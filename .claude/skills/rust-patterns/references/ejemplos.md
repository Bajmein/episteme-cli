# Ejemplos verificados

Compilados con Rust 1.100.1, edición 2024, solo `std`, con `clippy -D warnings` y `cargo test`. Aquí van los de construcción, newtype y contrastes; los de comportamiento, mutabilidad interior y gotchas están en [comportamiento.md](comportamiento.md). Cada bloque abre con `// file: <nombre>.rs`.

## Builder consumidor, typestate builder y guard con commit

```rust
// file: construccion.rs
use std::fmt;
use std::marker::PhantomData;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Client {
    url: String,
    retries: u8,
    timeout_ms: u32,
}

#[derive(Debug, PartialEq, Eq)]
pub enum BuildError {
    MissingUrl,
    InvalidRetries(u8),
}
impl fmt::Display for BuildError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::MissingUrl => f.write_str("missing url"),
            Self::InvalidRetries(n) => write!(f, "retries out of range: {n}"),
        }
    }
}
impl std::error::Error for BuildError {}

impl Client {
    pub fn builder() -> ClientBuilder {
        ClientBuilder::default()
    }
    pub fn url(&self) -> &str {
        &self.url // getter sin `get_`
    }
    pub fn retries(&self) -> u8 {
        self.retries
    }
}

#[derive(Debug, Default)]
#[must_use = "a builder does nothing until build() is called"]
pub struct ClientBuilder {
    url: Option<String>,
    retries: Option<u8>,
    timeout_ms: Option<u32>,
}

impl ClientBuilder {
    pub fn url(mut self, url: impl Into<String>) -> Self {
        self.url = Some(url.into());
        self
    }
    pub fn retries(mut self, n: u8) -> Self {
        self.retries = Some(n);
        self
    }
    pub fn timeout_ms(mut self, ms: u32) -> Self {
        self.timeout_ms = Some(ms);
        self
    }
    pub fn build(self) -> Result<Client, BuildError> {
        let retries = self.retries.unwrap_or(3);
        if retries > 10 {
            return Err(BuildError::InvalidRetries(retries));
        }
        Ok(Client {
            url: self.url.ok_or(BuildError::MissingUrl)?,
            retries,
            timeout_ms: self.timeout_ms.unwrap_or(30_000),
        })
    }
}

// Typestate: `build()` solo existe con la url puesta.
pub struct NoUrl;
pub struct HasUrl;

pub struct TsBuilder<U> {
    url: Option<String>,
    retries: u8,
    _u: PhantomData<fn() -> U>,
}

impl TsBuilder<NoUrl> {
    pub fn new() -> Self {
        Self { url: None, retries: 3, _u: PhantomData }
    }
    pub fn url(self, url: impl Into<String>) -> TsBuilder<HasUrl> {
        TsBuilder { url: Some(url.into()), retries: self.retries, _u: PhantomData }
    }
}
impl Default for TsBuilder<NoUrl> {
    fn default() -> Self {
        Self::new()
    }
}
impl<U> TsBuilder<U> {
    pub fn retries(mut self, n: u8) -> Self {
        self.retries = n;
        self
    }
}
impl TsBuilder<HasUrl> {
    /// Infallible: the type guarantees the url exists.
    pub fn build(self) -> Client {
        Client { url: self.url.unwrap_or_default(), retries: self.retries, timeout_ms: 30_000 }
    }
}

// Guard con commit/rollback: `commit(self)` consume el guard.
pub struct Tx<'a> {
    log: &'a mut Vec<String>,
    pending: Option<Vec<String>>, // None = ya confirmada
}
impl<'a> Tx<'a> {
    pub fn begin(log: &'a mut Vec<String>) -> Self {
        Self { log, pending: Some(Vec::new()) }
    }
    pub fn push(&mut self, entry: &str) {
        if let Some(p) = self.pending.as_mut() {
            p.push(entry.to_owned());
        }
    }
    pub fn commit(mut self) {
        if let Some(p) = self.pending.take() {
            self.log.extend(p);
        }
    }
}
impl Drop for Tx<'_> {
    fn drop(&mut self) {
        if let Some(p) = self.pending.take() {
            self.log.push(format!("rollback({})", p.len()));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builder_validates() {
        assert_eq!(Client::builder().build(), Err(BuildError::MissingUrl));
        assert_eq!(
            Client::builder().url("u").retries(11).build(),
            Err(BuildError::InvalidRetries(11))
        );
        let c = Client::builder().url("http://x").build().unwrap();
        assert_eq!((c.url(), c.retries(), c.timeout_ms), ("http://x", 3, 30_000));
    }

    #[test]
    fn typestate_builder() {
        let c = TsBuilder::new().retries(5).url("http://y").build();
        assert_eq!(c.retries(), 5);
    }

    #[test]
    fn guard_commit_or_rollback() {
        let mut log = Vec::new();
        {
            let mut tx = Tx::begin(&mut log);
            tx.push("a");
            tx.commit();
        }
        {
            let mut tx = Tx::begin(&mut log);
            tx.push("b");
        } // drop sin commit
        assert_eq!(log, ["a", "rollback(1)"]);
    }
}
```

Olvidar el campo obligatorio en el typestate no compila. Como doctest autónomo de un crate de librería:

````rust
// file: typestate_falla.rs
/// ```compile_fail,E0599
/// use std::marker::PhantomData;
/// pub struct NoUrl;
/// pub struct HasUrl;
/// pub struct TsBuilder<U>(PhantomData<fn() -> U>);
/// impl TsBuilder<HasUrl> {
///     pub fn build(self) {}
/// }
/// let b: TsBuilder<NoUrl> = TsBuilder(PhantomData);
/// b.build(); // no method named `build` found for `TsBuilder<NoUrl>`
/// ```
pub fn marker() {}
````

## Newtype validado, `Borrow<str>` y `DropGuard` (≥1.100)

```rust
// file: newtype.rs
use std::borrow::Borrow;
use std::fmt;
use std::mem::DropGuard;

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct Email(String);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InvalidEmail;

impl fmt::Display for InvalidEmail {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("invalid email address")
    }
}
impl std::error::Error for InvalidEmail {}

impl TryFrom<&str> for Email {
    type Error = InvalidEmail;

    fn try_from(raw: &str) -> Result<Self, Self::Error> {
        let trimmed = raw.trim();
        let Some((local, domain)) = trimmed.split_once('@') else {
            return Err(InvalidEmail);
        };
        if local.is_empty() || !domain.contains('.') {
            return Err(InvalidEmail);
        }
        // Normaliza antes de guardar: Hash/Eq derivados y Borrow<str> coinciden con str.
        Ok(Self(trimmed.to_ascii_lowercase()))
    }
}

impl AsRef<str> for Email {
    fn as_ref(&self) -> &str {
        &self.0
    }
}

// Permite `HashMap<Email, V>::get("ana@x.org")` sin construir un `Email`.
impl Borrow<str> for Email {
    fn borrow(&self) -> &str {
        &self.0
    }
}

// ≥1.100: rollback sin tipo propio; `dismiss` lo desarma y devuelve el valor.
pub fn apply(log: &mut Vec<String>, fail: bool) -> Result<(), &'static str> {
    let guard = DropGuard::new(&mut *log, |l| l.push("rollback".into()));
    if fail {
        return Err("failed"); // el guard se suelta aquí y hace rollback
    }
    DropGuard::dismiss(guard).push("commit".into());
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::collections::HashMap;

    use super::*;

    #[test]
    fn newtype_and_borrow() {
        let mut users: HashMap<Email, u32> = HashMap::new();
        users.insert(Email::try_from(" Ana@Example.org ").unwrap(), 7);
        assert_eq!(users.get("ana@example.org"), Some(&7));
        assert!(Email::try_from("no-at-sign").is_err());
    }

    #[test]
    fn dropguard() {
        let mut log = Vec::new();
        assert!(apply(&mut log, true).is_err());
        apply(&mut log, false).unwrap();
        assert_eq!(log, ["rollback", "commit"]);
    }
}
```

## Contrastes ❌/✅

Los ❌ compilan: el defecto es el diseño. Clippy solo marca `ptr_arg` (verificado).

```rust
// file: contraste_malo.rs
use std::cell::RefCell;
use std::rc::Rc;

pub struct Doc {
    pub lines: Vec<String>,
}

// ❌ Clona todo el vector solo para poder mutar `doc` mientras itera.
pub fn shout_all(doc: &mut Doc) {
    let copy = doc.lines.clone();
    for (i, l) in copy.iter().enumerate() {
        doc.lines[i] = l.to_uppercase();
    }
}

// ❌ Grafo con Rc<RefCell<..>>: pánicos por doble préstamo y ciclos que fugan memoria.
pub struct Node {
    pub name: String,
    pub parent: Option<Rc<RefCell<Node>>>,
    pub children: Vec<Rc<RefCell<Node>>>,
}

// ❌ Estado como flags: `done && failed` es representable.
pub struct JobFlags {
    pub running: bool,
    pub done: bool,
    pub failed: bool,
    pub output: Option<String>,
    pub reason: Option<String>,
}

// ❌ `&String`: obliga a tener un `String` aunque haya un literal (clippy::ptr_arg; no salta
// si el parámetro solo se interpola en `format!`).
pub fn greet_bad(prefix: &String, name: &str) -> String {
    format!("{}: {name}", prefix.to_uppercase())
}
```

```rust
// file: contraste_bueno.rs
pub struct Doc {
    pub lines: Vec<String>,
}

// ✅ Préstamo mutable único, sin clon.
pub fn shout_all(doc: &mut Doc) {
    for l in &mut doc.lines {
        *l = l.to_uppercase();
    }
}

// ✅ Arena con índices.
#[derive(Clone, Copy)]
pub struct NodeId(pub usize);
pub struct Node {
    pub name: String,
    pub parent: Option<NodeId>,
    pub children: Vec<NodeId>,
}
pub struct Tree {
    pub nodes: Vec<Node>,
}

// ✅ Estado como enum: cada variante lleva solo sus datos.
pub enum Job {
    Running,
    Done { output: String },
    Failed { reason: String },
}

// ✅ `&str` acepta `&String`, literales y subslices por deref-coerción.
pub fn greet_good(prefix: &str, name: &str) -> String {
    format!("{}: {name}", prefix.to_uppercase())
}
```
