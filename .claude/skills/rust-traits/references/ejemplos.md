# Ejemplos verificados y contrastes

Compilados en edición 2024 con Rust 1.100.1 (`cargo clippy --all-targets -- -D warnings` y `cargo test`). Los ❌ se comprobaron aparte: fallan o disparan el lint que dice el comentario.

## Dominio: newtype validado y orden manual

```rust
// ✅ dominio.rs
/// Campo privado: todo `UserId` existente pasó por `try_from`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct UserId(u64);

#[derive(Debug, PartialEq, Eq)]
pub struct InvalidId(i64);

impl TryFrom<i64> for UserId {
    type Error = InvalidId;
    fn try_from(v: i64) -> Result<Self, Self::Error> {
        u64::try_from(v).ok().filter(|n| *n > 0).map(Self).ok_or(InvalidId(v))
    }
}
impl From<UserId> for u64 {
    fn from(id: UserId) -> Self {
        id.0
    }
}

/// Orden manual: la prerelease va antes que la estable.
/// `Ord` es la fuente de verdad; `PartialOrd` delega.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct Version {
    pub major: u32,
    pub pre: Option<String>,
}
impl Ord for Version {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.major.cmp(&other.major).then_with(|| match (&self.pre, &other.pre) {
            (None, None) => std::cmp::Ordering::Equal,
            (None, Some(_)) => std::cmp::Ordering::Greater,
            (Some(_), None) => std::cmp::Ordering::Less,
            (Some(a), Some(b)) => a.cmp(b),
        })
    }
}
impl PartialOrd for Version {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn conversions() {
        assert_eq!(UserId::try_from(0), Err(InvalidId(0)));
        assert_eq!(UserId::try_from(-3), Err(InvalidId(-3)));
        assert_eq!(u64::from(UserId::try_from(7).unwrap()), 7);
    }

    #[test]
    fn order() {
        let v = |major, pre: Option<&str>| Version { major, pre: pre.map(str::to_owned) };
        assert!(v(1, Some("rc1")) < v(1, None));
        assert!(v(2, None) > v(1, None));
    }
}
```

## Contratos: nichos, Eq/Hash/Borrow, Clone sin bound, sealed, upcasting

```rust
// ✅ contratos.rs
use std::any::Any;
use std::borrow::Borrow;
use std::hash::{Hash, Hasher};
use std::mem::size_of;
use std::num::NonZero;
use std::sync::Arc;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct TenantId(NonZero<u64>);
impl TenantId {
    pub fn new(raw: u64) -> Option<Self> {
        NonZero::new(raw).map(Self)
    }
}
// Falla al compilar si se pierde el nicho.
const _: () = assert!(size_of::<Option<TenantId>>() == size_of::<u64>());

/// `Borrow<str>` coherente con `Eq` y `Hash`.
#[derive(Debug, Clone)]
pub struct Key {
    canonical: String,
    pub source_len: usize, // fuera de Eq y Hash
}
impl Key {
    pub fn new(raw: &str) -> Self {
        Self { canonical: raw.trim().to_ascii_lowercase(), source_len: raw.len() }
    }
}
impl PartialEq for Key {
    fn eq(&self, other: &Self) -> bool {
        self.canonical == other.canonical
    }
}
impl Eq for Key {}
impl Hash for Key {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.canonical.hash(state);
    }
}
impl Borrow<str> for Key {
    fn borrow(&self) -> &str {
        &self.canonical
    }
}

/// `derive(Clone)` exigiría `T: Clone`; a mano no.
#[derive(Debug)]
pub struct Shared<T>(Arc<T>);
impl<T> Clone for Shared<T> {
    fn clone(&self) -> Self {
        Self(Arc::clone(&self.0))
    }
}

// Upcasting (≥1.86): `&dyn Processor` a `&dyn Named` y a `&dyn Any`.
pub trait Named: Any {
    fn name(&self) -> &str;
}
pub trait Processor: Named {
    fn process(&self, input: &str) -> String;
}
pub struct Upper(pub String);
impl Named for Upper {
    fn name(&self) -> &str {
        &self.0
    }
}
impl Processor for Upper {
    fn process(&self, input: &str) -> String {
        input.to_ascii_uppercase()
    }
}
pub fn inspect(p: &dyn Processor) -> (&str, bool) {
    let named: &dyn Named = p;
    let any: &dyn Any = p;
    (named.name(), any.is::<Upper>())
}

#[cfg(test)]
mod tests {
    use std::collections::HashMap;

    use super::*;

    struct NoClone;

    #[test]
    fn contracts() {
        assert!(TenantId::new(0).is_none());
        let mut m: HashMap<Key, u32> = HashMap::new();
        let k = Key::new("  Alpha ");
        m.insert(k, 42);
        assert_eq!(m.get("alpha"), Some(&42)); // Borrow<str>, sin asignar
        assert_eq!(Key::new("ALPHA"), Key::new("alpha  "));
        let s = Shared(Arc::new(NoClone));
        let _t = s.clone(); // compila sin T: Clone
        let p = Upper("up".into());
        assert_eq!(inspect(&p), ("up", true));
        assert_eq!(p.process("a"), "A");
    }
}
```

## Dyn compatible: `where Self: Sized`, delegación y `Send`

```rust
// ✅ dispatch.rs
use std::fmt;

pub trait Notifier {
    fn name(&self) -> &str;
    fn send(&self, msg: &str) -> String;

    // Genérico: fuera de la vtable, el trait sigue siendo dyn compatible.
    fn send_into<W: fmt::Write>(&self, msg: &str, out: &mut W) -> fmt::Result
    where
        Self: Sized,
    {
        out.write_str(&self.send(msg))
    }
}

pub struct Sms;
impl Notifier for Sms {
    fn name(&self) -> &str {
        "sms"
    }
    fn send(&self, msg: &str) -> String {
        format!("sms: {msg}")
    }
}

// `Box<dyn Notifier>` también es `Notifier`; `?Sized` admite `dyn`.
impl<T: Notifier + ?Sized> Notifier for Box<T> {
    fn name(&self) -> &str {
        (**self).name()
    }
    fn send(&self, msg: &str) -> String {
        (**self).send(msg)
    }
}

pub fn notify<N: Notifier + ?Sized>(n: &N, msg: &str) -> String {
    n.send(msg)
}

// Guarda de CI: deja de compilar si el trait pierde dyn compatibility.
fn _assert_dyn_compatible(_: &dyn Notifier) {}

// Sin `+ Send` el objeto no cruza hilos.
pub fn spawn_all(ns: Vec<Box<dyn Notifier + Send>>) -> Vec<String> {
    std::thread::spawn(move || ns.iter().map(|n| n.send("hi")).collect())
        .join()
        .expect("thread panicked")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dispatch() {
        let ns: Vec<Box<dyn Notifier + Send>> = vec![Box::new(Sms)];
        assert_eq!(notify(&ns[0], "x"), "sms: x");
        assert_eq!(spawn_all(ns), ["sms: hi"]);
        let mut out = String::new();
        Sms.send_into("a", &mut out).unwrap();
        assert_eq!(out, "sms: a");
    }
}
```

## Contrastes

```rust
// ❌ antipatron_conversiones.rs: clippy avisa de `from_over_into` y `to_string_trait_impl`.
use std::fmt;
use std::ops::Deref;

pub struct Base {
    pub id: u32,
}
// Deref como herencia: `Derived` expone toda la API de `Base`.
pub struct Derived {
    base: Base,
}
impl Deref for Derived {
    type Target = Base;
    fn deref(&self) -> &Base {
        &self.base
    }
}

pub struct Celsius(pub f64);
pub struct Kelvin(pub f64);
impl Into<Kelvin> for Celsius {
    fn into(self) -> Kelvin {
        Kelvin(self.0 + 273.15)
    }
}
impl ToString for Celsius {
    fn to_string(&self) -> String {
        format!("{} C", self.0)
    }
}

// Display que ignora el formateador: `{:>10}` no tiene efecto.
pub struct Name(pub String);
impl fmt::Display for Name {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}
```

```rust
// ✅ conversiones.rs: composición explícita, From/Display, pad.
use std::fmt;

pub struct Base {
    pub id: u32,
}
impl Base {
    pub fn describe(&self) -> String {
        format!("base {}", self.id)
    }
}
pub struct Derived {
    base: Base,
}
impl Derived {
    pub fn describe(&self) -> String {
        self.base.describe() // delegación: solo se expone lo elegido
    }
}

pub struct Celsius(pub f64);
pub struct Kelvin(pub f64);
impl From<Celsius> for Kelvin {
    fn from(c: Celsius) -> Self {
        Kelvin(c.0 + 273.15)
    }
}
impl fmt::Display for Celsius {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.pad(&format!("{} C", self.0))
    }
}

pub struct Name(pub String);
impl fmt::Display for Name {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.pad(&self.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pad_and_from() {
        assert_eq!(format!("{:>4}", Name("ab".into())), "  ab");
        assert_eq!(Kelvin::from(Celsius(0.0)).0, 273.15);
        assert_eq!(Celsius(1.5).to_string(), "1.5 C");
        assert_eq!(Derived { base: Base { id: 1 } }.describe(), "base 1");
    }
}
```

```rust
// ❌ hash_roto.rs: clippy `derived_hash_with_manual_eq` (correctness); y `BadPlugin`
// no es dyn compatible, así que `&dyn BadPlugin` no compila (E0038).
use std::hash::Hash;

#[derive(Hash)]
pub struct BrokenKey {
    pub value: String,
    pub cached_len: usize, // Hash lo usa, PartialEq no
}
impl PartialEq for BrokenKey {
    fn eq(&self, other: &Self) -> bool {
        self.value == other.value
    }
}
impl Eq for BrokenKey {}

pub trait BadPlugin {
    fn parse_as<T: std::str::FromStr>(&self, raw: &str) -> Option<T>;
}
pub fn use_dyn(_: &dyn BadPlugin) {}
```

```rust
// ✅ hash_sano.rs: Eq y Hash sobre los mismos campos; el genérico sale de la vtable.
use std::hash::{Hash, Hasher};

pub struct SoundKey {
    pub value: String,
    pub cached_len: usize,
}
impl PartialEq for SoundKey {
    fn eq(&self, other: &Self) -> bool {
        self.value == other.value
    }
}
impl Eq for SoundKey {}
impl Hash for SoundKey {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.value.hash(state);
    }
}

pub trait Plugin {
    fn run(&self, input: &str);
    fn parse_as<T: std::str::FromStr>(&self, raw: &str) -> Option<T>
    where
        Self: Sized,
    {
        raw.parse().ok()
    }
}
pub fn use_dyn(p: &dyn Plugin) {
    p.run("x");
}
```
