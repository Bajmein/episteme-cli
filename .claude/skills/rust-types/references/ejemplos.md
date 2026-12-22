# Ejemplos verificados

Compilados con Rust 1.100.1, edición 2024, `cargo clippy --all-targets -- -D warnings` y `cargo test`. Los bloques con `// no compila` se comprobaron aparte: fallan por el motivo indicado. Verificado en diciembre de 2026.

## GAT: lending iterator (≥1.65)

```rust
// ok: gat
pub trait LendingIter {
    type Item<'a>
    where
        Self: 'a;
    fn next<'a>(&'a mut self) -> Option<Self::Item<'a>>;
}

pub struct WindowsMut<'t, T> {
    slice: &'t mut [T],
    start: usize,
    size: usize,
}
impl<'t, T> WindowsMut<'t, T> {
    pub fn new(slice: &'t mut [T], size: usize) -> Self {
        Self { slice, start: 0, size }
    }
}
impl<T> LendingIter for WindowsMut<'_, T> {
    type Item<'a>
        = &'a mut [T]
    where
        Self: 'a;
    fn next(&mut self) -> Option<&mut [T]> {
        let w = self.slice[self.start..].get_mut(..self.size)?;
        self.start += 1;
        Some(w)
    }
}

#[test]
fn gat() {
    let mut data = [1, 2, 3, 4];
    let mut w = WindowsMut::new(&mut data, 2);
    while let Some(win) = w.next() {
        win[0] += 10;
    }
    assert_eq!(data, [11, 12, 13, 4]);
}
```

## Const generics: buffer sin heap, relación entre parámetros, `_`

```rust
// ok: constgen
pub struct Ring<T, const N: usize> {
    buf: [Option<T>; N],
    head: usize,
    len: usize,
}
impl<T, const N: usize> Ring<T, N> {
    pub fn new() -> Self {
        const { assert!(N > 0, "N must be > 0") }; // ≥1.79; falla al instanciar Ring<_, 0>
        Self { buf: [const { None }; N], head: 0, len: 0 }
    }
    /// Returns the evicted element when full.
    pub fn push(&mut self, v: T) -> Option<T> {
        if self.len == N {
            let old = self.buf[self.head].replace(v);
            self.head = (self.head + 1) % N;
            old
        } else {
            self.buf[(self.head + self.len) % N] = Some(v);
            self.len += 1;
            None
        }
    }
}
impl<T, const N: usize> Default for Ring<T, N> {
    fn default() -> Self {
        Self::new()
    }
}

// Stable stand-in for `[u8; N + 1]`: two parameters and a check at instantiation.
pub fn push_byte<const N: usize, const M: usize>(a: [u8; N], tail: u8) -> [u8; M] {
    const { assert!(M == N + 1, "M must be N + 1") };
    std::array::from_fn(|i| if i < N { a[i] } else { tail })
}

pub fn header() -> [u8; 4] {
    let h: [u8; _] = [0xDE, 0xAD, 0xBE, 0xEF]; // ≥1.89
    h
}

#[test]
fn constgen() {
    let mut r: Ring<u8, 2> = Ring::new();
    assert_eq!(r.push(1), None);
    r.push(2);
    assert_eq!(r.push(3), Some(1));
    let b: [u8; 3] = push_byte([1, 2], 9);
    assert_eq!(b, [1, 2, 9]);
    assert_eq!(header().len(), 4);
}
```

```rust
// no compila: aritmética sobre un parámetro const (necesita generic_const_exprs, [nightly])
pub fn grow<const N: usize>(a: [u8; N]) -> [u8; N + 1] {
    let mut out = [0; N + 1];
    out[..N].copy_from_slice(&a);
    out
}
```

## RPIT con `use<..>`, RPITIT y futuro `Send`

```rust
// ok: impltrait
use std::future::Future;

// 2024: without `use<'a>` this would also capture the lifetime of `_tag`.
pub fn evens<'a>(v: &'a [u32], _tag: &str) -> impl Iterator<Item = u32> + use<'a> {
    v.iter().copied().filter(|n| n % 2 == 0)
}

pub fn indices_of_len(input: &str) -> impl Iterator<Item = usize> + use<> {
    0..input.len()
}

pub trait Repo {
    // In the trait declaration `use<..>` must name `Self`.
    fn ids(&self, prefix: &str) -> impl Iterator<Item = usize> + use<Self>;
    // `Send` future: generic callers can hand it to a multithreaded executor.
    fn load(&self, id: u32) -> impl Future<Output = Option<String>> + Send;
}

pub struct Mem(pub Vec<(u32, String)>);
impl Repo for Mem {
    // In the impl `Self` is an alias: `use<>` (or the impl parameters) only.
    fn ids(&self, prefix: &str) -> impl Iterator<Item = usize> + use<> {
        0..self.0.len() + prefix.len()
    }
    async fn load(&self, id: u32) -> Option<String> {
        self.0.iter().find(|(i, _)| *i == id).map(|(_, s)| s.clone())
    }
}

#[test]
fn impltrait() {
    use std::pin::pin;
    use std::task::{Context, Poll, Waker};
    let data = [1, 2, 3, 4];
    let r = {
        let tag = String::from("t");
        evens(&data, &tag).collect::<Vec<_>>() // `tag` may die
    };
    assert_eq!(r, [2, 4]);
    let it = {
        let tmp = String::from("abcd");
        indices_of_len(&tmp)
    };
    assert_eq!(it.count(), 4);
    let m = Mem(vec![(1, "a".into())]);
    assert_eq!(m.ids("ab").count(), 3);
    let mut fut = pin!(m.load(1));
    let mut cx = Context::from_waker(Waker::noop()); // ≥1.85
    match fut.as_mut().poll(&mut cx) {
        Poll::Ready(v) => assert_eq!(v.as_deref(), Some("a")),
        Poll::Pending => unreachable!(),
    }
}
```

```rust
// no compila: E0799, `Self` no se puede nombrar en `use<..>` dentro del impl
pub trait Store {
    fn ids(&self) -> impl Iterator<Item = usize> + use<Self>;
}
pub struct Mem;
impl Store for Mem {
    fn ids(&self) -> impl Iterator<Item = usize> + use<Self> {
        0..3
    }
}
```

```rust
// no compila: en 2024 el iterador captura el préstamo de `input`
pub fn indices(input: &str) -> impl Iterator<Item = usize> {
    0..input.len()
}
pub fn demo() {
    let it = {
        let tmp = String::from("abcd");
        indices(&tmp)
    };
    let _ = it.count();
}
```

## Typestate, `PhantomData`, auto traits como contrato

```rust
// ok: typestate
use std::cell::Cell;
use std::marker::PhantomData;

pub struct Closed;
pub struct Open;

pub struct Conn<S> {
    log: Vec<String>,
    _s: PhantomData<fn() -> S>, // Send + Sync always, covariant
}
impl Conn<Closed> {
    pub fn new() -> Self {
        Self { log: vec![], _s: PhantomData }
    }
    pub fn open(mut self) -> Conn<Open> {
        self.log.push("open".into());
        Conn { log: self.log, _s: PhantomData }
    }
}
impl Default for Conn<Closed> {
    fn default() -> Self {
        Self::new()
    }
}
impl Conn<Open> {
    pub fn send(&mut self, m: &str) {
        self.log.push(format!("send {m}"));
    }
    pub fn close(mut self) -> Vec<String> {
        self.log.push("close".into());
        self.log
    }
}

// Send but !Sync and invariant in T, on stable (no negative impls).
pub struct InvariantHandle<T> {
    id: u64,
    _inv: PhantomData<fn(T) -> T>,
    _not_sync: PhantomData<Cell<()>>,
}
impl<T> InvariantHandle<T> {
    pub fn new(id: u64) -> Self {
        Self { id, _inv: PhantomData, _not_sync: PhantomData }
    }
    pub fn id(&self) -> u64 {
        self.id
    }
}

const fn assert_send_sync<T: Send + Sync>() {}
const fn assert_send<T: Send>() {}
const _: () = assert_send_sync::<Conn<Open>>();
const _: () = assert_send::<InvariantHandle<String>>();

#[test]
fn typestate() {
    let mut c = Conn::new().open();
    c.send("hi");
    assert_eq!(c.close(), ["open", "send hi", "close"]);
    assert_eq!(InvariantHandle::<u8>::new(7).id(), 7);
}
```

```rust
// no compila: `send` no existe en Conn<Closed>
pub struct Closed;
pub struct Open;
pub struct Conn<S>(std::marker::PhantomData<fn() -> S>);
impl Conn<Open> {
    pub fn send(&self) {}
}
pub fn demo(c: Conn<Closed>) {
    c.send();
}
```

```rust
// no compila: Cell<&str> es invariante, no se acorta el lifetime
use std::cell::Cell;
fn shorten<'long: 'short, 'short>(c: &'short Cell<&'long str>) -> &'short Cell<&'short str> {
    c
}
```

```rust
// no compila: PhantomData<*const ()> quita Send, la aserción lo detecta
use std::marker::PhantomData;
pub struct Handle(PhantomData<*const ()>);
const fn assert_send<T: Send>() {}
const _: () = assert_send::<Handle>();
```

## `!` como tipo (≥1.100) y patrón irrefutable (≥1.82)

```rust
// ok: never
use std::convert::Infallible;

pub fn always(n: u32) -> Result<u32, Infallible> {
    Ok(n)
}
pub fn unwrap_never(r: Result<u32, Infallible>) -> u32 {
    let Ok(v) = r;
    v
}
pub fn unwrap_bang(r: Result<u32, !>) -> u32 {
    // ≥1.100: `Infallible` is an alias of `!`
    let Ok(v) = r;
    v
}
const _: () = assert!(size_of::<Result<u64, !>>() == size_of::<u64>());

#[test]
fn never() {
    assert_eq!(unwrap_never(always(5)), 5);
    assert_eq!(unwrap_bang(always(6)), 6);
}
```
