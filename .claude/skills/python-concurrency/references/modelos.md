# Modelos de ejecución: hilos, free-threading, subintérpretes, procesos

Código completo en [ejemplos.md](ejemplos.md). Verificado en diciembre de 2026 con Python 3.14.x y 3.15.0 (el build `3.15t` no se instaló: sus ejemplos solo se compilaron).

## Los cinco modelos

| Modelo | Carga | Primitiva | Memoria | Comunicación | Aislamiento de fallos |
|---|---|---|---|---|---|
| Cooperativo | E/S masiva no bloqueante | `asyncio.TaskGroup` | un hilo, estado compartido | despreciable | nulo (un bloqueo detiene el bucle) |
| Hilos con GIL | E/S bloqueante, C que libera el GIL | `threading`, `ThreadPoolExecutor` | compartida | referencias directas | nulo |
| Free-threading (`3.14t`/`3.15t`) | CPU con estructuras compartidas | los mismos hilos | compartida, sin GIL | referencias directas (ojo a la caché) | nulo (un segfault en C tumba el proceso) |
| Subintérpretes (≥3.14, PEP 734) | CPU con estado particionado | `InterpreterPoolExecutor`, `concurrent.interpreters` | mismo proceso; GIL, GC y módulos por intérprete | medio: tipos shareable o `pickle` | alto en Python, medio ante fallos en extensiones C |
| Multiproceso | CPU pesada, extensiones C inseguras, tareas no confiables | `ProcessPoolExecutor`, `multiprocessing` | espacios separados | alto: IPC y serialización | total |

Medir antes de elegir: `python -m profiling.sampling run|attach --mode wall|cpu|gil` (3.15) dice si el cuello es E/S, CPU o contención del GIL.

## Free-threading (PEP 703 / PEP 779)

Soporte oficial de Fase II desde 3.14 (ya no experimental). El instalador oficial de macOS trae `python3.15t` por defecto en 3.15. Sobrecoste monohilo frente al build estándar: 5 a 15 %. El JIT experimental no existe en builds `t`.

- **Atomicidad**: `dict`, `list` y `set` se protegen con locks por contenedor para no corromper memoria, pero `counters[k] += 1` o `if k not in cache: cache[k] = ...` siguen siendo carreras. Usa `threading.Lock`.
- **Rebote de caché**: muchos hilos tocando el mismo objeto caliente contienden por su contador de referencias. Particiona datos o usa buffers inmutables (`memoryview`).
- **Detectar el build**: `sys.abi_info.free_threaded` (≥3.15) o `sysconfig.get_config_var("Py_GIL_DISABLED")` (≥3.14).
- **Detectar el GIL en ejecución**: `sys._is_gil_enabled()`. Importar una extensión C que no declare `Py_MOD_GIL_NOT_USED` reactiva el GIL en silencio; `PYTHON_GIL=0` lo fuerza apagado (bajo tu riesgo).
- **Warnings**: `-X context_aware_warnings=1` (o `PYTHON_CONTEXT_AWARE_WARNINGS=1`; ya activo en builds `t`) hace `warnings.catch_warnings()` seguro entre hilos con `contextvars`.
- **Extensiones**: PyO3 0.30.1 declara `gil_used = false` por defecto desde 0.28 (confirma la versión actual). La ABI estable `abi3t` (PEP 803) llega en ≥3.15 y evita recompilar wheels por versión menor.
- **Adopción**: opt-in. Verifica `sys._is_gil_enabled() is False` tras importar *todas* las dependencias, y en CI corre pruebas de contención con `threading.Barrier` bajo `PYTHON_GIL=0`.

## Subintérpretes (PEP 734, ≥3.14)

Cada uno tiene su GIL, módulos, builtins y GC, con arranque y memoria muy inferiores a un proceso.

- `from concurrent.futures import InterpreterPoolExecutor`: **no** vive en `concurrent.interpreters`.
- Bajo nivel (`concurrent.interpreters`): `create()`, `prepare_main(**kw)` (inyecta en `__main__` del subintérprete), `exec()`, `call()`, `call_in_thread()`, `create_queue(maxsize=...)`, `close()`.
- `interpreters.is_shareable(obj)`: pasan sin serializar `None`, `bool`, `int`, `float`, `str`, `bytes`, `memoryview`, tuplas de shareables y las `Queue` de intérpretes. Una `list` o `dict` mutable no.
- El callable de `submit()` viaja por referencia (módulo y nombre): ponlo en un módulo puro, de nivel superior e importable (en `PYTHONPATH` o instalado). Un callable en el script lanzador también funcionó en 3.14 y 3.15. Si el módulo no se encuentra, o importa en el nivel superior una extensión C sin inicialización multifase (p. ej. `_tracemalloc`), `future.result()` lanza `NotShareableError` ("object could not be unpickled") y su `__cause__` trae el `ModuleNotFoundError` o el `ImportError`.
- Cada subintérprete arma su `sys.path` desde el entorno: un `sys.path.insert()` en el principal no le llega.
- Dentro del callable no uses expresiones generadoras sobre globals del módulo: en 3.14 y 3.15.0 dan `NameError` (el `sum(math.isqrt(v) for ...)` falla; el bucle o la lista por comprensión funcionan). Compruébalo con un test del worker en un pool real.

## Multiprocessing: forkserver (≥3.14)

En POSIX distinto de macOS el método por defecto pasó de `fork` a `forkserver`. Un `fork()` desde un proceso multihilo clona solo el hilo que llama: los mutex que tenían otros hilos (logging, OpenSSL, sqlite3) quedan bloqueados para siempre en el hijo. `forkserver` hace el `fork` desde un proceso semilla monohilo.

Consecuencias en todo código ≥3.14:

- Protege la entrada con `if __name__ == "__main__":`, también en Linux.
- `target` y argumentos: funciones y clases de nivel superior, picklables. Lambdas y closures fallan.
- No heredes globals mutados en el padre ni sockets, pools SQL o archivos abiertos: pasa parámetros explícitos y abre los clientes dentro del hijo.
- Fija el contexto explícito (`get_context("forkserver")`) en bibliotecas; así el comportamiento no depende del SO ni de la versión.
- Hacia el padre solo es seguro lo que cruza como `pickle`; para volúmenes grandes usa `multiprocessing.shared_memory`.
