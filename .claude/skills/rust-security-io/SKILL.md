---
name: rust-security-io
description: "Seguridad y E/S en Rust: cargo-deny, cargo audit, deny.toml, cooldown de dependencias, escritura atómica de archivos, rutas no confiables (path traversal), std::process::Command sin shell, secretos con zeroize y secrecy. No cubre errores, unsafe ni FFI (rust-errors-unsafe) ni tracing (rust-services)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
  - "**/deny.toml"
---

# rust-security-io

Cadena de suministro (`cargo-deny`, `cargo-audit`, `cargo-vet`), E/S de archivos robusta, subprocesos con `Command` y manejo de secretos en Rust (edición 2024).
Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-29** (cargo-deny 0.22.3, cargo-audit 0.23.0, cargo-vet 0.10.5). CI de dependencias → `cargo deny check` (advisories, bans, licenses, sources) en cada PR **y** programado (`schedule`, p. ej. diario), con `--locked`; `cargo-vet` solo si la criticidad es alta o hay requisito regulatorio. Motivo: dependencias, `build.rs` y proc-macros ejecutan código con tus privilegios, y un aviso puede aparecer sin que cambie tu repo. Instala `cargo-deny` con una toolchain ≥1.95 (su MSRV no es el de tu crate).
- **R-30** (todas las versiones). Escribir estado o configuración → temporal **en el mismo directorio** (`tempfile::NamedTempFile::new_in(dir)`), `write_all`, `sync_all()`, `persist(path)` y `sync_all()` del directorio (solo Unix); nunca `fs::write` directo ni `exists()` previo. Motivo: un corte deja el archivo a medias; `exists()` + operación es TOCTOU (haz la operación y maneja `ErrorKind::NotFound`).
- **R-31** (todas). Ruta no confiable (nombre de usuario, entrada de `.zip`/`.tar`) → validar que todos los `Component` son `Normal`; si el árbol admite symlinks, canonicalizar el padre existente y comprobar `starts_with(base)`; para sandbox real, `cap-std`. Nunca `base.join(rel)` directo: una `rel` absoluta reemplaza la base y `..` escapa de ella.
- **R-32** (todas). Lanzar un proceso → `Command::new(prog).arg(..)` con un `argv` por dato, `--` antes del posicional no confiable (o el dato pegado a su opción: `--grep=<dato>`), `env_clear()` + `env("PATH", ..)`, `stdin(Stdio::null())` y comprobar `status.success()`; nunca `sh -c` ni `cmd /C` con datos externos. Motivo: sin shell no hay inyección; con `sh -c "..{x}.."` vuelve.
- **R-33** (zeroize 1.9.2, secrecy 0.10.3). Manejar secretos → `Zeroizing<..>` o `secrecy::SecretString`, `Debug` redactado (sin `derive(Debug)` ni `Serialize`), comparar con `subtle::ConstantTimeEq`, nunca por argv, `#[instrument(skip(token))]`. Motivo: no filtrar a logs ni dejar copias en memoria.
- **R-48** (≥1.100, RFC 3923). Proyecto con dependencias de crates.io o `cargo update` automatizado → cooldown en `.cargo/config.toml`: `[registry] global-min-publish-age = "7 days"` (`resolver.incompatible-publish-age` ya es `"deny"` por defecto); combínalo con R-29. Motivo: una versión recién publicada no entra al lockfile hasta pasar el plazo, así un paquete comprometido se detecta antes.

## Decidir

| Situación | Usa |
| --- | --- |
| Proyecto pequeño o medio | `cargo deny check` en CI (avisos, licencias, fuentes, duplicados) |
| Solo avisos de vulnerabilidades, sin política | `cargo audit` |
| Alta criticidad o regulado | `cargo vet` + `cargo deny` |
| Binario ya desplegado | `cargo auditable build` + `cargo audit bin` |
| `build.rs` o proc-macro nuevos | Revisión manual en el PR |
| Archivo pequeño | `fs::read_to_string` / `fs::read`, con la ruta en el error |
| Línea a línea o archivo grande | `BufReader::new(File::open(p)?).lines()` |
| Configuración o estado | Escritura atómica (`tempfile` + `persist`) |
| Log | `OpenOptions::new().append(true).create(true)` (`O_APPEND`: cada `write` va al final, pero solo es atómico en archivos locales; no lo asumas en NFS ni con escrituras grandes o varios `write` por registro) |
| Directorio temporal | `tempfile::tempdir()` (nombre único, 0700, limpieza al soltar) |
| Archivo sensible | `OpenOptionsExt::mode(0o600)` al crear, no `chmod` después |
| Programa con datos externos | `Command::new(p).args([..])` |
| Pipeline | `Stdio::piped()` entre `Command`s, o hacerlo en Rust |
| Salida grande o continua | `spawn()` + lectura incremental (`output()` la carga entera) |
| Timeout | `tokio::process` + `timeout`, o hilo watchdog + `kill()` |
| Argumento que puede empezar por `-` | `--` previo o validar |
| ¿Existe el programa? | Ejecutarlo y manejar `ErrorKind::NotFound` (`which` previo es TOCTOU) |
| Borrar un buffer sensible | `Zeroizing<Vec<u8>>` / `Zeroizing<String>` |
| Evitar que se imprima | `secrecy::SecretString` o `Debug` manual |
| Comparar tokens o MAC | `subtle::ConstantTimeEq`, no `==` |
| Configuración secreta | Variable de entorno o archivo 0600; no argv ni repo |
| Contraseñas de usuarios | Guardar hash (`argon2`, `scrypt`); cripto con crates auditados (RustCrypto, `ring`, `rustls`) |

## Gotchas

- **Los permisos cambian**: `NamedTempFile` crea el temporal con 0600 y `persist` lo deja así; si el destino tenía otro modo, copia el del original antes del `persist` (`tmp.as_file().set_permissions(meta.permissions())`, ver ejemplos).
- `rename` entre sistemas de archivos falla (`EXDEV`): el temporal va junto al destino, no en `/tmp`.
- `Path::join` con ruta absoluta ignora la base (clippy lo marca: `join_absolute_paths`). Validar solo `Component::Normal` no detecta symlinks ya existentes en la base: canonicaliza el padre y compara, y rechaza también un symlink en el último componente (`symlink_metadata`). Aun así hay TOCTOU entre comprobar y abrir: si otro proceso puede escribir en la raíz, usa `cap-std` u `openat` con `O_NOFOLLOW`. `canonicalize` falla si la ruta no existe (canonicaliza el padre) y devuelve rutas UNC (`\\?\`) en Windows.
- `to_str().unwrap()` sobre una `Path` falla con rutas no UTF-8; `to_string_lossy()` solo para mostrar, nunca para reconstruir. Los argumentos no UTF-8 son válidos (`OsStr`).
- `read`/`write` sueltos casi nunca bastan: `read_exact`, `write_all` o `io::copy` reintentan `Interrupted`. `read_to_string` y `read_line` **añaden** al buffer: `clear()` entre usos. `BufWriter` exige `flush()` explícito (el `Drop` ignora errores).
- Con `panic = "abort"` no hay `Drop`: ni temporales ni `ZeroizeOnDrop` se limpian. La escritura atómica debe sobrevivir a un abort; no confíes en la limpieza.
- `Command::status()`/`output()` dan `Ok` aunque el hijo falle: revisa `success()` y `stderr`; `ExitStatus::code()` es `None` si murió por señal. Haz siempre `wait()` (sin zombis). Con `spawn()`, lee stderr en otro hilo o se interbloquea por pipe lleno.
- `env_clear()` quita también `PATH`: redefínelo. Sin `env_clear`, el hijo hereda todo, secretos incluidos; `Command::env("TOKEN", ..)` también se lo pasa.
- Los `.bat`/`.cmd` de Windows pasan por `cmd.exe` con escape propio (BatBadBut, CVE-2024-24576, mitigado en 1.77.2): no los lances con argumentos no confiables.
- Clippy no detecta `sh -c`: añade `rg 'arg\("-c"\)|"(sh|bash|cmd)"'` a la revisión.
- `SecretString` evita fugas por `Debug`, pero `expose_secret().to_owned()`, `clone()` y `format!("{token}")` crean copias que nunca se borran: presta `&str`/`&[u8]` el mínimo tiempo. `zeroize` tampoco cubre copias previas (realloc, `clone`, registros), swap ni volcados ya ocurridos.
- `serde_json::to_string(&config)` serializa el secreto: `#[serde(skip)]` o wrapper. `#[instrument]` sin `skip(token)` lo filtra a las trazas.
- Los argumentos de línea de comandos **no** son seguros (visibles en `ps`); las variables de entorno se ven en `/proc/<pid>/environ` y las heredan los hijos.
- `cargo audit` solo ve avisos ya publicados: typosquatting y *takeover* llegan antes (de ahí cooldown y revisión). Auditar el `Cargo.lock` de una librería no protege a sus consumidores.
- Ante un aviso: actualizar; si no hay parche, sustituir; solo si no, `ignore` del ID **con motivo y fecha de revisión**, nunca sin comentar. Un secreto que llegó al repo o a un `.crate` publicado se **rota**; borrarlo del historial no basta.
- En CI, para warnings de compilación usa `CARGO_BUILD_WARNINGS=deny` (≥1.97) y `cargo clippy -- -D warnings`, no `RUSTFLAGS="-D warnings"` (invalida la caché y afecta a las dependencias).
- `cargo install` usa por defecto el `Cargo.lock` del `.crate` (≥1.100) y `--locked` es no-op; ponlo igual por compatibilidad con toolchains anteriores. `cargo build --locked` sí exige el lock al día.
- `fsync` es costoso; para datos críticos añade checksum al leer.

## Checklist

| ID | Nivel | Comando | Falla si |
| --- | --- | --- | --- |
| CR-SUP-01 | CRITICAL | `cargo deny check`, `cargo audit` | Sin `cargo deny`/`audit` en CI; `Cargo.lock` sin versionar en un binario; dependencia `*` o git sin revisión (R-29) |
| CR-SUP-02 | WARNING | `deny.toml` | `ignore` de un aviso sin motivo ni fecha de revisión |
| CR-SUP-03 | WARNING | revisión del PR | `build.rs` o proc-macro nuevos sin revisión en el PR |
| CR-SUP-04 | WARNING | `cargo build` con `[lints.cargo] unused_dependencies = "warn"` en `Cargo.toml`; `cargo-machete` | Dependencia declarada que nadie usa; en `dev-dependencies`, machete o udeps |
| CR-SUP-05 | WARNING | `.cargo/config.toml` | Dependencias de crates.io sin cooldown (`[registry] global-min-publish-age`, ≥1.100) ni `cargo audit`/`cargo deny` en CI (R-29, R-48) |
| CR-IO-01 | CRITICAL | revisión | `fs::write` directo de estado o configuración, o `exists()` seguido de una operación (R-30) |
| CR-IO-02 | CRITICAL | revisión | Ruta no confiable unida con `join` sin validar (R-31) |
| CR-SEC-01 | CRITICAL | revisión; `rg 'arg\("-c"\)\|"(sh\|bash\|cmd)"'` (`rg 'sh -c'` no ve `.arg("-c")`) | `sh -c` o `cmd /C` con datos externos (R-32) |
| CR-SEC-02 | WARNING | revisión | `Command` sin `--` ante datos no confiables, sin `env_clear`, o sin comprobar `status` (R-32) |
| CR-SEC-03 | CRITICAL | revisión; `gitleaks` | Secreto con `derive(Debug)`/`Serialize`, impreso en logs o pasado por argv (R-33) |
| CR-SEC-04 | WARNING | `subtle`; revisión | Token comparado con `==`, o `#[instrument]` sin `skip` de campos secretos |

Búsqueda útil para CR-SEC-03: `derive(Debug)` en tipos con `token|secret|password|key`, más un test que afirme que `format!("{:?}", secreto)` no contiene el valor. Escáner de secretos en CI: `gitleaks` o `trufflehog`.

## Referencias

- [references/supply-chain.md](references/supply-chain.md): `deny.toml` mínimo, cooldown, workflow programado, `cargo audit`/`vet`, otras prácticas. Ábrelo al configurar CI de dependencias.
- [references/io-procesos-secretos.md](references/io-procesos-secretos.md): contratos de `Read`/`Write`, rutas no confiables, `Command`, secretos. Ábrelo al diseñar la API de E/S, de subprocesos o de credenciales.
- [references/ejemplos.md](references/ejemplos.md): código verificado (`write_atomic`, `safe_join`, `git_log_grep`, `ApiToken`) y contrastes ❌/✅. Ábrelo para copiar o contrastar un patrón.

## Skills hermanas

- `rust-errors-unsafe`: `Result`, `thiserror`/`anyhow`, panics, `unsafe` y FFI con C.
- `rust-services`: `tracing`, `#[instrument]`, `sqlx` (SQL parametrizado), `reqwest`.
- `rust-async`: `tokio::process`, timeouts y apagado de tareas.
- `rust-testing`: CI, clippy `-D warnings`, `tempfile` en tests, Miri.
