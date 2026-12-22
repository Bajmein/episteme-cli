# PyO3 y maturin con uv

Verificado en diciembre de 2026: `pyo3` 0.30.1 (MSRV 1.85), `maturin` 1.16.0 (MSRV 1.89), `PyO3/maturin-action` v1.51.0, `astral-sh/setup-uv` v10.4.2. Confirma la versión actual antes de fijarla.

## Layout mixto (Python + extensión Rust)

```
pkg/
  pyproject.toml    Cargo.toml    Cargo.lock
  src/lib.rs                        # crate cdylib
  python/pkg/__init__.py  py.typed  _core.pyi   # API pública y stubs
  tests/test_core.py
```

La extensión es un detalle interno: `__init__.py` reexporta la API pública. Entrega `_core.pyi` y `py.typed` (PEP 561). PyO3 0.30 puede generar stubs, pero su estado es experimental (sin verificar).

## Cargo.toml del crate de bindings

```toml
[package]
name = "pkg-py"
version = "0.1.0"
edition = "2024"
rust-version = "1.85"

[lib]
name = "_core"                       # igual al último segmento de module-name
crate-type = ["cdylib", "rlib"]      # rlib permite `cargo test` del propio crate

[dependencies]
# SIN `extension-module`: maturin >= 1.9.4 fija PYO3_BUILD_EXTENSION_MODULE
pyo3 = { version = "0.30.1", features = ["abi3-py311"] }   # un wheel para Python >= 3.11
```

El módulo se declara con bloque `mod` (el nombre coincide con `lib.name`):

```rust
#[pymodule]
mod _core {
    #[pymodule_export]
    use super::{Contador, checksum, invertir};
}
```

## pyproject.toml

```toml
[build-system]
requires = ["maturin>=1.16,<2"]
build-backend = "maturin"

[project]
name = "pkg"
version = "0.1.0"
description = "Núcleo en Rust con API Python"
requires-python = ">=3.11"
readme = "README.md"
classifiers = [
    "Programming Language :: Rust",
    "Programming Language :: Python :: Implementation :: CPython",
]

[dependency-groups]
dev = ["pytest>=8", "maturin>=1.16,<2"]

[tool.maturin]
manifest-path = "Cargo.toml"
python-source = "python"          # el paquete Python vive en python/pkg/
module-name = "pkg._core"         # la extensión se instala como submódulo pkg._core
strip = true
profile = "release"               # perfil de Cargo por defecto; `maturin develop` sin --release usa debug
# features = [...]                # SIN "pyo3/extension-module"

[tool.uv]
# uv no ve cambios en .rs por sí mismo: reconstruye si cambia cualquiera de estos
cache-keys = [
    { file = "pyproject.toml" },
    { file = "Cargo.toml" },
    { file = "Cargo.lock" },
    { file = "src/**/*.rs" },
]
```

`python-source` se indica siempre. Opciones de `[tool.maturin]`: `python-source`, `module-name` (con punto instala un submódulo), `features`, `strip`, `profile`, `manifest-path`, `include`/`exclude`, `compatibility`, `bindings` (por defecto `pyo3`). Quita `pyo3/extension-module` de `features` con PyO3 ≥0.27.

## Flujo de desarrollo

- `uv sync` construye la extensión en modo editable por el backend (`build-backend = "maturin"`) y la instala en `.venv`. Comprobado: sin `cache-keys` uv no recompila al cambiar un `.rs`; con ellos sí.
- Tras cambiar Rust: `uv sync --reinstall-package pkg` o `uv run maturin develop --uv`. `--release` para benchmarks (`develop` compila en debug). `--skip-install` solo con layout mixto.
- `uv run pytest`; `uv build` (sdist y wheel por el backend); `uv run maturin build --release --out dist` (wheel optimizado); `uv publish`.
- `cargo test` del crate funciona sin trucos de enlace (comprobado, con y sin la feature obsoleta); el núcleo puro, además, se prueba sin `libpython`.

## Tests de Python

```python
# tests/test_core.py — se ejecuta con: uv run maturin develop --uv && uv run pytest
import pytest
from pkg import Contador, checksum, invertir


def test_checksum_vacio_lanza_value_error() -> None:
    with pytest.raises(ValueError, match="vacía"):
        checksum(b"")


def test_invertir() -> None:
    assert invertir(b"abc") == b"cba"


def test_contador_frozen() -> None:
    assert Contador(10).siguiente(5) == 15
```

Comprobado con `uv sync --python 3.14 && uv run pytest`: 3 tests en verde. Si `lib.name`, `#[pymodule]` y `module-name` difieren, el import falla con `ImportError: dynamic module does not define module export function (PyModExport__core or PyInit__core)`.

## abi3, abi3t y free-threaded

- `abi3-py311`: un wheel para Python ≥3.11 (pierde algunas APIs y optimizaciones; no sirve para el build free-threaded).
- `abi3t` (`abi3t-py315`, PEP 803): Python ≥3.15 con y sin GIL.
- Free-threaded: wheel específico por versión, 3.14t y posteriores (PyO3 0.29 retiró 3.13t).
- Desde PyO3 0.28 el módulo declara `gil_used = false`: cada `#[pyclass]` debe ser seguro entre hilos (`frozen`, o `Mutex`/`RwLock`/atómicos). Si no, `#[pyo3::pymodule(gil_used = true)] mod m { … }`.
- `#[pyclass(frozen)]` con campos inmutables evita el `RefCell` interno; sin `frozen`, PyO3 comprueba préstamos en ejecución (`PyBorrowError`).

## Wheels y publicación

`PyO3/maturin-action` construye en contenedores `manylinux` (`manylinux: auto`) o `musllinux` con `--release --locked --out dist`, para x86_64/aarch64 en Linux, macOS (`universal2` opcional) y Windows. Con abi3 basta un wheel por plataforma. Siempre `Cargo.lock` versionado y `--locked`. Publica con trusted publishing de PyPI (OIDC) usando `uv publish` o `pypa/gh-action-pypi-publish`, desde un `environment` protegido por aprobación. Estructura (no ejecutada aquí; fija las acciones por SHA según tu política de CI):

```yaml
name: wheels
on:
  push:
    tags: ["v*"]
permissions:
  contents: read
jobs:
  build:
    name: wheel ${{ matrix.target }}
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
        with: { name: sdist, path: dist }
  publish:
    needs: [build, sdist]
    runs-on: ubuntu-latest
    environment: pypi              # protegido con aprobación manual
    permissions:
      id-token: write              # trusted publishing (OIDC), sin tokens de larga vida
    steps:
      - uses: actions/download-artifact@v8
        with: { path: dist, merge-multiple: true }
      - uses: astral-sh/setup-uv@v10.4.2
      - run: uv publish --trusted-publishing always dist/*
```

## Costes de la frontera

Cada `String`/`Vec<u8>` extraído por valor copia. Para datos grandes: `&[u8]` (copia cero desde `bytes`), `PyBytes::new_with` (construye en memoria de Python), crate `numpy` con `PyReadonlyArray`, o el protocolo de buffer. `experimental-async` permite `async fn` en `#[pyfunction]` (**[experimental]**, no para API estable); para async real, `pyo3-async-runtimes` con tokio.
