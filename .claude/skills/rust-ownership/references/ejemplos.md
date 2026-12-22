# Ejemplos verificados

Compilados con Rust 1.100.1, edición 2024: `cargo clippy --all-targets -- -D warnings` y `cargo test` sin avisos. Los bloques ❌ se comprobaron por separado y fallan con el código indicado. Los de `Cow`, rutas, `?Sized`, `Box::map` y layout están en [cadenas-y-layout.md](cadenas-y-layout.md) y [punteros-y-mutabilidad.md](punteros-y-mutabilidad.md). Identificadores en inglés; adáptalos al proyecto.

## Préstamos y disjunción

```rust
use std::collections::HashMap;
use std::sync::Mutex;

// Borrow in the signature: &str and &[T], not &String and &Vec<T>
pub fn total_len(items: &[String], sep: &str) -> usize {
    items.iter().map(String::len).sum::<usize>() + sep.len() * items.len().saturating_sub(1)
}

// Return ownership when the reference could not live long enough
pub fn greeting(name: &str) -> String {
    format!("hello, {name}")
}

// entry: one lookup, no clone of the key
pub fn count_words(text: &str) -> HashMap<&str, u32> {
    let mut m = HashMap::new();
    for w in text.split_whitespace() {
        *m.entry(w).or_default() += 1;
    }
    m
}

// Move out of a &mut without cloning
pub fn drain_buf(buf: &mut Vec<u8>) -> Vec<u8> {
    std::mem::take(buf)
}

// Split the exclusive borrow: disjoint struct fields
pub struct Pipe {
    pub input: Vec<u8>,
    pub output: Vec<u8>,
}

impl Pipe {
    pub fn forward(&mut self, n: usize) {
        let (src, dst) = (&self.input, &mut self.output);
        dst.extend_from_slice(&src[..n.min(src.len())]);
    }
}

// Split the exclusive borrow: disjoint slice halves
pub fn add_upper_half(v: &mut [i32]) {
    let mid = v.len() / 2;
    let (lo, hi) = v.split_at_mut(mid);
    for (a, b) in lo.iter_mut().zip(hi.iter()) {
        *a += *b;
    }
}

pub fn swap_ends(v: &mut [i32]) {
    if let Some((first, rest)) = v.split_first_mut()
        && let Some(last) = rest.last_mut()
    {
        std::mem::swap(first, last);
    }
}

// Edition 2024: the temporary of the tail expression drops before the locals
pub fn locked_len() -> usize {
    let m = Mutex::new(vec![1u8, 2]);
    m.lock().unwrap().len() // 2021: E0597; 2024: compiles
}

// Edition 2024: the `if let` temporary drops before `else` (2021: deadlock)
pub fn take_or_mark(m: &Mutex<Option<u8>>) {
    if let Some(v) = m.lock().unwrap().take() {
        let _ = v;
    } else {
        *m.lock().unwrap() = Some(0);
    }
}

// Stable alternative to NLL problem #3
pub fn get_or_insert(m: &mut HashMap<u32, String>, k: u32) -> &String {
    m.entry(k).or_default()
}
```

## Lifetimes

```rust
pub struct Parser<'a> {
    input: &'a str,
    pos: usize,
}

impl<'a> Parser<'a> {
    pub fn new(input: &'a str) -> Self {
        Self { input, pos: 0 }
    }

    /// The token lives as long as `input`, not as long as `&mut self`.
    pub fn next_token(&mut self) -> Option<&'a str> {
        let rest = self.input[self.pos..].trim_start();
        if rest.is_empty() {
            return None;
        }
        let start = self.input.len() - rest.len();
        let end = rest.find(char::is_whitespace).map_or(self.input.len(), |i| start + i);
        self.pos = end;
        Some(&self.input[start..end])
    }
}

/// Two sources: the output depends only on `a`; `b` may be a temporary.
pub fn first<'a>(a: &'a str, _b: &str) -> &'a str {
    a
}

// Edition 2024: the returned impl Trait captures `x`; `use<>` opts out.
pub fn bytes_of(x: &str) -> impl Iterator<Item = u8> + use<> {
    x.as_bytes().to_vec().into_iter()
}
```

## RAII y Drop

```rust
use std::cell::RefCell;
use std::mem::DropGuard;
use std::sync::Mutex;

pub struct Trace<'a>(pub &'static str, pub &'a RefCell<Vec<&'static str>>);

impl Drop for Trace<'_> {
    fn drop(&mut self) {
        self.1.borrow_mut().push(self.0);
    }
}

pub fn drop_order() -> Vec<&'static str> {
    let log = RefCell::new(Vec::new());
    {
        let _a = Trace("a", &log);
        let _b = Trace("b", &log);
        let _ = Trace("temp", &log); // `_` drops at once
        let _c = Trace("c", &log);
    } // locals drop in reverse order of declaration
    log.into_inner()
}

/// >=1.100: rollback unless `dismiss` is called.
pub fn commit_or_rollback(log: &RefCell<Vec<&'static str>>, ok: bool) {
    let guard = DropGuard::new((), |()| log.borrow_mut().push("rollback"));
    if ok {
        DropGuard::dismiss(guard);
        log.borrow_mut().push("commit");
    }
}

/// `let _g` keeps the lock until the end of the scope.
pub fn guarded(m: &Mutex<u32>) -> bool {
    let _g = m.lock().unwrap();
    m.try_lock().is_err() // still held
}
```

## Punteros inteligentes

```rust
use std::cell::RefCell;
use std::rc::{Rc, Weak};
use std::sync::{Arc, Mutex};

pub struct Node {
    pub name: String,
    pub parent: RefCell<Weak<Node>>, // Weak upwards: no Rc cycle
    pub children: RefCell<Vec<Rc<Node>>>,
}

impl Node {
    pub fn new(name: &str) -> Rc<Self> {
        Rc::new(Self {
            name: name.into(),
            parent: RefCell::new(Weak::new()),
            children: RefCell::default(),
        })
    }

    pub fn add(parent: &Rc<Self>, child: Rc<Self>) {
        *child.parent.borrow_mut() = Rc::downgrade(parent);
        parent.children.borrow_mut().push(child);
    }

    pub fn path(&self) -> String {
        match self.parent.borrow().upgrade() {
            Some(p) => format!("{}/{}", p.path(), self.name),
            None => self.name.clone(),
        }
    }
}

pub fn shared_counter(threads: usize) -> usize {
    let total = Arc::new(Mutex::new(0usize));
    std::thread::scope(|s| {
        for _ in 0..threads {
            let total = Arc::clone(&total);
            s.spawn(move || *total.lock().unwrap() += 1);
        }
    });
    Arc::try_unwrap(total).unwrap().into_inner().unwrap()
}

/// With `scope` no `Arc` is needed: the threads borrow the local data.
pub fn scoped_sum(data: &[u32]) -> u32 {
    let (a, b) = data.split_at(data.len() / 2);
    std::thread::scope(|s| {
        let h = s.spawn(|| a.iter().sum::<u32>());
        b.iter().sum::<u32>() + h.join().unwrap()
    })
}
```

## Mutabilidad interior

```rust
use std::cell::{Cell, OnceCell, RefCell};
use std::collections::HashMap;
use std::sync::LazyLock;

static ENV: LazyLock<HashMap<&'static str, &'static str>> =
    LazyLock::new(|| HashMap::from([("mode", "prod")]));

pub fn mode() -> &'static str {
    ENV["mode"]
}

pub struct Cache {
    hits: Cell<u32>,          // Copy, no references inside: Cell
    computed: OnceCell<u64>,  // initialised once
}

impl Cache {
    pub fn new() -> Self {
        Self { hits: Cell::new(0), computed: OnceCell::new() }
    }

    pub fn value(&self) -> u64 {
        self.hits.set(self.hits.get() + 1);
        *self.computed.get_or_init(|| 42) // &self, not &mut self
    }

    pub fn hits(&self) -> u32 {
        self.hits.get()
    }
}

impl Default for Cache {
    fn default() -> Self {
        Self::new()
    }
}

/// Keep the `RefMut` in a short block; `try_borrow_mut` turns the panic into a `Result`.
pub fn push_checked(cell: &RefCell<Vec<u8>>, b: u8) -> bool {
    match cell.try_borrow_mut() {
        Ok(mut v) => {
            v.push(b);
            true
        }
        Err(_) => false,
    }
}
```

## Polonius [nightly]

Compila solo con `cargo +nightly` (verificado con 1.103.0-nightly del 2026-12-20); en stable da E0502. La alternativa estable es `entry` (`get_or_insert` arriba).

```rust
use std::collections::HashMap;
pub fn get_or_insert(m: &mut HashMap<u32, String>, k: u32) -> &String {
    if let Some(v) = m.get(&k) {
        return v;
    }
    m.insert(k, String::new());
    &m[&k]
}
```

## ❌ No compilan

Cada uno se probó en su propio archivo.

### E0382: uso tras move

```rust
fn main() {
    let v = vec![1u8];
    let w = v;
    println!("{}", v.len() + w.len()); // E0382
}
```

### E0515: referencia a un local

```rust
pub fn dangling(n: u32) -> &'static String {
    let s = n.to_string();
    &s // E0515
}
```

### E0502: `&mut` con un `&` vivo

```rust
fn main() {
    let mut v = vec![1u8];
    let first = &v[0];
    v.push(1); // E0502
    println!("{first}");
}
```

### E0373: closure sin `move` en un hilo

```rust
fn main() {
    let v = vec![1];
    let h = std::thread::spawn(|| println!("{v:?}")); // E0373
    h.join().unwrap();
}
```

### E0793: referencia a campo de `repr(packed)`

```rust
#[repr(packed)]
struct P { a: u8, b: u32 }
fn main() {
    let p = P { a: 1, b: 2 };
    let r = &p.b; // E0793
    println!("{} {r}", p.a);
}
```

### `static_mut_refs`: error en 2024

```rust
static mut N: u32 = 0;
fn main() {
    let r = unsafe { &mut N }; // static_mut_refs (deny in 2024)
    *r += 1;
}
```

## ❌ Compilan con aviso o fallan en ejecución

`&Vec`/`&String` avisan con `clippy::ptr_arg`; `let _ =` con un lock es error de rustc (`let_underscore_lock`, deny por defecto).

```rust
use std::sync::Mutex;
pub fn a1(v: &Vec<String>, s: &String) -> usize { v.len() + s.len() }
pub fn guard(m: &Mutex<u32>) -> bool {
    let _ = m.lock().unwrap(); // dropped at once
    m.try_lock().is_ok()
}
```

En ejecución, ambos entran en pánico (`RefCell already borrowed`; `not a char boundary`).

```rust
let c = RefCell::new(vec![1u8]);
let _r = c.borrow();
c.borrow_mut().push(1); // panic: BorrowMutError

let s = String::from("ñ");
let _ = &s[0..1]; // panic: not a char boundary
```
