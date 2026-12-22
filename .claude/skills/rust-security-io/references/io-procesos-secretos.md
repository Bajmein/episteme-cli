# E/S, subprocesos y secretos: detalle

Verificado en diciembre de 2026 (crates: `tempfile` 3.27.0, `zeroize` 1.9.2, `secrecy` 0.10.3, `subtle` 2.6.1; confirma la versión actual). Otras versiones citadas de la fuente y no probadas aquí: `cap-std` 4.0.3, `camino` 1.2.6, `rpassword` 7.5.5, `getrandom` 0.4.4, `argon2` 0.6.0, `scrypt` 0.12.0, `memsec` 0.7.0.

## E/S de archivos

1. Propaga el error **con la ruta** (`io::Error` no la incluye): `with_context` en aplicaciones, variante con `path` en librerías.
2. No uses `Path::exists()` antes de operar: oculta errores de permisos y es TOCTOU. Haz la operación y maneja `ErrorKind::NotFound`.
3. `BufReader`/`BufWriter` para E/S por líneas o muchas escrituras pequeñas; `flush()` explícito.
4. `read_to_string` exige UTF-8; para otros orígenes, `fs::read`.
5. Las rutas del SO no son UTF-8: `Path`/`PathBuf`/`OsStr`. `camino::Utf8Path` si el proyecto exige UTF-8.

**Escritura atómica.** `fs::write` trunca y escribe: un fallo de disco, un `SIGKILL` o un corte dejan el archivo vacío o a medias. Patrón: temporal en el **mismo directorio** (mismo FS, para que `rename(2)` sea atómico), `sync_all()`, `rename` sobre el destino (`NamedTempFile::new_in(dir)` + `persist` también cubre Windows) y `fsync` del directorio. El archivo resultante queda con modo 0600 (comprobado): copia los permisos del original con `set_permissions` antes de `persist` (ver `write_atomic` en [ejemplos.md](ejemplos.md)). Para logs, `OpenOptions::append(true)`.

**Rutas no confiables.** `base.join(rel)` con `rel` absoluta reemplaza la base; con `..` escapa. `Path::join` no normaliza. Valida los `Component` (solo `Normal`); si hay symlinks, canonicaliza el padre, comprueba `starts_with(base)` y rechaza un symlink final (`symlink_metadata`). Comprobar y abrir son dos pasos (TOCTOU): si otro proceso puede escribir en la raíz, sandbox real con `cap-std` u `openat` + `O_NOFOLLOW`. Con el padre inexistente, `canonicalize` da `Err(NotFound)`. En temporales compartidos, nada de nombres previsibles: `tempfile` (creación exclusiva, 0600). Archivos sensibles: `OpenOptionsExt::mode(0o600)` al crear.

**Contratos de `Read`/`Write`.** Un `read` puede devolver menos de lo pedido (`Ok(n)` con `n < buf.len()` es normal en sockets, tuberías y terminales) y `Ok(0)` es fin de flujo (salvo `buf` vacío). Un `write` puede aceptar solo una parte. Usa `read_exact` (`UnexpectedEof`) y `write_all`, que repiten y reintentan `Interrupted`; `io::copy` hace el bucle completo. `read_to_end`, `read_to_string` y `read_line` añaden al buffer: `clear()` al reutilizar. Un bucle manual solo se justifica para conservar lo leído antes de un EOF; entonces `Interrupted` es cosa tuya (ver `read_fill` en [ejemplos.md](ejemplos.md)).

## `std::process::Command`

Ejecuta el programa directamente (`execvp`/`CreateProcess`): cada `.arg()` es un `argv[i]`, sin comodines, comillas ni `$VAR`. Eso elimina la inyección por construcción; reintroducirla con `sh -c "..{x}.."` es el error clásico.

- Nunca `sh -c`/`cmd /C` con datos externos. Pipes: encadena procesos con `Stdio::piped()` o hazlo en Rust.
- Separa opciones de datos: `--` antes del posicional no confiable, o `--grep=<dato>`; si el programa no admite `--`, valida que no empiece por `-`.
- Entorno mínimo: `env_clear()` + `env("PATH", ..)`; evita heredar `LD_PRELOAD`, `GIT_*` o secretos. Ruta absoluta del ejecutable cuando se pueda.
- `status()`/`output()` dan `Ok` aunque el hijo falle: `status.success()` y `stderr`. `code()` es `None` si murió por señal.
- `output()` carga stdout y stderr enteros; `stdin(Stdio::null())` evita bloqueos; para streaming, `spawn()` + `child.stdout.take()` y stderr en otro hilo.
- `std` no tiene timeout: `tokio::process` + `timeout` o hilo watchdog con `kill()`. Siempre `wait()`.
- Windows: `.bat`/`.cmd` van por `cmd.exe` con escape propio (BatBadBut, CVE-2024-24576, mitigado en 1.77.2); evítalos con argumentos no confiables.

## Secretos

Un secreto debe: (1) no estar en el código ni el repo, (2) no aparecer en logs, `Debug` ni mensajes de error, (3) vivir poco en memoria, (4) borrarse al soltarse. Un `String` corriente falla en dos: un `derive(Debug)` accidental lo imprime y sus bytes quedan en el heap.

- **`zeroize`**: `Zeroize::zeroize()` usa escrituras volátiles que el optimizador no elimina (un `memset` previo a `drop` sí puede eliminarse). `Zeroizing<T>` lo llama en `Drop`; `#[derive(Zeroize, ZeroizeOnDrop)]` con la feature `derive`. No borra copias previas (realloc de `String`/`Vec`, `clone`, swap, registros, entorno): pre-reserva capacidad.
- **`secrecy`**: `SecretBox<T>`/`SecretString` ocultan el `Debug` (`[REDACTED]`), no implementan `Display` ni `Serialize` por defecto, exigen `expose_secret()` (auditable con `grep`) y hacen `zeroize` al destruirse. Prefiérelo a un wrapper propio.
- `Debug`/`Serialize` de tipos con secretos: a mano o `#[serde(skip)]`.
- Comparación de tokens/MACs: `subtle::ConstantTimeEq`, no `==`.
- Fuentes: variable de entorno (visible en `/proc/<pid>/environ`, heredada) o archivo 0600; contraseñas interactivas sin eco con `rpassword`. Nunca argv (visible en `ps`).
- Trazas: los campos de `tracing` se formatean con `Debug`/`Display`; `#[instrument]` sin `skip(token)` filtra.
- Aleatoriedad criptográfica: `getrandom`/`OsRng`; nunca un RNG con semilla previsible ni `SystemTime`.
- Contraseñas de usuarios: hash con `argon2` o `scrypt`. Cifrado, MAC y firmas: RustCrypto, `ring`, `rustls`; la cripto propia casi siempre es insegura.
- Límites: `zeroize` no protege contra volcados ya ocurridos ni evita el swap (`mlock`); en casos extremos, `memsec`.
