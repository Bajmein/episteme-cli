# Proyecto híbrido Python + Rust con PyO3, maturin y uv

Verificado en diciembre de 2026: PyO3 0.30.1 (MSRV Rust 1.85, Python ≥3.9), maturin 1.17.0, uv 0.14.0, con un crate real compilado y probado en Python 3.15.3 y 3.15.3t. Confirma las versiones actuales antes de fijarlas. Para el código Rust de los bindings, la skill hermana es `rust-interop`.

Es el patrón de pydantic-core, ruff, uv, polars y cryptography: seguridad de memoria en compilación, paralelismo real con `rayon`, sin `Py_INCREF`/`Py_DECREF` manual y empaquetado como wheel PEP 517.

## Dos capas

Núcleo Rust puro (funciones sobre `&[u8]`, `&str`, structs propios, sin Python) más una capa fina de bindings (`crate-type = ["cdylib", "rlib"]`) que solo convierte tipos y traduce errores. Así `cargo test` corre sin enlazar el intérprete y el núcleo sirve para CLIs o WebAssembly.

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

`[lib] name` debe coincidir con el último segmento de `module-name` (`_core` en `fastcodec._core`). El código completo de `Cargo.toml`, `lib.rs`, `pyproject.toml` y stubs está en `ejemplos.md`.

## Reglas de PyO3 0.30

- **GIL.** `py.allow_threads` pasó a `py.detach` y `Python::with_gil` a `Python::attach`. Todo cómputo CPU-bound o E/S bloqueante va dentro de `py.detach(...)`; antes copia o extrae lo que no sea `Send`.
- **`gil_used = false` es el valor por defecto desde PyO3 0.28** y emite `Py_MOD_GIL_NOT_USED`. Cada `#[pyclass]` debe ser seguro entre hilos: `#[pyclass(frozen)]` o estado interno tras `Mutex`/`RwLock`/atómicos. Un módulo legado no seguro opta con `#[pymodule(gil_used = true)]` (o `child_module.gil_used(true)?`).
- **Sin `extension-module`.** Con maturin ≥1.9.4 no la declares ni en `Cargo.toml` ni en `[tool.maturin] features`: maturin define `PYO3_BUILD_EXTENSION_MODULE` al construir el wheel. Aviso: la guía de origen afirma que la feature rompe `cargo test`; en Linux con 0.30.1 `cargo test` pasó igual con y sin ella (con `abi3-py314` y sin ABI estable), así que es obsoleta y redundante, no una rotura confirmada. Puede variar en otras plataformas.
- **Errores.** `impl From<DomainError> for PyErr` y `PyResult<T>`. Un `unwrap()` que haga `panic` cruza como `pyo3_runtime.PanicException`, que hereda de `BaseException` y escapa de `except Exception:`.
- **ABI estable.** `features = ["abi3-py314"]` da un wheel `cp314-abi3` para CPython con GIL ≥3.14. `features = ["abi3t-py315"]` da un wheel `cp315-abi3.abi3t` para ≥3.15t (comprobado: se instala en 3.15.3t y el GIL sigue desactivado). Para `3.14t`, anterior a PEP 803, hay que compilar un wheel `cp314t` por versión.
- **uv.** Por defecto uv no vigila `.rs`: declara `cache-keys` con `pyproject.toml`, `Cargo.toml`, `Cargo.lock` y `src/**/*.rs`. Desarrollo: `uv run maturin develop --uv` (debug) o con `--release` para benchmarks; valida con `uv run pytest` y `uv run ty check` gracias a `_core.pyi` y `py.typed`.
- **Zero-copy y buffers.** `PyBytes::new_with` construye `bytes` directo en memoria de Python sin asignación intermedia.

## Verificación

```bash
cargo clippy --all-targets -- -D warnings && cargo test
uv run maturin develop --uv && uv run pytest && uv run ty check
# free-threading: con python3.15t
PYTHON_GIL=0 python -c "import fastcodec, sys; assert sys._is_gil_enabled() is False"
```

Sin la declaración `Py_MOD_GIL_NOT_USED`, el import reactivaría el GIL y el `assert` fallaría.
