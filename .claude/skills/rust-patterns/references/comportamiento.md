# Comportamiento: guards, estrategias, estados, visitor y mutabilidad interior

## Guards y `Drop`

- Guard propio: guarda lo necesario para deshacer y lo ejecuta en `drop` (restaurar directorio, borrar temporal, cerrar span, revertir transacción).
- Commit explícito: `Option<Cleanup>` o flag; `commit(self)` lo consume con `take()` y, si en `drop` queda `Some`, hace rollback.
- `Drop` no devuelve errores ni es `async`: si la limpieza puede fallar, ofrece `close(self) -> Result` y deja `Drop` como respaldo que ignora o registra. `BufWriter` ignora los errores de `flush` en `drop`.
- `drop` no corre con `mem::forget`, ciclos de `Rc`, `process::exit`, `panic = "abort"` ni al abortar un hilo: no sirve para garantizar seguridad (`unsafe`), la fuga es segura.
- Orden: los campos se destruyen en orden de declaración; las locales, en orden inverso. Un `drop` que entra en pánico durante un unwinding aborta el proceso.
- `std::mem::DropGuard` (≥1.100): clausura al soltarse; `DropGuard::dismiss` lo desarma y devuelve el valor. `scopeguard` 1.2.0 (`defer!`, `guard`) si el MSRV es menor. Para guards reutilizables, un tipo propio es más legible.
- `mem::take`, `mem::replace` y `Option::take` mueven un valor desde un `&mut` dejando uno válido: sirven para consumir campos en `drop` o en transiciones sin `clone`.

## Strategy

De más simple a más abierta: (1) enum con `match` si son pocas y cerradas; (2) closure `F: Fn(&Order) -> Money`, genérico (estático) o `Box<dyn Fn..>` (almacenado); (3) trait cuando hay varios métodos o estado propio; (4) `Box<dyn Trait + Send + Sync>` en un campo si se elige en ejecución. Empieza por 1 o 2. `impl<F: Fn(..)> Pricing for F` acepta ambas formas con una API, pero es un blanket impl: en un trait público, otros crates no podrán implementarlo para sus tipos si el compilador no descarta que sean `Fn`. Para inyección de dependencias el patrón es el mismo.

## Máquinas de estados con enum

- Cada variante lleva solo los datos válidos (`Connected { socket }`, no `socket: Option<_>`).
- Transición `fn next(self, ev: Event) -> State`: consumir `self` evita estados a medias. En `&mut self`, `mem::replace(&mut self.state, State::Poisoned)` o `mem::take` (exige `Default`).
- Si la transición in-place falla tras extraer el estado, restáuralo antes de devolver `Err`; si no, la máquina queda en `Default` o `Poisoned` sin aviso.
- `match (state, event)` exhaustivo; evita el `_ =>` que oculta combinaciones (clippy `wildcard_enum_match_arm`, `restriction`).
- Un enum no impide transiciones ilegales en compilación: elige enum si el estado viene de datos externos, typestate si el flujo lo controla el código.
- Deriva `Debug, Clone, PartialEq, Eq` en estados y eventos: la máquina se prueba como función pura (`assert_eq!(s.next(e), s2)`).

## Visitor y recorridos

- Enum cerrado (AST propio): un `match` por operación es el visitor; el compilador exige cubrir variantes nuevas.
- Estructura abierta o ajena con recorrido reutilizable: trait `Visit` con métodos por defecto que llaman a `walk_*` (`syn::visit::Visit`).
- Solo aplanar y consumir: iterador con pila explícita (`Vec`), sin recursión profunda en árboles grandes.
- Transformar: devuelve un árbol nuevo (`fn map(self, f) -> Expr`) en lugar de mutar con `&mut`.
- Grafos y árboles con enlace al padre: arena + índices (`Vec<Node>` con `NodeId(u32)`); `slotmap` e `id-arena` empaquetan el patrón.

## Mutabilidad interior con propósito

- `Cell<T>` (`T: Copy`) para contadores y flags en `&self`, sin coste.
- `RefCell<T>`: préstamos dinámicos, pánico `already borrowed` si se viola. Préstamos cortos, nunca devuelvas un `Ref` fuera del tipo, `try_borrow*` donde sea defendible. Un `borrow()` en la condición de un `if let` sigue vivo en el cuerpo (en 2024 se suelta antes del `else`, no antes del cuerpo): cierra el ámbito antes de `borrow_mut`.
- `OnceCell`/`OnceLock` (≥1.70) y `LazyLock` (≥1.80): valor calculado una vez; reemplazan `lazy_static` y `once_cell` en código nuevo.
- `Arc<Mutex<T>>` es el análogo concurrente de `Rc<RefCell<T>>`. Si `&RefCell<T>` o `Rc<RefCell<T>>` aparece en una firma pública, es un olor.
- Alternativas: separar datos que se mutan de los que se leen, pasar `&mut` explícito, IDs/arena, canales o `Vec` + índices.
- Cachés `RefCell<HashMap<..>>` u `OnceCell` mantienen `&self` en una API lógicamente inmutable, pero el tipo deja de ser `Sync`: documéntalo o usa `Mutex`/`OnceLock`.

## Anti-patrones

| Anti-patrón | Alternativa |
|---|---|
| `.clone()` para callar al borrow checker (copia con semántica distinta, oculta un diseño de propiedad errado) | `&`/`&mut`, acortar préstamos, mover, `mem::take`, índices; clona solo si necesitas propiedad independiente |
| `Rc<RefCell<T>>` / `Arc<Mutex<T>>` por defecto (pánicos, ciclos, acoplamiento oculto) | propiedad única + `&mut`, arena + IDs, canales |
| `Deref` como herencia | composición y delegación explícita |
| `unwrap`/`expect` en rutas de error reales | `?`, `Result` tipado, `let ... else`; `expect` solo para invariantes con mensaje |
| `String`/`&str` para todo | newtypes y enums |
| `&String`, `&Vec<T>`, `&PathBuf` en parámetros (clippy `ptr_arg`) | `&str`, `&[T]`, `&Path` |
| `bool` flags en firmas (`f(true, false)`) | enum de dos variantes o builder |
| `Box<dyn Trait>` prematuro | genérico o enum; `dyn` en el borde |
| `From`/`Into` para conversiones con pérdida | `TryFrom` |
| Genéricos con 5 bounds para un único uso | tipos concretos, generaliza después |
| `Option<Option<T>>`, `Result<Option<T>, E>` | enum propio con variantes nombradas |
| `mod utils`/`helpers`, structs «Manager» | módulos por dominio, una responsabilidad por tipo |
| `unsafe` por «optimización» sin medir | seguro primero; mide con `criterion`/`divan` |
| `#[derive(Default)]` en tipos con invariantes | `new` o builder |
| Errores `String` o `Box<dyn Error>` en una librería | `thiserror` con enum tipado |

Ante un `.clone()`: ¿necesito propiedad independiente? Ante `Rc<RefCell<..>>`: ¿una arena o un `&mut` lo resuelve? Ante `Deref` en un tipo propio: ¿es un puntero o una vista?

## Ejemplos verificados

Compilados con Rust 1.100.1, edición 2024, solo `std`, `clippy -D warnings` y `cargo test`.

```rust
// file: comportamiento.rs
use std::mem;

// Strategy: trait + impl para closures.
pub trait Pricing {
    fn price(&self, base: u32) -> u32;
}
impl<F: Fn(u32) -> u32> Pricing for F {
    fn price(&self, base: u32) -> u32 {
        self(base)
    }
}
pub struct Discount(pub u32); // estrategia con estado propio
impl Pricing for Discount {
    fn price(&self, base: u32) -> u32 {
        base - base * self.0 / 100
    }
}

pub struct Checkout {
    strategy: Box<dyn Pricing + Send + Sync>,
}
impl Checkout {
    pub fn new(s: impl Pricing + Send + Sync + 'static) -> Self {
        Self { strategy: Box::new(s) }
    }
    pub fn total(&self, base: u32) -> u32 {
        self.strategy.price(base)
    }
}

// Máquina de estados: datos solo en la variante donde son válidos.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Job {
    Pending,
    Running { attempt: u8 },
    Done { output: String },
    Failed { reason: String },
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Event {
    Start,
    Finish(String),
    Error(String),
}

impl Job {
    /// Pure transition: consumes the state and returns the next one.
    pub fn next(self, ev: Event) -> Job {
        match (self, ev) {
            (Job::Pending, Event::Start) => Job::Running { attempt: 1 },
            (Job::Running { .. }, Event::Finish(output)) => Job::Done { output },
            (Job::Running { attempt }, Event::Error(_)) if attempt < 3 => {
                Job::Running { attempt: attempt + 1 }
            }
            (Job::Running { .. }, Event::Error(reason)) => Job::Failed { reason },
            // Combinación ilegal: se conserva el estado.
            (state, _) => state,
        }
    }
}

/// Adaptador `&mut self`: extrae el estado con `mem::replace`, sin clone.
pub struct Runner {
    state: Job,
}
impl Runner {
    pub fn new() -> Self {
        Self { state: Job::Pending }
    }
    pub fn feed(&mut self, ev: Event) -> &Job {
        let old = mem::replace(&mut self.state, Job::Pending);
        self.state = old.next(ev);
        &self.state
    }
}
impl Default for Runner {
    fn default() -> Self {
        Self::new()
    }
}

// Visitor: `match` sobre un enum cerrado; trait solo si el recorrido se reutiliza.
#[derive(Debug)]
pub enum Expr {
    Num(f64),
    Neg(Box<Expr>),
    Add(Box<Expr>, Box<Expr>),
    Mul(Box<Expr>, Box<Expr>),
}
pub fn eval(e: &Expr) -> f64 {
    match e {
        Expr::Num(n) => *n,
        Expr::Neg(a) => -eval(a),
        Expr::Add(a, b) => eval(a) + eval(b),
        Expr::Mul(a, b) => eval(a) * eval(b),
    }
}

pub trait Visit {
    fn visit_expr(&mut self, e: &Expr) {
        walk_expr(self, e);
    }
    fn visit_num(&mut self, _n: f64) {}
}
pub fn walk_expr<V: Visit + ?Sized>(v: &mut V, e: &Expr) {
    match e {
        Expr::Num(n) => v.visit_num(*n),
        Expr::Neg(a) => v.visit_expr(a),
        Expr::Add(a, b) | Expr::Mul(a, b) => {
            v.visit_expr(a);
            v.visit_expr(b);
        }
    }
}
#[derive(Default)]
pub struct SumLiterals(pub f64);
impl Visit for SumLiterals {
    fn visit_num(&mut self, n: f64) {
        self.0 += n;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strategies() {
        assert_eq!(Checkout::new(Discount(10)).total(200), 180);
        assert_eq!(Checkout::new(|b| b + 5).total(200), 205);
    }

    #[test]
    fn state_machine() {
        let mut r = Runner::new();
        assert_eq!(r.feed(Event::Start), &Job::Running { attempt: 1 });
        r.feed(Event::Error("x".into()));
        r.feed(Event::Error("x".into()));
        assert_eq!(r.feed(Event::Error("fatal".into())), &Job::Failed { reason: "fatal".into() });
        assert_eq!(Job::Pending.next(Event::Finish("o".into())), Job::Pending);
    }

    #[test]
    fn visitor() {
        let e = Expr::Add(
            Box::new(Expr::Num(2.0)),
            Box::new(Expr::Mul(Box::new(Expr::Num(3.0)), Box::new(Expr::Neg(Box::new(Expr::Num(4.0)))))),
        );
        assert!((eval(&e) - -10.0).abs() < f64::EPSILON);
        let mut s = SumLiterals::default();
        s.visit_expr(&e);
        assert!((s.0 - 9.0).abs() < f64::EPSILON);
    }
}
```

```rust
// file: interior.rs
use std::cell::{OnceCell, RefCell};
use std::collections::HashMap;

// `&self` lógico; la mutabilidad interior no se ve en la API (tipo !Sync a propósito).
pub struct Report {
    raw: Vec<u32>,
    total: OnceCell<u64>,
    by_bucket: RefCell<HashMap<u32, usize>>,
}
impl Report {
    pub fn new(raw: Vec<u32>) -> Self {
        Self { raw, total: OnceCell::new(), by_bucket: RefCell::new(HashMap::new()) }
    }
    pub fn total(&self) -> u64 {
        *self.total.get_or_init(|| self.raw.iter().map(|&n| u64::from(n)).sum())
    }
    pub fn count_in_bucket(&self, bucket: u32) -> usize {
        if let Some(&n) = self.by_bucket.borrow().get(&bucket) {
            return n;
        } // el `Ref` se suelta aquí, antes de `borrow_mut`
        let n = self.raw.iter().filter(|&&x| x / 10 == bucket).count();
        self.by_bucket.borrow_mut().insert(bucket, n);
        n
    }
}

// Árbol con enlace al padre sin Rc<RefCell>: arena + índices tipados.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NodeId(usize);

struct Node {
    name: String,
    parent: Option<NodeId>,
    children: Vec<NodeId>,
}

#[derive(Default)]
pub struct Tree {
    nodes: Vec<Node>,
}
impl Tree {
    pub fn add(&mut self, name: &str, parent: Option<NodeId>) -> NodeId {
        let id = NodeId(self.nodes.len());
        self.nodes.push(Node { name: name.to_owned(), parent, children: vec![] });
        if let Some(p) = parent {
            self.nodes[p.0].children.push(id);
        }
        id
    }
    pub fn path(&self, mut id: NodeId) -> String {
        let mut parts = vec![self.nodes[id.0].name.as_str()];
        while let Some(p) = self.nodes[id.0].parent {
            parts.push(self.nodes[p.0].name.as_str());
            id = p;
        }
        parts.reverse();
        parts.join("/")
    }
    pub fn children(&self, id: NodeId) -> &[NodeId] {
        &self.nodes[id.0].children
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cache_and_arena() {
        let r = Report::new(vec![1, 12, 15, 25]);
        assert_eq!(r.total(), 53);
        assert_eq!(r.count_in_bucket(1), 2);
        assert_eq!(r.count_in_bucket(1), 2);

        let mut t = Tree::default();
        let root = t.add("etc", None);
        let c = t.add("nginx", Some(root));
        assert_eq!(t.path(c), "etc/nginx");
        assert_eq!(t.children(root), [c]);
    }
}
```

Gotchas con prueba:

```rust
// file: gotchas.rs
#[cfg(test)]
use std::cell::RefCell;

#[cfg(test)]
struct Noisy<'a>(&'a RefCell<Vec<&'static str>>, &'static str);
#[cfg(test)]
impl Drop for Noisy<'_> {
    fn drop(&mut self) {
        self.0.borrow_mut().push(self.1);
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Mutex;

    use super::*;

    // `let _ = x` destruye al instante; `let _g = x` vive hasta el final del ámbito.
    #[test]
    fn underscore_drops_now() {
        let log = RefCell::new(vec![]);
        {
            let _ = Noisy(&log, "wildcard");
            log.borrow_mut().push("after wildcard");
            let _g = Noisy(&log, "named");
            log.borrow_mut().push("after named");
        }
        assert_eq!(*log.borrow(), ["wildcard", "after wildcard", "after named", "named"]);
    }

    // Con un Mutex, rustc lo rechaza por defecto (`let_underscore_lock`, deny): el lock se
    // soltaría al instante. `#[expect]` solo para demostrarlo.
    #[test]
    fn underscore_does_not_lock() {
        let m = Mutex::new(0);
        #[expect(let_underscore_lock)]
        let _ = m.lock().unwrap();
        assert!(m.try_lock().is_ok());
        let _g = m.lock().unwrap();
        assert!(m.try_lock().is_err());
    }

    // `Borrow<str>` con Hash incoherente rompe la búsqueda sin avisar.
    #[test]
    fn borrow_must_hash_like_str() {
        use std::borrow::Borrow;
        use std::collections::HashMap;
        use std::hash::{Hash, Hasher};

        #[derive(PartialEq, Eq)]
        struct Key(String);
        impl Hash for Key {
            fn hash<H: Hasher>(&self, h: &mut H) {
                self.0.len().hash(h); // no coincide con el hash de str
            }
        }
        impl Borrow<str> for Key {
            fn borrow(&self) -> &str {
                &self.0
            }
        }
        let mut m = HashMap::new();
        m.insert(Key("abc".into()), 1);
        assert_eq!(m.get("abc"), None); // existe, pero no se encuentra
    }
}
```
