# Errores y panics en Rust

Versiones verificadas en diciembre de 2026: confirma la actual en crates.io antes de fijarla.

## Result, Option y `?`

Los fallos esperables son valores (`Result<T, E>`), la ausencia es `Option<T>` y lo irrecuperable (bugs, invariantes rotos) es `panic!`.

- `?` desazucara en un `match` que devuelve temprano y convierte el error con `From::from`. Un `?` sobre `ParseIntError` en una función que devuelve `Result<_, LoadError>` solo compila si existe `impl From<ParseIntError> for LoadError` (lo genera `#[from]`).
- Combinadores: `map`, `and_then`, `map_err`, `ok_or_else`, `transpose`. Usa las variantes perezosas (`ok_or_else`, `unwrap_or_else`) cuando construir el valor alternativo reserve memoria.
- `let … else` (≥1.65) para salidas tempranas sin anidar. Las `if let … && …` chains son de la edición 2024 (≥1.88).
- `Result` es `#[must_use]`: `let _ = f();` es una decisión explícita y lleva comentario con el motivo.
- No uses `Box<dyn Error>` ni `String` como error público de una librería: el llamador no puede hacer `match`.
- `core::error::Error` (≥1.81): el trait vive en `core` (se reexporta como `std::error::Error`), así que hay errores estándar en `no_std`. `source(&self) -> Option<&(dyn Error + 'static)>` forma la cadena causal.
- `std::backtrace::Backtrace` es estable (≥1.65); `RUST_BACKTRACE=1` lo activa y `anyhow` lo captura en estable.

## Qué crate para qué

| Crate | Versión | Para qué |
| --- | --- | --- |
| `thiserror` | 2.0.21 (MSRV 1.77) | `#[derive(Error)]`: `Display`, `source()` y `From` sin boilerplate (`#[error(...)]`, `#[from]`, `#[source]`, `#[error(transparent)]`). Sin coste en runtime; `no_std` con `default-features = false`. |
| `anyhow` | 1.0.105 | `anyhow::Error` opaco y `Context`; `bail!`, `ensure!`; `{:#}` imprime la cadena en una línea. Por defecto en aplicaciones. |
| `eyre` | 0.6.14 | Fork de `anyhow` con report handlers personalizables (`color-eyre`). Solo si necesitas esos handlers. |
| `miette` | 7.6.0 | Protocolo `Diagnostic`: códigos, `help`, enlaces y spans subrayados sobre código o configuración; natural en compiladores, linters y parsers de DSL. Feature `fancy` solo en el binario. |

Alternativas a `miette`: `ariadne` 0.6.0 y `codespan-reporting` 0.13.1.

La migración de `thiserror` 1.x a 2.x (sintaxis de formato, `no_std`) no se verificó en detalle: lee su changelog al migrar.

## Librería frente a aplicación

- Librerías: errores tipados con `thiserror`, enums `#[non_exhaustive]` para poder añadir variantes sin romper semver.
- Aplicaciones: `anyhow::Result` con `.context(...)`. Importa el mensaje y la cadena de causas, no la variante. Mezclar (tipados en el dominio, `anyhow` en `main`) es lo normal.
- Para clasificar errores en una app, un enum `thiserror` en el dominio más `anyhow` fuera. `downcast_ref::<T>()` sobre `anyhow::Error` es último recurso.
- Patrón de CLI: `fn main() -> ExitCode` que llama a `run() -> anyhow::Result<()>`, imprime el error en stderr con `{err:#}` y devuelve un `ExitCode` distinto de cero; stdout se reserva para datos. Para el código por tipo de error, `ExitCode::from(n)`.
- Para errores de usuario con ubicación (configuración, plantillas), devuelve un `miette::Report`.

Ejemplos completos en [ejemplos.md](ejemplos.md).

## Panics

Un panic es un fallo irrecuperable de ese hilo: desenrolla la pila, ejecuta los `Drop` y, si es el hilo principal, termina el proceso con código 101. Úsalo para bugs, no como control de flujo: precondición documentada imposible salvo por bug (un regex constante validado en tests, un índice bajo invariante probado), `unreachable!()` y tests. Todo lo atribuible al exterior (entrada de usuario, red, disco, permisos, JSON malformado, timeouts) es `Result`. Un panic con un `Mutex` tomado lo envenena.

- `panic = "unwind"` (defecto): permite `catch_unwind`, `#[should_panic]` y que un hilo muera sin matar al proceso.
- `panic = "abort"` en `[profile.release]`: binario más pequeño, sin tablas de unwinding; no corren los `Drop` ni `ZeroizeOnDrop` y `catch_unwind` no captura nada. Los perfiles solo se leen en el `Cargo.toml` raíz del workspace.
- Una librería no decide el perfil del binario que la enlaza; PyO3 convierte los panics en `PanicException` y necesita unwind. En WASM y en embebido sin unwinder, `abort` es la norma.
- Con `abort`, diseña lo que dependa de `Drop` (archivos temporales, escritura atómica) para sobrevivir a un abort.
- `catch_unwind` no es `try/catch`: aísla tareas de terceros (plugins, hooks) y hilos worker de un servidor. Exige `UnwindSafe`; `AssertUnwindSafe` queda bajo tu responsabilidad, tras comprobar que no queda estado compartido inconsistente. Tiene coste, oculta bugs si se abusa y no captura aborts.
- Hook global (`panic::set_hook`): registra ubicación y backtrace en stderr. En CLIs de agentes, el código de salida es distinto de cero.
- `unwrap_used` es del grupo `restriction`, que no está pensado para activarse en bloque. `allow-unwrap-in-tests` y `allow-expect-in-tests` van en `clippy.toml`. Con `deny` y sin ellos, los `#[test]` con `unwrap()` fallan.
- Frontera FFI: ver [unsafe-ffi.md](unsafe-ffi.md).

```toml
# Cargo.toml raíz del workspace de un BINARIO final
[profile.release]
panic = "abort"          # menos tamaño; sin desenrollado: ni Drop ni catch_unwind
overflow-checks = true   # opcional: el desbordamiento también es panic en release
```

## Contraste

```rust
// ❌ Panic en una librería por entrada externa: el llamador no puede reaccionar.
pub fn port(text: &str) -> u16 { text.trim().parse().unwrap() }

// ✅ El error es parte de la firma; el llamador decide.
pub fn port_ok(text: &str) -> Result<u16, std::num::ParseIntError> { text.trim().parse() }
```

```rust,ignore
// ❌ Panic como control de flujo y catch_unwind como try/catch de lógica de negocio.
let r = std::panic::catch_unwind(|| parse(user_input).unwrap());

// ✅ Errores como valores para lo esperable; catch_unwind solo en la frontera con código ajeno.
let n = parse(user_input)?;
```
