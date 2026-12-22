# Lints, rustfmt y CI

Versiones de acciones verificadas en diciembre de 2026 en GitHub Releases: `actions/checkout` v7.0.1, `actions/upload-artifact` v7.0.2, `Swatinem/rust-cache` v2.9.3, `taiki-e/install-action` v2.91.6, `EmbarkStudios/cargo-deny-action` v2.1.5, `obi1kenobi/cargo-semver-checks-action` v2.10. Confirma las vigentes antes de copiar.

## Clippy

Grupos: `correctness` (deny); `suspicious`, `style`, `complexity`, `perf` (warn por defecto); `pedantic`, `nursery`, `restriction`, `cargo` (allow por defecto). Activa `pedantic` en warn y desactiva lo que moleste con razón. `restriction` contiene lints contradictorios por diseño (`implicit_return` frente al estilo idiomático): solo lints concretos (`unwrap_used`, `expect_used`, `dbg_macro`, `todo`, `print_stdout` en librerías, `undocumented_unsafe_blocks`, `disallowed_methods`).

Dónde se configura (≥1.74):

- `[lints.rust]` y `[lints.clippy]` en `Cargo.toml`, con `priority = -1` en los grupos para que no pisen a los lints sueltos. En workspace: `[workspace.lints]` en la raíz y `[lints] workspace = true` en cada miembro.
- `[lints.cargo]` (≥1.100): lints del propio Cargo. `unused_dependencies` ya es `warn` por defecto (verificado en 1.100.1); el bloque sirve para subirlo a `deny`. Avisa desde el manifiesto de dependencias declaradas y no usadas.
- `clippy.toml` (o `.clippy.toml`): opciones con valor, no niveles (`msrv`, `allow-unwrap-in-tests`, `disallowed-methods`, `disallowed-types`, `cognitive-complexity-threshold`, `too-many-arguments-threshold`). Si `rust-version` está en `Cargo.toml`, clippy lo usa como `msrv`.

`#[expect(lint, reason = "...")]` (≥1.81) suprime y avisa cuando el lint deja de dispararse: evita supresiones zombi. Todo `allow`/`expect` lleva `reason` y va sobre el ítem más pequeño.

CI: `cargo clippy --workspace --all-targets --all-features --locked -- -D warnings`, con toolchain fijado. Alternativa limpia desde ≥1.97: `build.warnings = "deny"` en `.cargo/config.toml` o `CARGO_BUILD_WARNINGS=deny`, que convierte todos los avisos de compilación en error solo en CI sin cambiar `RUSTFLAGS`.

```toml
# Cargo.toml (extracto verificado en 1.100.1)
[package]
edition = "2024"
rust-version = "1.100"   # lo que el código usa de verdad: [lints.cargo] (≥1.100), std::assert_matches! (≥1.96)

[lints.rust]
unsafe_code = "forbid"
missing_docs = "warn"

[lints.clippy]
all = { level = "warn", priority = -1 }       # grupos con prioridad negativa: los lints sueltos mandan
pedantic = { level = "warn", priority = -1 }
unwrap_used = "warn"
expect_used = "warn"
dbg_macro = "warn"
todo = "warn"
allow_attributes = "warn"                     # obliga a #[expect] en vez de #[allow]
allow_attributes_without_reason = "warn"      # y todo allow/expect lleva reason

[lints.cargo]
unused_dependencies = "deny"

[profile.profiling]
inherits = "release"
debug = "line-tables-only"
```

```toml
# clippy.toml (verificado: allow-*-in-tests y disallowed-* funcionan)
msrv = "1.100"   # igual que rust-version
allow-unwrap-in-tests = true
allow-expect-in-tests = true
allow-dbg-in-tests = true
disallowed-methods = [
    { path = "std::env::set_var", reason = "inseguro en 2024; pasar la config por parámetros" },
]
disallowed-types = [
    { path = "std::collections::HashMap", reason = "orden no determinista: usar BTreeMap en salidas", replacement = "std::collections::BTreeMap" },
]
```

## rustfmt

`cargo fmt --all --check` es el gate de CI; configuración en `rustfmt.toml` en la raíz. Estables: `edition`, `style_edition`, `max_width`, `hard_tabs`, `tab_spaces`, `newline_style`, `use_small_heuristics`, `reorder_imports`, `reorder_modules`, `use_field_init_shorthand`, `use_try_shorthand`, `merge_derives`, `match_arm_leading_pipes`, `fn_params_layout`, `hex_literal_case`, `remove_nested_parens`. Inestables (exigen nightly con `unstable_features = true`): `imports_granularity`, `group_imports`, `wrap_comments`, `format_code_in_doc_comments`, `comment_width`, `format_strings`, `trailing_comma`. Verificado en estable: una opción inestable no falla, avisa «can't set `imports_granularity = Crate`, unstable features are only available in nightly channel» y el formato diverge entre desarrolladores.

Por defecto, estilo estándar y solo `edition`/`style_edition`. `style_edition = "2024"` (≥1.85) se deriva de `edition` si no se indica; en una migración de edición provoca un diff masivo y va en un commit aparte. `#[rustfmt::skip]` solo en tablas o matrices alineadas a mano.

```toml
# rustfmt.toml: solo opciones estables
edition = "2024"
style_edition = "2024"
max_width = 100
use_small_heuristics = "Default"
newline_style = "Unix"
```

## CI en GitHub Actions

Principios: `permissions: contents: read`, `concurrency` que cancele ejecuciones obsoletas, caché (`Swatinem/rust-cache`), toolchain fijado a una versión exacta (ni `stable` flotante ni el del runner; o un `rust-toolchain.toml` en el repo y `dtolnay/rust-toolchain` sin `with`). Sube la versión en un PR propio, **un job por señal**, matriz de SO y toolchain solo donde aporta (MSRV y la versión fijada en Linux; la fijada en macOS y Windows) y gates de supply chain. En repos sensibles, fija las acciones de terceros por SHA de commit. `actions/checkout` va en `@v7`; `taiki-e/install-action@v2` con `with: tool: a,b,c`.

El job MSRV prueba exactamente el `rust-version` del crate (aquí 1.100.0, porque se usa `[lints.cargo]`).

Estructura del flujo; **sin ejecutar** (no hay GitHub aquí): solo se comprobó que el YAML parsea y que los comandos de cada job corren en local salvo nextest, llvm-cov, Miri y fuzz.

```yaml
# .github/workflows/ci.yml
name: ci
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
concurrency:
  group: ci-${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
env:
  CARGO_TERM_COLOR: always
  CARGO_INCREMENTAL: "0"      # sin incremental en CI: cachés más pequeñas
  CARGO_BUILD_WARNINGS: deny  # ≥1.97: avisos de compilación como error sin tocar RUSTFLAGS

jobs:
  fmt:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1", components: rustfmt }
      - run: cargo fmt --all --check

  clippy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1", components: clippy }
      - uses: Swatinem/rust-cache@v2
      - run: cargo clippy --workspace --all-targets --all-features --locked -- -D warnings

  test:
    name: test (${{ matrix.os }}, ${{ matrix.toolchain }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest]
        toolchain: ["1.100.1", "1.100.0"]   # versión fijada y MSRV (= rust-version del crate)
        include:
          - { os: macos-latest, toolchain: "1.100.1" }
          - { os: windows-latest, toolchain: "1.100.1" }
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "${{ matrix.toolchain }}" }
      - uses: Swatinem/rust-cache@v2
      - uses: taiki-e/install-action@v2
        with: { tool: "nextest" }
      - run: cargo nextest run --workspace --all-features --locked --profile ci
      - run: cargo test --workspace --all-features --locked --doc   # nextest no corre doctests

  docs:
    runs-on: ubuntu-latest
    env:
      RUSTDOCFLAGS: -D warnings
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1" }
      - uses: Swatinem/rust-cache@v2
      - run: cargo doc --workspace --no-deps --all-features --locked

  features:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1" }
      - uses: Swatinem/rust-cache@v2
      - uses: taiki-e/install-action@v2
        with: { tool: "cargo-hack" }
      - run: cargo hack check --workspace --feature-powerset --depth 2 --locked

  coverage:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1", components: llvm-tools-preview }
      - uses: Swatinem/rust-cache@v2
      - uses: taiki-e/install-action@v2
        with: { tool: "cargo-llvm-cov,nextest" }
      - run: cargo llvm-cov nextest --workspace --all-features --locked --lcov --output-path lcov.info --fail-under-lines 70
      - uses: actions/upload-artifact@v7
        with: { name: lcov, path: lcov.info }

  miri:   # solo si el workspace tiene `unsafe` propio
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@nightly
        with: { components: miri }
      - run: cargo miri setup
      - run: cargo miri test --workspace
        env:
          MIRIFLAGS: -Zmiri-strict-provenance -Zmiri-many-seeds=0..8

  fuzz-smoke:   # 60 s por PR; la sesión larga va en un workflow programado
    runs-on: ubuntu-latest
    if: github.event_name == 'pull_request'
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@nightly
      - run: cargo install cargo-fuzz --locked   # install-action no tiene manifiesto de cargo-fuzz
      - run: cargo +nightly fuzz run parse_roundtrip -- -max_total_time=60

  supply-chain:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: EmbarkStudios/cargo-deny-action@v2   # lee deny.toml

  semver:   # solo crates de biblioteca publicados
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@master
        with: { toolchain: "1.100.1" }
      - uses: obi1kenobi/cargo-semver-checks-action@v2

  ci-ok:   # único check requerido en la protección de rama
    if: always()
    needs: [fmt, clippy, test, docs, features, coverage, supply-chain]
    runs-on: ubuntu-latest
    steps:
      - run: test "${{ contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled') }}" = "false"
```

## Hook de agente tras editar `.rs`

Estructura estándar de hooks de Claude Code. En `PostToolUse` el hook **no puede bloquear** (la edición ya ocurrió): solo devolver el mensaje a Claude, y únicamente la salida 2 entrega stderr; cualquier otro código distinto de cero es un error no bloqueante que el agente no ve. Por eso el script no usa `set -e`: cada fallo (incluido `jq` ausente o `cargo fmt` roto) sale con 2 y mensaje en stderr. Un hook de seguridad `PreToolUse` debe fallar cerrado de la misma forma. Probado: éxito sale 0; error de tipos, error de `cargo fmt` y `jq` ausente salen 2; un archivo que no es `.rs` sale 0.

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/rust-check.sh" }]
      }
    ]
  }
}
```

```bash
#!/usr/bin/env bash
# scripts/rust-check.sh: formatea y comprueba solo si el archivo editado es .rs.
# Todo fallo sale con 2 y mensaje en stderr: otros códigos distintos de cero no llegan al agente.
set -uo pipefail
fail() { printf 'rust-check: %s\n' "$1" >&2; exit 2; }
command -v jq >/dev/null || fail "jq no está instalado"
file=$(jq -r '.tool_input.file_path // empty') || fail "entrada JSON inválida"
case "$file" in *.rs) ;; *) exit 0 ;; esac
out=$(cargo fmt --all 2>&1) || fail "$out"
out=$(cargo check --workspace --all-targets --message-format=short 2>&1) || fail "$out"
```
