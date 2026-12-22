# Ejemplos verificados

Los bloques de la primera parte compilaron en un workspace de dos miembros (`acme-core`, `acme-sys`; el de `unsafe` está en `arquitectura.md`) con Rust 1.100.1, edición 2024: `cargo clippy --workspace --all-targets --all-features -- -D warnings`, `cargo test --workspace --all-features`, `RUSTDOCFLAGS="-D warnings" cargo doc` y `cargo publish --dry-run --locked`. Los ❌ de la segunda parte se probaron en otro crate para confirmar el defecto. Los manifiestos están en `arquitectura.md`.

## Verificados

### Visibilidad y fachada (`config.rs`, reexportado desde `lib.rs`)

```rust
mod parser {
    // Visible in the whole crate, invisible outside.
    pub(crate) fn tokenize(s: &str) -> Vec<&str> {
        s.split_whitespace().collect()
    }
}

/// Public type with private fields: adding a field is not a breaking change.
#[derive(Debug, Clone)]
pub struct Config {
    pub(super) retries: u8, // visible in the parent module only
    name: String,
}

impl Config {
    /// Configured name.
    #[must_use]
    pub fn name(&self) -> &str {
        &self.name
    }
}

impl Default for Config {
    fn default() -> Self {
        Self { retries: 3, name: "acme".into() }
    }
}

/// Uses a `pub(crate)` item.
#[must_use]
pub fn describe(c: &Config) -> String {
    parser::tokenize(&format!("{} {}", c.name(), c.retries)).join("|")
}
```

### Fachada del crate (extracto de `lib.rs`)

```rust
mod domain; // privado: el layout interno no es contrato
mod app;

pub use app::{DynamicOrderService, StaticOrderService};
pub use domain::{Clock, Order, OrderError, OrderId, OrderRepository};
```

### Puertos (extracto de `domain.rs`)

```rust
pub trait OrderRepository: Send + Sync {
    /// Saves an order.
    ///
    /// # Errors
    ///
    /// [`OrderError::Storage`] if persistence fails.
    fn save(&self, order: &Order) -> Result<(), OrderError>;
}

pub trait Clock: Send + Sync {
    /// Seconds since the UNIX epoch.
    fn now_epoch(&self) -> u64;
}
```

`Order` guarda `total_cents` en un campo privado (el invariante `> 0` de `Order::new` no se rompe con un literal) y `OrderError` es `#[non_exhaustive]` con `thiserror`.

### DI estática y dinámica (`app.rs`)

```rust
use std::sync::Arc;

use crate::domain::{Clock, Order, OrderError, OrderId, OrderRepository};

/// Use case with static injection (monomorphized).
#[derive(Debug)]
pub struct StaticOrderService<R, C> {
    repo: R,
    clock: C,
}

impl<R: OrderRepository, C: Clock> StaticOrderService<R, C> {
    /// Assembles the service with concrete adapters.
    #[must_use]
    pub const fn new(repo: R, clock: C) -> Self {
        Self { repo, clock }
    }

    /// Places an order and returns it with the clock reading.
    ///
    /// # Errors
    ///
    /// Propagates [`OrderError`] from validation or persistence.
    pub fn place_order(&self, id: OrderId, total_cents: u64) -> Result<(Order, u64), OrderError> {
        let order = Order::new(id, total_cents)?;
        self.repo.save(&order)?;
        Ok((order, self.clock.now_epoch()))
    }
}

/// Use case with dynamic injection (`Arc<dyn Port>`), for I/O borders.
pub struct DynamicOrderService {
    repo: Arc<dyn OrderRepository>,
}

impl DynamicOrderService {
    /// Accepts any implementation chosen at runtime.
    #[must_use]
    pub fn new(repo: Arc<dyn OrderRepository>) -> Self {
        Self { repo }
    }

    /// Places an order.
    ///
    /// # Errors
    ///
    /// Propagates [`OrderError`] from validation or persistence.
    pub fn place_order(&self, id: OrderId, total_cents: u64) -> Result<Order, OrderError> {
        let order = Order::new(id, total_cents)?;
        self.repo.save(&order)?;
        Ok(order)
    }
}
```

### Feature aditiva (`ids.rs`; `serde = ["dep:serde"]` en `[features]`)

```rust
/// Validated id.
pub struct UserId(String);

impl UserId {
    /// Wraps a string.
    #[must_use]
    pub fn new(s: impl Into<String>) -> Self {
        Self(s.into())
    }

    /// View as `&str`.
    #[must_use]
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

// Only adds an impl: additive feature.
#[cfg(feature = "serde")]
#[cfg_attr(docsrs, doc(cfg(feature = "serde")))]
mod serde_impls {
    use super::UserId;
    use serde::{Serialize, Serializer};

    impl Serialize for UserId {
        fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
            s.serialize_str(self.as_str())
        }
    }
}
```

### API pública: builder, enum extensible, trait sellado (`api.rs`)

```rust
use std::path::Path;

/// Generic over what the caller already has.
///
/// # Errors
///
/// Returns the I/O error if the file cannot be read.
pub fn open(path: impl AsRef<Path>) -> std::io::Result<String> {
    std::fs::read_to_string(path.as_ref())
}

/// Closed today, open tomorrow.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub enum Mode {
    /// Read only.
    ReadOnly,
    /// Read and write.
    ReadWrite,
}

/// Builder that consumes `self`.
#[derive(Debug, Default)]
#[must_use = "the builder does nothing until `build` is called"]
pub struct ClientBuilder {
    timeout_ms: Option<u64>,
}

/// Built client.
#[derive(Debug)]
pub struct Client {
    timeout_ms: u64,
}

impl ClientBuilder {
    /// Sets the timeout.
    pub fn timeout_ms(mut self, v: u64) -> Self {
        self.timeout_ms = Some(v);
        self
    }

    /// Builds with defaults for what was not set.
    #[must_use]
    pub fn build(self) -> Client {
        Client { timeout_ms: self.timeout_ms.unwrap_or(30_000) }
    }
}

impl Client {
    /// Entry point instead of a `new` with many positional parameters.
    pub fn builder() -> ClientBuilder {
        ClientBuilder::default()
    }

    /// Effective timeout.
    #[must_use]
    pub fn timeout_ms(&self) -> u64 {
        self.timeout_ms
    }
}

/// Sealed trait: only this crate implements it, so adding methods is not breaking.
pub trait Backend: sealed::Sealed {
    /// Backend name.
    fn name(&self) -> &'static str;
}

mod sealed {
    pub trait Sealed {}
    impl Sealed for super::Local {}
}

/// Local backend.
pub struct Local;

impl Backend for Local {
    fn name(&self) -> &'static str {
        "local"
    }
}
```

### Vista de un consumidor externo (`tests/consumer.rs`)

```rust
//! Compiles as an external consumer: `#[non_exhaustive]` applies here.
use acme_core::{Backend, Client, Local, Mode, OrderError};

#[test]
fn external_view() {
    assert_eq!(Client::builder().timeout_ms(5_000).build().timeout_ms(), 5_000);
    assert_eq!(Local.name(), "local");
    let m = Mode::ReadOnly;
    let label = match m {
        Mode::ReadOnly => "ro",
        Mode::ReadWrite => "rw",
        _ => "other", // required outside the defining crate
    };
    assert_eq!(label, "ro");
    assert!(matches!(OrderError::InvalidId, OrderError::InvalidId));
}
```

## Contrastes ❌ / ✅

Cada ❌ se compiló aparte y falla o avisa por el motivo indicado.

### Features excluyentes

```rust
// ❌ `cargo check --features tls-rustls,tls-native` falla con "pick one":
// la unificación de features activa ambas en cuanto dos dependientes las piden.
#[cfg(all(feature = "tls-rustls", feature = "tls-native"))]
compile_error!("pick one");
```

```rust
// ✅ Aditiva: cada feature añade una variante; el backend se elige en ejecución.
pub enum Tls {
    #[cfg(feature = "rustls")]
    Rustls,
    #[cfg(feature = "native")]
    Native,
}
```

### API frágil

```rust
// ❌ Campo público, constructor posicional y getter con `get_`.
// `clippy::pedantic` avisa: `must_use_candidate` (x2) y `missing_errors_doc`.
pub struct Client {
    pub timeout_ms: u64,
}

impl Client {
    pub fn new(timeout_ms: u64) -> Self { Self { timeout_ms } }
    pub fn get_timeout(&self) -> u64 { self.timeout_ms }
}
```

```rust
// ✅ Builder y getter sin prefijo (ver `api.rs` arriba).
let client = Client::builder().timeout_ms(5_000).build();
assert_eq!(client.timeout_ms(), 5_000);
```

### Todo público

```rust
// ❌ Módulo, campos y error opaco públicos: cada línea es contrato semver.
pub mod internal {
    pub struct Config {
        pub retries: u8,
        pub name: String,
    }
    pub fn parse(path: String) -> Result<Config, Box<dyn std::error::Error>> {
        let text = std::fs::read_to_string(path)?;
        Ok(Config { retries: 3, name: text })
    }
}
```

```rust
// ✅ Campos privados, `AsRef<Path>`, error concreto.
use std::{io, path::Path};

pub struct Config {
    retries: u8,
    name: String,
}

impl Config {
    pub fn load(path: impl AsRef<Path>) -> io::Result<Self> {
        Ok(Self { retries: 3, name: std::fs::read_to_string(path)? })
    }
    pub fn retries(&self) -> u8 { self.retries }
    pub fn name(&self) -> &str { &self.name }
}
```

### Semver

```rust
// ❌ Añadir `Yaml` más tarde rompe los `match` exhaustivos de los dependientes: versión mayor.
pub enum Format { Json, Toml }
```

```rust
// ✅ Previsto desde el principio: añadir `Yaml` es versión menor.
#[non_exhaustive]
pub enum Format { Json, Toml }
```

### Doc test

```rust
// ❌ `cargo test --doc` lo reporta como `ignored` y nadie lo compila; sin `# Errors`.
/// Divides.
///
/// ```ignore
/// div(1, 0).unwrap();
/// ```
pub fn div(a: u32, b: u32) -> Result<u32, &'static str> {
    a.checked_div(b).ok_or("division by zero")
}
```

```rust
// ✅ Resumen, `# Errors` y ejemplo ejecutable con `?` y línea oculta.
/// Divides with a check.
///
/// # Errors
///
/// Returns `Err` if `b` is zero.
///
/// # Examples
///
/// ```
/// # use mi_crate::div;
/// assert_eq!(div(6, 3)?, 2);
/// assert!(div(1, 0).is_err());
/// # Ok::<(), &'static str>(())
/// ```
pub fn div(a: u32, b: u32) -> Result<u32, &'static str> {
    a.checked_div(b).ok_or("division by zero")
}
```
