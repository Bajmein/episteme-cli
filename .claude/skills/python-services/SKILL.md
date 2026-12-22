---
name: python-services
description: "Servicios Python en producción: FastAPI (ejemplos; alternativa Litestar) sobre granian, lifespan, cliente httpx con timeout y reintentos, SQLAlchemy async, healthz/readyz, logs JSON con structlog y contextvars, trazas OpenTelemetry. No cubre asyncio puro (python-concurrency) ni tests (python-testing)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-services

Borde HTTP/ASGI, cliente HTTP saliente, acceso a datos con SQLAlchemy y observabilidad (logs estructurados y trazas) de servicios Python.
Cada frontera (servidor, framework, cliente, BD) tiene sus propios invariantes de rendimiento y seguridad.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-36 · Consumes HTTP o BD desde un servicio ASGI.** Crea y cierra `httpx.AsyncClient` y el motor/pool de SQLAlchemy (`create_async_engine`) o `psycopg` en el `lifespan`, guárdalos en `app.state` y ciérralos en el `finally` tras el `yield`. Nunca por petición ni al importar el módulo. Motivo: reutiliza conexiones TCP/TLS y pools; evita agotar puertos y descriptores y el *handshake* en el p99. Versiones: httpx ≥0.29, SQLAlchemy ≥2.1.
- **R-37 · Configuras reintentos HTTP o el servidor ASGI de producción.** Reintenta solo operaciones idempotentes (`GET`, `HEAD`, `PUT`, `DELETE`, o `POST` con `Idempotency-Key` constante entre intentos), con backoff exponencial + jitter y solo ante errores transitorios. Sirve con `granian` (≥2.8) con workers (`--workers`) y concurrencia (`--backpressure`) explícitos y sin `--reload`; el límite de cuerpo va en el proxy o en un middleware ASGI, porque granian no lo ofrece. Motivo: evita tormentas de reintentos, efectos duplicados y memoria sin tope por payloads enormes.
- **R-38 · Instrumentas logs y trazas.** Emite JSON de una línea por evento a `stderr`/`stdout` (`structlog` ≥26.1 o `logging` con un formateador JSON), con `request_id`, `trace_id` y `span_id` vía `contextvars` y OpenTelemetry. Excluye secretos y PII. Motivo: correlación determinista entre cientos de tareas concurrentes sin exponer datos sensibles.

Patrón de R-36 (el servicio completo está en `references/ejemplos.md`):

```python
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    client = httpx.AsyncClient(
        base_url="https://payments.internal",
        timeout=httpx.Timeout(connect=3.0, read=10.0, write=5.0, pool=2.0),
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", pool_pre_ping=True)
    app.state.http_client = client
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield
    finally:
        await client.aclose()
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
```

## Decidir

| Situación | Usa | Cuándo cambiarlo |
|---|---|---|
| API general con OpenAPI | `FastAPI` + `Pydantic` v2, `ConfigDict(strict=True, extra="forbid")` en contratos propios | `Litestar` + `msgspec` si priman la latencia y el volumen JSON/MsgPack o quieres DI de clase |
| Receptor de contratos de terceros que evolucionan | `extra="ignore"` | Contratos propios: `forbid` |
| Servidor ASGI | `granian` | `uvicorn` si el equipo ya lo opera bien |
| Cliente HTTP saliente | `httpx.AsyncClient` único + `Timeout` + `raise_for_status()` | `aiohttp` solo para streaming o WebSockets de alto volumen |
| BD relacional | `SQLAlchemy` async + `psycopg` 3 | `asyncpg` si solo Postgres y latencia mínima; `sqlite3` en WAL si es embebido |
| JSON en rutas calientes | `msgspec` u `orjson` | `json` de la stdlib si no está medido como cuello |
| Logs | `structlog` JSON | `logging` stdlib + formateador JSON si no quieres dependencia |
| Volumen alto de logs a disco o red | `QueueHandler` + `QueueListener` | Contenedor 12-Factor: JSON a stdout/stderr y que el nodo recoja |
| Frontera ASGI, `httpx` y BD | paquetes oficiales `opentelemetry-instrumentation-*` + OTLP al Collector | Sin Collector: exporta directo, pero propaga igual `traceparent` |
| Proyecto sin servicio (librería, CLI, worker de colas) | Sin framework web | n/a |

## Gotchas

- `httpx` no lanza en `4xx`/`5xx`: sin `raise_for_status()` los fallos del upstream pasan en silencio. Sin `httpx.Timeout` explícito rige el defecto de 5 s, que no es una decisión tuya.
- Un `AsyncClient` por petición agota descriptores y descarta la reutilización TLS. El cliente es de la aplicación, no del handler.
- Reintenta con una sola `Idempotency-Key` generada fuera del bucle de reintentos; una clave nueva por intento anula la idempotencia.
- SQLAlchemy async: con `expire_on_commit=True` (defecto) leer un atributo tras `commit()` lanza `MissingGreenlet` (en 2.1 llega envuelto en `StatementError`, `.orig`). Usa `async_sessionmaker(engine, expire_on_commit=False)`, y fija `pool_size`, `max_overflow`, `pool_timeout`, `pool_pre_ping=True`.
- Transacción abierta durante una llamada HTTP externa: retiene una conexión del pool y, con latencia degradada, agota `max_connections`. Cierra la transacción antes o usa *outbox*.
- Migraciones (Alembic) como paso explícito de despliegue (job o init container), nunca al arrancar varias réplicas.
- `/healthz` (liveness) no toca dependencias y responde al instante; `/readyz` verifica el pool de BD con timeout de 1-2 s. Mezclarlos reinicia pods sanos cuando cae la BD.
- Errores al cliente en formato RFC 9457 (Problem Details), sin trazas internas ni mensajes de excepción.
- Límites de tamaño de cuerpo y tiempo máximo por petición: granian 2.8.10 no tiene opción para ellos (comprobado con `--help`); impónlos en el proxy o con un middleware ASGI que cuente bytes.
- `ContextVar`: restaura siempre con `var.reset(token)` en `finally`. `asyncio.to_thread()` copia el contexto; `ThreadPoolExecutor.submit` directo no: usa `contextvars.copy_context().run(...)`.
- `structlog`: `clear_contextvars()` al inicio de cada petición y `bind_contextvars(request_id=...)` en el middleware de entrada, o los campos de la petición anterior se filtran. Registra con claves, no con f-strings.
- Propaga el `request_id` en las llamadas salientes (cabecera `X-Request-ID`) y las cabeceras W3C `traceparent` entre servicios.
- Secretos: nunca registres `Authorization`, tokens, contraseñas ni PII; redáctalos en un procesador central de `structlog` o en un `logging.Filter`.
- Dinero con `Decimal` y fechas en UTC (`datetime.UTC`); `uuid.uuid7()` existe desde ≥3.14.
- En CLIs y hooks todo log va a `sys.stderr`; stdout queda para la salida de máquina.

## Checklist

- **CR-WEB-01 · CRITICAL.** Revisa rutas ASGI y de BD. Falla si hay `httpx.AsyncClient(...)` o `create_async_engine(...)` dentro de un handler por petición en vez del `lifespan`.
- **CR-WEB-02 · WARNING.** Revisa los clientes HTTP. Falla si falta `httpx.Timeout` explícito o `raise_for_status()`, o si hay reintentos sobre operaciones no idempotentes o sin backoff + jitter.
- **CR-WEB-03 · WARNING.** Revisa los modelos de borde. Falla si un contrato propio no tiene `ConfigDict(strict=True, extra="forbid")` o si un endpoint de carga no limita el tamaño del cuerpo.
- **CR-OBS-01 · WARNING.** Revisa el logging: `uv run ruff check --select T201,G .`. Falla si el servicio usa `print()` o texto plano en vez de JSON estructurado con `contextvars`, o si emite secretos o PII en campos de log.
- **CR-OBS-02 · SUGGESTION.** Revisa las trazas. Falla si `request_id`/`trace_id` no se propagan del servidor ASGI a las peticiones salientes `httpx`.
- Verificación general: `uv run ruff check --select ASYNC,B,S,T20 .` y `uv run ty check`.

## Referencias

- [references/servicios-http.md](references/servicios-http.md): ábrelo al montar o revisar el servicio: lifespan, httpx, reintentos, SQLAlchemy, probes, granian, versiones verificadas.
- [references/observabilidad.md](references/observabilidad.md): ábrelo al configurar logs JSON, `contextvars`, OpenTelemetry y redacción de secretos.
- [references/ejemplos.md](references/ejemplos.md): servicio de referencia completo, logging por tarea y contrastes ❌/✅ verificados.

## Skills hermanas

- `python-concurrency`: asyncio, `TaskGroup`, hilos, free-threading, procesos.
- `python-errors-security`: excepciones, subprocess, SQLite y secretos.
- `python-testing`: pytest, CI, cobertura y pruebas de servicios.
- `python-architecture`: layout, `pyproject.toml`, uv y publicación.
