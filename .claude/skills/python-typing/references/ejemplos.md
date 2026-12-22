# Ejemplos verificados de python-typing

Cada bloque `python` con primera línea `# file: <nombre>.py` se ejecutó solo en Python 3.15.0 (no se probó en 3.14) y se pasó por `ty` (verificado en diciembre de 2026; confirma la versión actual de `ty` antes de fiarte de un mensaje exacto). Los bloques marcados ❌ deben fallar por el motivo que dice el texto. En `3.14`, `typing` no tiene `TypeForm` ni `disjoint_base` (comprobado): impórtalos desde `typing_extensions>=4.16.0`, igual que `TypedDict` con `closed=`/`extra_items=`.

## 1. Genéricos, alias perezosos y varianza inferida (R-16)

```python
# file: generics.py
from dataclasses import dataclass


class Ok[T]:
    __slots__ = ("_value",)

    def __init__(self, value: T) -> None:
        self._value = value

    @property
    def value(self) -> T:  # solo lectura: ty infiere Ok covariante en T
        return self._value


@dataclass(frozen=True, slots=True)
class Err[E: Exception = Exception]:
    error: E


type Result[T, E: Exception = Exception] = Ok[T] | Err[E]
type Json = None | bool | int | float | str | list[Json] | dict[str, Json]


def first[T](items: list[T], default: T) -> T:
    return items[0] if items else default


def widen(r: Ok[int]) -> Ok[int | str]:
    return r  # varianza inferida; un dataclass frozen con campo `value: T` NO se infiere covariante en ty 1.5


if __name__ == "__main__":
    assert first([1, 2], 0) == 1
    assert widen(Ok(3)).value == 3
    j: Json = {"a": [1, None, {"b": True}]}
    assert isinstance(j, dict)
```

## 2. Narrowing, `TypeIs` y exhaustividad (R-17, R-18)

```python
# file: narrowing.py
from enum import Enum
from typing import TypeIs, assert_never


class Mode(Enum):
    READ = "r"
    WRITE = "w"


def describe(mode: Mode) -> str:
    match mode:
        case Mode.READ:
            return "read"
        case Mode.WRITE:
            return "write"
        case _ as unreachable:
            assert_never(unreachable)  # una variante nueva rompe ty en CI


def is_str(val: int | str) -> TypeIs[str]:
    return isinstance(val, str)


def twice(val: int | str) -> int | str:
    if is_str(val):
        return val * 2  # str
    return val + val  # exactamente int (TypeGuard no estrecharía el else)


def parse_port(raw: object) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    raise TypeError(f"port must be int, got {raw!r}")


if __name__ == "__main__":
    assert describe(Mode.READ) == "read"
    assert twice("ab") == "abab" and twice(2) == 4
    assert parse_port(8080) == 8080
    try:
        parse_port(True)
    except TypeError:
        pass
    else:
        raise AssertionError("bool no es un puerto")
```

## 3. `NewType` y `TypedDict` cerrado con `ReadOnly` (R-18)

```python
# file: typeddict.py
from collections.abc import Mapping, Sequence
from typing import Literal, NewType, ReadOnly, Required, TypedDict

UserId = NewType("UserId", int)
TenantId = NewType("TenantId", int)


class HookEvent(TypedDict, closed=True):
    event_id: Required[ReadOnly[str]]
    severity: Required[Literal["INFO", "WARN"]]
    tags: ReadOnly[Sequence[str]]


class Flags(TypedDict, extra_items=bool):
    name: str


def load(user: UserId, tenant: TenantId) -> str:
    return f"{tenant}/{user}"


def keys_of(data: Mapping[str, object]) -> list[str]:
    return sorted(data)  # Mapping, no dict[str, object]: un TypedDict no es asignable a dict


if __name__ == "__main__":
    ev: HookEvent = {"event_id": "e1", "severity": "INFO", "tags": ("ci",)}
    assert keys_of(ev) == ["event_id", "severity", "tags"]
    fl: Flags = {"name": "x", "verbose": True}
    assert keys_of(fl) == ["name", "verbose"]
    assert load(UserId(1), TenantId(2)) == "2/1"
```

```python
# file: typeddict_bad.py  (❌ ty debe rechazar las tres líneas marcadas)
from typing import NewType, ReadOnly, TypedDict

UserId = NewType("UserId", int)
TenantId = NewType("TenantId", int)


class Closed(TypedDict, closed=True):
    id: ReadOnly[str]


def load(user: UserId, tenant: TenantId) -> None: ...


def takes_dict(d: dict[str, object]) -> None: ...


c: Closed = {"id": "a", "extra": 1}  # clave no declarada en un TypedDict cerrado
c["id"] = "b"  # ReadOnly
takes_dict(c)  # TypedDict no es dict[str, object]
load(TenantId(1), UserId(2))  # IDs cruzados
```

## 4. `TypeForm` y `disjoint_base` (R-18)

```python
# file: typeform.py
import types
from typing import Annotated, TypeForm, Union, get_args, get_origin, disjoint_base, override


def matches(form: object, candidate: object) -> bool:
    origin = get_origin(form)
    if origin is Annotated:
        return matches(get_args(form)[0], candidate)
    if origin is types.UnionType or origin is Union:
        return any(matches(branch, candidate) for branch in get_args(form))
    if form is None or form is type(None):
        return candidate is None
    if isinstance(form, type):
        return isinstance(candidate, form)
    raise TypeError(f"unsupported type form: {form!r}")


def validate[T](form: TypeForm[T], candidate: object) -> T:
    if matches(form, candidate):
        return candidate  # ty: ignore[invalid-explicit-return]  # narrowed at runtime by form
    raise TypeError(f"{candidate!r} does not match {form!r}")


@disjoint_base
class NativeBase:
    __slots__ = ("_size",)

    def __init__(self, size: int) -> None:
        self._size = size

    def length(self) -> int:
        return self._size


class Managed(NativeBase):
    __slots__ = ()

    @override
    def length(self) -> int:
        return self._size


if __name__ == "__main__":
    assert validate(int | str, "ok") == "ok"
    assert validate(Annotated[int, "gt0"], 7) == 7
    assert not isinstance(int | str, type)  # UnionType: descomponer con get_origin
    assert Managed(8).length() == 8
```

## 5. `annotationlib` (R-19)

```python
# file: annos.py
from annotationlib import Format, ForwardRef, get_annotations
from typing import evaluate_forward_ref


def link(head: Node, tail: Node | None) -> Node:
    return Node(head.value, tail)


forward = get_annotations(link, format=Format.FORWARDREF)  # sin NameError
text = get_annotations(link, format=Format.STRING)


class Node:
    def __init__(self, value: int, nxt: Node | None = None) -> None:
        self.value = value
        self.nxt = nxt


if __name__ == "__main__":
    assert isinstance(forward["head"], ForwardRef)
    assert text["tail"] == "Node | None"
    assert evaluate_forward_ref(forward["head"], globals=globals()) is Node
    assert get_annotations(link, format=Format.VALUE)["return"] is Node
```

## 6. Contrastes ❌ / ✅ (R-16, R-17, R-20)

```python
# file: contrast_bad.py  (❌ el `# ty: ignore` desnudo oculta un error real de la última línea; ruff UP marca lo obsoleto)
from typing import Any, Dict, List, Optional, TypeGuard, TypeVar

T = TypeVar("T")


def process(items: List[int | str], meta: Dict[str, Any]) -> Optional[Any]:
    return items[0] if items else meta.get("default")


def is_str(val: int | str) -> TypeGuard[str]:
    return isinstance(val, str)  # la rama else sigue siendo int | str


def use(val: int | str) -> int:
    if is_str(val):
        return 0
    return val  # error real (val sigue siendo int | str) silenciado por el ignore  # ty: ignore
```

```python
# file: contrast_good.py
from collections.abc import Mapping, Sequence
from typing import TypeIs


def process[T](items: Sequence[T], meta: Mapping[str, object], *, fallback: T) -> T:
    return items[0] if items else fallback


def is_str(val: int | str) -> TypeIs[str]:
    return isinstance(val, str)


def use(val: int | str) -> int:
    if is_str(val):
        return 0
    return val


if __name__ == "__main__":
    ints: list[int] = [10, 20]
    assert process(ints, {"source": "cli"}, fallback=0) == 10  # acepta list[int]
    assert use("a") == 0 and use(5) == 5
```

## 7. Narrowing sobre atributos mutables (gotcha)

```python
# file: attr_narrowing.py
class Client:
    def __init__(self) -> None:
        self.conn: str | None = None

    def reset(self) -> None:
        self.conn = None

    def bad(self) -> int:
        if self.conn is not None:
            self.reset()
            return len(self.conn)  # ty y pyright NO avisan, pero en runtime es TypeError
        return 0

    def good(self) -> int:
        conn = self.conn
        if conn is not None:
            self.reset()
            return len(conn)  # ✅ la local no puede cambiar bajo tus pies
        return 0


if __name__ == "__main__":
    c = Client()
    c.conn = "x"
    assert c.good() == 1
    c.conn = "x"
    try:
        c.bad()
    except TypeError:
        pass
    else:
        raise AssertionError("bad() debia fallar en runtime")
```
