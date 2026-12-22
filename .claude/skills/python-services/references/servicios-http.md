# Servicios HTTP/ASGI, clientes y datos

## Capas y versiones

Un servicio en producción une cuatro capas: servidor ASGI, framework, cliente HTTP saliente y acceso a datos.

Versiones verificadas en diciembre de 2026 (confirma la actual en PyPI antes de fijar):

| Capa | Elección | Alternativa | Regla crítica |
|---|---|---|---|
| Servidor ASGI | `granian` 2.8.10 (Rust; HTTP/1.1-2; ASGI, WSGI, RSGI; free-threading `3.14t`/`3.15t`) | `uvicorn` (+ `uvloop`/`httptools`) | Sin `--reload` en producción; keep-alive y concurrencia con límite |
| Framework | `FastAPI` 0.168 + `Pydantic` 2.14 | `Litestar` 2.25 (DI de clase, `msgspec`) | Pools y clientes en `lifespan` |
| Cliente HTTP | `httpx` 0.29 | `aiohttp` | Un cliente por aplicación, timeout y `limits` explícitos |
| Serialización | `msgspec` 0.21 u `orjson` 3.13 | `json` stdlib | Dinero con `Decimal`, fechas UTC |
| BD | `SQLAlchemy` 2.1 async + `psycopg` 3.3 | `asyncpg`, `sqlite3` WAL | Consultas parametrizadas; sin transacción abierta durante HTTP externo |

Fija la elección en `pyproject.toml` y el servidor ASGI en el `Dockerfile`.

## Lifespan y estado compartido

FastAPI y Litestar sustituyen los hooks `on_event("startup"/"shutdown")` por un gestor de contexto `lifespan`. Crea ahí el `httpx.AsyncClient`, el motor (`create_async_engine`) o el pool de `psycopg`, guárdalos en `app.state` y ciérralos tras el `yield`. Entrega el cliente a los handlers con una dependencia (`Depends`) que lo lea de `request.app.state`, no con un global del módulo.

Los ajustes salen de `pydantic-settings` (`BaseSettings`, `env_prefix`), leídos dentro del `lifespan`.

## Cliente httpx resiliente

- `httpx.Timeout(connect=3.0, read=10.0, write=5.0, pool=2.0)` y `httpx.Limits(max_connections=100, max_keepalive_connections=20)` como punto de partida; ajusta con medidas.
- `response.raise_for_status()` en cada llamada; captura `httpx.HTTPStatusError` (upstream rechazó, suele ser 502 hacia tu cliente), `httpx.TimeoutException` (504) y, después, `httpx.TransportError` (502, p. ej. `ConnectError` con los reintentos agotados).
- Reintentos (por ejemplo con `tenacity`: `wait_random_exponential` + `stop_after_attempt`) solo ante `httpx.TimeoutException` y `httpx.ConnectError`; para los códigos `429`, `502`, `503`, `504` añade un predicado sobre `HTTPStatusError` (`retry_if_exception`), que el ejemplo no incluye; y solo en operaciones idempotentes. Con `reraise=True` para que el llamador vea el error original.
- Para `POST`: `Idempotency-Key` generada una vez fuera del bucle de reintentos.
- Respeta `Retry-After` en `429` y `503` si el upstream lo manda.

## SQLAlchemy async y psycopg

- `async_sessionmaker(engine, expire_on_commit=False)`; una sesión por petición con una dependencia que haga `async with sessions() as session: yield session`.
- Motor con `pool_size`, `max_overflow`, `pool_timeout` y `pool_pre_ping=True`.
- Nada de carga perezosa en async: precarga relaciones con `selectinload`/`joinedload` o consulta explícita.
- `psycopg` 3: `AsyncConnectionPool` (`psycopg-pool`), *pipelining* nativo y parámetros `%s`; nunca formatear cadenas.
- `sqlite3` embebido: desde `≥3.15` todos los parámetros de `sqlite3.connect()` salvo `database` son solo por keyword (`sqlite3.connect(path, timeout=5.0, isolation_level=None)`); activa `PRAGMA journal_mode=WAL` y `PRAGMA busy_timeout=5000`.
- Alembic versionado en Git y ejecutado como paso de despliegue (init container o job previo).

## Probes y límites

- `/healthz`: liveness, sin dependencias externas, responde en menos de 5 ms.
- `/readyz`: readiness, comprueba la BD o dependencias críticas con timeout de 1-2 s.
- Límite de tamaño de payload, tiempo máximo por petición y errores RFC 9457 sin trazas internas.
- `granian`: `granian --interface asgi --workers N --backpressure M app:app` (flags confirmados con `granian --help` de la 2.8.10; revisa `--help` en tu versión). Cuerpo máximo: en el proxy delante o con middleware propio.

## Pydantic en la frontera

`ConfigDict(strict=True, extra="forbid")` en contratos propios: rechaza `"5"` donde se espera `5` y campos desconocidos. En receptores de contratos de terceros que evolucionan, `extra="ignore"`. Contratos con campos de dinero: enteros en unidades menores (`amount_minor_units`) o `Decimal`, nunca `float`.

## Midiendo antes de cambiar de stack

`Litestar` + `msgspec` o `orjson` solo si la serialización JSON/MsgPack medida bajo carga lo justifica. Si no hay servicio (librería de dominio, CLI, worker de colas), no metas framework web.
