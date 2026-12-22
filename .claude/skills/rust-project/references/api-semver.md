# API pública, features y semver

Verificado en diciembre de 2026 con Rust 1.100.1. Confirma las versiones de las herramientas antes de fijarlas.

## Features aditivas

Una feature activa código (`#[cfg(feature = "x")]`) y/o dependencias opcionales. Cargo unifica las features pedidas por todos los dependientes del grafo.

- Activar una feature solo añade API o impls; nunca cambia lo existente ni quita nada.
- Sin features negativas ni excluyentes (`no_std`, `mock`, `backend-a` frente a `backend-b`). `no_std`: `default = ["std"]` y `#![cfg_attr(not(feature = "std"), no_std)]`.
- `dep:nombre` (≥1.60) evita la feature implícita y deja el nombre público libre para cambiar.
- Weak dependency features: `json = ["serde?/derive"]` activa `derive` solo si `serde` ya estaba activo.
- `default = []` salvo que el uso típico lo exija.
- Resolver 2 y 3: las features de `build-dependencies`, proc-macros y `dev-dependencies` no se filtran a producción.
- Declara `cfg` propios: `[lints.rust] unexpected_cfgs = { level = "warn", check-cfg = ['cfg(mi_cfg)'] }`.
- Prueba combinaciones: `cargo check --no-default-features`, por defecto y `--all-features`; `cargo hack --each-feature` o `--feature-powerset` en librerías públicas. Quién activa qué: `cargo tree -e features -i <crate>`.
- docs.rs: `#[cfg_attr(docsrs, doc(cfg(feature = "x")))]` es [nightly] (estabilización pendiente en rust-lang/rust#43781 a diciembre de 2026).

## Rust API Guidelines (lo que más pesa)

Lista: https://rust-lang.github.io/api-guidelines/checklist.html

- Nombres: `snake_case` funciones, `UpperCamelCase` tipos. `as_` (barata, `&`→`&`), `to_` (cara), `into_` (consume). Getters sin `get_` (`name()`), salvo `get`/`get_mut` en colecciones.
- Interoperabilidad: `Debug` siempre; `Clone`, `PartialEq`, `Eq`, `Hash`, `Default`, `Display` donde tengan sentido; tipos `Send + Sync` salvo razón; errores `std::error::Error + Send + Sync + 'static`.
- Flexibilidad: acepta `impl AsRef<Path>`, `impl Into<String>`, `impl IntoIterator`; devuelve tipos concretos, no `Box<dyn …>` sin necesidad. Si necesitas un valor, pide ownership; si solo lees, una referencia.
- Previsión: traits sellados, campos privados, newtypes para esconder representaciones.
- Robustez: valida en el borde (`OrderId::new` devuelve `Result`); los destructores no fallan ni bloquean.
- Documentación: ejemplo por ítem público; `# Errors`, `# Panics`, `# Safety`.
- `#[must_use]` en funciones puras y builders (`clippy::must_use_candidate`, pedantic).
- `impl Trait` en argumentos impide el turbofish: en API pública estable, genérico nombrado si alguien podría necesitar `f::<T>()`.
- `#[non_exhaustive]` en enums de error y configuración, y en structs públicos que pueden crecer; los externos deben usar `..`/`_`. Úsalo con criterio, no en todo.

## Qué rompe semver

Referencia: https://doc.rust-lang.org/cargo/reference/semver.html. `0.y.z`: cada `y` es mayor.

| Cambio | ¿Rompe? | Nota |
| --- | --- | --- |
| Añadir función, tipo o método público | Compatible | Salvo choque con glob imports o métodos de extensión |
| Quitar o renombrar ítem público | Mayor | Reexporta el nombre antiguo con `#[deprecated]` |
| Campo público nuevo en struct sin `#[non_exhaustive]` | Mayor | Los literales dejan de compilar |
| Variante nueva en enum sin `#[non_exhaustive]` | Mayor | Los `match` exhaustivos dejan de compilar |
| Método sin default nuevo en trait público | Mayor | Rompe a los implementadores; sella o usa defaults |
| Bound nuevo en un genérico existente | Mayor | Restringe a los llamadores |
| Cambiar el MSRV | Política del proyecto | Documéntalo y pruébalo en CI |
| Añadir un auto-trait (`Send`) al retorno | Compatible; quitarlo rompe | Los auto-traits se filtran: son API |
| Añadir una feature a `default` | Posible rotura | Cambia lo que ven los dependientes |
| Añadir o quitar `Hash`/`Ord`/`Eq` | Añadir compatible; quitar rompe | |

Rotura inevitable: deprecación en el ciclo anterior (`#[deprecated(since = "0.4.0", note = "...")]`), CHANGELOG y versión mayor.

## cargo-semver-checks

Compara la rustdoc JSON del crate con una baseline (última versión publicada, `--baseline-rev` o `--baseline-root`) con cientos de lints (≈280). Úsalo antes de publicar y en PRs.

```sh
cargo semver-checks                                      # contra crates.io
cargo semver-checks --baseline-rev v0.3.0                # contra un tag
cargo semver-checks --package acme-core                  # un miembro
cargo semver-checks check-release --release-type minor   # exige cambio <= minor
```

- Instalación: `cargo install cargo-semver-checks` o el binario. Para instalar, `cargo install` desde Cargo 1.100 usa por defecto el `Cargo.lock` del `.crate` (`--locked` es no-op; déjalo por compatibilidad con toolchains antiguas).
- Atrapa: campo público nuevo, variante nueva, bound, `Sized`, cambios de firma. No ve comportamiento ni MSRV.
- Cambios solo de features o `cfg`: `--all-features` o `--features`. La rustdoc JSON es inestable: mantén la herramienta al día.
- Acción de CI: `obi1kenobi/cargo-semver-checks-action@v2`.
- Listado textual de la superficie para diffs: `cargo public-api`.
- Tipos que no deben compilar: `trybuild` o doctests `compile_fail`.

Versiones (diciembre de 2026): `cargo-semver-checks` 0.52.0, `cargo-hack` 0.6.48, `cargo-public-api` 0.53.0.
