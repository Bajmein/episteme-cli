# Ejemplos de concurrencia

Snippets verificados en Python 3.15.0 (uv, diciembre de 2026) salvo los marcados. Cada bloque abre con `# <archivo>.py`. Los ❌ muestran el defecto; los ✅ son el patrón a copiar.

## asyncio: TaskGroup frente a gather

```python
# gather_unsafe.py (❌)
import asyncio


async def critical_task() -> None:
    await asyncio.sleep(0.05)
    raise RuntimeError("fatal")


async def secondary_task() -> None:
    try:
        await asyncio.sleep(5.0)
    except asyncio.CancelledError:
        raise  # sin limpieza real: ruido (ruff TRY203)


async def orchestrate_unsafe() -> None:
    try:
        await asyncio.gather(critical_task(), secondary_task())
    except RuntimeError:
        pass  # secondary_task sigue viva y sin supervisión
```

```python
# taskgroup_structured.py (✅)
import asyncio
import logging

logger = logging.getLogger("orchestrator")


async def critical_task() -> None:
    await asyncio.sleep(0.05)
    raise RuntimeError("fatal")


async def secondary_task() -> None:
    await asyncio.sleep(5.0)  # el grupo la cancela solo


async def orchestrate_structured() -> None:
    try:
        async with asyncio.TaskGroup() as tg:
            tg.create_task(critical_task(), name="critical")
            tg.create_task(secondary_task(), name="secondary")
    except* RuntimeError as exc_group:
        for err in exc_group.exceptions:
            logger.error("task failed: %s", err)
```

## asyncio: pipeline acotado, aclosing y timeout

Productor y workers con `Queue(maxsize)` + `Semaphore`, generador cerrado con `aclosing()` y plazo global con `asyncio.timeout()`.

```python
# async_pipeline.py
import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator, Sequence

logger = logging.getLogger("async_pipeline")


async def stream_segments(
    items: Sequence[tuple[str, float]],
) -> AsyncGenerator[tuple[str, float]]:
    try:
        for segment_id, delay in items:
            await asyncio.sleep(0.005)
            yield segment_id, delay
    finally:
        logger.debug("stream closed")


async def process_segment(segment_id: str, delay: float) -> str:
    await asyncio.sleep(delay)
    if delay > 1.5:
        raise TimeoutError(f"segment {segment_id} too slow")
    return f"Result::{segment_id}"


async def run_bounded_pipeline(
    batch: Sequence[tuple[str, float]],
    *,
    max_concurrency: int = 3,
    queue_capacity: int = 8,
    global_timeout: float = 2.0,
) -> list[str]:
    work_queue: asyncio.Queue[tuple[str, float] | None] = asyncio.Queue(
        maxsize=queue_capacity
    )
    limiter = asyncio.Semaphore(max_concurrency)
    results: list[str] = []

    async def producer() -> None:
        async with contextlib.aclosing(stream_segments(batch)) as segments:
            async for item in segments:
                await work_queue.put(item)  # suspende si la cola está llena
        for _ in range(max_concurrency):
            await work_queue.put(None)  # centinela por worker

    async def worker() -> None:
        while True:
            item = await work_queue.get()
            try:
                if item is None:
                    return
                async with limiter:
                    results.append(await process_segment(*item))
            finally:
                work_queue.task_done()

    async with asyncio.timeout(global_timeout):
        async with asyncio.TaskGroup() as tg:
            tg.create_task(producer(), name="producer")
            for idx in range(max_concurrency):
                tg.create_task(worker(), name=f"worker-{idx}")
    return sorted(results)


if __name__ == "__main__":
    batch = [(f"s{i}", 0.01) for i in range(20)]
    out = asyncio.run(run_bounded_pipeline(batch))
    assert len(out) == 20, out
    print("ok", len(out))
```

## asyncio: apagado ordenado con SIGTERM

```python
# graceful_shutdown.py
import asyncio
import contextlib
import logging
import signal
import sys

logger = logging.getLogger("shutdown")


async def run_with_graceful_shutdown(drain_seconds: float = 1.0) -> int:
    stop_event = asyncio.Event()
    queue: asyncio.Queue[int] = asyncio.Queue(maxsize=8)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # Windows
            loop.add_signal_handler(sig, stop_event.set)

    done = 0

    async def producer() -> None:  # deja de aceptar trabajo al parar
        n = 0
        while not stop_event.is_set():
            await queue.put(n)
            n += 1
            await asyncio.sleep(0.005)

    async def consumer() -> None:
        nonlocal done
        try:
            while True:
                await queue.get()
                try:
                    await asyncio.sleep(0.01)
                    done += 1
                finally:
                    queue.task_done()
        except asyncio.CancelledError:
            logger.info("consumer cancelled")  # limpieza real, y se relanza
            raise

    async with asyncio.TaskGroup() as tg:
        producer_task = tg.create_task(producer(), name="producer")
        consumer_task = tg.create_task(consumer(), name="consumer")
        await asyncio.sleep(0.05)
        stop_event.set()  # en producción lo dispara SIGTERM
        await producer_task
        try:
            async with asyncio.timeout(drain_seconds):
                await queue.join()  # drena lo que vuela
        except TimeoutError:
            logger.warning("drain deadline hit; %d items dropped", queue.qsize())
        if sys.version_info >= (3, 15):
            tg.cancel()  # el async with sale sin CancelledError
        else:
            consumer_task.cancel()
    return done


if __name__ == "__main__":
    assert asyncio.run(run_with_graceful_shutdown()) > 0
    # plazo vencido: queda trabajo en la cola, se descarta y el grupo cierra igual
    asyncio.run(run_with_graceful_shutdown(drain_seconds=0.001))
    print("ok")
```

Al vencer el plazo, `asyncio.timeout` cancela el `join()` y lanza `TimeoutError`: registra lo descartado y cancela al consumidor.

## asyncio: bloqueo del bucle

```python
# blocking_loop.py (❌)
import asyncio
import time


async def bad() -> None:
    time.sleep(1)  # congela todas las tareas (ruff ASYNC251); usa await asyncio.to_thread(...)
```

## Subintérpretes: pool y colas

El callable vive en un módulo importable y puro de nivel superior: el pool lo envía por referencia (módulo y nombre). Un callable definido en el propio script lanzador también funcionó (3.14 y 3.15), pero un módulo que el subintérprete no encuentra o no puede importar falla (ver Gotchas).

```python
# workers/cpu_worker.py
import math


def compute_partial_isqrt_sum(bounds: tuple[int, int]) -> int:
    start, end = bounds
    total = 0
    for value in range(start, end):  # no uses una expresión generadora (ver Gotchas)
        total += math.isqrt(value)
    return total
```

```python
# subinterpreters_demo.py
from concurrent import interpreters
from concurrent.futures import InterpreterPoolExecutor  # no está en concurrent.interpreters

from workers.cpu_worker import compute_partial_isqrt_sum


def run_parallel_subinterpreters() -> int:
    partitions = [(1, 500_000), (500_000, 1_000_000), (1_000_000, 1_500_000)]
    with InterpreterPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(compute_partial_isqrt_sum, p) for p in partitions]
        return sum(f.result() for f in futures)


def exchange_via_interpreter_queue(raw_payload: bytes) -> tuple[str, int]:
    if not interpreters.is_shareable(raw_payload):
        raise TypeError("payload must be shareable")
    in_queue = interpreters.create_queue(maxsize=4)
    out_queue = interpreters.create_queue(maxsize=4)
    in_queue.put(raw_payload)

    sub = interpreters.create()
    try:
        sub.prepare_main(in_q=in_queue, out_q=out_queue)
        sub.exec(
            "raw = in_q.get()\n"
            "parts = raw.decode('utf-8').split(':')\n"
            "out_q.put((':'.join(reversed(parts)), len(parts)))\n"
        )
        result = out_queue.get(timeout=5)
    finally:
        sub.close()
    if not (isinstance(result, tuple) and len(result) == 2):
        raise TypeError(f"unexpected payload: {result!r}")
    return result[0], result[1]


if __name__ == "__main__":
    print(run_parallel_subinterpreters())
    print(exchange_via_interpreter_queue(b"a:b:c"))
    assert not interpreters.is_shareable([1, 2])  # lista mutable: no es shareable
```

## Free-threading: introspección y carrera compuesta

```python
# runtime_info.py
import sys
import sysconfig


def inspect_threading_runtime() -> dict[str, bool | str]:
    gil_enabled = sys._is_gil_enabled() if hasattr(sys, "_is_gil_enabled") else True
    abi_info = getattr(sys, "abi_info", None)  # >=3.15
    if abi_info is not None:
        free_threaded = bool(abi_info.free_threaded)
    else:  # >=3.14
        free_threaded = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))
    return {
        "python": sys.version.split()[0],
        "gil_enabled": gil_enabled,
        "free_threaded_build": free_threaded,
        "context_aware_warnings": bool(sys.flags.context_aware_warnings),
    }


if __name__ == "__main__":
    print(inspect_threading_runtime())
```

```python
# ft_counter.py: sin sys.flags especial; la carrera solo se ve en 3.15t
import threading
from collections import defaultdict

counters: defaultdict[str, int] = defaultdict(int)
lock = threading.Lock()


def bump_unsafe(key: str, n: int) -> None:
    for _ in range(n):
        counters[key] += 1  # ❌ read-modify-write: pierde incrementos sin GIL


def bump_safe(key: str, n: int) -> None:
    for _ in range(n):
        with lock:  # ✅
            counters[key] += 1


if __name__ == "__main__":
    barrier = threading.Barrier(4)

    def run() -> None:
        barrier.wait()  # maximiza la contención en CI
        bump_safe("k", 50_000)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert counters["k"] == 200_000, counters
    print("ok")
```

## multiprocessing: forkserver

```python
# fork_unsafe.py (❌)
import threading
from multiprocessing import Process

shared_state: dict[str, int] = {"counter": 100}
global_lock = threading.Lock()


def unsafe_worker() -> None:
    # forkserver (defecto en Linux >=3.14) re-importa __main__: imprime 100, no 999.
    # Con fork y otro hilo reteniendo un lock, el hijo se bloquea para siempre.
    print(shared_state["counter"])


def launch_unsafe() -> None:
    shared_state["counter"] = 999  # el hijo no lo hereda
    thread = threading.Thread(target=global_lock.acquire, daemon=True)
    thread.start()
    proc = Process(target=unsafe_worker)
    proc.start()
    proc.join()


if __name__ == "__main__":
    launch_unsafe()
```

```python
# fork_safe.py (✅)
from multiprocessing import Queue, get_context
from typing import Final


def safe_worker(params: dict[str, int], out_queue: Queue[int]) -> None:
    out_queue.put(params.get("counter", 0) * 2)  # nivel superior, picklable


def launch_safe() -> int:
    ctx = get_context("forkserver")
    out_queue: Queue[int] = ctx.Queue()
    payload: Final[dict[str, int]] = {"counter": 100}
    proc = ctx.Process(target=safe_worker, args=(payload, out_queue))
    proc.start()
    result = out_queue.get(timeout=5.0)
    proc.join(timeout=2.0)
    return result


if __name__ == "__main__":  # obligatorio también en Linux >=3.14
    print(launch_safe())
```
