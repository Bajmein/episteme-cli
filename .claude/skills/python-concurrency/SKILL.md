---
name: python-concurrency
description: "Elegir y escribir concurrencia en Python 3.14/3.15: asyncio y TaskGroup, cancelación, timeouts, backpressure, apagado con SIGTERM, free-threading (3.14t/3.15t), subintérpretes, multiprocessing y forkserver. No cubre ASGI ni httpx (python-services) ni pytest (python-testing)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---
# python-concurrency

Elección del modelo de concurrencia (asyncio, hilos, free-threading, subintérpretes, procesos) y su uso correcto en Python ≥3.14.
Concurrencia estructurada, cancelación, contrapresión, apagado ordenado y las trampas de `forkserver` y de los subintérpretes.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-31 · Elegir modelo (≥3.14 / ≥3.15).** E/S masiva: `asyncio`. CPU puro: `InterpreterPoolExecutor` (≥3.14) o procesos con `forkserver`. `3.14t`/`3.15t` solo si todas las extensiones dejan `sys._is_gil_enabled() is False`. Motivo: evita contención del GIL en CPU, procesos de más en E/S y reactivaciones silenciosas del GIL.
- **R-32 · Lanzar o cancelar tareas (≥3.14 / ≥3.15).** `asyncio.TaskGroup` (o `anyio.create_task_group()`); `TaskGroup.cancel()` en ≥3.15. Nunca `create_task()` huérfano, nunca tragar `CancelledError`, nunca políticas de bucle legacy (se eliminan en 3.16). Motivo: sin fugas de tareas ni bloqueos al cancelar.
- **R-33 · Código bloqueante o fan-out dentro de asyncio.** I/O bloqueante a `asyncio.to_thread()`; CPU a `InterpreterPoolExecutor` o a procesos (hilos solo en free-threading); acota siempre con `asyncio.Semaphore` y `asyncio.Queue(maxsize=...)`. Motivo: bloquear el bucle congela todas las corrutinas; el fan-out sin límite da OOM.
- **R-34 · Red asíncrona y generadores async.** Toda espera de red bajo `asyncio.timeout()` (y timeout propio en el cliente HTTP); generadores cerrados con `contextlib.aclosing()`. Motivo: corrutinas colgadas y fugas de descriptores al interrumpir `async for`.
- **R-35 · Servicios de larga vida y contexto (≥3.14).** Apagado ordenado en `SIGTERM`/`SIGINT` con plazo de drenado acotado; contexto por petición en `contextvars.ContextVar`; `-X context_aware_warnings` bajo free-threading. Motivo: no cortar peticiones en vuelo ni contaminar entre peticiones.

Esqueleto mínimo (R-32 a R-34): grupo, plazo y límite de concurrencia.

```python
# skill_core.py
import asyncio
import contextlib
from collections.abc import AsyncGenerator


async def fetch(item: str) -> str:
    await asyncio.sleep(0.01)
    return item.upper()


async def numbers() -> AsyncGenerator[str]:
    for i in range(10):
        yield str(i)


async def fan_out(limit: int = 3, deadline: float = 5.0) -> list[str]:
    sem = asyncio.Semaphore(limit)

    async def bounded(item: str) -> str:
        async with sem:
            return await fetch(item)

    async with asyncio.timeout(deadline):  # TimeoutError sale del bloque
        async with asyncio.TaskGroup() as tg:
            tasks = []
            async with contextlib.aclosing(numbers()) as items:
                async for item in items:
                    tasks.append(tg.create_task(bounded(item)))
    return [t.result() for t in tasks]


if __name__ == "__main__":
    assert len(asyncio.run(fan_out())) == 10
```

Con entrada externa ilimitada no crees una tarea por elemento como arriba: usa el pipeline con `Queue(maxsize)` de [references/ejemplos.md](references/ejemplos.md).

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| Miles de llamadas HTTP/BD/WebSocket | `asyncio` + `TaskGroup` + `Semaphore`/`Queue(maxsize)` | poca memoria por tarea, cancelación léxica y contrapresión |
| Librería async para `asyncio` y `trio` | `anyio` (`create_task_group`, `CancelScope`) | no acopla el contrato público a un bucle |
| E/S bloqueante o C que libera el GIL | `asyncio.to_thread()` o `ThreadPoolExecutor` | sin congelar el bucle y sin coste de procesos |
| CPU con estado independiente (≥3.14) | `InterpreterPoolExecutor` | arranca más rápido que un proceso; GIL y GC aislados |
| CPU sobre estructuras grandes compartidas | `3.14t`/`3.15t` + locks | paralelismo real sin copiar ni serializar |
| Extensión C insegura, o aislar un segfault | `ProcessPoolExecutor` (`forkserver`) | aislamiento del kernel |
| No sabes si es E/S o CPU | medir con `python -m profiling.sampling run --mode wall` (≥3.15) | elegir con datos |

Por defecto, `3.15t` es opt-in: cámbialo cuando el código sea CPU-bound en Python puro o en Rust/C con `Py_MOD_GIL_NOT_USED`, `sys._is_gil_enabled()` dé `False` tras importar todo y el CI incluya tests de contención con `threading.Barrier`.

## Gotchas

- `InterpreterPoolExecutor` está en `concurrent.futures`, no en `concurrent.interpreters`. El callable viaja por referencia: ponlo en un módulo de nivel superior importable por el subintérprete. Si el módulo no se encuentra o importa una extensión C sin inicialización multifase (p. ej. `_tracemalloc`), `result()` lanza `NotShareableError` con el `ImportError` o `ModuleNotFoundError` como causa.
- En un worker de subintérprete, una expresión generadora sobre globals del módulo (`sum(math.isqrt(v) for ...)`) lanza `NameError` en 3.14 y 3.15.0; usa un bucle o una lista por comprensión.
- Un subintérprete arma su `sys.path` desde el entorno: un `sys.path.insert()` en el principal no le llega.
- Free-threading: los locks de `dict`/`list` evitan corrupción, no hacen atómico `d[k] += 1` ni `if k not in d: d[k] = ...`; sigue haciendo falta `threading.Lock`. Un objeto caliente compartido entre muchos hilos rebota líneas de caché: particiona o usa `memoryview`.
- Importar una extensión C sin `Py_MOD_GIL_NOT_USED` reactiva el GIL en 3.15t sin avisar: comprueba `sys._is_gil_enabled()` después de importar las dependencias, no antes.
- `forkserver` (defecto en Linux ≥3.14): `if __name__ == "__main__":` obligatorio, `target` de nivel superior y picklable, nada de globals mutados ni conexiones abiertas antes de crear el hijo; abre clientes dentro del worker.
- `except asyncio.CancelledError: raise` sin limpieza es ruido (ruff `TRY203`); `except BaseException:` sin relanzar rompe la cancelación.
- `asyncio.wait_for()` en corrutinas compuestas tiene carreras de cancelación: usa `asyncio.timeout()` sobre el bloque entero.
- `break` o excepción en `async for` no ejecuta el `finally` del generador hasta que lo recoge el GC, quizá con el bucle ya cerrado: `aclosing()`.
- `loop.add_signal_handler` no existe en Windows (`NotImplementedError`): suprímelo. `select.select([sys.stdin])` tampoco sirve en Windows; lee en un hilo daemon con `queue.Queue.get(timeout=...)`.
- No retengas una conexión del pool ni una transacción abierta mientras esperas una API externa: agota `max_connections` con latencia degradada. Cierra antes o usa outbox.

## Checklist

- **CR-CONC-01 · CRITICAL.** `uv run ruff check --select ASYNC` detecta `time.sleep`, `open`, `requests`/HTTP síncrono y `subprocess` dentro de `async def`; `sqlite3`, drivers SQL síncronos y cómputo pesado (hashing, parseo grande) no los detecta: revisión manual de cada `async def` buscando llamadas que no hacen `await`. Falla si queda alguno sin `asyncio.to_thread()` o pool (R-33).
- **CR-CONC-02 · CRITICAL.** Revisión de tareas async. Falla si hay `asyncio.create_task()` sin referencia retenida ni `TaskGroup`, o un `except BaseException:` / `except CancelledError:` que impide propagar la cancelación (R-32).
- **CR-CONC-03 · WARNING.** Revisión de límites async. Falla si hay fan-out sobre entrada externa sin `Semaphore` ni `Queue(maxsize=...)`, o una llamada de red sin `asyncio.timeout()` (R-33, R-34).
- **CR-CONC-04 · WARNING.** Revisión de subintérpretes y `3.15t`. Falla si `InterpreterPoolExecutor` se importa de `concurrent.interpreters`, o si se despliega en `3.14t`/`3.15t` sin verificar `sys._is_gil_enabled() is False` tras importar dependencias (R-31).
- **CR-CONC-05 · WARNING.** Revisión del ciclo de vida. Falla si un generador asíncrono no se consume con `contextlib.aclosing()`, o si un servicio no maneja `SIGTERM` con plazo de drenado acotado (R-34, R-35).

Verificación extra: `uv run ruff check --select ASYNC,B,S,T20 .`, `uv run ty check`, pruebas bajo `python3.15t` con `PYTHON_GIL=0` e inspección de tareas vivas con `python -m asyncio pstree <PID>`.

## Referencias

- [references/asyncio.md](references/asyncio.md): TaskGroup, cancelación, plazos, contrapresión, apagado e introspección; ábrelo al escribir o revisar código `async`.
- [references/modelos.md](references/modelos.md): los cinco modelos, free-threading, subintérpretes y `forkserver` con sus restricciones; ábrelo al elegir modelo o paralelizar CPU.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅ (pipeline acotado, apagado, subintérpretes, forkserver, contador con lock).

## Skills hermanas

- `python-services`: ASGI, `httpx.AsyncClient`, SQLAlchemy asíncrono, logs y trazas con `contextvars`.
- `python-testing`: pytest asíncrono, pruebas de contención, CI y perfilado.
- `python-errors-security`: `ExceptionGroup`, `except*`, subprocess y recursos.
- `python-native-deploy`: extensiones C/PyO3 y `abi3t`, wheels y contenedores con `3.15t`.
