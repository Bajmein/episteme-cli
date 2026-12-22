# Observabilidad: logs estructurados, contextvars y OpenTelemetry

Tres señales correlacionadas (logs, métricas y trazas) unidas por un identificador de contexto que se propaga solo. Versiones verificadas en diciembre de 2026: `structlog` 26.1; confirma la actual y las de los paquetes `opentelemetry-*`.

## contextvars

- A diferencia de `threading.local`, un `ContextVar` aísla cada tarea `asyncio` en el mismo hilo y se hereda al crear subtareas (`TaskGroup.create_task()`).
- `asyncio.to_thread()` copia el contexto activo. Con `ThreadPoolExecutor` directo, envuelve el envío: `executor.submit(contextvars.copy_context().run, fn, *args)`.
- Patrón: `token = var.set(valor)`; `try: ...`; `finally: var.reset(token)`.

## Logging JSON

- Un evento por línea: `ts` ISO 8601 UTC, `level`, `logger`, `event`/`message`, `request_id`, `trace_id`, `span_id` y campos de dominio.
- `structlog`: `bind_contextvars(request_id=...)` en el middleware de entrada y `clear_contextvars()` al inicio de cada petición (ver `ejemplos.md`).
- `logging` stdlib: un `Formatter` que lea el `ContextVar` (ver `ejemplos.md`).
- Llama con argumentos, no con f-strings: `logger.info("order processed order_id=%s", order_id)` o pares clave-valor en `structlog`. Evita trabajo con el nivel apagado y deja los campos consultables. Regla ruff `G` lo vigila.
- No bloquear el bucle: para alto volumen a disco o red, `QueueHandler` + `QueueListener`. En contenedores 12-Factor, JSON en una línea a `stdout`/`stderr` y el daemon del nodo recoge.
- `print()` en servicios (ruff `T201`) es un fallo: no es estructurado ni lleva contexto.

## OpenTelemetry

- Paquetes oficiales: `opentelemetry-sdk`, `opentelemetry-exporter-otlp`, `opentelemetry-instrumentation-fastapi`, `opentelemetry-instrumentation-httpx`, `opentelemetry-instrumentation-sqlalchemy`.
- Exporta por OTLP (gRPC o HTTP) a un OpenTelemetry Collector.
- Instrumenta la frontera ASGI, `httpx` y el driver de BD. La instrumentación de `httpx` inyecta `traceparent` (W3C) en las llamadas salientes; si no la usas, propaga a mano `traceparent` y `X-Request-ID`.
- Copia `trace_id` y `span_id` del span activo a cada línea de log (un procesador de `structlog` que lea `opentelemetry.trace.get_current_span().get_span_context()`), para saltar del error al árbol de spans.
- Sin verificar en esta skill: la API exacta de configuración de los instrumentadores en cada versión; consulta su documentación.

## Privacidad

- Nunca registres tokens, cabeceras `Authorization`, contraseñas, claves privadas ni PII sin enmascarar.
- Redacta en un procesador central de `structlog` (lista de claves sensibles, p. ej. `authorization`, `password`, `token`, `api_key`) o en un `logging.Filter`; no confíes en que cada llamada se acuerde.
- En CLIs y hooks los logs van a `sys.stderr` y stdout queda para la salida de máquina.
