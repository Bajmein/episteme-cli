---
name: python-native-deploy
description: "Cruzar a código nativo y desplegar: C-API de 3.14/3.15 (abi3t, PyModExport), PyO3 desde Python con maturin y uv, ctypes/cffi, zero-copy, wheels manylinux en CI, Dockerfile multi-etapa con uv. No cubre PyO3 en sí (rust-interop) ni publicación pura (python-architecture)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
  - "**/Dockerfile*"
  - "**/*.c"
---

# python-native-deploy

Cuándo cruzar la frontera nativa (C-API, PyO3/Rust, ctypes, cffi, Arrow) y cómo empaquetar wheels y contenedores de producción.
Alcance: el lado Python de la extensión y su despliegue; el código Rust de los bindings es de `rust-interop`.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

Formato: disparador → acción → motivo [versión mínima].

- **R-46** Quieres reescribir un algoritmo caliente en C o Rust → antes mide (perfilador), vectoriza con Polars/Arrow/NumPy y pasa datos por buffer protocol (`__buffer__`) o Arrow PyCapsule, en llamadas de grano grueso por lote → cada cruce Python↔nativo paga conversión de tipos y cambio de estado de hilo; 10 millones de cruces para sumar dos enteros pierden contra Python puro.
- **R-47** Escribes o modernizas una extensión C-API [≥3.15] → usa `PyModExport_*` (PEP 793), `PySlot` (PEP 820), `abi3t` (PEP 803), `PyBytesWriter` (PEP 782) y `PyInterpreterGuard` (PEP 788); evita `PyGILState_Ensure`/`Release` y el acceso a campos de `PyObject` → ABI estable compatible con free-threading y seguridad ante la finalización del intérprete.
- **R-48** Construyes una extensión con PyO3 + maturin → separa el núcleo Rust puro de los bindings; sin `unwrap()` en `#[pyfunction]`; libera el GIL con `py.detach()`; quita la feature `extension-module`; audita `gil_used` (por defecto `false`; pon `true` si hay estado compartido sin sincronizar); declara `[tool.uv] cache-keys` y entrega `.pyi` + `py.typed` → evita `PanicException` (hereda de `BaseException`, escapa de `except Exception`), GIL retenido, wheels cacheados viejos y carreras en `3.15t`.
- **R-49** Distribuyes wheels nativos → matriz `manylinux`/`musllinux`/macOS/Windows con `maturin-action` (extensiones C/C++/Cython: `cibuildwheel`); prueba el wheel en `python3.15t` con `PYTHON_GIL=0` y comprueba `sys._is_gil_enabled() is False`; publica por OIDC con PEP 740/770 → verifica ABI y free-threading real antes de publicar artefactos inmutables.
- **R-50** Construyes una imagen Docker/OCI con uv → multi-etapa; `uv sync --frozen --no-dev --no-editable --compile-bytecode`; usuario no-root; que funcione con `--read-only`; `PYTHONFAULTHANDLER=1`; `ENTRYPOINT` en exec form → menos superficie y tamaño, trazas ante fallos nativos y `SIGTERM` que llega al PID 1.

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| ETL o analítica tabular sobre millones de filas | Polars `LazyFrame` + Arrow PyCapsule | Motor columnar nativo sin mantener extensión propia |
| Algoritmo CPU-bound propio, parser binario, validador crítico | PyO3 + Rust + maturin | Seguridad de memoria, `py.detach`, free-threading nativo |
| Envolver una librería C con cabeceras `.h` | `cffi` modo API (o `bindgen` + PyO3) | Verifica tipos contra las cabeceras reales |
| Llamada puntual a una librería del SO sin compilar nada | `ctypes` con `argtypes` y `restype` | Stdlib; sin contrato explícito corrompe la ABI en silencio |
| Código científico legado con NumPy | Cython | Migración gradual; disciplina `nogil` manual |
| Mover arrays o buffers sin copiar | `memoryview` / `__buffer__`, PyCapsule Arrow, DLPack | Cero copias en RAM/VRAM |
| Wheel para CPython estándar [≥3.14] | `abi3-py314` + `manylinux: auto` | Un wheel por plataforma, no por versión menor |
| Wheel free-threaded [≥3.15] | `abi3t-py315` (PEP 803) | ABI estable opaca sin GIL; `3.14t` exige un wheel `cp314t` propio |
| Servicio Python en contenedor | Dockerfile multi-etapa con uv + servidor ASGI en exec form | Imagen mínima, arranque rápido, apagado limpio |

## Gotchas

- Sin `cache-keys` (`src/**/*.rs`, `Cargo.toml`, `Cargo.lock`) uv reutiliza el wheel cacheado tras editar Rust y los tests prueban el binario viejo.
- La feature `extension-module` sobra desde maturin 1.9.4 (maturin define `PYO3_BUILD_EXTENSION_MODULE`): quítala. El detalle del crate es de `rust-interop`.
- Un `#[pyfunction]` sin `py.detach` bloquea el resto de hilos con GIL y paraliza `asyncio` si se llama vía `to_thread()`. Dentro del cierre no entra un `Bound<'py, T>`; un `Py<T>` sí, y el `&[u8]` de un `bytes` se captura sin copiar. `bytearray` y `memoryview` no se aceptan como `&[u8]`: para ellos, `PyBuffer<u8>` (ver `rust-interop`).
- `unwrap()` en la frontera: el `panic` llega como `pyo3_runtime.PanicException`, que hereda de `BaseException` y escapa de `except Exception`.
- `memoryview` vivo sobre un `bytearray`: `append`/`extend`/`clear` lanza `BufferError`. Usa `with memoryview(buf) as view:`.
- Slicing de `bytes` en bucle (`rest = rest[n:]`) copia todo el resto cada vuelta: O(n²). Usa vistas.
- Un módulo C sin `Py_MOD_GIL_NOT_USED` reactiva el GIL al importarse en `3.14t`/`3.15t`. Para subintérpretes: `Py_mod_multiple_interpreters = Py_MOD_PER_INTERPRETER_GIL_SUPPORTED`, estado solo en `PyModule_GetState()`, y secciones críticas o `PyMutex` en lugar de fiarse del GIL.
- ctypes sin `restype` lee el retorno como `int` de C (un `double` 2.0 sale como `1`); sin `argtypes` rechaza floats (`ArgumentError`) y trunca enteros y punteros de 64 bits a 32. Fija ambos siempre.
- `CMD granian ...` en shell form arranca `/bin/sh -c` como PID 1: no propaga `SIGTERM`, Kubernetes mata con `SIGKILL` y corta peticiones en vuelo.
- Los hilos C externos que llaman a Python deben tomar un `PyInterpreterGuard` [≥3.15]; un guard ausente da use-after-free al cerrar el intérprete.
- En el Dockerfile, la capa de dependencias usa `--no-install-project`, y `--compile-bytecode` puede ir como flag o como `UV_COMPILE_BYTECODE=1`: ambos cumplen CR-DEP-01 y CR-DEP-02.
- No uses `PYTHONOPTIMIZE=1` (`-O`) sin auditar que nada dependa de `assert`.
- Para `3.14t` no hay `abi3t`: compila `cp314t` por separado; el wheel `abi3` no sirve en builds free-threaded.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-NAT-01 | CRITICAL | `cargo clippy --lib -- -D warnings -D clippy::unwrap_used -D clippy::expect_used`; revisión manual de `py.detach` | `unwrap()`/`expect()` sobre entradas externas en un `#[pyfunction]`, o cómputo largo en Rust sin `py.detach()` |
| CR-NAT-02 | CRITICAL | `rg -n 'extension-module' Cargo.toml pyproject.toml`; revisión manual del estado mutable y `gil_used` en `lib.rs` | aparece la feature `pyo3/extension-module`, o hay estado mutable sin sincronizar sin `#[pymodule(gil_used = true)]` |
| CR-NAT-03 | WARNING | `rg --files-without-match 'cache-keys' pyproject.toml`; `rg --files -g '*.pyi' -g py.typed`; revisión manual del CI | híbrido PyO3 sin `[tool.uv] cache-keys`, sin `.pyi`/`py.typed`, o sin probar el wheel bajo `python3.15t` con `PYTHON_GIL=0` |
| CR-NAT-04 | WARNING | `rg -n 'PyGILState_Ensure\|ob_refcnt\|Py_REFCNT' --glob '*.c'`; revisión manual de la inicialización | extensión C nueva para [≥3.15] con `PyGILState_Ensure`, acceso directo a campos de `PyObject` o inicialización legacy en vez de `PyModExport_*`/`PySlot`/`abi3t` |
| CR-DEP-01 | CRITICAL | `rg --files-without-match '^USER\s+[^0\s]' Dockerfile*`; `rg -n '^(CMD\|ENTRYPOINT)\s+[^\[\s]' Dockerfile*`; `docker run --rm --read-only --entrypoint id <imagen> -u` | corre como `root`, `CMD`/`ENTRYPOINT` en shell form, o `uv sync` sin `--frozen --no-dev --no-editable` |
| CR-DEP-02 | WARNING | `rg --files-without-match 'PYTHONFAULTHANDLER=1' Dockerfile*`; `rg -c '^FROM ' Dockerfile*` (al menos 2); `rg -l 'compile-bytecode\|UV_COMPILE_BYTECODE' Dockerfile*` | falta `PYTHONFAULTHANDLER=1`, `--compile-bytecode` o el build multi-etapa (compiladores o caché de uv en la imagen final) |

Verificación recomendada, de barata a cara:

1. Núcleo Rust: `cargo clippy --lib -- -D warnings -D clippy::unwrap_used -D clippy::expect_used && cargo test`.
2. Frontera Python: `uv run maturin develop --uv && uv run pytest && uv run ty check`.
3. Free-threading: importa el módulo con `python3.15t` y `PYTHON_GIL=0`; `sys._is_gil_enabled()` debe dar `False`.
4. Imagen: `docker run --rm --read-only --entrypoint id <imagen> -u` no debe devolver `0`.

Un CRITICAL bloquea el merge; un WARNING exige corrección o justificación escrita.

## Referencias

- [references/c-api-y-zero-copy.md](references/c-api-y-zero-copy.md): abrir al escribir una extensión C para 3.14/3.15, elegir entre ctypes/cffi/Cython, o pasar buffers y tablas sin copiar.
- [references/pyo3-maturin.md](references/pyo3-maturin.md): abrir al montar o revisar un proyecto híbrido Python + Rust (layout, `Cargo.toml`, `pyproject.toml`, stubs, ABI, verificación en `3.15t`).
- [references/wheels-y-contenedores.md](references/wheels-y-contenedores.md): abrir al armar el workflow de wheels, la publicación OIDC o el Dockerfile de producción.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅ (buffer, ctypes, Dockerfile). El workflow de wheels está en `wheels-y-contenedores.md`.

## Skills hermanas

- `rust-interop`: el código Rust de PyO3, maturin, WASM y cross-compilation.
- `python-architecture`: layout, `pyproject`, uv y publicación de paquetes puros.
- `python-concurrency`: free-threading, subintérpretes y asyncio.
- `python-testing`: perfilado previo, pytest y CI.
