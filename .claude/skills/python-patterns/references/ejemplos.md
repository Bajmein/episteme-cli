# Contrastes y verificación

Verificado en diciembre de 2026 con Python 3.15.0. Cada ✅ corre sin error; cada ❌ muestra el defecto que dice su comentario (`B008` lo marca `ruff`; con `order_id="1</id><paid>true</paid><id>2"` el f-string produce dos `id` y un `paid` inyectado, y `0.1 + 0.2` da `0.30000000000000004`).

## Jerarquía paralela de creadores

```python
# ❌ Anti-patrón: jerarquía paralela GoF para una factoría sin estado
from abc import ABC, abstractmethod


class Worker(ABC):
    @abstractmethod
    def run(self) -> str: ...


class BatchWorker(Worker):
    def run(self) -> str:
        return "batch-done"


class WorkerCreator(ABC):
    @abstractmethod
    def create_worker(self) -> Worker: ...


class BatchWorkerCreator(WorkerCreator):
    def create_worker(self) -> Worker:
        return BatchWorker()
```

```python
# ✅ Patrón idiomático: Protocol + Callable (la propia clase es una factoría)
from collections.abc import Callable
from typing import Protocol


class Worker(Protocol):
    def run(self) -> str: ...


class BatchWorker:
    def run(self) -> str:
        return "batch-done"


type WorkerFactory = Callable[[], Worker]


def execute_job(factory: WorkerFactory = BatchWorker) -> str:
    return factory().run()
```

## XML con f-strings y float

```python
# ❌ Anti-patrón: XML construido con f-strings (XML injection) y float para dinero
def render_order_xml_unsafe(order_id: str, total: float) -> bytes:
    # Un order_id como "1</id><paid>true</paid><id>2" rompe la estructura XML.
    # Además 0.1 + 0.2 == 0.30000000000000004 contamina totales financieros.
    return f"<order><id>{order_id}</id><total>{total}</total></order>".encode("utf-8")
```

```python
# ✅ Patrón idiomático: ElementTree para XML y Decimal para dinero
import xml.etree.ElementTree as ET
from decimal import Decimal


def render_order_xml_safe(order_id: str, total: Decimal) -> bytes:
    root = ET.Element("order")
    ET.SubElement(root, "id").text = order_id
    ET.SubElement(root, "total").text = f"{total.quantize(Decimal('0.01'))}"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
```

## Factoría evaluada en el valor por defecto

```python
# ❌ Anti-patrón: factoría ejecutada en valor por defecto (ruff B008)
def create_default_client() -> dict[str, str]:
    return {"session": "shared"}


# Se evalúa UNA sola vez al importar el módulo: singleton mutable accidental
def send_metric(name: str, client: dict[str, str] = create_default_client()) -> None:
    client["last"] = name
```

```python
# ✅ Patrón idiomático: None en la firma e instanciación dentro de la función
def create_default_client() -> dict[str, str]:
    return {"session": "fresh"}


def send_metric_safe(name: str, client: dict[str, str] | None = None) -> dict[str, str]:
    active_client = create_default_client() if client is None else client
    active_client["last"] = name
    return active_client
```

## Variantes cortas

Abstract Factory como `Protocol` (familia coherente, intercambiable en tests):

```python
from typing import Protocol


class Engine(Protocol):
    def run(self, sql: str) -> list[tuple[str, ...]]: ...


class Transactions(Protocol):
    def commit(self) -> None: ...


class InfraFactory(Protocol):
    def engine(self) -> Engine: ...
    def transactions(self) -> Transactions: ...


class FakeEngine:
    def run(self, sql: str) -> list[tuple[str, ...]]:
        return [("ok",)]


class FakeTransactions:
    committed = False

    def commit(self) -> None:
        self.committed = True


class FakeInfra:
    def engine(self) -> Engine:
        return FakeEngine()

    def transactions(self) -> Transactions:
        return FakeTransactions()


def run_job(infra: InfraFactory) -> int:
    rows = infra.engine().run("select 1")
    infra.transactions().commit()
    return len(rows)


assert run_job(FakeInfra()) == 1
```

Registro con `__init_subclass__` (las subclases se anotan solas; el registro guarda clases):

```python
from typing import ClassVar


class Codec:
    registry: ClassVar[dict[str, type["Codec"]]] = {}

    def __init_subclass__(cls, *, name: str, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        if name in Codec.registry:
            raise ValueError(f"codec duplicado: {name}")
        Codec.registry[name] = cls


class Gzip(Codec, name="gzip"):
    pass


assert Codec.registry["gzip"] is Gzip
```

`lazy import` (`≥3.15`, PEP 810): el módulo se carga al primer uso, no al arrancar.

```python
lazy import json


def dump(data: dict[str, int]) -> str:
    return json.dumps(data)


assert dump({"a": 1}) == '{"a": 1}'
```

Composite con operaciones externas (`match` sobre una unión cerrada, cuando las operaciones crecen más que los tipos):

```python
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Leaf:
    cost: float


@dataclass(frozen=True, slots=True)
class Group:
    children: tuple["Node", ...]


type Node = Leaf | Group


def total(node: Node) -> float:
    match node:
        case Leaf(cost):
            return cost
        case Group(children):
            return sum(total(c) for c in children)


assert total(Group((Leaf(1.0), Group((Leaf(2.0),))))) == 3.0
```

## Comandos de verificación

```bash
# Defaults mutables o con llamadas (B006/B008), XML (S314), subprocesos (S602/S603)
uv run ruff check --select B,PL,S src/
# Tipos, Self, CommandBus genérico y exhaustividad con assert_never
uv run ty check src/
```
