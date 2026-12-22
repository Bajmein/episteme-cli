# Arquitectura: módulos, workspace y Cargo.toml

Verificado en diciembre de 2026 con Rust 1.100.1, edición 2024. Confirma las versiones actuales antes de fijarlas.

## Módulos

- Un módulo es una unidad de privacidad, no de archivos. Lo privado es visible al módulo y sus descendientes.
- `pub(crate)`: todo el crate. `pub(super)`: el padre. `pub(in ruta)`: un ancestro (raro).
- Fachada: `mod domain;` privado y `pub use domain::{Order, OrderId};` en `lib.rs`. Mover archivos deja de romper semver.
- Campos privados permiten añadir campos sin romper; un campo público nuevo rompe los literales de struct.
- Lints: `unreachable_pub`, `missing_docs`, `clippy::pub_underscore_fields`.
- Todo módulo se declara con `mod nombre;` en el padre; un archivo sin declarar no compila.

## Workspace

Vocabulario: un paquete (`Cargo.toml`) tiene como mucho una librería y N binarios; cada uno es un crate. Un workspace comparte `Cargo.lock`, `target/` y configuración (`[workspace.package]`, `[workspace.dependencies]`, `[workspace.lints]`, `[profile.*]`).

Divide en varios crates por: frontera semver (librería publicada frente a binario interno), de dependencias (el núcleo sin `tokio`), de seguridad (todo el `unsafe` en un crate pequeño) o de compilación (paralelo y cacheado). Doce crates para 3 000 líneas es sobreingeniería.

Thin binary + thick library: la lógica en `lib.rs`; `main.rs` solo CLI, configuración, composición y código de salida. Los tests de `tests/`, benchmarks y doc tests solo importan la librería.

```text
acme/
├── Cargo.toml          # [workspace] + [workspace.package/dependencies/lints] + [profile.*]
├── Cargo.lock          # se commitea siempre
├── rust-toolchain.toml
├── clippy.toml  rustfmt.toml  deny.toml
└── crates/
    ├── acme-core/      # dominio + puertos (traits); sin I/O
    ├── acme-cli/       # binario: adaptadores + composición (publish = false)
    └── acme-sys/       # FFI/unsafe aislado
```

`members = ["crates/*"]` añade crates sin tocar la raíz; `default-members` fija qué compila `cargo build` sin `-p`. `resolver = "3"` (escribible desde 1.84; implícito con `edition = "2024"` en un paquete, ≥1.85) elige versiones compatibles con `rust-version`. Para tests pesados: `[profile.dev.package."*"] opt-level = 2`.

## Cargo.toml canónico

Raíz del workspace:

```toml
[workspace]
resolver = "3"
members = ["crates/*"]
default-members = ["crates/acme-core", "crates/acme-cli"]

[workspace.package]
version = "0.1.0"
edition = "2024"
rust-version = "1.85"
license = "MIT OR Apache-2.0"
repository = "https://github.com/acme/acme"
readme = "README.md"
keywords = ["acme", "example"]
categories = ["development-tools"]

[workspace.dependencies]
acme-core = { path = "crates/acme-core", version = "0.1.0" }
serde = { version = "1", features = ["derive"] }
thiserror = "2"

[workspace.lints.rust]
unsafe_code = "forbid"
missing_docs = "warn"
rust_2018_idioms = { level = "warn", priority = -1 }
unreachable_pub = "warn"

[workspace.lints.rustdoc]
broken_intra_doc_links = "deny"

[workspace.lints.clippy]
all = { level = "warn", priority = -1 }
pedantic = { level = "warn", priority = -1 }
unwrap_used = "warn"
expect_used = "warn"
undocumented_unsafe_blocks = "deny"

[profile.dev]
debug = "line-tables-only"

[profile.dev.package."*"]
opt-level = 2

[profile.release]
lto = "thin"
codegen-units = 1
strip = "symbols"

[profile.dist]
inherits = "release"
lto = "fat"
```

Miembro publicable:

```toml
[package]
name = "acme-core"
description = "Domain core (ports and use cases)"
version.workspace = true
edition.workspace = true
rust-version.workspace = true
license.workspace = true
repository.workspace = true
readme.workspace = true
keywords.workspace = true
categories.workspace = true

[features]
default = []
serde = ["dep:serde"]

[dependencies]
serde = { workspace = true, optional = true }
thiserror.workspace = true

[lints]
workspace = true

[package.metadata.docs.rs]
all-features = true
rustdoc-args = ["--cfg", "docsrs"]
```

Miembro con `unsafe` (no hereda: `workspace = true` no se mezcla con claves propias, y `forbid` no admite `#[expect]`, que daría E0453):

```toml
[lints.rust]
unsafe_code = "warn"
unsafe_op_in_unsafe_fn = "deny"
missing_docs = "warn"

[lints.clippy]
all = { level = "warn", priority = -1 }
undocumented_unsafe_blocks = "deny"
multiple_unsafe_ops_per_block = "warn"
missing_safety_doc = "deny"
```

`clippy.toml`: `allow-unwrap-in-tests = true` y `allow-expect-in-tests = true`. Sin él, con `unwrap_used = "deny"` los `#[test]` con `unwrap()` fallan.

Reglas del manifiesto:

- Una declaración por dependencia en la raíz. Un miembro puede añadir features a una heredada (`miette = { workspace = true, features = ["fancy"] }`) y, en edición 2024 (Cargo ≥1.99), también sobrescribir `default-features` (`serde = { workspace = true, default-features = false }`); en ediciones anteriores se ignora con aviso. Con `cargo tree -e features` se ve que el miembro solo las deja fuera si ningún otro miembro las pide: si otro usa `serde.workspace = true` sin más, la unificación del workspace las vuelve a activar al compilar juntos. Si la mayoría de los miembros no necesita los defaults, pon `default-features = false` en la raíz.
- Perfiles: `panic = "abort"` solo en binarios finales sin `catch_unwind`, nunca en tests. `strip = "symbols"` impide backtraces simbolizados: usa `"none"`/`"debuginfo"` si los necesitas.
- Versiones de dependencia: `"1"` (caret). Nunca `"*"` (crates.io lo rechaza al subir; `cargo package` no lo detecta, sin verificar aquí). `"=1.2.3"` solo en binarios con motivo.
- Desde Cargo 1.100, `[lints.cargo]` avisa de `cargo::unused_dependencies` y `cargo::unused_workspace_dependencies`. `build.warnings` (≥1.97) convierte avisos de compilación en error sin tocar `RUSTFLAGS`.

## `.cargo/config.toml`, `[patch]` y `build.rs`

Cargo lee `.cargo/config.toml` del directorio actual y sus ancestros, y al final `$CARGO_HOME/config.toml`; gana el más cercano. Tablas habituales: `[alias]`, `[env]` (no pisa el entorno salvo `force = true`), `[target.<triple>]` (`linker`, `runner`, `rustflags`). `RUSTFLAGS` en el entorno anula los `rustflags` de la config.

```toml
[alias]
lint = "clippy --all-targets -- -D warnings"

[env]
APP_MODO = "rapido"
```

`[patch.crates-io]` en la raíz sustituye una dependencia por un fork o copia local; anota cuándo quitarlo.

`build.rs` habla con Cargo con `cargo::` (≥1.77; `rustc-check-cfg` desde 1.80). Sin `rerun-if-*` se reejecuta ante cualquier cambio, y un `cfg` propio sin `rustc-check-cfg` dispara `unexpected_cfgs`:

```rust
fn main() {
    println!("cargo::rerun-if-changed=build.rs");
    println!("cargo::rerun-if-env-changed=APP_MODO");
    println!("cargo::rustc-check-cfg=cfg(app_modo, values(\"rapido\", \"lento\"))");
    if std::env::var("APP_MODO").as_deref() == Ok("rapido") {
        println!("cargo::rustc-cfg=app_modo=\"rapido\"");
    }
}
```

## Hexagonal con traits

- Los puertos son traits en el crate núcleo (`OrderRepository`, `Clock`); los adaptadores (SQL, HTTP, memoria) los implementan. La dependencia apunta al dominio.
- Inyectar es pasar al constructor valores que implementan el trait; no hace falta contenedor.
- Genéricos (`Service<R: Repo, C: Clock>`): despacho estático, sin asignación; coste: propagar parámetros de tipo (alias de tipo en la composición final).
- `Arc<dyn Port>`: tipos homogéneos, plugins, menos compilación; coste: indirección y dyn compatibility. Úsalo en bordes con I/O, no en lo caliente.
- Puerto async: `async fn` en trait (estable desde 1.75) no es dyn compatible; para `dyn` usa `Box<dyn Future>`, `async-trait` o un enum.
- Composición en `main`: construye adaptadores concretos e inyéctalos; los tests inyectan dobles a mano (un fake de 10 líneas basta).
- Estructura: `acme-core` (dominio, sin I/O) ← `acme-store-sql`, `acme-notify-smtp` (adaptadores) ← `acme-cli` (composición). Hazlo cumplir con `cargo tree -p acme-core --edges normal` en CI o `[bans]` de `cargo-deny`.
- Un puerto con `&mut self` exige propiedad o `Mutex` en el caso de uso; no escondas `Rc<RefCell<…>>` en el dominio.
