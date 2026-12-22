# Ejemplos verificados de tokio

Verificados en diciembre de 2026 (Rust 1.100.1, edición 2024, tokio 1.55, tokio-util 0.7.20); confirma las versiones actuales. Compilan con `cargo clippy --all-targets -- -D warnings`. Dependencias y features: ver `ejemplos.md`.

## tokio: JoinSet, Semaphore, spawn_blocking, select!, timeout y async closures

```rust
// file: tokio_core.rs
use std::sync::Arc;
use std::time::Duration;

use tokio::sync::{Semaphore, mpsc, oneshot};
use tokio::task::JoinSet;
use tokio::time::{interval, timeout};
use tokio_util::sync::CancellationToken;

// Bounded concurrency; dropping the JoinSet aborts what is left.
async fn process_batch(ids: Vec<u32>, limit: usize) -> Vec<u32> {
    let permits = Arc::new(Semaphore::new(limit));
    let mut set = JoinSet::new();
    for id in ids {
        let permits = Arc::clone(&permits);
        set.spawn(async move {
            let _permit = permits.acquire_owned().await.expect("semaphore open");
            tokio::time::sleep(Duration::from_millis(5)).await;
            id * 2
        });
    }
    let mut out = Vec::new();
    while let Some(res) = set.join_next().await {
        match res {
            Ok(v) => out.push(v),
            Err(e) => eprintln!("task failed: {e}"), // panic or abort: decide, do not ignore
        }
    }
    out.sort_unstable();
    out
}

async fn heavy_hash(data: Vec<u8>) -> Result<u64, tokio::task::JoinError> {
    tokio::task::spawn_blocking(move || {
        data.iter().fold(0u64, |a, b| a.wrapping_mul(31) ^ u64::from(*b))
    })
    .await
}

// rx.recv() is cancel-safe: losing the race loses no message.
async fn worker_loop(mut rx: mpsc::Receiver<String>, token: CancellationToken) -> usize {
    let mut tick = interval(Duration::from_millis(50));
    let mut handled = 0;
    loop {
        tokio::select! {
            () = token.cancelled() => break,
            _ = tick.tick() => {}
            msg = rx.recv() => match msg {
                Some(_m) => handled += 1,
                None => break,
            },
        }
    }
    rx.close();
    while rx.recv().await.is_some() {
        handled += 1; // drain what is already queued
    }
    handled
}

async fn request_with_timeout() -> Result<u8, &'static str> {
    let (tx, rx) = oneshot::channel::<u8>();
    tokio::spawn(async move {
        let _ = tx.send(7); // Err only if the receiver is gone: fine to ignore
    });
    match timeout(Duration::from_secs(1), rx).await {
        Ok(Ok(v)) => Ok(v),
        Ok(Err(_)) => Err("sender dropped"),
        Err(_) => Err("timeout"),
    }
}

// Async closures (≥1.85): the future may borrow from the capture.
async fn retry<F>(mut op: F, attempts: u32) -> Option<u32>
where
    F: AsyncFnMut(u32) -> Option<u32>,
{
    for n in 1..=attempts {
        if let Some(v) = op(n).await {
            return Some(v);
        }
    }
    None
}

#[tokio::main]
async fn main() {
    assert_eq!(process_batch(vec![1, 2, 3, 4], 2).await, vec![2, 4, 6, 8]);
    assert!(heavy_hash(vec![1, 2, 3]).await.is_ok());

    let (tx, rx) = mpsc::channel(16);
    let token = CancellationToken::new();
    let h = tokio::spawn(worker_loop(rx, token.clone()));
    for i in 0..3 {
        tx.send(format!("m{i}")).await.expect("receiver alive");
    }
    tokio::time::sleep(Duration::from_millis(20)).await;
    token.cancel();
    assert_eq!(h.await.expect("no panic"), 3);

    assert_eq!(request_with_timeout().await, Ok(7));

    let mut seen = Vec::new();
    let r = retry(
        async |n| {
            seen.push(n);
            (n == 3).then_some(n * 10)
        },
        5,
    )
    .await;
    assert_eq!(r, Some(30));
    assert_eq!(seen, [1, 2, 3]);
    println!("ok");
}
```

## select! sin recrear el future (cancel-safety)

Una lectura no cancel-safe (`read_exact`) va fuera de las ramas, fijada una vez y reutilizada con `&mut`.

```rust
// file: select_pinned.rs
use std::time::Duration;

use tokio::io::{AsyncReadExt, duplex};
use tokio_util::sync::CancellationToken;

#[tokio::main]
async fn main() {
    let (mut client, mut server) = duplex(64);
    let token = CancellationToken::new();

    tokio::spawn(async move {
        use tokio::io::AsyncWriteExt;
        client.write_all(b"ab").await.expect("write");
        tokio::time::sleep(Duration::from_millis(30)).await;
        client.write_all(b"cd").await.expect("write");
    });

    let mut buf = [0u8; 4];
    // Created once; `&mut fut` keeps the partial progress across loop iterations.
    let read = server.read_exact(&mut buf);
    tokio::pin!(read);
    let mut ticks = 0;
    loop {
        tokio::select! {
            biased; // shutdown is polled first
            () = token.cancelled() => return,
            r = &mut read => {
                r.expect("read");
                break;
            }
            () = tokio::time::sleep(Duration::from_millis(10)) => ticks += 1,
        }
    }
    assert!(ticks >= 1);
    assert_eq!(&buf, b"abcd");
    println!("ok");
}
```

## Apagado ordenado

```rust
// file: graceful_shutdown.rs
use std::time::Duration;

use tokio::signal::unix::{SignalKind, signal};
use tokio::time::timeout;
use tokio_util::sync::CancellationToken;
use tokio_util::task::TaskTracker;

async fn worker(id: u32, token: CancellationToken) {
    loop {
        tokio::select! {
            () = token.cancelled() => break,
            () = tokio::time::sleep(Duration::from_millis(10)) => {}
        }
    }
    // Cleanup of in-flight work goes here, bounded by the caller's deadline.
    eprintln!("worker {id} drained");
}

#[tokio::main]
async fn main() -> std::io::Result<()> {
    let token = CancellationToken::new();
    let tracker = TaskTracker::new();
    for id in 0..3 {
        tracker.spawn(worker(id, token.child_token()));
    }
    tracker.close(); // no new tasks; wait() resolves when the existing ones end

    // Stop source: Ctrl-C and SIGTERM (the normal stop signal in containers).
    let mut term = signal(SignalKind::terminate())?;
    tokio::select! {
        _ = tokio::signal::ctrl_c() => {}
        _ = term.recv() => {}
        // Demo only: stop by itself so the example terminates.
        () = tokio::time::sleep(Duration::from_millis(50)) => {}
    }

    token.cancel();
    // Bounded drain: do not hang a deploy on a stuck task. TaskTracker does not abort:
    // on timeout we only stop waiting (with a JoinSet, call shutdown().await instead).
    if timeout(Duration::from_secs(5), tracker.wait()).await.is_err() {
        eprintln!("drain deadline exceeded; exiting anyway");
    }
    // Then close resources (DB pool, log flush).
    Ok(())
}
```
