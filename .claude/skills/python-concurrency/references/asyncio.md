# asyncio: concurrencia estructurada

Código completo en [ejemplos.md](ejemplos.md). Verificado en diciembre de 2026 con Python 3.15.0; `anyio 4.16.0` (confirma la versión actual antes de fijarla).

## Invariante

Toda bifurcación concurrente se cierra en el mismo bloque léxico en que nace. `create_task()` suelto y `gather()` rompen el contrato: dejan tareas huérfanas, pierden excepciones si nadie consulta el `Task` y dejan subtareas vivas cuando una rama falla.

## TaskGroup

- `async with asyncio.TaskGroup() as tg:` espera a todas las subtareas. Si una falla, cancela al resto, espera su limpieza y propaga un `ExceptionGroup`: captúralo con `except*`.
- Si necesitas una referencia, guarda el `Task` que devuelve `tg.create_task(...)`. Fuera de un grupo, retén la referencia (conjunto o atributo): el bucle solo guarda referencias débiles y la tarea puede recolectarse a mitad.
- `TaskGroup.cancel()` (≥3.15): cancela el grupo entero, también el cuerpo del bloque, de forma idempotente, y el `async with` sale **sin** `CancelledError` hacia el llamador. Puede llamarse antes de entrar al contexto, desde otra tarea. En 3.14 cancela las tareas una a una.
- Una tarea cancelada dentro del grupo no aborta a las demás; una excepción que no es `CancelledError`, sí.

## Cancelación

- `CancelledError` hereda de `BaseException`. No lo captures con `except BaseException:` sin relanzarlo.
- `except asyncio.CancelledError: raise` sin limpieza es código muerto (ruff `TRY203`). Captúralo solo para drenar buffers, liberar recursos o registrar telemetría, y relánzalo.
- No hagas `await` largos dentro de ese `except`/`finally`: en asyncio la cancelación se entrega una vez, así que corren, pero un segundo `cancel()` (del timeout o del grupo) los interrumpe; en anyio y trio se reentrega en cada `await` mientras el scope siga cancelado. Para limpieza que debe acabar, `asyncio.timeout()` acotado o `asyncio.shield()`.

## Plazos

`asyncio.timeout(seg)` / `timeout_at(when)` delimitan un bloque completo con un solo temporizador. Sustituyen a `wait_for()`, que envuelve una sola corrutina y tiene carreras de cancelación al componer. El `TimeoutError` sale del `async with timeout`, no de dentro. Con `httpx` y similares, pon además el timeout propio del cliente.

## Contrapresión

Una tarea por mensaje entrante, sin límite, convierte un pico en OOM o en sockets agotados.

- `Semaphore(n)`: acota concurrencia hacia una API o una BD.
- `Queue(maxsize=N)`: `put()` suspende al productor cuando se llena. Cierra los consumidores con un centinela por worker (patrón en ejemplos.md) o con `queue.shutdown()` (≥3.13).
- No crees el `Semaphore` ni la `Queue` a nivel de módulo si cambian de bucle (tests con varios `asyncio.run`).

## Generadores asíncronos

Un `break` o una excepción en `async for` no ejecuta el `finally` del generador hasta que lo recoge el GC, quizá con el bucle ya cerrado. Envuelve: `async with contextlib.aclosing(stream) as items: async for x in items: ...`.

## Apagado ordenado

1. `loop.add_signal_handler(signal.SIGTERM, stop_event.set)` (POSIX; en Windows lanza `NotImplementedError`: suprímelo). El orquestador manda `SIGTERM` y luego `SIGKILL`.
2. Deja de aceptar trabajo nuevo.
3. Drena lo que vuela bajo `asyncio.timeout(drain_seconds)`.
4. Cancela lo restante (`tg.cancel()` en ≥3.15, `task.cancel()` en 3.14).

## Bucle bloqueado

`time.sleep`, `requests`, drivers SQL síncronos, `open()` grande o hashing pesado congelan todas las tareas. Deriva a `await asyncio.to_thread(fn, ...)`, o a `InterpreterPoolExecutor` / `ProcessPoolExecutor` si es CPU. `to_thread` hereda el `contextvars` actual. Audita con `uv run ruff check --select ASYNC`.

Las políticas de bucle (`set_event_loop_policy`, `get_event_loop_policy`) están deprecadas desde 3.14 y se eliminan en 3.16 (emiten `DeprecationWarning`): usa `asyncio.run()` o `asyncio.Runner(loop_factory=...)`. `uvloop` se inyecta con `Runner(loop_factory=uvloop.new_event_loop)`.

## Introspección (≥3.14)

- Proceso vivo, sin tocar el código: `python -m asyncio ps <PID>` y `python -m asyncio pstree <PID>`.
- Programático: `asyncio.capture_call_graph()` y `asyncio.print_call_graph()`.
- Event-loop lag: mide el retraso de un `call_later` periódico, o activa `PYTHONASYNCIODEBUG=1` en desarrollo.

## anyio

`anyio.create_task_group()`, `anyio.CancelScope` y `create_memory_object_stream(max_buffer_size)` dan las mismas garantías y funcionan sobre `asyncio` y `trio`. Úsalo al escribir librerías agnósticas del backend; en una aplicación solo-asyncio, `TaskGroup` basta. Ojo: en anyio la cancelación es por nivel (se reentrega mientras el scope esté cancelado), no una sola vez como en asyncio.
