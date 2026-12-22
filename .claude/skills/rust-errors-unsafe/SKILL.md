---
name: rust-errors-unsafe
description: "Errores, panics, unsafe y FFI con C en Rust: Result, ?, thiserror, anyhow, unwrap, panic abort, catch_unwind, SAFETY, Miri, extern C, CString, bindgen, cbindgen. Úsala al escribir o revisar manejo de errores o código inseguro. No cubre I/O ni secretos (rust-security-io) ni PyO3 (rust-interop)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-errors-unsafe

Errores con `Result` y `thiserror`, panics y `panic = "abort"`, `unsafe` con su contrato y FFI con C en edición 2024.
Cubre lo que decide la firma de un error, cuándo se permite un panic y cómo se acota y verifica un `unsafe`.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-22** Errores de librería frente a aplicación → `thiserror` (enum `#[non_exhaustive]`) en librerías; `anyhow::Result` con `.context(...)` en binarios, CLIs y servicios; nunca `anyhow` ni `Box<dyn Error>` en una API pública → el llamador necesita poder hacer `match`. Cambiarlo tras la 1.0 rompe semver. `thiserror` 2.x, `anyhow` 1.x.
- **R-23** Entrada externa (red, disco, argv, JSON) → devuelve `Result`; nada de `unwrap`, `expect`, `panic!` ni indexación `v[i]` (usa `get`). `expect("invariante: …")` solo si el mensaje enuncia una invariante que el código garantiza → un panic no es manejable por el llamador.
- **R-24** Configurar `panic = "abort"` → solo en el `[profile.release]` de un binario final; nunca en librerías ni con `catch_unwind` ni en bindings que recuperan panics (PyO3) → no corren los `Drop` (ni `ZeroizeOnDrop`) y `catch_unwind` no captura nada. `cargo test` lo ignora.
- **R-25** Cada `unsafe` → `// SAFETY:` por bloque (invariante y por qué se cumple), `# Safety` en cada `unsafe fn` o `unsafe trait` (lo que garantiza el llamador), una operación insegura por bloque, y todo el `unsafe` en un crate aislado con `#![expect(unsafe_code, reason = "…")]` (≥1.81) mientras el resto del workspace usa `unsafe_code = "forbid"` → perímetro auditable; una función segura nunca debe permitir UB.
- **R-26** `unsafe` propio → `cargo +nightly miri test` en CI **[nightly]** → detecta UB que los tests normales no ven. Miri no ejecuta FFI real: pruébalo sobre la capa Rust.
- **R-27** FFI en edición 2024 (≥1.82) → `unsafe extern "C" { … }` con cada ítem `safe fn` o `unsafe fn`, `#[unsafe(no_mangle)]` y `unsafe {}` explícito dentro de cada `unsafe fn` → `extern` sin `unsafe` y `no_mangle` desnudo no compilan; `unsafe_op_in_unsafe_fn` es warn y `static_mut_refs` es deny.
- **R-28** `extern "C"` que puede entrar en pánico (≥1.81) → `catch_unwind` y devolver un código de error; si desreferencia punteros, es `unsafe fn` → un panic que cruza `extern "C"` aborta el proceso (no es UB); `extern "C-unwind"` (≥1.71) permite cruzar el desenrollado, p. ej. hacia C++.

## Decidir

| Situación | Usa |
| --- | --- |
| Fallo esperable (E/S, parseo, red) | `Result`; `?` propaga y convierte por `From` |
| Ausencia sin causa que reportar | `Option`; `ok_or_else` al cruzar a `Result` en la frontera |
| Invariante interno roto (bug) | `panic!`, `assert!`, `expect("invariante: …")` |
| Descartar un `Result` a propósito | `let _ = f(); // motivo` |
| Acumular varios errores (validación) | `Result<_, Vec<E>>`; `?` aborta en el primero |
| Librería publicada | `thiserror`; `Box<dyn Error + Send + Sync>` solo en prototipos |
| Binario, CLI o servicio | `anyhow` + `.context`; `eyre` solo si necesitas sus report handlers |
| Error de usuario con ubicación en un texto | `miette` (feature `fancy` solo en el binario) |
| Plugin o hook de terceros | `catch_unwind` en la frontera (cuida `UnwindSafe`) |
| CLI final que debe morir ante un bug | `panic = "abort"` + hook a stderr |
| Servicio que no debe caer por un request | `tokio::spawn` aísla cada tarea: el `JoinHandle` devuelve `Err` |
| `unsafe` por rendimiento | Mide antes; iteradores y `get` suelen rendir igual |
| Invariante que el compilador no ve | Newtype con constructor que valida |
| Estado global mutable | Atómicos, `Mutex`/`RwLock`, `LazyLock`/`OnceLock` (nunca `static mut` por referencia) |
| `unsafe impl Send/Sync` | Solo con el invariante demostrado por escrito |
| Cabecera C grande | `bindgen` en un crate `-sys` |
| 3 a 5 funciones C | Declaraciones a mano en `unsafe extern`, con `safe fn` donde no haya precondiciones |
| Exponer Rust a C | `cbindgen` + `extern "C"` + `crate-type = ["cdylib"]` o `"staticlib"` |
| Compilar C propio | `cc` en `build.rs` |

`unwrap_used` y `expect_used` de clippy: recomendado `warn` con `allow-unwrap-in-tests = true` y `allow-expect-in-tests = true` en `clippy.toml`. Sube a `deny` en librerías críticas o producción sin tests con `unwrap`; `allow` solo en prototipos descartables. Si CI ya usa `-D warnings`, `warn` ya bloquea. Documenta el nivel en el `CLAUDE.md`.

`panic = "abort"`: recomendado dejar `unwind` (el de Cargo). Pasa a `abort` en binarios sin `catch_unwind` (CLIs, embebido, WASM) para ganar tamaño, y comprueba que ningún `Drop` sea necesario para la corrección (bloqueos, temporales, transacciones).

## Gotchas

- `unsafe` no apaga el borrow checker: solo autoriza cinco acciones (desreferenciar punteros crudos, llamar a `unsafe fn`, acceder a `static mut`, implementar un `unsafe trait`, leer campos de `union`). Un E0499, E0502 o E0505 no se arregla con `unsafe` y punteros crudos, sino con el diseño: dividir préstamos, `split_at_mut`, índices, `mem::take`, `Cell` o `RefCell`. Convertir la referencia en puntero crudo para callar el error suele acabar en UB por aliasing. Es legítimo en FFI, en estructuras que el compilador no puede verificar y en rendimiento medido.
- `{err}` imprime solo el mensaje superior; `{err:#}`, la cadena en una línea; `{err:?}`, la cadena multilínea con backtrace. El `Display` de un envoltorio no interpola el texto de su `source()`: quien presenta el error recorre la cadena.
- `#[from] io::Error` genérico pierde la ruta y hace indistinguibles los fallos de E/S: usa una variante con `path` y `#[source]`. Dos `#[from]` del mismo tipo en un enum dan E0119.
- `anyhow::Error` no implementa `std::error::Error`: no sirve de `source` ni donde se exija esa bound. Convierte con `.into()` a `Box<dyn Error + Send + Sync>`.
- `?` en una función que devuelve `Option` solo admite `Option`: convierte con `ok_or` o `.ok()`.
- `std::process::exit` salta los destructores: devuelve `ExitCode` desde `main`.
- Un panic dentro de un `Drop` durante un desenrollado aborta; no hagas trabajo falible en `Drop`. Ofrece `close()` o `flush()` que devuelvan `Result` y deja `Drop` como red de seguridad.
- Desbordamiento aritmético: panic en debug, wrap en release salvo `overflow-checks = true`.
- No muestres al usuario cadenas de causas con datos sensibles (rutas internas, tokens en URLs).
- Una `pub extern "C" fn` que desreferencia un puntero debe ser `unsafe fn` (clippy `not_unsafe_ptr_arg_deref`).
- `CString::new(s).unwrap().as_ptr()` deja un puntero colgante: el temporal muere al acabar la sentencia (`dangling_pointers_from_temporaries`). Enlaza el `CString` a una variable.
- Un `&mut` aliasado o desalineado ya es UB aunque no se use: para campos de `repr(packed)` o memoria sin inicializar usa `&raw const` o `&raw mut`.
- `MaybeUninit<T>`, nunca `mem::uninitialized` ni `mem::zeroed` en tipos con niches (`&T`, `NonNull`, `bool`, enums). Inicializa con `write`, no con `*p = v`.
- `repr(Rust)` no tiene layout estable: cruza FFI con `#[repr(C)]`; los enums sin `repr` no son FFI-safe. Trata `improper_ctypes*` como error.
- El crate unsafe aislado no debe heredar `[lints] workspace = true` si el workspace tiene `unsafe_code = "forbid"`: daría E0453. Usa `deny` en el workspace, que sí admite el `expect`.
- En CI, la cabecera regenerada por `cbindgen` debe coincidir con la versionada: `git diff --exit-code include/acme.h`.

## Checklist

| ID | Nivel | Comando | Falla si |
| --- | --- | --- | --- |
| CR-ERR-01 | CRITICAL | `cargo clippy -- -W clippy::unwrap_used -W clippy::expect_used -W clippy::indexing_slicing` | `unwrap`, `expect`, `panic!` o indexación sobre entrada externa |
| CR-ERR-02 | WARNING | revisión de la API pública | `anyhow` o `Box<dyn Error>` en la API pública de una librería; CRITICAL si el crate es ≥1.0 (cambiarlo rompe semver) |
| CR-ERR-03 | WARNING | revisión | `#[from] io::Error` genérico que pierde la ruta, o error sin contexto en una aplicación |
| CR-ERR-04 | CRITICAL | buscar `panic = "abort"` en los `Cargo.toml` | `panic = "abort"` en un crate que usa `catch_unwind`, o impuesto por una librería |
| CR-ERR-05 | WARNING | `cargo clippy -- -W clippy::let_underscore_must_use` (restriction) | `let _ =` sobre un `Result` sin comentario |
| CR-UNS-01 | CRITICAL | `cargo clippy -- -D clippy::undocumented_unsafe_blocks -D clippy::multiple_unsafe_ops_per_block` | bloque `unsafe` sin `// SAFETY:` o con varias operaciones inseguras |
| CR-UNS-02 | CRITICAL | buscar `unsafe_code` en `[workspace.lints]` | `unsafe` fuera del crate aislado, o crate sin `unsafe_code = "forbid"` |
| CR-UNS-03 | CRITICAL | `cargo +nightly miri test` **[nightly]** | función segura que puede causar UB con entradas seguras (unsound), o `unsafe` propio sin Miri en CI |
| CR-UNS-04 | CRITICAL | `cargo clippy -- -D static_mut_refs -D unsafe_op_in_unsafe_fn` | referencia a `static mut`, `extern` sin `unsafe` en edición 2024, u operación insegura dentro de una `unsafe fn` sin bloque `unsafe {}` |
| CR-UNS-05 | CRITICAL | `cargo clippy -- -D improper_ctypes_definitions` (solo tipos de la firma); el resto, revisión manual: cada `extern "C"` con `catch_unwind` y quién llama a `free` | panic que puede cruzar `extern "C"`, tipo no `#[repr(C)]` o no FFI-safe en una firma, o liberación con el asignador equivocado |

## Referencias

- [references/errores.md](references/errores.md): `Result`, `thiserror`, `anyhow`, `miette`, panics, `catch_unwind`, `panic = "abort"` y versiones de las crates. Ábrelo al diseñar el tipo de error de un crate o al configurar el perfil release.
- [references/unsafe-ffi.md](references/unsafe-ffi.md): invariantes de `unsafe`, cambios de la edición 2024, Miri, strict provenance, `MaybeUninit`, FFI con C, `bindgen` y `cbindgen`. Ábrelo al escribir o revisar un bloque `unsafe` o una frontera `extern "C"`.
- [references/ejemplos.md](references/ejemplos.md): snippets compilados con clippy y tests, y contrastes que no compilan o fallan. Ábrelo para copiar un patrón completo.

## Skills hermanas

- `rust-security-io`: escritura atómica, `Command`, secretos, `cargo-deny` y supply chain.
- `rust-interop`: PyO3, WASM, `no_std` y cross-compilation (los panics en bindings).
- `rust-cli`: salida por stdout y stderr, códigos de salida y hooks de agentes.
- `rust-testing`: clippy en CI, nextest, Miri como job y fuzzing.
