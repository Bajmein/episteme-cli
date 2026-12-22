# Versiones de Rust 1.84 a 1.100

Verificado en diciembre de 2026 (stable 1.100.1 del 27 de noviembre; beta 1.101 el 24 de diciembre). Confirma la versión actual en https://releases.rs antes de fijar nada.

## Canales

| Canal | Versión | Uso |
|---|---|---|
| stable | 1.100.1 | producción, CI principal |
| beta | 1.101 | job de CI informativo: detecta regresiones antes de que lleguen |
| nightly | 1.103 | Miri, fuzzing, `cargo-udeps`, rustfmt con opciones inestables |

- Una versión menor cada 6 semanas; los parches `1.NN.1` salen solo ante regresiones graves o fallos de seguridad.
- Semver del lenguaje: lo que compila en una stable compila en las siguientes, salvo correcciones de soundness, ambigüedades por métodos nuevos en traits de `std`, cambios de inferencia y lints `future-incompatible`. Cada versión lista esos casos en sus «Compatibility Notes».
- `#![feature]` y `-Z` solo en nightly. `RUSTC_BOOTSTRAP=1` ata el proyecto a un compilador exacto: nunca.

## Línea de tiempo

| Versión | Fecha | Relevante |
|---|---|---|
| 1.84 | 2025-01 | resolver 3 (MSRV-aware); `resolver.incompatible-rust-versions = "fallback"` |
| 1.85 | 2025-02-20 | edición 2024; closures async y `AsyncFn*` (todas las ediciones); `#[diagnostic::do_not_recommend]` |
| 1.86 | 2025-04 | trait upcasting; `get_disjoint_mut`; `Vec::pop_if` |
| 1.87 | 2025-05 | `use<..>` en RPIT dentro de traits; `io::pipe`; `Vec::extract_if`; `is_multiple_of` |
| 1.88 | 2025-06-26 | let chains (solo 2024); `#[unsafe(naked)]`; `Cell::update`; GC automático de cachés de Cargo |
| 1.89 | 2025-08 | `File::lock`; `Result::flatten`; lint `mismatched_lifetime_syntaxes` |
| 1.90 | 2025-09 | `lld` por defecto en `x86_64-unknown-linux-gnu`; `cargo publish` de workspaces |
| 1.91 | 2025-10 | `build.build-dir`; `Duration::from_mins`; `Path::file_prefix` |
| 1.92 | 2025-12 | lints de never type fallback a deny; `RwLockWriteGuard::downgrade` |
| 1.93 | 2026-01 | `fmt::from_fn`; `VecDeque::pop_front_if`; `deref_nullptr` a deny |
| 1.94 | 2026-03 | `<[T]>::array_windows`; `LazyLock::get`; Cargo lee TOML 1.1; macros de `std` por prelude (pueden chocar con macros propias como `matches`) |
| 1.95 | 2026-04 | `if let` guards; `cfg_select!`; `core::range::RangeInclusive`; `Atomic*::update` |
| 1.96 | 2026-05 | `assert_matches!`; `core::range::{Range, RangeFrom, RangeToInclusive}` (`Copy`); `uninhabited_static` a deny |
| 1.97 | 2026-07 | `build.warnings`; mangling `v0` por defecto; `bit_width` y afines en enteros; `std::char::*` anunciado como obsoleto (en 1.100.1 los ítems llevan `deprecated(since = "TBD")` y rustc no avisa) |
| 1.98 | 2026-08 | `str::strip_circumfix`; `map_or_default`; operaciones `algebraic_*` de flotantes |
| 1.99 | 2026-10 | funciones C-variádicas en Rust; perfil `debug` integrado; `std::i32::MAX` y demás módulos de enteros obsoletos |
| 1.100 | 2026-11-12 | `!` estable y `Infallible = !`; API de allocators; `mem::DropGuard`; `str::trim_prefix`; `[lints.cargo]`; `min-publish-age`; `cargo install` usa el `Cargo.lock` del `.crate`; nuevo layout de `target/` |
| 1.100.1 | 2026-11-27 | parche: regresión de inferencia sobre `Iterator` |

## Consecuencias que cambian el código

- Captura alrededor de patrones (≥1.94, notas de 1.94.0): una closure no-`move` que capturaba una variable entera por valor puede capturar ahora una parte por valor y otra por préstamo, lo que cambia el instante de `Drop` o da errores nuevos del borrow checker. No es la captura disjunta por campos, que es de la edición 2021.
- `core::range` aporta rangos `Copy` que implementan `IntoIterator` sin ser `Iterator`: caben en un `struct` `Copy`.
- `cargo install --locked` es un no-op desde 1.100; consérvalo si el proyecto admite toolchains anteriores.
- Un panic que sale de un `extern "C"` aborta (≥1.81) en vez de ser UB.
- `async fn` y RPITIT en traits desde 1.75 (sin `#[async_trait]`; cuida el `+ Send`).

## Hitos anteriores a 1.84 que el código usa a diario

`#[derive(Default)]` con `#[default]` ≥1.62; `let-else` y GATs ≥1.65; `LazyLock`/`LazyCell` ≥1.80; `core::error::Error` y `#[expect]` ≥1.81.

## Plataformas

- Tier 1: suite completa de tests (`x86_64-unknown-linux-gnu`, `aarch64-apple-darwin`, `x86_64-pc-windows-msvc`). Tier 2: compila y se distribuye con binarios oficiales sin tests completos (`x86_64-unknown-linux-musl`, `wasm32-wasip2`, `thumbv7em-none-eabihf`). Tier 3: solo el código.
- `wasm32-wasip3` pasó a Tier 2 en 1.100; `x86_64-apple-darwin` bajó a Tier 2 con host tools en 1.90.
