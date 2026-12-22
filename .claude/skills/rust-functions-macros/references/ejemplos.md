# Ejemplos: closures, iteradores y proc-macros

Verificados con Rust 1.100, edición 2024 (closures async ≥1.85), `cargo clippy --all-targets -- -D warnings` y `cargo test` en diciembre de 2026. Los ❌ compilan o fallan como dice el comentario.

## Closures: cota, `move`, capturas disjuntas, async

```rust
pub fn once<T>(f: impl FnOnce() -> T) -> T {
    f()
}

pub fn repeat(mut f: impl FnMut() -> u32, n: usize) -> Vec<u32> {
    (0..n).map(|_| f()).collect()
}

// `move`: sin él, E0373 (la closure presta `n` y sale de la función).
pub fn adder(n: i32) -> impl Fn(i32) -> i32 {
    move |x| x + n
}

// Closures distintas por rama: Box<dyn Fn> obligatorio; el alias evita type_complexity.
pub type Op = Box<dyn Fn(f64, f64) -> f64>;

pub fn op(name: &str) -> Option<Op> {
    match name {
        "add" => Some(Box::new(|a, b| a + b)),
        "pow" => Some(Box::new(f64::powf)), // un fn item también es Fn
        _ => None,
    }
}

pub struct Cfg {
    pub factor: u32,
    pub name: String,
}

// Captura disjunta (2021+): la closure toma solo `cfg.factor`.
pub fn scale(cfg: &mut Cfg, xs: &[u32]) -> Vec<u32> {
    let by_factor = |x: &u32| x * cfg.factor;
    cfg.name.push('!');
    xs.iter().map(by_factor).collect()
}

// AsyncFn (≥1.85): el futuro puede tomar prestado de la closure.
pub async fn twice<F>(f: F, x: u32) -> u32
where
    F: AsyncFn(u32) -> u32,
{
    f(x).await + f(x + 1).await
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::task::{Context, Poll, Waker};

    fn block_on<T>(fut: impl Future<Output = T>) -> T {
        let mut fut = std::pin::pin!(fut);
        let mut cx = Context::from_waker(Waker::noop());
        loop {
            if let Poll::Ready(v) = fut.as_mut().poll(&mut cx) {
                return v;
            }
        }
    }

    #[test]
    fn closures() {
        let mut c = 0;
        assert_eq!(repeat(|| { c += 1; c }, 3), vec![1, 2, 3]);
        assert_eq!(once(|| 7), 7);
        assert_eq!(adder(2)(3), 5);
        assert_eq!(op("pow").unwrap()(2.0, 3.0), 8.0);
        let mut cfg = Cfg { factor: 3, name: "a".into() };
        assert_eq!(scale(&mut cfg, &[1, 2]), vec![3, 6]);
        assert_eq!(cfg.name, "a!");
        assert_eq!(block_on(twice(async |x| x * 10, 1)), 30);
    }
}
```

```rust
// ❌ `self.helper()` dentro de la closure captura `self` entero: E0500 (la closure pide acceso único a `*self`, ya prestado).
pub struct Counter {
    pub items: Vec<u32>,
    pub total: u32,
}

impl Counter {
    fn weight(&self) -> u32 {
        2
    }

    pub fn bad(&mut self) {
        self.items.iter().for_each(|x| self.total += x * self.weight());
    }
}
```

```rust
// ✅ Extrae lo que necesitas a locales antes de la closure.
pub struct Counter {
    pub items: Vec<u32>,
    pub total: u32,
}

impl Counter {
    fn weight(&self) -> u32 {
        2
    }

    pub fn good(&mut self) {
        let w = self.weight();
        let total = &mut self.total;
        self.items.iter().for_each(|x| *total += x * w);
    }
}
```

## Iteradores

```rust
use std::iter::FusedIterator;
use std::ops::ControlFlow;

// `collect::<Result<_, _>>()`: corta en el primer error, sin vectores intermedios.
pub fn parse_all(input: &str) -> Result<Vec<u32>, std::num::ParseIntError> {
    input
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(str::parse)
        .collect()
}

// `try_fold` + ControlFlow: corte temprano sin estado mutable externo.
pub fn bounded_sum(xs: &[u64], max: u64) -> Result<u64, u64> {
    match xs.iter().try_fold(0u64, |acc, &n| {
        let next = acc.saturating_add(n);
        if next > max { ControlFlow::Break(next) } else { ControlFlow::Continue(next) }
    }) {
        ControlFlow::Continue(t) => Ok(t),
        ControlFlow::Break(t) => Err(t),
    }
}

// Iterador propio: size_hint exacto permite preasignar en `collect`.
pub struct StepRange {
    current: u64,
    end: u64,
    step: u64,
}

impl StepRange {
    pub const fn new(start: u64, end: u64, step: u64) -> Self {
        assert!(step > 0);
        Self { current: start, end, step }
    }
}

impl Iterator for StepRange {
    type Item = u64;

    fn next(&mut self) -> Option<u64> {
        if self.current >= self.end {
            return None;
        }
        let item = self.current;
        self.current = self.current.saturating_add(self.step);
        Some(item)
    }

    fn size_hint(&self) -> (usize, Option<usize>) {
        let left = self.end.saturating_sub(self.current).div_ceil(self.step);
        match usize::try_from(left) {
            Ok(n) => (n, Some(n)),
            Err(_) => (usize::MAX, None),
        }
    }
}

impl FusedIterator for StepRange {}

// Devolver un iterador perezoso; en 2024 `impl Trait` ya captura el lifetime de `xs`.
pub fn even_squares(xs: &[u32]) -> impl Iterator<Item = u32> {
    xs.iter().filter(|x| **x % 2 == 0).map(|x| x * x)
}

// `windows` en vez de índices; `total_cmp` en vez de `partial_cmp().unwrap()`.
pub fn deltas(xs: &[i64]) -> Vec<i64> {
    xs.windows(2).map(|w| w[1] - w[0]).collect()
}

pub fn max_f64(xs: &[f64]) -> Option<f64> {
    xs.iter().copied().max_by(f64::total_cmp)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn iterators() {
        assert_eq!(parse_all("1\n# c\n 2 \n"), Ok(vec![1, 2]));
        assert!(parse_all("1\nx").is_err());
        assert_eq!(bounded_sum(&[1, 2, 3], 10), Ok(6));
        assert_eq!(bounded_sum(&[5, 6, 7], 10), Err(11));
        let r = StepRange::new(0, 10, 3);
        assert_eq!(r.size_hint(), (4, Some(4)));
        assert_eq!(r.collect::<Vec<_>>(), vec![0, 3, 6, 9]);
        assert_eq!(even_squares(&[1, 2, 4]).collect::<Vec<_>>(), vec![4, 16]);
        assert_eq!(deltas(&[1, 4, 9]), vec![3, 5]);
        assert!(max_f64(&[1.0, f64::NAN]).unwrap().is_nan()); // total_cmp: NaN ordena por encima de todo
        assert_eq!(max_f64(&[1.0, 3.0, 2.0]), Some(3.0));
    }
}
```

```rust
// ❌ `map` perezoso por su efecto: no hace nada (rustc: unused_must_use y map_unit_fn, ambos en el grupo unused; `clippy::option_map_unit_fn` para `Option::map`);
// el bucle por índice dispara clippy::needless_range_loop.
pub fn bad_sum(xs: &[u32]) -> u32 {
    let mut t = 0;
    for i in 0..xs.len() {
        t += xs[i];
    }
    t
}

pub fn bad_push(xs: &[u32], out: &mut Vec<u32>) {
    xs.iter().map(|x| out.push(*x));
}
```

```rust
// ✅ Consumidor directo y `extend` para el efecto.
pub fn sum(xs: &[u32]) -> u32 {
    xs.iter().sum()
}

pub fn push(xs: &[u32], out: &mut Vec<u32>) {
    out.extend_from_slice(xs);
}
```

## Macros procedurales: esqueleto sin dependencias

Crate `my_macros` con `[lib] proc-macro = true` y `edition = "2024"`, sin dependencias. Un derive real parsea con `syn::parse_macro_input!`, genera con `quote!` y reporta con `syn::Error::to_compile_error()`.

```rust
use proc_macro::{TokenStream, TokenTree};

/// Function-like: `answer!()` expande a `42u32`.
#[proc_macro]
pub fn answer(_input: TokenStream) -> TokenStream {
    "42u32".parse().expect("valid literal")
}

/// Derive: añade `impl T { pub const NAME: &'static str = "T"; }`.
#[proc_macro_derive(Name)]
pub fn derive_name(input: TokenStream) -> TokenStream {
    let mut it = input.into_iter().skip_while(
        |t| !matches!(t, TokenTree::Ident(i) if matches!(i.to_string().as_str(), "struct" | "enum")),
    );
    it.next();
    let Some(TokenTree::Ident(name)) = it.next() else {
        return r#"compile_error!("Name only derives on struct or enum");"#
            .parse()
            .expect("valid tokens");
    };
    format!("impl {name} {{ pub const NAME: &'static str = \"{name}\"; }}")
        .parse()
        .expect("valid impl")
}

/// Atributo: recibe el ítem y debe devolverlo (aquí, intacto).
#[proc_macro_attribute]
pub fn trace(_args: TokenStream, item: TokenStream) -> TokenStream {
    item
}
```

Test de integración en `tests/expand.rs` del mismo crate:

```rust
use my_macros::{Name, answer, trace};

#[derive(Name)]
struct Client;

#[trace]
fn f() -> u32 {
    answer!()
}

#[test]
fn expands() {
    assert_eq!(Client::NAME, "Client");
    assert_eq!(f(), 42);
}
```
