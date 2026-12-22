# Ejemplos verificados

Ejecutados con `uv run --no-project --python 3.15` (los de `≥3.14` también en 3.14). Cada bloque es autónomo y falla con `assert` o `SystemExit` si el resultado no es el esperado.

## Baseline 3.14: entidad inmutable, memoryview, ExitStack y pipeline perezoso

```python
import copy, itertools, struct, tempfile, uuid
from collections.abc import Generator, Iterable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass(slots=True, frozen=True, kw_only=True)
class Entry:
    entry_id: uuid.UUID
    actor: str
    amount: Decimal
    recorded_at: datetime

    @classmethod
    def create(cls, *, actor: str, amount: str | Decimal) -> Entry:
        return cls(
            entry_id=uuid.uuid7(),
            actor=actor,
            amount=Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN),
            recorded_at=datetime.now(UTC),
        )

    def with_actor(self, actor: str) -> Entry:
        return copy.replace(self, actor=actor)


e = Entry.create(actor="bot", amount="19.995")
assert e.amount == Decimal("20.00")
assert e.with_actor("x").actor == "x"
assert e.recorded_at.astimezone(ZoneInfo("Europe/Madrid")).utcoffset() is not None

HEADER = struct.Struct("!HHI")


def payload(raw: bytes | bytearray) -> memoryview:
    view = memoryview(raw)
    _magic, _flags, n = HEADER.unpack_from(view, 0)
    return view[HEADER.size : HEADER.size + n]


buf = bytearray(HEADER.pack(1, 2, 4) + b"DATA")
with memoryview(buf) as v:
    with payload(buf) as p:
        assert bytes(p) == b"DATA"
buf.append(0)  # ok: vistas liberadas
v2 = memoryview(buf)
try:
    buf.append(0)
    raise SystemExit("expected BufferError")
except BufferError:
    pass
v2.release()


def _rm(path: Path) -> None:
    with suppress(FileNotFoundError):
        path.unlink()


@contextmanager
def staged(targets: Iterable[Path]) -> Generator[list[Path]]:
    finals = list(targets)
    with ExitStack() as stack:
        temps = []
        for path in finals:
            tmp = path.with_suffix(f"{path.suffix}.{uuid.uuid7().hex}.tmp")
            temps.append(tmp)
            stack.callback(_rm, tmp)
        yield temps
        for tmp, dst in zip(temps, finals, strict=True):
            tmp.move(dst)


with tempfile.TemporaryDirectory() as d:
    targets = [Path(d) / "a.txt", Path(d) / "b.txt"]
    with staged(targets) as temps:
        for i, t in enumerate(temps):
            t.write_text(f"p{i}", encoding="utf-8")
    assert [t.read_text(encoding="utf-8") for t in targets] == ["p0", "p1"]
    try:
        with staged(targets) as temps:
            temps[0].write_text("x", encoding="utf-8")
            raise RuntimeError
    except RuntimeError:
        pass
    assert sorted(p.name for p in Path(d).iterdir()) == ["a.txt", "b.txt"]


def scaled(nested: Iterable[Iterable[int]], factors: Iterable[int], *, n: int) -> Iterator[tuple[int, ...]]:
    flat = itertools.chain.from_iterable(nested)
    yield from itertools.batched(map(lambda v, f: v * f, flat, factors, strict=True), n, strict=True)


assert list(scaled([[1, 2], [3, 4]], [10] * 4, n=2)) == [(10, 20), (30, 40)]
try:
    list(scaled([[1, 2, 3]], [10, 10], n=2))
    raise SystemExit("expected ValueError")
except ValueError:
    pass
print("a ok")
```

## Solo `≥3.15`: frozendict, math.integer y unpacking en comprensiones

```python
import functools, json, math.integer as mint
from collections.abc import Iterable, Iterator
from dataclasses import dataclass


@dataclass(slots=True, frozen=True, kw_only=True)
class Config:
    env: str
    flags: frozendict[str, bool] = frozendict()

    def with_flag(self, name: str, on: bool) -> Config:
        return Config(env=self.env, flags=self.flags | {name: on})


@functools.lru_cache(maxsize=64)
def sig(flags: frozendict[str, bool]) -> str:
    return json.dumps(flags, sort_keys=True)


cfg = Config(env="prod").with_flag("strict_tls", True)
assert isinstance(cfg.flags, frozendict) and not isinstance(cfg.flags, dict)
assert cfg.flags.copy() is cfg.flags
assert sig(cfg.flags) == '{"strict_tls": true}'
assert hash(cfg) == hash(Config(env="prod", flags=frozendict(strict_tls=True)))
try:
    hash(frozendict({"items": [1, 2]}))
    raise SystemExit("expected TypeError")
except TypeError:
    pass

huge = 10**30 + 1
assert mint.isqrt(huge * huge) == huge
assert int((huge * huge) ** 0.5) != huge


def flat(chunks: Iterable[Iterable[int]]) -> list[int]:
    return [*c for c in chunks]


def flat_lazy(chunks: Iterable[Iterable[int]]) -> Iterator[int]:
    return (*c for c in chunks)


assert flat([[1, 2], [3]]) == [1, 2, 3]
assert list(flat_lazy([[1], [2, 3]])) == [1, 2, 3]
assert {**d for d in [frozendict(a=1), frozendict(b=2, a=9)]} == {"a": 9, "b": 2}
print("b ok")
```

## Contraste: return en finally, float y Decimal

Bloque ❌ (verificado: emite `SyntaxWarning` en 3.14 y 3.15, y la excepción se traga):

```python
import warnings
from decimal import Decimal

assert 0.1 + 0.2 != 0.3                  # ❌ float binario para dinero
assert Decimal(0.1) != Decimal("0.1")    # ❌ Decimal desde float hereda el error
src = "def f():\n    try:\n        raise RuntimeError\n    finally:\n        return 1\n"
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    compile(src, "x", "exec")
assert w and w[0].category is SyntaxWarning   # ❌ PEP 765
ns = {}
exec(src, ns)
assert ns["f"]() == 1                    # ❌ RuntimeError tragada
```

Bloque ✅:

```python
from decimal import ROUND_HALF_EVEN, Decimal


def total(unit_price: Decimal) -> Decimal:
    return (unit_price * Decimal("1.21")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def read_audit(path):
    with open(path, encoding="utf-8") as fh:   # cierre determinista, sin saltos en finally
        return fh.read()


assert total(Decimal("10.00")) == Decimal("12.10")
```

## Contraste: doble pasada y datetime naive

```python
from datetime import UTC, datetime


def twice(xs):                       # ❌ con un generador la segunda pasada queda vacía
    return list(xs), list(xs)


first, second = twice(i for i in range(3))
assert second == []


def once(xs):                        # ✅ materializa una vez
    items = list(xs)
    return items, items


assert once(i for i in range(3)) == ([0, 1, 2], [0, 1, 2])

try:
    datetime.now(UTC) - datetime.now()   # ❌ aware menos naive
except TypeError:
    pass
else:
    raise SystemExit("expected TypeError")
assert (datetime.now(UTC) - datetime.now(UTC)).total_seconds() <= 0
```
