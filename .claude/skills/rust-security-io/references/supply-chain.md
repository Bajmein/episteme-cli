# Supply chain: capas y configuración

Verificado en diciembre de 2026 (versiones de herramientas; confirma la actual antes de fijarlas). Las configuraciones de abajo son ilustrativas y **no se ejecutaron**: contrasta las claves con `cargo deny init` de tu versión, porque cargo-deny ha cambiado campos entre versiones.

## Capas, de menor a mayor esfuerzo

1. **Lockfile**: versiona `Cargo.lock`. Desde 1.100, `cargo install` usa el lock empaquetado y `--locked` es no-op; ponlo igual por compatibilidad con toolchains anteriores. `cargo build --locked` falla si el lock no está al día.
2. **Cooldown** (≥1.100, RFC 3923): `[registry] global-min-publish-age = "7 days"` en la configuración de Cargo. Impide resolver versiones recién publicadas; `resolver.incompatible-publish-age` ya es `"deny"` por defecto.
3. **`cargo-audit`** (0.23.0, RustSec): compara `Cargo.lock` con `rustsec/advisory-db` (vulnerabilidades, *unmaintained*, *yanked*, *unsound*). Sin política. `cargo audit bin` sobre binarios construidos con `cargo-auditable`.
4. **`cargo-deny`** (0.22.3, MSRV 1.95, EmbarkStudios): política en `deny.toml` con cuatro comprobaciones: **advisories**, **bans** (crates prohibidos, duplicados, comodines), **licenses** (lista SPDX permitida) y **sources** (registros y git permitidos). `cargo deny init` genera la plantilla, `cargo deny check` las ejecuta. Elección por defecto en CI.
5. **`cargo-vet`** (Mozilla, 0.10.5): auditorías humanas por versión en `supply-chain/`, con importación de las de otras organizaciones. Cubre lo que las listas de CVE no ven. Alto coste: `cargo vet init`, `cargo vet`, `cargo vet certify`.

Otras prácticas: fijar *actions* por SHA; Trusted Publishing al publicar; revisar `build.rs` y proc-macros nuevos; `cargo tree -d` para duplicados; revisar el diff de `Cargo.lock` en cada PR; `cargo-auditable` para incrustar dependencias en el binario; escáner de secretos en CI (`gitleaks` 8.30.1 o `trufflehog` 3.100.2).

## Configuración

```toml
# .cargo/config.toml (o ~/.cargo/config.toml): cooldown de 7 días (≥1.100)
[registry]
global-min-publish-age = "7 days"
```

```toml
# deny.toml (mínimo razonable; sin verificar con tu versión de cargo-deny)
[advisories]
ignore = [
    # { id = "RUSTSEC-XXXX-NNNN", reason = "no usamos la ruta afectada; revisar 2027-03" },
]

[licenses]
allow = ["MIT", "Apache-2.0", "Unicode-3.0", "BSD-3-Clause", "ISC"]

[bans]
multiple-versions = "warn"
wildcards = "deny"

[sources]
unknown-registry = "deny"
unknown-git = "deny"
```

`unmaintained` y `yanked` pueden ser `warn` o fallo: define la política en `deny.toml`. Cambia la lista de licencias a lo que tu proyecto acepte.

```yaml
# .github/workflows/audit.yml (extracto): también programado, no solo en PR
on:
  pull_request:
  schedule: [{ cron: "0 6 * * *" }]   # los avisos llegan sin que cambie tu código
jobs:
  deny:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7                  # v7.0.1
      - uses: EmbarkStudios/cargo-deny-action@v2   # v2.1.5
```

Fija las actions por SHA si el repo lo exige.

```sh
cargo audit                      # avisos RustSec sobre Cargo.lock
cargo deny check                 # advisories + bans + licenses + sources
cargo vet init && cargo vet      # auditorías humanas (supply-chain/)
```

## Frente a un aviso

1. Actualizar. 2. Sustituir la dependencia si no hay parche. 3. Ignorar el ID con **motivo y fecha de revisión**; nunca sin comentar.

Si un secreto llegó al repo o a un `.crate` publicado, se **rota**; borrarlo del historial no basta.

## Contraste en `Cargo.toml`

```toml
# ❌ Sin límite, desde git en rama móvil y sin auditoría.
[dependencies]
foo = "*"
bar = { git = "https://github.com/alguien/bar" }

# ✅ Rango semver, fuente de registro, lockfile versionado y política en deny.toml.
# [dependencies]
# foo = "1.4"
# bar = "0.9"
```

## Verificación en CI

Rojo ante licencia no permitida, fuente desconocida o aviso sin `ignore` justificado. Para warnings de compilación: `cargo clippy -- -D warnings` y `CARGO_BUILD_WARNINGS=deny` (≥1.97), no `RUSTFLAGS="-D warnings"` (invalida la caché y afecta a las dependencias).
