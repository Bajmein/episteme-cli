# Ejemplos verificados: funciones

Los de clases están en [ejemplos-clases.md](ejemplos-clases.md). Verificados en Python 3.15.0 (diciembre de 2026): cada bloque se ejecuta solo y sus `assert` pasan; los ❌ muestran el defecto. Salvo que se indique, valen desde 3.14. `ty` (verificado en diciembre de 2026) acepta todo salvo lo intencionado: los ❌, `partial` con `Placeholder` (inferencia incompleta; suprime con `# ty: ignore[invalid-argument-type]` y motivo, o envuelve en una fábrica) y `__code__`/`__closure__` sobre un `Callable`.

## Firma: `/`, `*` y centinela

```python
# firma_centinela.py
from collections.abc import Mapping
from enum import Enum, auto


class _UnsetType(Enum):
    UNSET = auto()


UNSET = _UnsetType.UNSET


def build_request_options(
    endpoint: str,
    /,
    *,
    retries: int = 3,
    timeout: float | None | _UnsetType = UNSET,
    headers: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """UNSET = no tocar; None = sin límite."""
    config: dict[str, object] = {
        "endpoint": endpoint,
        "retries": retries,
        "headers": dict(headers) if headers is not None else {},
    }
    if timeout is not UNSET:
        config["timeout"] = timeout
    return config


assert "timeout" not in build_request_options("/health")
assert build_request_options("/health", timeout=None)["timeout"] is None
```

Con `≥3.15` el built-in `sentinel` sustituye al `Enum`:

```python
# sentinel_315.py  (≥3.15)
import copy

UNSET = sentinel("UNSET", repr="<UNSET>")


def update_cache_policy(
    namespace: str,
    /,
    *,
    ttl_seconds: int | None | sentinel = UNSET,
    tags: frozendict[str, str] = frozendict(),
) -> dict[str, object]:
    patch: dict[str, object] = {"namespace": namespace, "tags": dict(tags)}
    if ttl_seconds is not UNSET:
        patch["ttl_seconds"] = ttl_seconds
    return patch


assert repr(UNSET) == "<UNSET>"
assert copy.copy(UNSET) is UNSET and copy.deepcopy(UNSET) is UNSET
assert "ttl_seconds" not in update_cache_policy("sessions")
assert update_cache_policy("sessions", ttl_seconds=None)["ttl_seconds"] is None
```

## Default mutable (❌) frente a `None`

```python
# default_mutable.py
def bad(tag: str, tags: list[str] = []) -> list[str]:  # ❌ B006
    tags.append(tag)
    return tags


assert bad("a") == ["a"] and bad("b") == ["a", "b"]  # la lista se comparte


def good(tag: str, tags: list[str] | None = None) -> list[str]:  # ✅
    result = [] if tags is None else list(tags)
    result.append(tag)
    return result


assert good("a") == ["a"] and good("b") == ["b"]
```

## Closures y late binding

```python
# late_binding.py
import operator
from collections.abc import Callable
from functools import Placeholder as _
from functools import partial

bad = [lambda x: x * i for i in range(5)]  # ❌ B023: una sola celda
assert [f(10) for f in bad] == [40] * 5

good = [partial(operator.mul, _, i) for i in range(5)]  # ✅ valor congelado
assert [f(10) for f in good] == [0, 10, 20, 30, 40]


def make_affine_scaler(factor: int, offset: int) -> Callable[[int], int]:
    def scale(value: int) -> int:
        return value * factor + offset

    return scale  # cada llamada crea celdas nuevas


scaler = make_affine_scaler(3, 5)
assert scaler(10) == 35
names = scaler.__code__.co_freevars
assert dict(zip(names, (c.cell_contents for c in scaler.__closure__), strict=True)) == {"factor": 3, "offset": 5}
```

## Decorador tipado con `ParamSpec` y anotaciones diferidas

```python
# decorador_tipado.py
import functools
import inspect
from annotationlib import Format, get_annotations
from collections.abc import Callable


def observe[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    # Format.FORWARDREF: `FutureBox` aún no existe al ejecutarse el decorador
    sig = inspect.signature(func, annotation_format=Format.FORWARDREF)
    annos = get_annotations(func, format=Format.FORWARDREF)
    assert "return" in annos and str(sig)

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        return func(*args, **kwargs)

    return wrapper


@observe
def build_future_box(x: int) -> FutureBox:
    return FutureBox(x)


class FutureBox:
    def __init__(self, value: int) -> None:
        self.value = value


assert build_future_box(9).value == 9
assert build_future_box.__name__ == "build_future_box"
assert inspect.signature(build_future_box).parameters.keys() == {"x"}
```

```python
# decorador_nameerror.py
import inspect


def eager(fn):  # ❌ Format.VALUE por defecto
    inspect.signature(fn)
    return fn


try:

    @eager
    def f() -> Later: ...

except NameError as exc:
    assert "Later" in str(exc)
else:
    raise AssertionError("debía fallar con NameError")
```

## Decorador con estado como clase

```python
# decorador_clase.py
import functools
import types
from collections.abc import Callable
from typing import Self, overload


class CallCounter[**P, R]:
    # No pongas __doc__ ni __module__ en __slots__: chocan con atributos de clase
    __slots__ = ("__name__", "__wrapped__", "_func", "count")

    def __init__(self, func: Callable[P, R]) -> None:
        self._func = func
        self.count = 0
        functools.update_wrapper(self, func, assigned=("__name__",), updated=())

    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> R:
        self.count += 1
        return self._func(*args, **kwargs)

    @overload
    def __get__(self, instance: None, owner: type[object]) -> Self: ...
    @overload
    def __get__(self, instance: object, owner: type[object] | None = None) -> Callable[..., R]: ...
    def __get__(self, instance: object | None, owner: type[object] | None = None) -> Self | Callable[..., R]:
        if instance is None:
            return self
        return types.MethodType(self, instance)


@CallCounter
def add(a: int, b: int) -> int:
    return a + b


assert add(2, 3) == 5 and add.count == 1 and add.__name__ == "add"


class Service:
    @CallCounter
    def ping(self, tag: str) -> str:
        return f"pong:{tag}"


assert Service().ping("ok") == "pong:ok" and Service.ping.count == 1
```

```python
# update_wrapper_slots.py
import functools


class Bad:  # ❌ update_wrapper con los valores por defecto
    __slots__ = ("_f",)

    def __init__(self, f):
        self._f = f
        functools.update_wrapper(self, f)


try:
    Bad(lambda: None)
except AttributeError:
    pass
else:
    raise AssertionError("debía fallar con AttributeError")
```

## `@deprecated` y `Placeholder`

```python
# deprecated_placeholder.py
import warnings
from functools import Placeholder as _
from functools import partial


@warnings.deprecated("Usa calculate_net_margin.")
def legacy_margin(price: float, cost: float) -> float:
    return (price - cost) / price


with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    assert legacy_margin(100.0, 60.0) == 0.4
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)


def format_metric(prefix: str, value: float, unit: str, /, *, precision: int = 2) -> str:
    return f"[{prefix}] {value:.{precision}f} {unit}"


cpu_ms = partial(format_metric, "CPU", _, "ms", precision=3)
assert cpu_ms(4.5) == "[CPU] 4.500 ms"
try:
    cpu_ms()
except TypeError:
    pass
else:
    raise AssertionError("un hueco sin cubrir debe fallar")
```

## Caché: fuga en métodos (❌) y `singledispatch`

```python
# cache_fuga.py
import functools
import gc
import weakref


class Leaky:
    @functools.lru_cache(maxsize=None)  # ❌ B019: la caché retiene `self`
    def compute(self, x: int) -> int:
        return x


@functools.lru_cache(maxsize=256)
def _pure(x: int, multiplier: int) -> int:
    return x * multiplier


class Clean:
    def __init__(self, multiplier: int) -> None:
        self.multiplier = multiplier

    def compute(self, x: int) -> int:
        return _pure(x, self.multiplier)  # ✅ clave escalar

    @functools.cached_property
    def label(self) -> str:
        return f"x{self.multiplier}"


leaky = Leaky()
leaky.compute(1)
ref = weakref.ref(leaky)
del leaky
gc.collect()
assert ref() is not None  # sigue vivo: fuga

clean = Clean(3)
assert clean.compute(2) == 6 and clean.label == "x3"
ref = weakref.ref(clean)
del clean
gc.collect()
assert ref() is None


@functools.singledispatch
def normalize(value: object) -> str:
    raise TypeError(type(value).__name__)


@normalize.register
def _(value: str) -> str:
    return value.strip().lower()


@normalize.register
def _(value: int | float) -> str:
    return f"{value:.4f}"


assert normalize("  OK ") == "ok" and normalize(2.5) == "2.5000"
```
