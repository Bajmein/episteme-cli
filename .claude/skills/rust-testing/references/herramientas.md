# Herramientas de prueba

Versiones verificadas en diciembre de 2026 (crates.io y GitHub Releases); confirma la actual antes de fijarlas: `cargo-nextest` 0.9.154, `proptest` 1.12.0, `insta` y `cargo-insta` 1.49.0, `divan` 0.1.21, `criterion` 0.8.2, `trybuild` 1.0.128 (MSRV 1.88), `assert_cmd` 2.2.2, `predicates` 3.1.4, `cargo-fuzz` 0.13.2 (`libfuzzer-sys` 0.4.13), `cargo-llvm-cov` 0.9.4, `cargo-hack` 0.6.48, `cargo-mutants` 27.1.0, `cargo-machete` 0.10.1, `cargo-udeps` 0.1.61, `cargo-careful` 0.4.10, `cargo-semver-checks` 0.52.0, `bacon` 3.27.0, `sccache` 0.22.0.

## Los tres tipos de test

- **Unitarios**: `#[cfg(test)] mod tests` en el mismo archivo; ven lo privado (`use super::*`); no existen en el binario de producción.
- **Integración**: `tests/*.rs`, cada archivo es un crate que solo ve la API pública. Código compartido en `tests/common/mod.rs`.
- **Doctests**: bloques en `///` y `//!`. Desde la edición 2024 rustdoc **combina** los doctests de un crate en un solo binario (compilación mucho más rápida); aparta solos los `compile_fail` y los de otra `edition`; `standalone_crate` aísla los que dependen de números de línea o de `Location::caller`. Atributos: `no_run`, `ignore`, `should_panic`, `compile_fail`, y `# ` para ocultar líneas.

Comandos base: `cargo test`, `cargo test --doc`, `cargo test --lib`, `cargo test --test nombre`, `cargo test -- --nocapture --test-threads=1` (diagnóstico), `cargo test --workspace --all-features`. Un test caro: `#[ignore = "motivo"]` y `-- --ignored`. `#[should_panic(expected = "...")]` solo para pánicos que son contrato.

## nextest

Un proceso por test, en paralelo y con reintentos; aísla el estado global entre tests, detecta tests lentos y flaky, reparte en shards (`--partition count:1/4`) y emite JUnit.

- Config en `.config/nextest.toml` (ruta fija, relativa a la raíz del workspace). Perfil con `--profile ci`; `default` si no se indica.
- `cargo nextest run --no-fail-fast` ve todos los fallos de una pasada. `-E 'test(/roundtrip/)'` filtra con filtersets. `cargo nextest archive` + `run --archive-file` separa compilar de ejecutar en CI.
- No ejecuta doctests: `cargo test --doc` aparte.

```toml
# .config/nextest.toml
[profile.default]
fail-fast = true
slow-timeout = { period = "30s" }

[profile.ci]
fail-fast = false          # reporta todos los fallos de una pasada
retries = 1                # los que pasan al reintento salen como FLAKY
slow-timeout = { period = "60s", terminate-after = 4 }

[profile.ci.junit]
path = "junit.xml"
```

## proptest

Genera entradas desde *strategies* y reduce (shrinking) el contraejemplo; guarda los fallos en `proptest-regressions/` (versiónalo). Propiedades que rinden: round-trip (`parse(render(x)) == x`), idempotencia, invariantes (orden tras `sort`), oráculo (implementación simple frente a optimizada) y totalidad (nunca hace `panic`). Es dev-dependency: los tests con `proptest!` y sus helpers van bajo `#[cfg(test)]` o en `tests/`. `quickcheck` es más simple y sin shrinking integrado; para casos nuevos, proptest.

## insta

Snapshots revisables (`assert_snapshot!`, `assert_debug_snapshot!`, `assert_json_snapshot!` con la feature `json`), con `redactions` (feature `redactions`) para campos volátiles (ids, fechas). En `snapshots/*.snap` o en línea (`@"..."`). `INSTA_UPDATE`: `auto` (por defecto: `new` fuera de CI, `no` en CI), `no`, `new`, `unseen`, `always`. Nunca `cargo insta accept` sin leer el diff.

## trybuild y assert_cmd

- `trybuild` prueba que un código **no compila** y con qué mensaje: un `.rs` por caso en `tests/ui/` con su `.stderr`, lanzado desde un único test con `trybuild::TestCases::new().compile_fail("tests/ui/*.rs")` (`pass(...)` para los que sí compilan). La primera vez, `TRYBUILD=overwrite cargo test` crea los `.stderr`; sin él, el test falla y deja el esperado en `wip/` (verificado). Sirve para macros con casos fallidos y para invariantes de tipos (typestate, campos privados).
- `assert_cmd` ejecuta el binario del propio paquete y `predicates` aporta los comprobadores de `stdout`/`stderr`. Comprueba siempre el **código de salida**, no solo el texto. Ejemplo en [ejemplos.md](ejemplos.md).

## Mutación y combinatoria

- `cargo-mutants` cambia el código (`+` por `-`, devuelve `Default`) y comprueba que algún test falla: mide la calidad de los tests. Es lento: módulos críticos o el diff (`git diff origin/main.. > pr.diff && cargo mutants --in-diff pr.diff`).
- `cargo hack check --feature-powerset --depth 2` prueba combinaciones de features; imprescindible porque las features deben ser aditivas.

## Benchmarks

`#[bench]` de libtest sigue siendo [nightly]; en estable, un arnés externo con `[[bench]] harness = false`.

- **divan**: atributos (`#[divan::bench]`), `args = [...]`/`types = [...]`, contadores de bytes/items, `AllocProfiler`. Por defecto en microbenchmarks nuevos.
- **criterion**: estadística más completa, *baselines* guardados y reportes HTML; para historial entre commits.
- **gungraun** (antes `iai-callgrind`): cuenta instrucciones con Valgrind; cuando el reloj de CI es ruidoso. Solo Linux.

Reglas: `std::hint::black_box` (estable desde ≥1.66) en entradas y resultados; datos fuera de la medición; `--release` (el perfil `bench` ya lo hereda); no compares entre máquinas. Ejemplo divan verificado en [ejemplos.md](ejemplos.md).

## Fuzzing, Miri y sanitizers

- **cargo-fuzz** exige nightly: `cargo +nightly fuzz init`, `cargo +nightly fuzz add parse_roundtrip`, `cargo +nightly fuzz run parse_roundtrip -- -max_total_time=60`. El target recibe `&[u8]` (o un tipo `Arbitrary`) y codifica invariantes: no hace `panic` y round-trips. Guarda el corpus y los `artifacts/`. En CI, una pasada de 60 s por PR y una larga programada. Prioriza parsers, deserializadores, decoders y todo `unsafe`.
- **Miri** [nightly] interpreta MIR y detecta UB (accesos fuera de límites, datos sin inicializar, violaciones de Stacked/Tree Borrows, data races): `rustup +nightly component add miri` y `cargo +nightly miri test`; `MIRIFLAGS="-Zmiri-strict-provenance -Zmiri-many-seeds=0..16"`. Obligatorio en un crate con `unsafe` propio; inútil sin `unsafe`.
- **cargo-careful** [nightly]: std con comprobaciones extra a velocidad casi nativa. **Sanitizers** (`-Zsanitizer=address|thread`) [nightly], útiles con FFI.

## Cobertura

`cargo-llvm-cov` usa `-C instrument-coverage` (estable) y el componente `llvm-tools-preview` (`rustup component add llvm-tools`). Con nextest: `cargo llvm-cov nextest --workspace --lcov --output-path lcov.info`. Umbral: `--fail-under-lines 80`. Informes: `--html`, `--lcov`, `--json`. Los doctests solo con `--doctests` [nightly]. Excluye código generado o `main` con `--ignore-filename-regex`. La cobertura encuentra código sin probar; no es un objetivo ni mide qué se verifica.

## Perfilado, tamaño, tiempos y dependencias

- **CPU**: `[profile.profiling] inherits = "release"`, `debug = "line-tables-only"`; `RUSTFLAGS="-C force-frame-pointers=yes"` si el desenrollado falla. `perf record --call-graph dwarf`, `samply record ./target/profiling/app`, `cargo flamegraph` 0.6.15, `cargo-show-asm` 0.2.65. Memoria: `heaptrack`, `dhat`, `divan::AllocProfiler`. Mide antes y después.
- **Tamaño**: `opt-level = "s"|"z"`, `lto = "fat"`, `codegen-units = 1`, `panic = "abort"`, `strip = "symbols"`. `cargo bloat --release --crates` 0.12.1; `cargo llvm-lines` 0.4.48. `panic = "abort"` rompe `catch_unwind` y los tests que lo usen.
- **Compilación**: `cargo build --timings`; `[profile.dev] debug = "line-tables-only"` o `split-debuginfo = "unpacked"`; `[profile.dev.package."*"] opt-level = 2` para dependencias pesadas; workspace de crates pequeños; `sccache` (`RUSTC_WRAPPER=sccache`) o `rust-cache` en CI. Desde Rust 1.90 el linker por defecto en `x86_64-unknown-linux-gnu` es `lld`: no hace falta `mold` en el caso común. Cranelift y `-Zthreads` son [nightly].
- **Dependencias**, por orden: lint `cargo::unused_dependencies` (≥1.100, `warn` por defecto, `deny` en CI); `cargo-machete` (heurística rápida; falsos positivos en `[package.metadata.cargo-machete] ignored = [...]`); `cargo-udeps` [nightly], solo aporta sobre el lint en dev-/build-dependencies y features. `cargo tree -d` lista duplicados; `cargo tree -i <crate>` explica por qué entra.

## Bucle de desarrollo con agentes

1. Escribe primero la verificación (test que falla, snapshot revisado o propiedad); `cargo nextest run -E 'test(nombre)'` debe fallar por la razón correcta antes de tocar el código.
2. Escalera de comandos, de más barato a más caro, sin saltar peldaños: `cargo check --workspace --all-targets` → `cargo clippy --workspace --all-targets -- -D warnings` → `cargo nextest run` → `cargo test --doc` → `cargo fmt --all --check`. Lo lento solo si el cambio lo justifica: `unsafe` → Miri; parser → fuzz; lógica crítica → mutantes.
3. Lee los diagnósticos (`help:`, `note:`); `--message-format=short` reduce ruido y `json` es para tooling. `cargo clippy --fix --allow-dirty` y `cargo fix` valen, revisando el diff.
4. Arregla la causa: sin `#[allow]`, `unwrap()` ni `clone()` solo para compilar; un `#[expect]` lleva `reason`; sin borrar o debilitar tests, aceptar snapshots a ciegas ni `#[ignore]` para «verde».
5. `bacon` (`bacon clippy`, `bacon nextest`) vigila archivos; sustituye a `cargo-watch` (en mantenimiento mínimo). Un agente con comandos puntuales no lo necesita.
6. Hook `PostToolUse` sobre `Edit|Write` de `*.rs` con `cargo fmt` y `cargo check --message-format=short` (script en [lints-ci.md](lints-ci.md)); clippy y tests bloquean en un hook `Stop` o de pre-commit.
7. «Hecho» = todos los peldaños en verde y el comando exacto con su salida citados. «Debería funcionar» no es evidencia.
8. El `CLAUDE.md` o `AGENTS.md` del proyecto lista los comandos exactos (build, test, lint, fmt), el MSRV, los lints en deny y las zonas con `unsafe`.
