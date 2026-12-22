---
name: rust-testing
description: "Pruebas y calidad en Rust: cargo test, nextest, proptest, insta, benchmarks (divan, criterion), Miri, fuzz, cobertura, clippy, #[expect], rustfmt y CI en GitHub Actions. Úsala al escribir tests, lints o workflows. No cubre unsafe (rust-errors-unsafe), cargo-deny (rust-security-io) ni MSRV (rust-versions)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
  - "**/.github/workflows/*.yml"
---

# rust-testing

Tests (unitarios, integración, doctests, propiedades, snapshots), benchmarks, Miri, fuzz, cobertura, clippy, rustfmt y CI de un crate Rust.
Baseline: Rust estable 1.100, edición 2024. Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-43** Al escribir o cambiar un test: hazlo hermético (sin red, sin reloj real, sin orden implícito; `tempfile::tempdir()` para ficheros, reloj inyectado) y nómbralo por el comportamiento (`rechaza_linea_sin_igual`, no `test1`). Motivo: `cargo test` y nextest los ejecutan en paralelo. Un test puede devolver `Result<(), E>` y usar `?` en vez de `unwrap()`. Versión: todas.
- **R-44** Al suprimir un lint: `#[expect(lint, reason = "...")]` sobre el ítem más pequeño; nada de `#[allow]` ni supresión de crate o módulo para un solo sitio. Motivo: `expect` avisa (`unfulfilled_lint_expectations`) cuando la supresión sobra, y el `reason` queda auditable. Versión: ≥1.81.
- **R-45** Para convertir avisos en error en CI: `-- -D warnings` en la línea de comandos de clippy con toolchain fijado, o `CARGO_BUILD_WARNINGS=deny`; nunca `RUSTFLAGS=-D warnings` ni `#![deny(warnings)]`. Motivo: no invalida la caché y un clippy nuevo no rompe a quien compile con otro. Versión: `build.warnings` ≥1.97.
- **R-46** Como agente en bucle de desarrollo: sube la escalera `cargo check` → `cargo clippy` → `cargo nextest run` → `cargo test --doc` → `cargo fmt --all --check`, y cita el comando y su salida como evidencia de «hecho». Sin `#[allow]`, `#[ignore]`, `unwrap()` ni `clone()` para poner en verde, ni tests borrados o debilitados. Motivo: la única verdad es la salida de las herramientas. Versión: todas.

## Decidir

| Necesidad | Por defecto | Alternativa y cuándo |
|---|---|---|
| Ejecutar tests en CI y bucle de agentes | `cargo nextest run` + `cargo test --doc` | `cargo test` si no quieres instalar nada |
| Casos generales de parser o serializador | `proptest` (round-trip, totalidad) | `quickcheck` solo si basta sin shrinking |
| Salidas grandes o estructuradas | `insta`, leyendo el diff | `assert_eq!` con literales si son cortas |
| Microbenchmarks | `divan` | `criterion` con historial entre commits; `gungraun` (antes `iai-callgrind`) si el reloj de CI es ruidoso |
| Entradas hostiles (parsers, decoders) | `cargo-fuzz` [nightly] | `afl.rs` o `honggfuzz-rs`; sin nightly, `proptest` con semillas fijas |
| `unsafe` propio | Miri [nightly] | `cargo-careful` [nightly] (barato); sanitizers [nightly] si hay FFI |
| Calidad de los tests | `cargo-mutants` en módulos críticos | cobertura de líneas (mide ejecución, no verificación) |
| Cobertura | `cargo-llvm-cov` + nextest | `tarpaulin` (solo Linux) |
| Dependencias sin usar | lint `cargo::unused_dependencies` (≥1.100) | `cargo-machete`; `cargo-udeps` [nightly] |
| Combinaciones de features | `cargo hack --feature-powerset --depth 2` | matriz manual |
| Código que no debe compilar | `trybuild` | `compile_fail` en doctests si es un caso suelto |
| Avisos como error en CI | `-- -D warnings` o `CARGO_BUILD_WARNINGS=deny` | nunca `RUSTFLAGS` |
| Perfilar CPU | `samply` o `perf` con perfil `profiling` | `cargo flamegraph` |

Nivel de lints: `clippy::all` en warn, una selección de `pedantic`, `unsafe_code = "forbid"` salvo en el crate aislado y `-D warnings` solo en CI. Recomendación: más estricto (`pedantic` completo, `missing_docs = "deny"`, `unreachable_pub`) en librerías publicadas; más laxo, con baseline de `#[expect]` revisado por tandas, en código heredado. Un lint nuevo no debe exigir un toolchain mayor que el MSRV.

## Gotchas

- nextest **no ejecuta doctests** ni `#[bench]`: un CI con solo `cargo nextest run` deja los ejemplos de la documentación sin probar. Añade `cargo test --doc`.
- `tests/common.rs` se ejecuta como un test más: usa `tests/common/mod.rs`. Un crate binario no se importa desde `tests/`: extrae `src/lib.rs` y deja `main.rs` delgado.
- `cargo insta accept` sin leer el diff fija el bug como comportamiento esperado. En CI, `INSTA_UPDATE=no`; `cargo insta test --check` falla con snapshots pendientes. Lo mismo vale para `TRYBUILD=overwrite`: revisa los `.stderr` antes de versionarlos y fija el compilador con `rust-toolchain.toml`.
- `proptest` es dev-dependency: `proptest!` y sus helpers van bajo `#[cfg(test)]` o en `tests/`; fuera, `cargo build` no compila. Versiona `proptest-regressions/`.
- `RUSTFLAGS="-D warnings"` cambia las banderas y reconstruye las dependencias. Verificado: `CARGO_BUILD_WARNINGS=deny cargo build` falla con «warnings are denied by `build.warnings` configuration».
- `#[expect]` sobre un lint que no se dispara es un aviso (error bajo `-D warnings`): al cambiar el código, retira el `expect`. Con versiones distintas de clippy el lint puede no existir: acota con `#[cfg_attr(...)]`.
- `std::assert_matches!` (≥1.96) está en la raíz de `std`; `std::assert_matches::assert_matches!` da E0433. No lo uses si el MSRV es menor.
- Opciones inestables de rustfmt (`imports_granularity`, `group_imports`, `wrap_comments`, `format_code_in_doc_comments`, `comment_width`, `format_strings`, `trailing_comma`) en estable se **ignoran con aviso** y el formato diverge en silencio. Fija solo `edition` y `style_edition`. Cambiar `style_edition` va en un commit aparte.
- Miri [nightly] es 10-100 veces más lento, no ejecuta FFI real ni la mayoría de syscalls y no aporta nada en crates sin `unsafe`. `-Zmiri-disable-isolation` solo en tests que lo necesiten.
- Benchmarks sin `std::hint::black_box` en entrada **y** resultado miden nada; la construcción de datos va fuera de la medición (`with_inputs` en divan, `iter_batched` en criterion). No compares números entre máquinas ni los uses como gate en CI compartido.
- Cobertura de doctests con `cargo-llvm-cov` es [nightly]; `#[coverage(off)]` también [nightly] (en estable, `--ignore-filename-regex`).
- Flaky = bug: `retries` de nextest es una red de seguridad; lo que pasa al reintento sale como FLAKY y se arregla (estado compartido, puertos fijos, reloj real).
- Un `rust-version` del crate debe coincidir con lo que el código usa (`std::assert_matches!` ≥1.96, `[lints.cargo]` ≥1.100): el job MSRV prueba exactamente ese valor. Una dev-dependency puede subir el MSRV del job de tests sin subir el del crate publicado.
- `taiki-e/install-action@v2` instala varias herramientas con `with: tool: a,b,c`; una ref con comas (`@cargo-audit,cargo-deny`) no existe.
- `clippy::restriction` o `nursery` en bloque vuelven el crate imposible de satisfacer (lints contradictorios); elige lints sueltos.
- Un hook `PostToolUse` solo entrega stderr al agente con salida 2; cualquier otro código distinto de cero no lo ve.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-TEST-01 | CRITICAL | revisión | Test con red, reloj real, `static mut` compartido u orden implícito |
| CR-TEST-02 | CRITICAL | `git diff` de tests; `cargo insta pending-snapshots` | `#[ignore]`, assert debilitado o test borrado para dar verde; snapshots aceptados sin revisar el diff |
| CR-TEST-03 | WARNING | revisión del workflow: `cargo nextest run` va acompañado de `cargo test --doc` | CI con nextest sin `cargo test --doc` |
| CR-TEST-04 | WARNING | revisión manual: cada parser o decoder tiene `proptest!` o un target en `fuzz/fuzz_targets/` | Parser o decoder sin propiedad ni fuzz |
| CR-TEST-05 | SUGGESTION | revisión manual: `black_box` en entrada y resultado, datos creados fuera de la medición | Benchmark sin `black_box` o con la preparación dentro de la medición |
| CR-LINT-01 | CRITICAL | `clippy::allow_attributes`, `allow_attributes_without_reason` | `#[allow]` sin `reason`, o supresión de crate o módulo para silenciar un solo sitio |
| CR-LINT-02 | WARNING | revisión del CI | `RUSTFLAGS="-D warnings"` o `#![deny(warnings)]` en vez de `-- -D warnings` o `CARGO_BUILD_WARNINGS=deny` / `build.warnings` (≥1.97) |
| CR-LINT-03 | WARNING | `cargo fmt --check 2>&1 \| grep -F "can't set"` (el aviso solo sale en estable) | `rustfmt.toml` con opciones inestables (se ignoran con aviso) |
| CR-LINT-04 | SUGGESTION | revisión del manifiesto: `[lints.clippy]` | Grupos sin `priority = -1`; `unwrap_used`, `expect_used`, `dbg_macro` o `todo` sin configurar |
| CR-CI-01 | WARNING | revisión del workflow | Sin `permissions` mínimos, sin `concurrency` o con toolchain sin fijar |
| CR-CI-02 | WARNING | revisión del workflow | Sin gates de fmt, clippy, tests, doc y deny; sin MSRV en la matriz |
| CR-CI-03 | SUGGESTION | revisión del workflow | Acciones de terceros sin fijar por SHA |

Un CRITICAL bloquea el merge; WARNING se corrige o se justifica por escrito; SUGGESTION es opcional. Los criterios que clippy, rustc o `cargo fmt` ya bloquean en CI solo se revisan cuando hay supresiones; toda supresión nombra el lint y lleva `reason`.

## Referencias

- [references/herramientas.md](references/herramientas.md): configuración de nextest, proptest, insta, trybuild, `assert_cmd`, mutants, hack, benchmarks, fuzz, Miri, cobertura y perfilado, con versiones. Ábrelo al instalar o configurar una herramienta.
- [references/lints-ci.md](references/lints-ci.md): `[lints]`, `clippy.toml`, `rustfmt.toml`, workflow completo de GitHub Actions y hook de agentes. Ábrelo al montar o revisar lints o CI.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅ (tests herméticos, `allow` frente a `expect`, `-D warnings`). Ábrelo al escribir un test o suprimir un lint.

## Skills hermanas

- `rust-errors-unsafe`: `unsafe`, `// SAFETY:`, panics y FFI (aquí solo Miri y fuzz como gates).
- `rust-security-io`: `cargo-deny`, `cargo-audit`, escritura atómica y secretos.
- `rust-versions`: MSRV, canales, `rust-toolchain.toml` y migración de edición.
- `rust-project`: workspaces, `[workspace.lints]`, features, semver y rustdoc.
