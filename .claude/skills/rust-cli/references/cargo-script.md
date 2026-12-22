# Scripts de un archivo: `cargo script` y alternativas

**Estado verificado el 19 de diciembre de 2026: sigue siendo `[nightly]`.** Seguimiento: rust-lang/cargo#12207; estabilización de `frontmatter` en rustc: rust-lang/rust#148051 (abierto, sin hito ni versión). No asumas una versión concreta.

Comprobado con cargo 1.100.1 estable y cargo 1.103.0-nightly (18 de diciembre de 2026):

- `cargo script.rs` en estable falla con «running the file requires `-Zscript`»; `cargo script …` no existe como subcomando.
- `rustc` estable rechaza el frontmatter con `error[E0658]: frontmatters are experimental`.
- `cargo +nightly -Zscript script.rs` y `./script.rs` (con shebang) funcionan.

## Uso en nightly

- Shebang `#!/usr/bin/env -S cargo +nightly -Zscript`, un bloque `---cargo … ---` con el manifiesto mínimo (`[package] edition = "2024"` y `[dependencies]`) y el código. Valen `---` y `---cargo`; usa `---cargo` por explícito.
- Cargo deriva el nombre del paquete del nombre del archivo y compila en caché. No admite `[workspace]`, `[lib]` ni `[[bin]]`.
- Clippy: `CARGO_UNSTABLE_SCRIPT=true cargo +nightly clippy --manifest-path script.rs -- -D warnings`. Con solo `-Zscript` delante, el subcomando `clippy` se queja de que requiere `-Zscript`.
- El primer arranque compila las dependencias; los siguientes usan la caché.

## Alternativas estables

- **Crate normal** (`cargo run -- args`, `cargo install --path .`): lo predeterminado para cualquier cosa que viva en un repo. Para tareas del repo, `xtask` (crate de workspace más alias en `.cargo/config.toml`).
- `rust-script` (tercero; 0.36.0 y MSRV 1.74 en la verificación): ejecuta `.rs` con manifiesto embebido. No ejecutado aquí. No lo confundas con el crate `cargo-script` de 2017, abandonado.
- Para pegamento de una sola vez, shell o Python (`uv run --script`). Si el script va a vivir más de un día o en CI, conviértelo en crate.

## Script que va a un agente

Dependencias con versión exacta (`=x.y.z`), mismas reglas de stdout/stderr y códigos de salida que una CLI, y nunca ejecutes un script descargado sin leerlo: trae dependencias arbitrarias con sus `build.rs`.
