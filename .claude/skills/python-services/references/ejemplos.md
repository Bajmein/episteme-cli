# Ejemplos verificados

Todos los ejemplos usan FastAPI; con Litestar cambian el framework y la DI, no los principios.

Ejecutados en Python 3.15 con `uv run --no-project --python 3.15 --with <paquetes>` en diciembre de 2026 (FastAPI 0.168, httpx 0.29, SQLAlchemy 2.1, structlog 26.1, tenacity 9.2). Confirma las versiones actuales. Los ❌ muestran el defecto por el motivo indicado; `bad_client` y `bad_tx` solo se compilaron.

## Logging por tarea con ContextVar, sin dependencias (≥3.14)

Dos peticiones concurrentes registran cada una su `request_id`, y al final el contexto vuelve a `"-"`.

```python
import asyncio
import contextvars
import json
import logging
import sys
from datetime import UTC, datetime

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


class StructuredJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event: dict[str, object] = {
            "ts": datetime.now(tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_var.get(),
            "message": record.getMessage(),
        }
        if record.exc_info:
            event["exception"] = self.formatException(record.exc_info)
        return json.dumps(event, ensure_ascii=False)


def configure_stderr_json_logging(level: int = logging.INFO) -> logging.Logger:
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setFormatter(StructuredJsonFormatter())
    logger = logging.getLogger("billing.service")
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


async def handle_scoped_request(req_id: str, logger: logging.Logger) -> str:
    token = request_id_var.set(req_id)
    try:
        logger.info("order processed order_id=%s", 42)
        await asyncio.sleep(0.01)
        return request_id_var.get()
    finally:
        request_id_var.reset(token)


async def main() -> None:
    log = configure_stderr_json_logging()
    ids = await asyncio.gather(
        handle_scoped_request("a", log), handle_scoped_request("b", log)
    )
    assert ids == ["a", "b"] and request_id_var.get() == "-"


asyncio.run(main())
```

## Servicio de referencia: lifespan, correlación, reintentos idempotentes, readiness

Requiere `fastapi httpx structlog pydantic-settings sqlalchemy[asyncio] aiosqlite tenacity`. Probado con `TestClient` y un `httpx.MockTransport`: reintenta tras un `ConnectError`, reutiliza la misma `Idempotency-Key`, reenvía `X-Request-ID` y rechaza campos extra y tipos no estrictos con 422.

```python
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import uuid7

import httpx
import structlog
import structlog.contextvars
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

logger = structlog.get_logger("billing.api")


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BILLING_")

    upstream_base_url: str = "https://payments.internal"
    database_url: str = "sqlite+aiosqlite:///:memory:"
    http_timeout_seconds: float = 5.0
    max_connections: int = 100


class ChargeRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    account_id: str = Field(min_length=3, max_length=64)
    amount_minor_units: int = Field(gt=0)
    currency: str = Field(pattern="^[A-Z]{3}$")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = ServiceSettings()
    client = httpx.AsyncClient(
        base_url=settings.upstream_base_url,
        timeout=httpx.Timeout(
            connect=2.0, read=settings.http_timeout_seconds, write=5.0, pool=2.0
        ),
        limits=httpx.Limits(
            max_connections=settings.max_connections, max_keepalive_connections=20
        ),
    )
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    app.state.http_client = client
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield
    finally:
        await client.aclose()
        await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def bind_correlation_id(request: Request, call_next) -> Response:
    req_id = request.headers.get("X-Request-ID") or str(uuid7())
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=req_id)
    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


@app.get("/readyz")
async def readiness(session: Annotated[AsyncSession, Depends(get_session)]) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ready"}


@retry(
    retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
    wait=wait_random_exponential(multiplier=0.1, max=2),
    stop=stop_after_attempt(3),
    reraise=True,
)
async def post_charge(client: httpx.AsyncClient, body: dict, key: str) -> httpx.Response:
    ctx = structlog.contextvars.get_contextvars()
    resp = await client.post(
        "/charges",
        json=body,
        headers={"Idempotency-Key": key, "X-Request-ID": ctx.get("request_id", "-")},
    )
    resp.raise_for_status()
    return resp


@app.post("/v1/charges")
async def create_charge(
    payload: ChargeRequest,
    client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> dict[str, object]:
    key = str(uuid7())  # one key for all attempts
    try:
        upstream = await post_charge(client, payload.model_dump(mode="json"), key)
    except httpx.HTTPStatusError as exc:
        logger.warning("upstream.rejected", status=exc.response.status_code)
        raise HTTPException(status_code=502, detail="Upstream payment error") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Upstream timeout") from exc
    except httpx.TransportError as exc:
        raise HTTPException(status_code=502, detail="Upstream unreachable") from exc
    return {"accepted": True, "upstream_status": upstream.status_code}
```

## Redacción de secretos en structlog

Salida: `"password": "***"` y `request_id` presente.

```python
import sys

import structlog
from structlog.typing import EventDict

SENSITIVE = {"authorization", "password", "token", "api_key"}


def redact(logger: object, method: str, event_dict: EventDict) -> EventDict:
    for key in event_dict.keys() & SENSITIVE:
        event_dict[key] = "***"
    return event_dict


structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact,
        structlog.processors.JSONRenderer(),
    ],
    logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
)
structlog.contextvars.bind_contextvars(request_id="r1")
structlog.get_logger().info("login", user="ana", password="hunter2")
```

## ❌/✅ Cliente por petición

```python
import httpx
from fastapi import FastAPI

app = FastAPI()


@app.get("/x")
async def handler() -> int:
    async with httpx.AsyncClient() as client:  # ❌ new pool/TLS per request
        r = await client.get("https://api.example.com/x")  # ❌ no raise_for_status
        return r.status_code
```

✅ Cliente del `lifespan` inyectado con `Depends(get_http_client)` y `raise_for_status()` (ver el servicio de referencia).

## ❌/✅ Sesión async: expirar al confirmar y transacción durante HTTP

El primer bloque falla con `MissingGreenlet` (llega como `StatementError` en 2.1); el segundo funciona. Aparece un `RuntimeWarning: coroutine ... never awaited` por el fallo provocado a propósito.

```python
import asyncio

from sqlalchemy import select
from sqlalchemy.exc import MissingGreenlet, StatementError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase): ...


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str]


async def main() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # ❌ default expire_on_commit=True: attributes expire after commit
    bad = async_sessionmaker(engine)
    async with bad() as s:
        order = Order(status="new")
        s.add(order)
        await s.commit()
        try:
            _ = order.status
        except StatementError as exc:
            assert isinstance(exc.orig, MissingGreenlet)
            print("bad: MissingGreenlet")

    # ✅ expire_on_commit=False
    good = async_sessionmaker(engine, expire_on_commit=False)
    async with good() as s:
        order = Order(status="new")
        s.add(order)
        await s.commit()
        assert order.status == "new"

    # ✅ transaction closed before the HTTP call
    async with good() as s, s.begin():
        row = (await s.execute(select(Order.id))).first()
    # ...here the HTTP call, with no connection held...
    assert row is not None
    await engine.dispose()


asyncio.run(main())
```

```python
import httpx
from sqlalchemy.ext.asyncio import AsyncSession


async def bad(session: AsyncSession, client: httpx.AsyncClient) -> None:
    async with session.begin():  # ❌ connection held during the HTTP call
        await session.execute(...)
        r = await client.get("/slow")
        r.raise_for_status()


async def good(session: AsyncSession, client: httpx.AsyncClient) -> None:
    async with session.begin():
        await session.execute(...)
    r = await client.get("/slow")  # ✅ no connection held
    r.raise_for_status()
```
