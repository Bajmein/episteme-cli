# Snippets verificados y contrastes

Verificado en diciembre de 2026 (PyO3 0.30.1, maturin 1.17.0, Python 3.15.3 y 3.15.3t, uv 0.14.0). Confirma las versiones actuales antes de fijarlas. Sin verificar: el Dockerfile (no se pudo bajar la imagen de uv) y el workflow de CI (solo se comprobó el YAML y las versiones de las acciones).

## Buffer protocol y zero-copy

```python
from collections.abc import Buffer


class ZeroCopyRingSlice:
    """Expone una ventana de solo lectura sobre un bytearray sin copiar memoria."""

    def __init__(self, backing: bytearray, offset: int, length: int) -> None:
        if offset < 0 or length < 0 or offset + length > len(backing):
            raise ValueError("Slice bounds out of range")
        self._backing = backing
        self._offset = offset
        self._length = length

    def __buffer__(self, flags: int) -> memoryview:
        view = memoryview(self._backing)[self._offset : self._offset + self._length]
        return view.toreadonly()


def xor_checksum_zero_copy(source: Buffer) -> int:
    """Calcula un checksum sobre memoryview sin reservar buffers intermedios."""
    checksum = 0
    with memoryview(source) as view:
        flat = view.cast("B")
        for byte_val in flat:
            checksum ^= byte_val
    return checksum
```

## Proyecto híbrido PyO3 (`fastcodec`)

`Cargo.toml`: compilado con clippy `-D warnings` y `cargo test`.

```toml
[package]
name = "fastcodec-py"
version = "0.1.0"
edition = "2024"
rust-version = "1.85"

[lib]
name = "_core"                       # debe coincidir con el último segmento de module-name
crate-type = ["cdylib", "rlib"]      # rlib permite `cargo test` sin Python

[dependencies]
# Para ABI estable en builds GIL (>=3.14): features = ["abi3t-py315"]
# Para ABI estable en builds free-threaded (>=3.15t, PEP 803): features = ["abi3t-py315"]
pyo3 = { version = "0.30.1", features = ["abi3t-py315"] }
```

`src/lib.rs`

```rust
//! Extensión Rust expuesta a Python como `fastcodec._core` con soporte free-threaded.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// Error puro de dominio (sin tipos de PyO3: testeable con `cargo test`).
#[derive(Debug)]
pub enum CodecError {
    EmptyInput,
    TooLarge(usize),
}

impl std::fmt::Display for CodecError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::EmptyInput => f.write_str("input buffer cannot be empty"),
            Self::TooLarge(size) => write!(f, "input exceeds maximum size: {size} bytes"),
        }
    }
}

impl std::error::Error for CodecError {}

impl From<CodecError> for PyErr {
    fn from(err: CodecError) -> Self {
        PyValueError::new_err(err.to_string())
    }
}

fn rolling_checksum_core(data: &[u8]) -> Result<u32, CodecError> {
    if data.is_empty() {
        return Err(CodecError::EmptyInput);
    }
    if data.len() > 64 * 1024 * 1024 {
        return Err(CodecError::TooLarge(data.len()));
    }
    Ok(data
        .iter()
        .fold(0u32, |acc, &byte| acc.rotate_left(5) ^ u32::from(byte)))
}

/// Calcula un checksum liberando el GIL / desacoplando el hilo con `py.detach`.
#[pyfunction]
#[pyo3(signature = (data, *, salt = 0))]
fn rolling_checksum(py: Python<'_>, data: &[u8], salt: u32) -> PyResult<u32> {
    // Copiamos la vista a propiedad de Rust para poder cruzar `py.detach` con seguridad Send.
    let owned = data.to_vec();
    let base = py.detach(move || rolling_checksum_core(&owned))?;
    Ok(base ^ salt)
}

/// Construye `bytes` directamente en memoria de Python evitando una asignación intermedia.
#[pyfunction]
fn reverse_bytes<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
    PyBytes::new_with(py, data.len(), |dst| {
        for (target, src) in dst.iter_mut().zip(data.iter().rev()) {
            *target = *src;
        }
        Ok(())
    })
}

/// Clase inmutable (`frozen`): segura entre hilos en 3.14t/3.15t sin RefCell interno.
#[pyclass(frozen)]
struct FrameHasher {
    seed: u32,
}

#[pymethods]
impl FrameHasher {
    #[new]
    fn new(seed: u32) -> Self {
        Self { seed }
    }

    fn digest(&self, py: Python<'_>, data: &[u8]) -> PyResult<u32> {
        rolling_checksum(py, data, self.seed)
    }
}

/// Desde PyO3 0.28+, `gil_used = false` es el valor por defecto (emite Py_MOD_GIL_NOT_USED).
/// Se declara explícitamente por claridad; módulos NO thread-safe deben usar `gil_used = true`.
#[pymodule(gil_used = false)]
mod _core {
    #[pymodule_export]
    use super::{FrameHasher, reverse_bytes, rolling_checksum};
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pure_core_rejects_empty() {
        assert!(matches!(rolling_checksum_core(&[]), Err(CodecError::EmptyInput)));
        assert!(rolling_checksum_core(b"payload").is_ok());
    }
}
```

`pyproject.toml`: con `abi3t-py315` en lugar de `abi3-py314` el wheel (`cp315-abi3.abi3t`) se instala y pasa pytest en 3.15.3t con el GIL desactivado.

```toml
[build-system]
requires = ["maturin>=1.16,<2"]
build-backend = "maturin"

[project]
name = "fastcodec"
version = "0.1.0"
description = "High-throughput binary framing codec backed by Rust/PyO3"
requires-python = ">=3.14"
readme = "README.md"
license = "Apache-2.0"
classifiers = [
    "Programming Language :: Rust",
    "Programming Language :: Python :: Implementation :: CPython",
]

[dependency-groups]
dev = ["maturin>=1.16,<2", "pytest>=9.2.0", "ruff>=0.17.8", "ty>=1.4.0"]

[tool.maturin]
manifest-path = "Cargo.toml"
python-source = "python"
module-name = "fastcodec._core"
strip = true
profile = "release"

[tool.uv]
# Indica a uv cuándo recompilar la extensión nativa si cambian fuentes Rust
cache-keys = [
    { file = "pyproject.toml" },
    { file = "Cargo.toml" },
    { file = "Cargo.lock" },
    { file = "src/**/*.rs" },
]
```

`python/fastcodec/_core.pyi` (y `__init__.py` con `from fastcodec._core import FrameHasher, reverse_bytes, rolling_checksum` y su `__all__`)

```python
from collections.abc import Buffer

def rolling_checksum(data: Buffer, *, salt: int = 0) -> int: ...
def reverse_bytes(data: Buffer) -> bytes: ...

class FrameHasher:
    def __init__(self, seed: int) -> None: ...
    def digest(self, data: Buffer) -> int: ...
```

## Contrastes

Slicing de `bytes` en bucle.

```python
# ❌ Anti-patrón: slicing repetido de bytes que copia el buffer en cada iteración (O(n^2))
def consume_chunks_copying(payload: bytes, chunk_size: int = 4096) -> int:
    remaining = payload
    checksum = 0
    while remaining:
        chunk = remaining[:chunk_size]
        checksum ^= chunk[0]
        remaining = remaining[chunk_size:]  # Reserva y copia todo el resto en cada vuelta
    return checksum
```

```python
from collections.abc import Buffer


def consume_chunks_zero_copy(payload: Buffer, chunk_size: int = 4096) -> int:
    checksum = 0
    with memoryview(payload) as view:
        flat = view.cast("B")
        for offset in range(0, len(flat), chunk_size):
            chunk = flat[offset : offset + chunk_size]
            checksum ^= chunk[0]
    return checksum
```

ctypes sin contrato.

```python
import ctypes


def unsafe_c_call(lib_path: str, value: float) -> float:
    lib = ctypes.CDLL(lib_path)
    # Sin argtypes ctypes rechaza el float (o trunca punteros de 64 bits a int); sin restype lee el retorno como int
    return lib.compute_metric(value)
```

```python
import ctypes


def typed_c_call(lib_path: str, value: float) -> float:
    lib = ctypes.CDLL(lib_path)
    fn = lib.compute_metric
    fn.argtypes = [ctypes.c_double]
    fn.restype = ctypes.c_double
    return float(fn(value))
```

Dockerfile ❌ (el ✅ es el Dockerfile completo del apartado siguiente: multi-etapa, usuario no-root y `ENTRYPOINT` en exec form).

```dockerfile
# ❌ Anti-patrón: imagen única como root, sin lockfile, con cachés y CMD en shell
FROM python:3.14
WORKDIR /app
COPY . .
RUN pip install .
# Ejecuta bajo sh -c (PID 1 no reenvía SIGTERM), corre como root y arrastra compiladores
CMD granian --interface asgi billing_platform.api:app
```

## Dockerfile completo (sin verificar)

```dockerfile
FROM python:3.14-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Capa 1: instalar solo dependencias fijadas en uv.lock (máxima reutilización de caché)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

# Capa 2: copiar código e instalar proyecto como paquete no-editable
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ----------------------------------------------------------------------
# Etapa final mínima sin compiladores ni herramientas de build
# ----------------------------------------------------------------------
FROM python:3.14-slim AS runtime

RUN groupadd --system appgroup && useradd --system --gid appgroup --no-create-home appuser

WORKDIR /app
COPY --from=builder --chown=appuser:appgroup /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONFAULTHANDLER=1 \
    PYTHONUNBUFFERED=1

USER appuser
EXPOSE 8000
STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

# Exec form directo (sin sh -c) para entregar SIGTERM al proceso PID 1
ENTRYPOINT ["granian", "--interface", "asgi", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "billing_platform.api:app"]
```

## Workflow de wheels y publicación (YAML comprobado, no ejecutado)

```yaml
# referencia (estructura GitHub Actions; acciones verificadas al 2026-12-21)
name: Build and Publish Native Wheels

on:
  push:
    tags: ["v*"]

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  build-wheels:
    name: Wheel (${{ matrix.os }} / ${{ matrix.target }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: ubuntu-latest, target: x86_64, manylinux: auto }
          - { os: ubuntu-24.04-arm, target: aarch64, manylinux: auto }
          - { os: macos-latest, target: aarch64, manylinux: "" }
          - { os: windows-latest, target: x64, manylinux: "" }
    steps:
      - uses: actions/checkout@v7
      - uses: PyO3/maturin-action@v1
        with:
          command: build
          target: ${{ matrix.target }}
          manylinux: ${{ matrix.manylinux }}
          args: --release --locked --out dist
      - uses: actions/upload-artifact@v7
        with:
          name: wheels-${{ matrix.os }}-${{ matrix.target }}
          path: dist

  sdist:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: PyO3/maturin-action@v1
        with:
          command: sdist
          args: --out dist
      - uses: actions/upload-artifact@v7
        with:
          name: sdist
          path: dist

  publish:
    needs: [build-wheels, sdist]
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      id-token: write   # OIDC Trusted Publishing + atestaciones PEP 740
    steps:
      - uses: actions/download-artifact@v8
        with:
          path: dist
          merge-multiple: true
      - uses: astral-sh/setup-uv@v10
        with:
          version: "0.14.0"
      - name: Publish to PyPI via OIDC
        run: uv publish dist/*
```
