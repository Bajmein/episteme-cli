# Ejemplos verificados de rust-async

Verificados en diciembre de 2026 con Rust 1.100.1, edición 2024, tokio 1.55, tokio-util 0.7.20 y rayon 1.12; confirma las versiones actuales antes de fijarlas. Cada bloque compila con `cargo clippy --all-targets -- -D warnings`, salvo el ❌ del final, que falla por diseño.

Dependencias (también para `ejemplos-tokio.md`): `rayon`, `tokio` (features `rt-multi-thread`, `macros`, `time`, `sync`, `signal`, `fs`, `io-util`; `test-util` en `dev-dependencies`) y `tokio-util` (features `rt`).

## Hilos, canales, locks, atómicos y rayon

```rust
// file: threads.rs
use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Condvar, Mutex, OnceLock, RwLock};
use std::thread;

use rayon::prelude::*;

// thread::scope (≥1.63): borrows from the stack, no Arc and no 'static.
fn sum_in_halves(data: &[u64]) -> u64 {
    let (left, right) = data.split_at(data.len() / 2);
    thread::scope(|s| {
        let a = s.spawn(|| left.iter().sum::<u64>());
        let b = s.spawn(|| right.iter().sum::<u64>());
        a.join().expect("thread a") + b.join().expect("thread b")
    })
}

// Bounded channel: send blocks when full (backpressure); dropping tx ends the consumer loop.
fn bounded_pipeline() -> Vec<u32> {
    let (tx, rx) = mpsc::sync_channel::<u32>(8);
    let producer = thread::spawn(move || {
        for i in 0..32 {
            if tx.send(i * i).is_err() {
                break; // receiver gone: shutdown, not a bug
            }
        }
    });
    let out: Vec<u32> = rx.iter().collect();
    producer.join().expect("producer");
    out
}

#[derive(Default)]
struct Cache {
    map: RwLock<HashMap<String, u64>>,
    hits: AtomicU64,
}

impl Cache {
    fn get(&self, key: &str) -> Option<u64> {
        // Poison tolerated: the map is valid even after a panic mid-insert.
        let guard = self.map.read().unwrap_or_else(|e| e.into_inner());
        let v = guard.get(key).copied();
        if v.is_some() {
            self.hits.fetch_add(1, Ordering::Relaxed); // independent counter: Relaxed
        }
        v
    }

    fn insert(&self, key: String, value: u64) {
        self.map
            .write()
            .unwrap_or_else(|e| e.into_inner())
            .insert(key, value);
    }
}

// Condvar always waits on a predicate (spurious wakeups are legal).
fn wait_for_flag() -> bool {
    let pair = Arc::new((Mutex::new(false), Condvar::new()));
    let pair2 = Arc::clone(&pair);
    let h = thread::spawn(move || {
        let (m, cv) = &*pair2;
        *m.lock().expect("mutex") = true;
        cv.notify_one();
    });
    let (m, cv) = &*pair;
    let ready = cv
        .wait_while(m.lock().expect("mutex"), |ready| !*ready)
        .expect("mutex");
    let v = *ready;
    drop(ready);
    h.join().expect("thread");
    v
}

fn global_config() -> &'static str {
    static CONFIG: OnceLock<String> = OnceLock::new();
    CONFIG.get_or_init(|| "expensive".to_owned())
}

fn squares_of_evens(v: &[u64]) -> u64 {
    v.par_iter().filter(|x| **x % 2 == 0).map(|x| x * x).sum()
}

fn main() {
    let data: Vec<u64> = (1..=100).collect();
    assert_eq!(sum_in_halves(&data), 5050);
    assert_eq!(bounded_pipeline().len(), 32);
    let c = Cache::default();
    c.insert("a".into(), 1);
    assert_eq!(c.get("a"), Some(1));
    assert!(wait_for_flag());
    assert_eq!(global_config(), "expensive");
    assert_eq!(squares_of_evens(&data), (1..=50u64).map(|i| (2 * i) * (2 * i)).sum());
    println!("ok");
}
```

## Future a mano y lock std en async

```rust
// file: futures_manual.rs
use std::future::Future;
use std::pin::Pin;
use std::task::{Context, Poll};
use std::time::Duration;

// A Future is an inert state machine until polled.
struct Countdown(u32);

impl Future for Countdown {
    type Output = &'static str;

    fn poll(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Self::Output> {
        if self.0 == 0 {
            Poll::Ready("done")
        } else {
            self.0 -= 1;
            // Pending without a registered waker would hang the task forever.
            cx.waker().wake_by_ref();
            Poll::Pending
        }
    }
}

struct Counter {
    value: std::sync::Mutex<u64>,
}

impl Counter {
    async fn bump_after_io(&self) -> u64 {
        tokio::time::sleep(Duration::from_millis(1)).await; // I/O first...
        let mut g = self.value.lock().unwrap_or_else(|e| e.into_inner()); // ...short lock after
        *g += 1;
        *g // guard dropped here, before any later .await
    }
}

#[tokio::main]
async fn main() {
    assert_eq!(Countdown(3).await, "done");
    let c = Counter { value: std::sync::Mutex::new(0) };
    assert_eq!(c.bump_after_io().await, 1);
    println!("ok");
}
```

## Prueba determinista con reloj pausado

Requiere `tokio` con la feature `test-util` en `[dev-dependencies]`; sin ella no compila.

```rust
// file: paused_clock.rs
fn main() {}

#[cfg(test)]
mod tests {
    use std::time::Duration;
    use tokio::time::{Instant, timeout};

    async fn slow() -> u8 {
        tokio::time::sleep(Duration::from_secs(3600)).await;
        1
    }

    #[tokio::test(start_paused = true)]
    async fn timeout_expires_without_waiting() {
        let t0 = Instant::now();
        assert!(timeout(Duration::from_secs(5), slow()).await.is_err());
        assert_eq!(t0.elapsed(), Duration::from_secs(5));
    }
}
```

## Contraste: anti-patrones async

El ❌ compila, pero `cargo clippy -- -D warnings` lo rechaza con `await_holding_lock`; el resto de sus fallos solo se ven en producción.

```rust
// file: bad_async.rs
use std::sync::Mutex;
use std::time::Duration;

async fn bad(m: &Mutex<Vec<u32>>) {
    let mut g = m.lock().unwrap(); // ❌ unwrap + std guard held across await
    tokio::time::sleep(Duration::from_millis(1)).await; // ❌ await with the lock taken
    g.push(1);
}

async fn blocks() {
    std::thread::sleep(Duration::from_secs(1)); // ❌ blocks a runtime worker
    let _ = std::fs::read_to_string("/etc/hostname"); // ❌ sync I/O on the reactor
}

#[tokio::main]
async fn main() {
    let m = Mutex::new(vec![]);
    bad(&m).await;
    blocks().await;
    tokio::spawn(async { /* ❌ dropped JoinHandle: errors and panics are lost */ });
}
```

```rust
// file: good_async.rs
use std::sync::Mutex;
use std::time::Duration;

use tokio::task::JoinSet;

async fn good(m: &Mutex<Vec<u32>>) {
    tokio::time::sleep(Duration::from_millis(1)).await; // wait first...
    // ...then a short lock with no await inside; poisoning handled, not unwrapped.
    m.lock().unwrap_or_else(|e| e.into_inner()).push(1);
}

async fn does_not_block() -> std::io::Result<String> {
    tokio::time::sleep(Duration::from_millis(1)).await;
    tokio::fs::read_to_string("/etc/hostname").await // uses spawn_blocking inside
}

#[tokio::main]
async fn main() {
    let m = Mutex::new(vec![]);
    good(&m).await;
    let _ = does_not_block().await;

    let mut set = JoinSet::new();
    set.spawn(async { 1u8 });
    while let Some(r) = set.join_next().await {
        if let Err(e) = r {
            eprintln!("task failed: {e}");
        }
    }
}
```

| ❌ Anti-patrón | ✅ Patrón |
|---|---|
| `thread::spawn` + `Arc<Mutex<Vec<_>>>` para repartir un slice | `thread::scope` con `&[T]`/`split_at`, o `rayon::par_chunks` |
| `mpsc::channel()` no acotado con productor rápido y consumidor lento | `sync_channel(n)` / `tokio::sync::mpsc::channel(n)` |
| `tokio::spawn` sin límite por cada petición o mensaje | `JoinSet` + `Semaphore`, o `buffer_unordered(n)` |
| `read_exact` directo en una rama de `select!` | Tarea propia y `select!` sobre su canal, o el future fijado fuera del bucle |
