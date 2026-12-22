# Publicación en crates.io y rustdoc

Verificado en diciembre de 2026 con Rust 1.100.1. Las herramientas externas no se ejecutaron; confirma las versiones actuales.

## Publicar

Requisitos del paquete: `description`, `license` (SPDX) o `license-file`; recomendados `repository`, `readme`, `keywords` (≤5), `categories`, `rust-version`. El tarball es inmutable: solo se puede `cargo yank --version X.Y.Z` (frena nuevas resoluciones, no rompe lockfiles ni oculta un secreto: rótalo).

Orden previo:

1. `cargo semver-checks` y CHANGELOG.
2. `cargo package -p acme-core --list`: revisa archivos sensibles y tamaño (límite 10 MiB); acota con `include`/`exclude`.
3. `cargo publish --dry-run -p acme-core --locked`: empaqueta y compila el tarball extraído en aislamiento (detecta archivos faltantes, `path` sin `version`, features que solo funcionan en el workspace).
4. `RUSTDOCFLAGS="-D warnings" cargo doc --no-deps` y `cargo test --doc`.
5. Etiqueta git `vX.Y.Z` coherente con la versión.

```toml
include = ["src/**", "Cargo.toml", "README.md", "LICENSE-*"]
# o: exclude = ["/tests/fixtures/**", "/.github/**", "*.sqlite"]
```

Workspace: `cargo publish --workspace` (≥1.90) publica en orden de dependencias y verifica el conjunto; `--exclude` deja fuera crates internos, `-p` elige. Antes de 1.90, uno a uno o con `cargo-release`/`release-plz`. Crates internos: `publish = false`.

Un nombre publicado no se recupera. Reservar un nombre: `0.0.1` mínimo y funcional.

## Trusted Publishing

Preferible a un token de larga vida (GitHub Actions + OIDC, GA desde julio de 2025). Se configura en crates.io (repositorio, workflow y entorno) y el job intercambia su token OIDC por uno temporal con `rust-lang/crates-io-auth-action`. La primera publicación de un crate nuevo es manual.

```yaml
name: release
on:
  push:
    tags: ["v*"]
jobs:
  publish:
    runs-on: ubuntu-latest
    environment: release          # igual que en crates.io
    permissions:
      id-token: write             # imprescindible para OIDC
      contents: read
    steps:
      - uses: actions/checkout@v7
      - uses: dtolnay/rust-toolchain@stable
      - uses: rust-lang/crates-io-auth-action@v1
        id: auth
      - run: cargo publish --workspace --locked
        env:
          CARGO_REGISTRY_TOKEN: ${{ steps.auth.outputs.token }}
```

Fija las actions por SHA en proyectos reales. Automatiza versión, changelog y tag con `release-plz` (flujo por PR) o `cargo-release` (manual, local). Binarios: GitHub Releases + `cargo-dist`; `cargo install` compila en la máquina del usuario.

Versiones (diciembre de 2026): `release-plz` 0.5.0, `cargo-release` 1.1.7, `cargo-dist` 0.34.0, `actions/checkout` v7.

## rustdoc

`///` documenta el ítem siguiente; `//!` el contenedor. Markdown CommonMark. Cada bloque de código es un doc test (`cargo test --doc`), compilado como programa aparte contra la API pública.

- Primera línea: una frase resumen. Secciones: `# Examples`, `# Errors`, `# Panics`, `# Safety` (obligatoria en `unsafe fn`/`unsafe trait`), `# Aborts`.
- Enlaces intra-doc: ``[`Type::method`]``, ``[`crate::OrderId`]``. Los rotos los marca `rustdoc::broken_intra_doc_links`; con `-D warnings` fallan el build. Enlazar a privados desde públicos avisa (`private_intra_doc_links`).
- Líneas ocultas con `# `; para `?` termina con `# Ok::<(), Error>(())`.
- Atributos de bloque: `ignore` (evítalo), `no_run`, `compile_fail`, `should_panic`, `edition2024`.
- Lints: `#![warn(missing_docs)]` o `[lints.rust] missing_docs = "warn"`; `broken_intra_doc_links = "deny"` en `[workspace.lints.rustdoc]` (≥1.74, sin prefijo `rustdoc::`).
- Edición 2024 combina los doctests compatibles en un solo binario: ejecución mucho más rápida en crates grandes.
- docs.rs: `[package.metadata.docs.rs] all-features = true` y `rustdoc-args = ["--cfg", "docsrs"]`, con `#![cfg_attr(docsrs, feature(doc_cfg))]` [nightly].
- README como docs del crate: `#![doc = include_str!("../README.md")]` (sus ejemplos también se prueban).
- Privados y arquitectura: `cargo doc --document-private-items` o mdBook.

```sh
cargo doc --workspace --no-deps --all-features --open
RUSTDOCFLAGS="-D warnings" cargo doc --workspace --no-deps
cargo test --doc
```

Revisión: todo `pub fn` con `Result` lleva `# Errors`; el que puede entrar en pánico, `# Panics`; todo `unsafe`, `# Safety`.
