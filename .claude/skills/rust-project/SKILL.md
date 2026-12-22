---
name: rust-project
description: "Organizar un proyecto Rust: módulos y visibilidad (pub, pub(crate), pub use), workspace, Cargo.toml, features, API pública, semver, cargo-semver-checks, publicar en crates.io y rustdoc. No cubre MSRV ni toolchain (rust-versions), errores (rust-errors-unsafe) ni CI (rust-testing)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-project

Estructura de un proyecto Rust: módulos, workspaces, features de Cargo, API pública, semver, publicación y rustdoc.
Aquí «público» significa «contrato semver»: todo lo que un tercero puede nombrar.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-17** Item `pub`, struct o enum público de un crate publicado → privado o `pub(crate)` por defecto, campos privados, `#[non_exhaustive]` en enums de error y de configuración, `unreachable_pub` activo. Todo lo público es contrato semver; sin `non_exhaustive`, añadir una variante es cambio mayor.
- **R-18** Nuevo workspace o crate → `resolver = "3"` (≥1.84), dependencias y lints en `[workspace.dependencies]` y `[workspace.lints]`, heredados con `.workspace = true` y `[lints] workspace = true`. Una sola fuente de versiones y lints; el resolver 3 respeta el MSRV. En un workspace virtual escríbelo: sin `[package]` raíz, Cargo usa el resolver antiguo aunque los miembros sean edición 2024.
- **R-19** Feature de Cargo → aditiva; dependencia opcional con `dep:` (≥1.60); sin features excluyentes ni negativas. Cargo unifica las features de todos los dependientes: si dos piden cada una, se compilan ambas.
- **R-20** Antes de publicar en crates.io → `cargo semver-checks`, `cargo publish --dry-run --locked`, `cargo package --list`, `RUSTDOCFLAGS="-D warnings" cargo doc --no-deps`. Desde CI, Trusted Publishing (OIDC), no un token de larga vida. Publicar es irreversible; la credencial efímera limita el daño de una fuga.
- **R-21** Dominio con I/O → los puertos son traits en el crate núcleo, que no depende de crates de I/O (`tokio`, `sqlx`, `reqwest`); inyección por constructor; genéricos por defecto, `dyn` en los bordes. Se prueba sin red ni disco y las dependencias apuntan al dominio.

## Decidir

| Situación | Decisión |
| --- | --- |
| Compartir entre módulos del crate | `pub(crate)`; `pub(super)` solo hacia el padre. Empieza privado y sube lo mínimo |
| Ruta pública distinta del layout | `pub use` con nombres explícitos, nunca `*` |
| Submódulos | `foo.rs` + `foo/bar.rs`; `foo/mod.rs` solo en bases heredadas (ambos a la vez: E0761) |
| Tipo que ganará campos o variantes | Campos privados + constructor o builder; `#[non_exhaustive]` en enums |
| Una librería + un binario pequeño | Un solo paquete (`lib.rs` + `main.rs` delgado) |
| Núcleo reutilizable + varios binarios | Workspace virtual `crates/*`; divide por frontera semver, de dependencias, de seguridad (`unsafe`) o de compilación, no por orden mental |
| `unsafe`/FFI, proc-macros | Crate propio (`*-sys`, `*-macros`) |
| Dependencia entre miembros | `path` + `version` en `[workspace.dependencies]` (`path` solo no se publica) |
| `Cargo.lock` | Commitear siempre |
| Integración opcional (serde, tracing) | `serde = ["dep:serde"]` |
| `std` vs `no_std` | `default = ["std"]`; nunca una feature `no_std` |
| Backends excluyentes | Crates separados, o trait + selección en ejecución |
| Mock de pruebas | `dev-dependency` o `#[cfg(test)]`, no una feature pública `mock` |
| Quitar o renombrar una feature | Cambio mayor; deja la antigua como alias vacío |
| MSRV | 1.85 (mínimo de la edición 2024) como recomendación; súbelo solo si una característica o dependencia lo exige, y no a «la estable actual» en librerías |
| `unwrap_used`/`expect_used` | `warn` + `allow-unwrap-in-tests = true` en `clippy.toml`; `deny` en librerías críticas |
| `unsafe_code` | `forbid` en el workspace; el crate `-sys` declara su propia `[lints]` y no hereda. Alternativa: `deny` global, que sí admite `#![expect]` |
| Más de 3-4 parámetros de construcción | Builder `#[must_use]` |
| `&str`, `String` o `impl Into<String>` | `&str` si solo lees; `impl Into<String>` si almacenas |
| Trait que solo implemento yo | Sellado (`mod sealed`) |
| Trait que implementan terceros | Abierto, pequeño, con defaults (cada método sin default nuevo es cambio mayor) |
| Error de librería | Enum `#[non_exhaustive]` con `thiserror`; sin `anyhow` en la firma |
| DI, adaptador conocido en compilación | Genérico `S: Trait` (por defecto, y en rutas calientes) |
| DI, adaptador elegido en ejecución | `Arc<dyn Trait>` (indirección despreciable frente a I/O); sin contenedor DI ni `static` mutable |
| Crate interno | `publish = false` |
| Versión con bug grave | `cargo yank` + nueva versión; yank no oculta un secreto: rota el secreto |
| Ejemplo en doc | Doc test normal; `no_run` con red o E/S; `compile_fail` para invariantes de tipos; evita `ignore` |
| README = docs del crate | `#![doc = include_str!("../README.md")]` |

## Gotchas

- `pub` dentro de un módulo privado no es público: manda la visibilidad mínima del camino. `unreachable_pub` avisa; en un binario es ruido (usa `pub(crate)` o desactívalo).
- `#[non_exhaustive]` no limita dentro del crate que lo define: comprueba la ergonomía externa desde `tests/`. Tampoco impide mutar campos `pub`: un invariante (`total > 0`) exige campo privado.
- Un tipo de otra dependencia en tu firma pública (`serde_json::Value`, `bytes::Bytes`) acopla tu semver al suyo: reexpórtalo o envuélvelo en un newtype.
- Auto-traits (`Send`) de un `impl Trait` de retorno son API: quitarlos rompe. `impl Trait` en retorno captura todos los lifetimes en edición 2024; `use<..>` lo acota.
- Añadir una feature a `default`, o quitar algo de `default`, es posible rotura. Hacer pública la feature implícita de una dependencia opcional (sin `dep:`) también.
- Las features se unifican entre todos los miembros compilados juntos: `-p a` y `--workspace` compilan `a` con features distintas. Verifica el crate publicado aislado con `cargo publish --dry-run`.
- `cfg(feature = "typo")` avisa (`unexpected_cfgs`, ≥1.80), pero un `cfg` propio (`cfg(mi_cfg)`) necesita declararse con `check-cfg`.
- Los `[profile.*]` solo se leen de la raíz; los de miembros se ignoran con aviso. `[patch.crates-io]` también solo vale en la raíz: anota cuándo quitarlo.
- `[lints] workspace = true` no se mezcla con claves `[lints.rust]` propias en el mismo miembro. Agrupa `all`/`pedantic` con `priority = -1`, o el orden alfabético pisa las excepciones.
- Un miembro sin `edition` cae en 2015: `edition.workspace = true`.
- `cargo build` en un workspace virtual compila `default-members`: en CI usa `--workspace`.
- `cargo publish --dry-run` sin `--locked` puede resolver dependencias distintas de las probadas. La primera publicación de un crate nuevo es manual (Trusted Publishing no aplica) y el nombre no se recupera.
- Trusted Publishing: `permissions: id-token: write` y `environment` igual al configurado en crates.io.
- Los doc tests son crates aparte: no ven `pub(crate)` ni `#[cfg(test)]`. Usa `--all-features` en CI. En `[workspace.lints.rustdoc]` la clave va sin prefijo (`broken_intra_doc_links`).
- `feature(doc_cfg)` es [nightly]: bajo `--cfg docsrs` en docs.rs; en estable, el `cfg_attr` queda inactivo y el requisito se describe en el texto.
- `cargo-semver-checks` no ve cambios de comportamiento ni de MSRV, y exige que la baseline compile con la toolchain actual.
- Puertos pequeños: un trait de 15 métodos obliga a cada doble a implementarlos. Con métodos genéricos o que devuelven `Self`, el trait no es dyn compatible (`where Self: Sized` en ellos).

## Checklist

- **CR-ARQ-01** WARNING · `unreachable_pub` (no ve un `pub use mod::*`: búscalos a mano con `grep -rn "pub use .*::\*"`) · falla: item `pub` inalcanzable desde fuera del crate, o `pub use mod::*` en la API pública.
- **CR-ARQ-02** CRITICAL · `cargo semver-checks` · falla: struct público con campos `pub`, o enum público sin `#[non_exhaustive]`, en un crate publicado ≥1.0.
- **CR-ARQ-03** CRITICAL · `cargo hack --feature-powerset` · falla: feature no aditiva o excluyente; dependencia opcional sin `dep:`.
- **CR-ARQ-04** WARNING · `cargo::unused_workspace_dependencies` (≥1.100, estable; avisa de entradas sin uso, también cuando un miembro declara su propia versión) más revisión manual: busca en los `Cargo.toml` de los miembros dependencias con versión que no tengan entrada en la raíz · falla: dependencia versionada en un miembro en vez de `[workspace.dependencies]`; edición o `rust-version` ausentes.
- **CR-ARQ-05** WARNING · `cargo tree -p <núcleo>` · falla: el crate núcleo depende de crates de I/O, o el caso de uso construye su dependencia concreta.
- **CR-ARQ-06** CRITICAL · `cargo semver-checks` · falla: cambio de API marcado sin subir la versión mayor.
- **CR-PUB-01** CRITICAL · `cargo publish --dry-run --locked` · falla: publicar sin `--dry-run`/`--locked`, o con token de larga vida habiendo Trusted Publishing.
- **CR-PUB-02** WARNING · `cargo package --list` · falla: el paquete incluye archivos sensibles o fixtures grandes; faltan `description`, `license` o `rust-version`.
- **CR-DOC-01** WARNING · `clippy::missing_errors_doc`, `missing_panics_doc` (pedantic) · falla: `pub fn` con `Result` sin `# Errors`, o que puede entrar en pánico sin `# Panics`.
- **CR-DOC-02** CRITICAL · `clippy::missing_safety_doc` · falla: `unsafe fn` o `unsafe trait` sin `# Safety`.
- **CR-DOC-03** SUGGESTION · `cargo test --doc` · falla: doc tests con `ignore`, o con `unwrap` donde cabe `?`; `missing_docs` o `RUSTDOCFLAGS=-D warnings` sin activar.

## Referencias

- [references/arquitectura.md](references/arquitectura.md): módulos, workspace, `Cargo.toml` canónico, `.cargo/config.toml`, `build.rs`, hexagonal con DI. Ábrelo al crear o reorganizar un workspace.
- [references/api-semver.md](references/api-semver.md): features, API Guidelines, tabla de cambios que rompen, `cargo-semver-checks`. Ábrelo al diseñar API pública o decidir la versión.
- [references/publicacion-docs.md](references/publicacion-docs.md): crates.io, Trusted Publishing, rustdoc, doc tests, versiones de herramientas. Ábrelo al publicar o documentar.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅. Ábrelo para copiar un patrón.

## Skills hermanas

- `rust-versions`: MSRV, ediciones, toolchain, migración.
- `rust-traits`: derive, conversiones, coherencia, dyn o genéricos.
- `rust-errors-unsafe`: `thiserror`, panics, `unsafe`, FFI.
- `rust-testing`: nextest, clippy, CI, doctests en CI.
