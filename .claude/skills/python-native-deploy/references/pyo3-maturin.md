# Proyecto híbrido Python + Rust: empaquetado con maturin y uv

Verificado en diciembre de 2026: PyO3 0.30.1 (MSRV Rust 1.85, Python ≥3.9), maturin 1.17.0, uv 0.14.0, con un crate real compilado y probado en Python 3.15.3 y 3.15.3t. Confirma las versiones actuales antes de fijarlas.

El código Rust de los bindings (`#[pyclass]`, `Bound`/`Py`, `detach`, la feature `extension-module`, `abi3` en `Cargo.toml`, errores y panics) es de `rust-interop`. Aquí va lo que ve el lado Python: layout, `pyproject.toml`, stubs, ABI de los wheels y verificación.

Separa un núcleo Rust puro de una capa fina de bindings (`crate-type = ["cdylib", "rlib"]`): así `cargo test` corre sin enlazar el intérprete.

## Layout

```text
fastcodec/
├── Cargo.toml          # cdylib + rlib; sin la feature `extension-module`
├── Cargo.lock          # versionado (--locked)
├── pyproject.toml      # build-backend = "maturin" + [tool.uv] cache-keys
├── src/lib.rs          # bindings; módulo interno fastcodec._core
├── python/fastcodec/
│   ├── __init__.py     # API pública estable que reexporta _core
│   ├── _core.pyi       # stubs para ty e IDE
│   └── py.typed        # marcador PEP 561
└── tests/test_fastcodec.py
```

`[lib] name` debe coincidir con el último segmento de `module-name` (`_core` en `fastcodec._core`) y `python-source` apunta a `python`. El `Cargo.toml`, `lib.rs`, `pyproject.toml` y los stubs completos están en `ejemplos.md`.

## Puntos que tocan al lado Python

- **uv no vigila `.rs`.** Declara `cache-keys` con `pyproject.toml`, `Cargo.toml`, `Cargo.lock` y `src/**/*.rs`; sin ellos los tests prueban el wheel cacheado.
- **`extension-module`.** Con maturin ≥1.9.4 sobra: maturin define `PYO3_BUILD_EXTENSION_MODULE` al construir el wheel. No la declares en `Cargo.toml` ni en `[tool.maturin] features`. En Linux con PyO3 0.30.1 `cargo test` pasó igual con y sin ella, así que es redundante, no una rotura confirmada.
- **ABI y etiquetas del wheel.** `abi3-py314` da un wheel `cp314-abi3` para CPython con GIL ≥3.14 (requiere `requires-python = ">=3.14"`). `abi3t-py315` da un wheel `cp315-abi3.abi3t` para ≥3.15t (requiere `">=3.15"`; comprobado: se instala en 3.15.3t y el GIL sigue desactivado). Un wheel `abi3` no sirve en builds free-threaded: ahí maturin construye `cp315t`. Para `3.14t`, anterior a PEP 803, hay un wheel `cp314t` por versión.
- **Entrada y salida.** `&[u8]` en un `#[pyfunction]` solo acepta `bytes`, no `bytearray` ni `memoryview`; los stubs deben decir `bytes`. Para otros buffers, `PyBuffer<u8>` (ver `rust-interop`).
- **GIL.** El cómputo largo va dentro de `py.detach`; un `#[pyfunction]` sin él bloquea los demás hilos. Dentro del cierre no entra un `Bound<'py, T>` (no es `Send`); un `Py<T>` sí, y el `&[u8]` de un `bytes` se captura sin copiar. Con `gil_used = false` (valor por defecto desde PyO3 0.28) cada `#[pyclass]` debe ser seguro entre hilos; un módulo que no lo sea declara `gil_used = true`.
- **Desarrollo.** `uv run maturin develop --uv` (debug) o con `--release` para benchmarks; valida con `uv run pytest` y `uv run ty check` gracias a `_core.pyi` y `py.typed`.

## Verificación

```bash
cargo clippy --lib -- -D warnings -D clippy::unwrap_used -D clippy::expect_used
cargo test
uv run maturin develop --uv && uv run pytest && uv run ty check
# free-threading, con python3.15t
PYTHON_GIL=0 python -c "import fastcodec, sys; assert sys._is_gil_enabled() is False"
```

Sin `Py_MOD_GIL_NOT_USED` el import reactivaría el GIL y el `assert` fallaría. `clippy::unwrap_used` marca los `unwrap()`; `--lib` deja fuera los tests.
