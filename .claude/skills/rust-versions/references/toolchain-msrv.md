# Toolchain, MSRV y características nightly

Verificado en diciembre de 2026 (rustup 1.29.4, clippy 0.1.100, rustfmt 1.11.0, cargo-msrv). Confirma las versiones actuales antes de fijarlas.

## Qué toolchain se usa

Prioridad de rustup: `cargo +beta` > `RUSTUP_TOOLCHAIN` > `rustup override` > `rust-toolchain.toml` (se busca hacia arriba) > toolchain por defecto. `rustup show` audita el activo y su origen.

- Aplicaciones y repos de agentes: `channel` exacto; súbelo con un PR; versiona `Cargo.lock`.
- Librerías: `stable` (o sin fichero) y un job de MSRV aparte.
- `profile = "minimal"` más `components = ["rustfmt", "clippy"]`; `rust-src` y `rust-analyzer` para el editor; `targets` solo con los que compilas.
- `channel` y `path` son excluyentes.
- Con rustup `auto-install` activo, un canal ausente se descarga solo: en CI haz `rustup toolchain install` explícito.
- Editor: `rust-analyzer.check.command = "clippy"` y `rust-analyzer.cargo.features = "all"`.
- Subcomandos externos (`cargo-nextest`, `cargo-deny`, `cargo-semver-checks`): `cargo install` o `cargo binstall`.

## MSRV

`rust-version` es un número sin operadores (`"1.88"`). Lo respetan Cargo (error temprano; se anula con `--ignore-rust-version`), `cargo add`, el resolver y `clippy::incompatible_msrv`. Para clippy, `msrv` también va en `clippy.toml`.

- Dependencias que ya superan un MSRV típico (verificado en diciembre de 2026): `sqlx` 0.9 pide 1.94; `parking_lot` 0.13 y `cargo-deny` 0.22 piden 1.95; `proptest` 1.12 pide 1.88. Un job de MSRV de 1.85 no los resuelve.
- Features del lenguaje que fijan el mínimo: let chains ≥1.88, `if let` guards ≥1.95, `assert_matches!` ≥1.96, `!` ≥1.100.
- Resolver 3 (escribible ≥1.84; implícito con edición 2024 en paquetes sueltos) prefiere versiones cuyo `rust-version` sea compatible (`resolver.incompatible-rust-versions = "fallback"`). Con resolver 2 equivale a `"allow"`.
- `cargo-msrv` calcula el MSRV real.

## Dependencias y lints de Cargo

- Cooldown (≥1.100): `registry.global-min-publish-age = "7 days"` (o `registries.<n>.min-publish-age`); `resolver.incompatible-publish-age` ya es `"deny"`. Las versiones sin `pubtime` en el índice no se retienen y `cargo install` lo ignora.
- `build.warnings = "deny"` (≥1.97) o `CARGO_BUILD_WARNINGS=deny`: solo en CI.
- `[lints.cargo] unused_dependencies` (≥1.100): no ve `dev-dependencies` sin usar ni distingue binarios; para eso, `cargo-machete` o `cargo-udeps` (nightly).

## Características nightly y su alternativa estable

| Necesidad | Estable | Nightly |
|---|---|---|
| Script de un archivo | crate normal, `xtask` o `rust-script` | `cargo +nightly -Zscript archivo.rs` (sin hito de estabilización) |
| Préstamo devuelto en una rama y mutado en otra | `contains_key` + `&m[&k]`, o `entry` | Polonius |
| Canal multiproductor y multiconsumidor | `crossbeam-channel` | `std::sync::mpmc` |
| «Requiere la feature X» en docs.rs | `#[cfg_attr(docsrs, doc(cfg(feature = "x")))]` | `feature(doc_cfg)` |
| Benchmarks | `divan` o `criterion` con `harness = false` | `#[bench]` |
| UB en `unsafe` propio | `// SAFETY:`, tests, `clippy::undocumented_unsafe_blocks` | Miri |
| Fuzzing | `proptest` | `cargo-fuzz` |
| Dependencias sin usar | `[lints.cargo]`, `cargo-machete` | `cargo-udeps`, sanitizers |
| `impl Trait` en tipos asociados | nombrar el tipo, `Box<dyn ..>` o RPITIT | TAIT |
| Bounds sobre futuros de un método de trait | `-> impl Future<Output = T> + Send` o `trait-variant` | return type notation |
| Especialización | trait auxiliar, `Any` o un enum | `specialization` |
| Const generics con expresiones | enteros, `bool` y `char`; constante asociada | `generic_const_exprs` |
| `impl !Send` | `PhantomData<*const ()>` | negative impls |
| Opciones de rustfmt | solo estables, con `style_edition = "2024"` | `unstable_features = true` (en estable se ignoran con aviso y el formato diverge) |
| Excluir una función de la cobertura | `--ignore-filename-regex` | `#[coverage(off)]` |

En estable, todo lo de la columna nightly da E0658: la respuesta es la alternativa, no `RUSTC_BOOTSTRAP`.
