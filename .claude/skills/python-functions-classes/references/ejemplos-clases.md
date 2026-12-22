# Ejemplos verificados: clases

Verificados en Python 3.15.0 (diciembre de 2026): cada bloque se ejecuta solo y sus `assert` pasan; los ❌ muestran el defecto. Valen desde 3.14. Los de funciones están en [ejemplos.md](ejemplos.md). `ty` acepta todo salvo lo intencionado (los ❌ y `Node()` abstracto).

## Descriptor

```python
# descriptor.py
from typing import Self, overload


class BoundedFloat:
    __slots__ = ("_max", "_min", "_name", "_storage")

    def __init__(self, *, min_val: float = 0.0, max_val: float = 1.0) -> None:
        self._min, self._max = min_val, max_val
        self._name = self._storage = ""

    def __set_name__(self, owner: type[object], name: str) -> None:
        self._name = name
        self._storage = f"_{owner.__name__}__{name}"

    @overload
    def __get__(self, instance: None, owner: type[object]) -> Self: ...
    @overload
    def __get__(self, instance: object, owner: type[object] | None = None) -> float: ...
    def __get__(self, instance: object | None, owner: type[object] | None = None) -> Self | float:
        if instance is None:
            return self  # acceso desde la clase: inspect, help() y ty lo necesitan
        value: float = getattr(instance, self._storage)
        return value

    def __set__(self, instance: object, value: float) -> None:
        if not self._min <= value <= self._max:
            raise ValueError(f"{self._name!r} fuera de [{self._min}, {self._max}]: {value}")
        setattr(instance, self._storage, float(value))


class RiskScore:
    __slots__ = ("_RiskScore__confidence",)
    confidence = BoundedFloat()

    def __init__(self, confidence: float) -> None:
        self.confidence = confidence


assert isinstance(RiskScore.confidence, BoundedFloat)
score = RiskScore(0.85)
assert score.confidence == 0.85
try:
    score.confidence = 1.5
except ValueError:
    pass
else:
    raise AssertionError("debía rechazar 1.5")
```

## `dataclass`: slots, frozen, `ClassVar` y herencia

```python
# dataclass.py
import copy
import uuid
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import ClassVar


@dataclass(slots=True, frozen=True, kw_only=True)
class WorkItem:
    SCHEMA_VERSION: ClassVar[int] = 2
    title: str
    entity_id: uuid.UUID = field(default_factory=uuid.uuid7)
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    parent: WorkItem | None = None  # sin comillas desde 3.14
    slug: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "slug", self.title.lower().replace(" ", "-"))


root = WorkItem(title="Migrate Now")
child = copy.replace(root, title="Child", parent=root)
assert child.parent is root and child.slug == "child"
assert [f.name for f in fields(WorkItem)] == ["title", "entity_id", "updated_at", "parent", "slug"]
assert not hasattr(root, "__dict__")


@dataclass(slots=True)
class Base:
    a: int = 1


try:

    @dataclass(slots=True)
    class Child(Base):  # ❌ campo obligatorio tras uno con default
        b: int

except TypeError as exc:
    assert "non-default argument" in str(exc)
else:
    raise AssertionError("debía fallar")


@dataclass(slots=True)
class Consts:
    FLAG = 1  # sin anotación: constante de clase, no es campo
    X: int = 1  # ❌ con anotación y sin ClassVar: es un campo de instancia


assert [f.name for f in fields(Consts)] == ["X"]
```

## `Protocol` frente a `ABC`, mixin y composición

```python
# protocol_abc.py
import abc
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, override


class TelemetrySink(Protocol):
    def record_event(self, payload: Mapping[str, object]) -> None: ...


class InMemorySink:  # no hereda de nada: cumple el Protocol por estructura
    def __init__(self) -> None:
        self.events: list[Mapping[str, object]] = []

    def record_event(self, payload: Mapping[str, object]) -> None:
        self.events.append(payload)


@dataclass(slots=True, frozen=True, kw_only=True)
class Processor:
    sink: TelemetrySink

    def process(self, label: str) -> None:
        self.sink.record_event({"label": label})


sink = InMemorySink()
Processor(sink=sink).process("x")
assert sink.events == [{"label": "x"}]


class _HasName(Protocol):
    @property
    def name(self) -> str: ...


class GreetMixin:
    __slots__ = ()  # sin estado; con slots vacíos no reintroduce __dict__

    def greet(self: _HasName) -> str:
        return f"hola {self.name}"


class Node(abc.ABC):
    __slots__ = ()

    @abc.abstractmethod
    def label(self) -> str: ...


class Person(GreetMixin, Node):  # mixins a la izquierda, base concreta a la derecha
    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name

    @override
    def label(self) -> str:
        return f"Person:{self.name}"


p = Person("ana")
assert p.greet() == "hola ana" and not hasattr(p, "__dict__")
try:
    Node()  # type: ignore[abstract]
except TypeError:
    pass
else:
    raise AssertionError("la ABC no debe instanciarse")
```

## `@property` con I/O (❌) frente a método explícito

```python
# property_io.py
from dataclasses import dataclass
from typing import Protocol


class BadChecker:
    def __init__(self, url: str) -> None:
        self.url = url

    @property
    def remote_status(self) -> str:  # ❌ parece un atributo y abre un socket
        import urllib.request

        with urllib.request.urlopen(self.url, timeout=2.0) as resp:  # noqa: S310
            return str(resp.status)


class HttpTransport(Protocol):
    def get_status(self, url: str, *, timeout: float) -> int: ...


@dataclass(slots=True, frozen=True, kw_only=True)
class EndpointHealthChecker:
    base_url: str
    transport: HttpTransport

    def fetch_remote_status(self, resource_path: str, *, timeout: float = 2.0) -> int:
        url = f"{self.base_url.rstrip('/')}/{resource_path.lstrip('/')}"
        return self.transport.get_status(url, timeout=timeout)


class FakeTransport:
    def get_status(self, url: str, *, timeout: float) -> int:
        return 200 if url == "http://x/health" else 404


checker = EndpointHealthChecker(base_url="http://x/", transport=FakeTransport())
assert checker.fetch_remote_status("/health") == 200
```
