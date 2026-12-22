---
name: rust-versions
description: "Canales, ediciones, MSRV (rust-version), rust-toolchain.toml y migración a la edición 2024 en Rust: qué versión fijar, let chains, if let guards, RUSTC_BOOTSTRAP, nightly, cargo fix --edition. No cubre Cargo features ni semver (rust-project) ni clippy y CI (rust-testing)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
  - "**/rust-toolchain.toml"
---

# rust-versions

Qué versión de Rust, qué edición y qué toolchain usar, y cómo migrar entre ellas. Línea base: Rust 1.100.1 (publicada el 27 de noviembre de 2026; era la stable vigente al 19 de diciembre de 2026), edición 2024.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-01. Crear o tocar un `Cargo.toml`.** Declara `edition = "2024"` y `rust-version`. En librerías, prueba el MSRV en CI con `cargo +<msrv> check --locked` y súbelo solo como cambio menor de semver. Por defecto `rust-version = "1.85"` (mínimo de la edición 2024); cámbialo según [Decidir](#decidir). Motivo: sin `edition`, Cargo asume 2015; un `rust-version` sin probar miente. `rust-version` ≥1.56, edición 2024 ≥1.85.
- **R-02. Necesitas algo de nightly** (cargo script, `std::sync::mpmc`, `doc_cfg`, TAIT, RTN). Da la alternativa estable, o aísla el uso tras una `feature` y un job con `cargo +nightly`. Nunca `RUSTC_BOOTSTRAP`; nunca cargo script en CI estable ni en producción. Motivo: nightly no tiene garantía de estabilidad y en estable el código da E0658. Las librerías y servicios de producción nunca requieren nightly.
- **R-03. Aplicación desplegable o proyecto con CI.** `rust-toolchain.toml` con `channel` exacto (`1.100.1`, no `1.100`). En librerías, `stable` más un job de MSRV. Motivo: builds reproducibles; un clippy nuevo no rompe CI sin aviso. Sube el pin con un PR deliberado.

Reflejos de código nuevo (los comprueba el [Checklist](#checklist)):

- Usa `let` chains (≥1.88, solo 2024) en vez de `if let` anidados, y `if let` guards (≥1.95) en `match` en vez de un `if` dentro del brazo con `_ => unreachable!()`.
- `LazyLock`/`OnceLock`/`LazyCell`/`OnceCell` de `std` (≥1.80); nada de `lazy_static` ni `once_cell` en código nuevo.
- `u32::MAX`, no `std::u32::MAX` (módulos de enteros obsoletos ≥1.99).
- `Result<T, !>` (≥1.100) para «no puede fallar»; con `rust-version` < 1.100, `Infallible`.
- `#[expect(lint)]` (≥1.81) en vez de `#[allow(lint)]`: avisa cuando la excepción sobra.

## Decidir

| Escenario | Decisión | Motivo |
|---|---|---|
| Proyecto nuevo | `edition = "2024"` | let chains, RPIT con captura completa, `unsafe` explícito, resolver 3 |
| Crate en 2015/2018/2021 | `cargo fix --edition` en un PR dedicado, crate a crate | las ediciones conviven; desde 1.100 el fallback del never type ya cambió en todas |
| Aplicación | `channel = "1.NNN.P"` exacto; `rust-version` = la estable usada; CI con `beta` informativo | reproducible; la beta avisa con 6 semanas |
| Librería publicada | `rust-version` explícito (1.85) + job de MSRV + `stable` | el MSRV es contrato semver; uno conservador amplía la adopción |
| Una feature o dependencia exige más | Sube el MSRV y anótalo en el changelog | let chains ≥1.88, `if let` guards ≥1.95, `assert_matches!` ≥1.96, `!` ≥1.100 |
| Nunca subir «a la estable actual» | en librerías, jamás por defecto | rompe a quien compila con un toolchain más viejo |
| Característica solo nightly | alternativa estable; si no hay, `feature` + `cargo +nightly` aparte | no bloquea a los consumidores |
| Dependencia recién publicada | `registry.global-min-publish-age = "7 days"` (≥1.100) | ventana para detectar paquetes maliciosos; no es defensa completa |
| CI que falla con warnings | `build.warnings = "deny"` o `CARGO_BUILD_WARNINGS=deny` (≥1.97) | `RUSTFLAGS=-D warnings` recompila las dependencias |
| No sé mi MSRV real | `cargo-msrv` mide; `clippy::incompatible_msrv` previene | el lint solo no basta: compila con el toolchain del MSRV |

Elegir MSRV: aplicación, sin política (toolchain exacto). Librería: publica una política («últimas N versiones»), cuenta las features del código y el `rust-version` de las dependencias directas (`cargo info <crate>`), y prueba el resultado en CI. Una dev-dependency sube el MSRV del job de CI aunque no el del crate publicado.

## Gotchas

- **Sin `edition`, Cargo asume 2015** y avisa solo con un warning; let chains, `unsafe extern` o `async` como identificador fallan por eso.
- **`rust-version = "1.88"` con código de la 1.100 compila** en un toolchain nuevo: solo `clippy::incompatible_msrv` o un toolchain real lo detectan. Tampoco `edition = "2024"` limita las APIs.
- **`cargo fix --edition` no migra doctests** (revisa `cargo test --doc`), exige árbol Git limpio y puede insertar `let` intermedios por `tail_expr_drop_order`: reescríbelos. Los lints `if_let_rescope`, `static_mut_refs`, `unsafe_op_in_unsafe_fn` y `set_var` piden juicio humano.
- **Resolver 3 en un workspace virtual** (sin `[package]`): escribe `resolver = "3"` en `[workspace]`; no se hereda de la edición.
- **`cargo fmt` en commit aparte** tras migrar: la style edition 2024 reordena `use`; añade ese commit a `.git-blame-ignore-revs`.
- **`#![deny(warnings)]` en el código** rompe a los consumidores cuando un rustc nuevo añade un lint; `RUSTFLAGS` invalida la caché. Usa `[lints]` en el manifiesto y `build.warnings` solo en CI.
- **TOML 1.1 en `Cargo.toml`** (≥1.94) sube el MSRV de desarrollo, no el del manifiesto publicado.
- **Fijar `1.100.1`, no `1.100`**: 1.100.0 trae una regresión de inferencia sobre `Iterator`. Ante errores de tipos tras actualizar, lee primero las «Compatibility Notes» de esa versión.
- **`channel` y `path` son excluyentes** en `rust-toolchain.toml`. Con un canal ausente, rustup lo instala solo (`auto-install` activo): en CI instala el toolchain de forma explícita.
- **No hay LTS**: solo la última stable recibe parches. La estabilidad la da la compatibilidad hacia atrás.
- **≥1.100:** el fallback del never type pasa de `()` a `!` en todas las ediciones; puede aparecer como código «inalcanzable» o un error nuevo en 2015/2018/2021.
- **`#[allow]` sobre un lint `future-incompatible`** silencia el error de las próximas versiones. Míralos con `cargo report future-incompatibilities`.
- **Código de modelos antiguos**: `std::u32::MAX`, `lazy_static`, `if let` anidados.
- **Siguiente edición**: sin nombre ni fecha (sin verificar); `rustc` acepta `future`, inestable. No asumas nada de ella.
- **Fuera de la promesa de estabilidad**: formato de errores, layout de tipos sin `repr`, `Debug` de `std`, contenido de `target/`.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-VER-01 | CRITICAL | `cargo metadata`; revisar el manifiesto | falta `edition` en algún `Cargo.toml`, o un proyecto nuevo no usa 2024 |
| CR-VER-02 | WARNING | `cargo +<msrv> check --locked` | librería publicada sin `rust-version` o sin job de CI que lo pruebe |
| CR-VER-03 | WARNING | `rust-toolchain.toml` | `channel` flotante (`nightly` o `stable` sin pin) en una aplicación desplegable |
| CR-VER-04 | CRITICAL | buscar `RUSTC_BOOTSTRAP` y `#![feature]` | `RUSTC_BOOTSTRAP` en el entorno, o `#![feature]` en un crate que dice ser estable |
| CR-VER-05 | SUGGESTION | buscar `cargo script` y `-Zscript` | cargo script (nightly) en CI estable o producción, o dependencias del script sin versión fijada |
| CR-VER-06 | WARNING | `clippy::legacy_numeric_constants`; buscar `lazy_static` y `once_cell` | `std::<int>::MAX`, `lazy_static` u `once_cell` donde hay equivalente en `std` |
| CR-VER-07 | WARNING | `cargo report future-incompatibilities` | un lint `future-incompatible` o «will become a hard error» silenciado con `#[allow]` |
| CR-VER-08 | WARNING | `clippy::collapsible_if` (`if let` anidados); `clippy::collapsible_match` (anidamiento en un brazo de `match`) | `if let` anidados o `if` dentro de un brazo de `match` donde caben let chains (≥1.88, 2024) o `if let` guards (≥1.95). `collapsible_if` respeta el MSRV: con `rust-version` < 1.88 no salta, así que revisa a mano si el proyecto lo sube |
| CR-VER-09 | WARNING | revisar el manifiesto | sintaxis o API que exige más que `rust-version` (`assert_matches!` ≥1.96, `!` como tipo ≥1.100) sin subir el MSRV |

Tras cada salto de edición o toolchain: `cargo check --all-targets --all-features`, `cargo clippy --all-targets -- -D warnings`, `cargo test` (con `cargo test --doc`) y `cargo fmt --check`.

## Referencias

- [references/versiones.md](references/versiones.md): línea de tiempo 1.84 a 1.100, qué estabilizó cada versión, tiers de plataforma. Ábrelo para saber desde qué versión existe una API o para fijar un MSRV.
- [references/ediciones-migracion.md](references/ediciones-migracion.md): cambios de la edición 2024 con su lint, los nueve pasos de `cargo fix --edition` y los casos de juicio humano. Ábrelo al migrar.
- [references/toolchain-msrv.md](references/toolchain-msrv.md): `rust-toolchain.toml`, resolver 3, cooldown, `build.warnings`, `[lints.cargo]`, características nightly con su alternativa estable. Ábrelo al configurar CI o un manifiesto.
- [references/ejemplos.md](references/ejemplos.md): snippets compilados y contrastes ❌/✅. Ábrelo para copiar un patrón.

## Skills hermanas

- `rust-project`: workspaces, features, API pública, semver y rustdoc.
- `rust-testing`: nextest, clippy, Miri y CI.
- `rust-errors-unsafe`: `unsafe`, `unsafe extern` y FFI, que la edición 2024 endurece.
- `rust-interop`: cross-compilation, WASM y `no_std`.
