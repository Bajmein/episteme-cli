# Patrones creacionales

Verificado en diciembre de 2026 con Python 3.15.0 (corre sin error y pasa `ty check`); solo usa la biblioteca estándar.

Elige por acoplamiento:

| Mecanismo | Punto de extensión | Cuándo |
|---|---|---|
| `@classmethod` + `Self` | métodos de la propia clase | construir desde dict, JSON, entorno o CLI |
| Registry `dict[str, Callable[[], T]]` | registro externo por módulos | formatos, codecs, plugins, subcomandos |
| `Callable` + `Protocol` | raíz de composición | inyectar dependencias y sustituir por fakes |
| Abstract Factory (`Protocol`) | familias de adaptadores | infraestructura intercambiable (local, nube, test) |
| Builder fluido (`-> Self`) | pasos + `build()` | objeto inmutable con más de 4 opciones o invariantes cruzadas |

Notas sobre el código:

- `_parse_int` descarta `bool` antes de `int`: `isinstance(True, int)` es `True` y `{"port": true}` pasaría.
- El registro guarda factorías, nunca instancias; `register` falla si la clave ya existe.
- `SafeXmlSerializer` valida el nombre de etiqueta con una regex y deja que `ElementTree` escape los valores.
- `LazyPluginRegistry` difiere el import con `importlib.import_module`; en `≥3.15` existe `lazy import` (PEP 810) para lo mismo a nivel de módulo.
- `ruff --select S` marca `S314` en el `fromstring` de la verificación y `S104` en `"0.0.0.0"`: son del propio ejemplo, no del patrón.

```python
"""Patrones creacionales idiomáticos: @classmethod/Self, Registry seguro, Callable/DI y Builder."""

import importlib
import json
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Self

# --- 1. Constructores alternativos con narrowing estricto (sin supresiones de tipo) ---

def _require_str(mapping: Mapping[str, object], key: str, default: str | None = None) -> str:
    raw = mapping.get(key, default)
    if not isinstance(raw, str) or not raw.strip():
        msg = f"El campo '{key}' debe ser una cadena no vacía"
        raise ValueError(msg)
    return raw.strip()


def _parse_int(mapping: Mapping[str, object], key: str, default: int) -> int:
    raw = mapping.get(key, default)
    # bool hereda de int en Python: rechazar explícitamente True/False
    if isinstance(raw, bool):
        msg = f"El campo '{key}' no acepta valores booleanos"
        raise TypeError(msg)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        try:
            return int(raw.strip())
        except ValueError as exc:
            msg = f"El campo '{key}' no es un entero válido: {raw!r}"
            raise ValueError(msg) from exc
    msg = f"Tipo no soportado para '{key}': {type(raw).__name__}"
    raise TypeError(msg)


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    host: str
    port: int
    database: str
    max_connections: int

    def __post_init__(self) -> None:
        if not (1 <= self.port <= 65535):
            msg = f"Puerto fuera de rango TCP (1..65535): {self.port}"
            raise ValueError(msg)
        if self.max_connections < 1:
            msg = f"max_connections debe ser >= 1, recibido: {self.max_connections}"
            raise ValueError(msg)

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> Self:
        return cls(
            host=_require_str(data, "host", default="localhost"),
            port=_parse_int(data, "port", default=5432),
            database=_require_str(data, "database"),
            max_connections=_parse_int(data, "max_connections", default=10),
        )

    @classmethod
    def from_json_file(cls, path: Path) -> Self:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            msg = f"Se esperaba un objeto JSON en {path}, recibido {type(raw).__name__}"
            raise TypeError(msg)
        return cls.from_dict(raw)

    @classmethod
    def from_environment(
        cls,
        prefix: str = "DB_",
        environ: Mapping[str, str] | None = None,
    ) -> Self:
        env = os.environ if environ is None else environ
        if f"{prefix}NAME" not in env:
            msg = f"Variable de entorno obligatoria ausente: {prefix}NAME"
            raise KeyError(msg)
        return cls.from_dict(
            {
                "host": env.get(f"{prefix}HOST", "localhost"),
                "port": env.get(f"{prefix}PORT", "5432"),
                "database": env[f"{prefix}NAME"],
                "max_connections": env.get(f"{prefix}MAX_CONNS", "10"),
            }
        )


# --- 2. Registry-based Factory con serialización XML segura (sin inyección) ---

_XML_TAG_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


class Serializer(Protocol):
    def serialize(self, data: Mapping[str, object]) -> bytes: ...


type SerializerFactory = Callable[[], Serializer]


class SerializerRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, SerializerFactory] = {}

    def register(
        self, format_name: str
    ) -> Callable[[SerializerFactory], SerializerFactory]:
        def decorator(factory: SerializerFactory) -> SerializerFactory:
            key = format_name.strip().lower()
            if key in self._factories:
                msg = f"Serializador ya registrado para el formato: {key}"
                raise ValueError(msg)
            self._factories[key] = factory
            return factory

        return decorator

    def create(self, format_name: str) -> Serializer:
        key = format_name.strip().lower()
        factory = self._factories.get(key)
        if factory is None:
            available = ", ".join(sorted(self._factories))
            msg = f"Formato no soportado: {format_name!r}. Disponibles: [{available}]"
            raise KeyError(msg)
        return factory()


class JsonSerializer:
    def serialize(self, data: Mapping[str, object]) -> bytes:
        return json.dumps(dict(data), ensure_ascii=False, sort_keys=True).encode("utf-8")


class SafeXmlSerializer:
    """Construye XML con ElementTree validando etiquetas y escapando valores."""

    def serialize(self, data: Mapping[str, object]) -> bytes:
        root = ET.Element("root")
        for tag, value in data.items():
            if not _XML_TAG_PATTERN.fullmatch(tag):
                msg = f"Nombre de etiqueta XML inválido o inseguro: {tag!r}"
                raise ValueError(msg)
            child = ET.SubElement(root, tag)
            child.text = "" if value is None else str(value)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class LazyPluginRegistry:
    """Carga clases de plugins bajo demanda usando importlib (compatible con ≥3.14)."""

    def __init__(self) -> None:
        self._specs: dict[str, tuple[str, str]] = {}

    def register(self, name: str, module_path: str, symbol_name: str) -> None:
        self._specs[name.strip().lower()] = (module_path, symbol_name)

    def resolve(self, name: str) -> object:
        key = name.strip().lower()
        if key not in self._specs:
            msg = f"Plugin no registrado: {name!r}"
            raise KeyError(msg)
        module_path, symbol_name = self._specs[key]
        module = importlib.import_module(module_path)
        return getattr(module, symbol_name)


# --- 3. Factoría inyectable con Callable y Protocol ---

class MessageTransport(Protocol):
    def send(self, destination: str, payload: bytes) -> int: ...


@dataclass(slots=True)
class InMemoryTransport:
    endpoint: str
    sent_messages: list[tuple[str, bytes]]

    def send(self, destination: str, payload: bytes) -> int:
        self.sent_messages.append((f"{self.endpoint}/{destination}", payload))
        return len(payload)


type TransportFactory = Callable[[], MessageTransport]


class NotificationDispatcher:
    def __init__(self, transport_factory: TransportFactory) -> None:
        self._create_transport = transport_factory

    def dispatch(self, channel: str, message: str) -> int:
        transport = self._create_transport()
        return transport.send(channel, message.encode("utf-8"))


# --- 4. Builder fluido para configuración inmutable ---

@dataclass(frozen=True, slots=True)
class ServiceEnvironment:
    host: str
    port: int
    tls_enabled: bool
    workers: int
    timeout_seconds: float


class ServiceEnvironmentBuilder:
    def __init__(self) -> None:
        self._host = "127.0.0.1"
        self._port = 8000
        self._tls_enabled = True
        self._workers = 4
        self._timeout_seconds = 30.0

    def with_host(self, host: str) -> Self:
        if not host.strip():
            msg = "El host no puede estar vacío"
            raise ValueError(msg)
        self._host = host.strip()
        return self

    def with_port(self, port: int) -> Self:
        if not (1 <= port <= 65535):
            msg = f"Puerto inválido: {port}"
            raise ValueError(msg)
        self._port = port
        return self

    def disable_tls(self) -> Self:
        self._tls_enabled = False
        return self

    def with_workers(self, workers: int) -> Self:
        if workers < 1:
            msg = "workers debe ser >= 1"
            raise ValueError(msg)
        self._workers = workers
        return self

    def with_timeout(self, seconds: float) -> Self:
        if seconds <= 0:
            msg = "timeout debe ser > 0"
            raise ValueError(msg)
        self._timeout_seconds = seconds
        return self

    def build(self) -> ServiceEnvironment:
        return ServiceEnvironment(
            host=self._host,
            port=self._port,
            tls_enabled=self._tls_enabled,
            workers=self._workers,
            timeout_seconds=self._timeout_seconds,
        )


def _verify_creational() -> None:
    cfg = DatabaseConfig.from_environment(
        environ={"DB_NAME": "billing", "DB_PORT": "5433", "DB_MAX_CONNS": "16"}
    )
    assert cfg == DatabaseConfig("localhost", 5433, "billing", 16)

    # Verifica que bool no se cuela como int en from_dict
    try:
        DatabaseConfig.from_dict({"database": "billing", "port": True})
        raise AssertionError("Debió rechazar bool como puerto")
    except TypeError:
        pass

    registry = SerializerRegistry()
    registry.register("json")(JsonSerializer)
    registry.register("xml")(SafeXmlSerializer)

    # Intento de inyección XML en valor: queda escapado como texto literal
    xml_bytes = registry.create("xml").serialize({"user": "<admin>&'\"x"})
    parsed = ET.fromstring(xml_bytes)
    user_el = parsed.find("user")
    assert user_el is not None and user_el.text == "<admin>&'\"x"

    # Intento de inyección XML en nombre de etiqueta: rechazado
    try:
        registry.create("xml").serialize({"a><evil": "1"})
        raise AssertionError("Debió rechazar etiqueta XML inválida")
    except ValueError:
        pass

    # Factoría Callable + DI sin jerarquía creadora
    outbox: list[tuple[str, bytes]] = []
    dispatcher = NotificationDispatcher(
        transport_factory=lambda: InMemoryTransport("https://notify.internal", outbox)
    )
    assert dispatcher.dispatch("alerts", "deploy-ok") == len(b"deploy-ok")
    assert outbox == [("https://notify.internal/alerts", b"deploy-ok")]

    # Builder fluido con invariantes
    env = (
        ServiceEnvironmentBuilder()
        .with_host("0.0.0.0")
        .with_port(8443)
        .with_workers(8)
        .build()
    )
    assert env == ServiceEnvironment("0.0.0.0", 8443, True, 8, 30.0)


if __name__ == "__main__":
    _verify_creational()
```
