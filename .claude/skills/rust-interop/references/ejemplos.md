# Ejemplos verificados y contrastes

Verificado en diciembre de 2026 con Rust 1.100 (edición 2024): `cargo clippy --all-targets -- -D warnings` y `cargo test`; los de wasm con `--target wasm32-unknown-unknown`. Confirma las versiones de los crates antes de copiar.

## PyO3: crate de bindings (`src/lib.rs`)

`Cargo.toml` y `pyproject.toml` están en [pyo3-maturin.md](pyo3-maturin.md). El núcleo (`checksum_core`, `CoreError`) no usa tipos de PyO3.

```rust
//! Núcleo Rust expuesto a Python como `pkg._core`.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// Error de dominio de la librería Rust (sin tipos de PyO3).
#[derive(Debug)]
pub enum CoreError {
    Vacio,
    Largo(usize),
}

impl std::fmt::Display for CoreError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Vacio => f.write_str("entrada vacía"),
            Self::Largo(n) => write!(f, "entrada demasiado larga: {n} bytes"),
        }
    }
}

impl std::error::Error for CoreError {}

// La frontera traduce el error de dominio a la excepción de Python.
impl From<CoreError> for PyErr {
    fn from(e: CoreError) -> Self {
        PyValueError::new_err(e.to_string())
    }
}

fn checksum_core(data: &[u8]) -> Result<u32, CoreError> {
    if data.is_empty() {
        return Err(CoreError::Vacio);
    }
    if data.len() > 1 << 30 {
        return Err(CoreError::Largo(data.len()));
    }
    Ok(data.iter().fold(0u32, |a, &b| a.rotate_left(5) ^ u32::from(b)))
}

/// Calcula un checksum; libera el GIL durante el cómputo.
#[pyfunction]
#[pyo3(signature = (data, *, verbose = false))]
fn checksum(py: Python<'_>, data: &[u8], verbose: bool) -> PyResult<u32> {
    // `data` es un préstamo del buffer de Python; copiarlo permite soltar el GIL.
    let owned = data.to_vec();
    let sum = py.detach(move || checksum_core(&owned))?;
    if verbose {
        eprintln!("checksum={sum:#010x}");
    }
    Ok(sum)
}

/// Devuelve bytes de Python construidos desde Rust sin copia intermedia extra.
#[pyfunction]
fn invertir<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    PyBytes::new_with(py, data.len(), |dst| {
        for (d, s) in dst.iter_mut().zip(data.iter().rev()) {
            *d = *s;
        }
        Ok(())
    })
}

/// Clase con estado propio, sin compartir referencias a Python.
#[pyclass(frozen)]
struct Contador {
    inicio: u64,
}

#[pymethods]
impl Contador {
    #[new]
    fn new(inicio: u64) -> Self {
        Self { inicio }
    }

    fn siguiente(&self, paso: u64) -> u64 {
        self.inicio.saturating_add(paso)
    }
}

#[pymodule]
mod _core {
    #[pymodule_export]
    use super::{Contador, checksum, invertir};
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nucleo_puro_sin_python() {
        assert!(matches!(checksum_core(&[]), Err(CoreError::Vacio)));
        assert!(checksum_core(b"abc").is_ok());
    }
}
```

Con el layout completo de `pyo3-maturin.md`: `uv sync` construye, `uv run pytest` pasa los 3 tests, un cambio en `src/lib.rs` provoca la recompilación gracias a `cache-keys`, y `checksum(b"")` lanza `ValueError`.

## ❌/✅ La frontera PyO3

```rust
// ❌ Compila; el defecto es de diseño: unwrap en la frontera (panic -> PanicException,
// que hereda de BaseException) y copia por valor de todo el buffer.
use pyo3::prelude::*;

fn pesado(d: &[u8]) -> Result<u32, CoreError> {
    if d.is_empty() { Err(CoreError::Vacio) } else { Ok(1) }
}

#[pyfunction]
fn procesar(data: Vec<u8>) -> u32 {
    pesado(&data).unwrap()
}
```

```rust
// ✅ `&[u8]` (copia cero; solo acepta `bytes`), error de dominio -> PyErr por `From`, GIL liberado con detach.
// Comprobado: el préstamo se captura en detach sin copiar. Con `Cow<'_, [u8]>` (o PyBackedBytes)
// también se acepta `bytearray` (comprobado: `&[u8]` lo rechaza con TypeError).
use pyo3::prelude::*;

#[pyfunction]
fn procesar(py: Python<'_>, data: &[u8]) -> PyResult<u32> {
    Ok(py.detach(|| pesado(data))?)
}
```

## ❌/✅ Dependencias portables

```toml
# ❌ Arrastra std y rompe en wasm32/embebido; wasm_js en una biblioteca contamina a los demás
[dependencies]
serde = "1"
getrandom = { version = "0.4", features = ["wasm_js"] }
```

```toml
# ✅ Sin defaults; std/alloc por feature propia; wasm_js solo en la aplicación final
[dependencies]
serde = { version = "1", default-features = false, features = ["derive"] }
[features]
default = ["std"]
std = ["alloc", "serde/std"]
alloc = ["serde/alloc"]
```

Comprobado: `getrandom = "0.4"` sin `wasm_js` falla con `compile_error!` en `wasm32-unknown-unknown`; con la feature compila. Con una dependencia con defaults, `cargo check --no-default-features --target wasm32v1-none` falla (`can't find crate for `std``); sin defaults pasa.

## ❌ `static mut` en edición 2024

```rust
// ❌ error: creating a shared reference to mutable static (lint static_mut_refs, deny en 2024)
static mut N: u32 = 0;
pub fn f() -> u32 { unsafe { N += 1; let r = &N; *r } }
// ✅ AtomicU32, critical_section::Mutex<RefCell<_>> o StaticCell
```

## Biblioteca portable `std`/`alloc`/`no_std`

Cargo.toml: `[features] default = ["std"]`, `std = ["alloc"]`, `alloc = []`. Pasan clippy y test en host, y `cargo check --no-default-features [--features alloc] --target wasm32v1-none` (target sin `std`: detecta fugas; `wasm32-unknown-unknown` no).

```rust
#![cfg_attr(not(feature = "std"), no_std)]
#![forbid(unsafe_code)]

#[cfg(feature = "alloc")]
extern crate alloc;

use core::fmt;

/// Error sin dependencia de `std`: implementa `core::error::Error` (≥1.81).
#[derive(Debug, PartialEq, Eq)]
pub enum FrameError {
    /// Faltan bytes para completar la trama.
    Corta { esperados: usize, recibidos: usize },
    /// El checksum no coincide.
    Checksum,
}

impl fmt::Display for FrameError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Corta { esperados, recibidos } => {
                write!(f, "trama corta: {recibidos}/{esperados} bytes")
            }
            Self::Checksum => f.write_str("checksum inválido"),
        }
    }
}

impl core::error::Error for FrameError {}

/// Trama `[len, payload..., xor]`; devuelve el payload prestado, sin copiar ni asignar.
///
/// # Errors
/// [`FrameError::Corta`] o [`FrameError::Checksum`].
pub fn decodificar(buf: &[u8]) -> Result<&[u8], FrameError> {
    let (&len, resto) = buf.split_first().ok_or(FrameError::Corta { esperados: 2, recibidos: 0 })?;
    let len = usize::from(len);
    if resto.len() < len + 1 {
        return Err(FrameError::Corta { esperados: len + 2, recibidos: buf.len() });
    }
    let (payload, cola) = resto.split_at(len);
    let xor = payload.iter().fold(0u8, |a, b| a ^ b);
    if cola[0] != xor {
        return Err(FrameError::Checksum);
    }
    Ok(payload)
}

/// Solo con `alloc`: construye la trama en un `Vec`; `None` si el payload supera 255 bytes
/// (el campo `len` es un `u8`: truncarlo produciría una trama que `decodificar` rechaza).
#[cfg(feature = "alloc")]
#[must_use]
pub fn codificar(payload: &[u8]) -> Option<alloc::vec::Vec<u8>> {
    let len = u8::try_from(payload.len()).ok()?;
    let mut v = alloc::vec::Vec::with_capacity(payload.len() + 2);
    v.push(len);
    v.extend_from_slice(payload);
    v.push(payload.iter().fold(0u8, |a, b| a ^ b));
    Some(v)
}

#[cfg(all(test, feature = "alloc"))]
mod tests {
    use super::*;

    #[test]
    fn roundtrip() {
        let t = codificar(b"hola").unwrap();
        assert_eq!(decodificar(&t), Ok(&b"hola"[..]));
    }

    #[test]
    fn rechaza_payload_largo() {
        assert!(codificar(&[0u8; 256]).is_none());
    }

    #[test]
    fn detecta_corrupcion() {
        let mut t = codificar(b"hola").unwrap();
        t[1] ^= 0xFF;
        assert_eq!(decodificar(&t), Err(FrameError::Checksum));
    }
}
```
