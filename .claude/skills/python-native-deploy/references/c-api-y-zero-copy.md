# C-API moderno, mecanismos de extensión y zero-copy

Verificado en diciembre de 2026 contra Python 3.14.11 y 3.15.x; confirma las versiones actuales antes de fijarlas.

## Escalera antes de escribir C a mano

1. Vectorizar o delegar a motores existentes (Polars, PyArrow, DuckDB, NumPy, pydantic-core, orjson, msgspec): un bucle por filas sustituido por una expresión nativa suele ganar 20-100x sin compilación propia.
2. Evaluar la frontera: el cruce cuesta conversión de tipos y `attach`/`detach` de hilo. Pasa un buffer o un bloque completo una sola vez.
3. Elegir mecanismo:

| Tecnología | Seguridad de memoria | Free-threading | Cuándo |
|---|---|---|---|
| Arrow / Polars / NumPy | Alta (motores auditados) | Alta | ETL, analítica, álgebra |
| PyO3 + Rust (maturin) | Muy alta (borrow checker) | Nativa | Opción por defecto para extensiones nuevas |
| Cython | Media (punteros C, `nogil` manual) | Soportada desde Cython 3.1 con disciplina estricta | Código científico legado |
| cffi (modo API) | Media (lee cabeceras reales) | Manual | Envolver una librería C existente |
| ctypes | Baja (ABI manual sin cabeceras) | Manual (libera el GIL al llamar) | Llamadas puntuales a librerías del SO |

## C-API en 3.14/3.15

El C-API clásico accede a campos internos de `PyObject` (`ob_refcnt`), lo que impide cambiar el modelo de memoria sin romper wheels. Cinco PEPs lo modernizan para free-threading y subintérpretes.

- **`abi3t`, Stable ABI free-threaded [≥3.15, PEP 803].** `abi3` no sirve en builds `Py_GIL_DISABLED`: el layout de `PyObject` cambia con el conteo de referencias sesgado. `abi3t` hace `PyObject` opaco y añade la etiqueta de wheel `abi3t`: una compilación sirve en `3.15t` y en futuras `3.xt`. El mismo fuente puede compilarse para `abi3` (GIL) y para `abi3t`. Lo soportan maturin, meson-python y scikit-build-core.
- **`PyModExport_*` [≥3.15, PEP 793].** Punto de entrada que exporta el módulo como tabla de slots (`PyModuleDef_Slot`); elimina el `PyModuleDef` estático, incompatible con `abi3t`, y simplifica la inicialización multifase.
- **`PySlot` [≥3.15, PEP 820].** Unifica los slots de tipos y módulos en una interfaz extensible. Se complementa con `PyObject_GetTypeData()` (PEP 697), obligatorio en `abi3t` para guardar estado nativo en subtipos opacos.
- **`PyBytesWriter` [≥3.15, PEP 782].** Construye `bytes` en una pasada sin exponer buffers incompletos; depreca el patrón `PyBytes_FromStringAndSize(NULL, n)` + `_PyBytes_Resize()`. También llega `PyTuple_FromArray()`.
- **`PyInterpreterGuard`, `PyInterpreterView`, `PyThreadState_Ensure*` [≥3.15, PEP 788].** Evitan use-after-free cuando hilos C externos o callbacks asíncronos corren mientras el intérprete se cierra; deprecan suavemente `PyGILState_Ensure`/`Release`.

### Contrato de hilos y subintérpretes en C

- Declara el slot `Py_MOD_GIL` con `Py_MOD_GIL_NOT_USED`; si no, CPython reactiva el GIL al importar la extensión en `3.14t`/`3.15t`.
- Declara `Py_mod_multiple_interpreters = Py_MOD_PER_INTERPRETER_GIL_SUPPORTED` con inicialización multifase y cero estado global mutable en C: todo en `PyModule_GetState()`, para que funcione en `InterpreterPoolExecutor`.
- Protege el estado por objeto con `Py_BEGIN_CRITICAL_SECTION`/`Py_END_CRITICAL_SECTION` o con `PyMutex`; nunca supongas la exclusión mutua implícita del GIL.

## ctypes y cffi

- ctypes: fija siempre `fn.argtypes` y `fn.restype`. Sin `argtypes` rechaza los floats (`ArgumentError`) y trunca enteros y punteros de 64 bits a 32; sin `restype` lee el retorno como `int` (corrupción de ABI silenciosa). Ejemplo ❌/✅ en `ejemplos.md`.
- cffi en modo API compila contra las cabeceras reales: es el paso intermedio cuando hay una `.h` y no quieres escribir Rust.
- Para una frontera compleja (estructuras, callbacks, ciclos de vida), PyO3 antes que ctypes.

## Zero-copy

- **Buffer protocol (PEP 688) [≥3.12].** `__buffer__(self, flags) -> memoryview` y `__release_buffer__` permiten que cualquier clase exponga memoria; se tipa con `collections.abc.Buffer`. `view[a:b]` es una vista O(1), no una copia. `memoryview` cubre `bytes`, `bytearray`, `array.array`, `mmap` y NumPy; en Rust, `&[u8]` de PyO3 solo acepta `bytes`, y para el resto de buffers hace falta `PyBuffer<u8>`. Cierra la vista con `with memoryview(buf) as view:` antes de redimensionar el `bytearray`.
- **Arrow PyCapsule Interface** (`__arrow_c_schema__`, `__arrow_c_array__`, `__arrow_c_stream__`): intercambio tabular zero-copy entre Polars, PyArrow, DuckDB, nanoarrow, pandas y extensiones Rust (`arro3`, `arrow-rs`) sin enlazar `libarrow` ni exigir `pyarrow`.
- **DLPack** (`__dlpack__`, `__dlpack_device__`): tensores en CPU o GPU entre NumPy, PyTorch, JAX y CuPy, sin pasar por la RAM del host.
- Con Polars mantén los datos en el motor (`LazyFrame`: predicate y projection pushdown, ejecución paralela). Para pasarlos a DuckDB o a una extensión propia, entrega el objeto por PyCapsule (`pl.from_arrow(obj)`, `df.__arrow_c_stream__()`), no con `to_dicts()`.
- Memoryview multidimensional con slicing zero-copy y asignación directa es [3.16 alpha]: no lo uses en producción.

Versiones de paquetes de la fecha de verificación: Polars 2.2.0.
