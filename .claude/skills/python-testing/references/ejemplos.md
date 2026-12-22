# Ejemplos verificados

Ejecutados en diciembre de 2026 con Python 3.15.0, pytest 9.2.0, hypothesis 6.177.3 y coverage 7.18.0 (`uv run --no-project --python 3.15 --with pytest --with hypothesis --with coverage ...`). Confirma las versiones actuales. Los tipos se comprobaron con `ty`.

## Fake con Protocol, fixture con yield, parametrize y subtests

```python
from collections.abc import Generator
from pathlib import Path
from typing import Protocol

import pytest


class ConfigRepository(Protocol):
    def save(self, key: str, value: str) -> None: ...
    def get(self, key: str) -> str | None: ...


class InMemoryConfigRepository:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def save(self, key: str, value: str) -> None:
        self._store[key] = value

    def get(self, key: str) -> str | None:
        return self._store.get(key)


@pytest.fixture
def repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[ConfigRepository]:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("APP_DATA_DIR", str(data))
    yield InMemoryConfigRepository()


@pytest.mark.parametrize(
    ("key", "value"),
    [("mode", "production"), ("workers", "16")],
    ids=["mode", "workers"],
)
def test_save_and_get(repo: ConfigRepository, key: str, value: str) -> None:
    repo.save(key, value)
    assert repo.get(key) == value


def test_batch_with_subtests(repo: ConfigRepository, subtests: pytest.Subtests) -> None:
    entries = {"node_1": "10.0.0.1", "node_2": "10.0.0.2"}
    for key, ip in entries.items():
        repo.save(key, ip)
    for key, expected in entries.items():
        with subtests.test(key=key):
            assert repo.get(key) == expected
```

## Hypothesis: idempotencia y round-trip

```python
import json

from hypothesis import given
from hypothesis import strategies as st


def normalize(raw: str) -> str:
    return "_".join(raw.strip().lower().split())


@given(raw=st.text(alphabet=st.characters(exclude_categories=("Cs",))))
def test_normalize_is_idempotent(raw: str) -> None:
    once = normalize(raw)
    assert normalize(once) == once


@given(
    limits=st.dictionaries(
        st.text(min_size=1, max_size=20),
        st.integers(-50_000, 50_000),
        max_size=15,
    )
)
def test_roundtrip(limits: dict[str, int]) -> None:
    assert json.loads(json.dumps(limits, sort_keys=True)) == limits
```

## EDD: regla convertida en test

Especificación: GIVEN una suscripción cancelada WHEN se autoriza un débito recurrente THEN se lanza `InactiveSubscriptionError`.

```python
import pytest


class InactiveSubscriptionError(Exception):
    pass


def authorize_recurring_debit(*, subscription_active: bool) -> None:
    if not subscription_active:
        raise InactiveSubscriptionError("Subscription is cancelled")


def test_rule_01_blocks_inactive_subscription() -> None:
    with pytest.raises(InactiveSubscriptionError):
        authorize_recurring_debit(subscription_active=False)
```

## Contención con `threading.Barrier`

El test sincroniza el arranque de los hilos. Es válido en cualquier build; su valor aparece bajo `PYTHON_GIL=0` en `3.14t` o `3.15t`, que no se ejecutó aquí (Python 3.15.0 con GIL).

```python
import threading


class Counter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.value = 0

    def incr(self) -> None:
        with self._lock:
            self.value += 1


def test_counter_under_contention() -> None:
    n_threads, n_iter = 8, 10_000
    counter = Counter()
    barrier = threading.Barrier(n_threads)

    def worker() -> None:
        barrier.wait()
        for _ in range(n_iter):
            counter.incr()

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert counter.value == n_threads * n_iter
```

## Fake o mock

```python
# ❌ MagicMock acepta cualquier atributo: el typo `chagre` pasa en verde y ty no avisa
from unittest.mock import MagicMock


def test_charge_brittle() -> None:
    gateway = MagicMock()
    gateway.chagre.return_value = True  # typo: nothing detects it
    assert gateway.chagre()
```

```python
# ✅ El fake cumple el Protocol; un typo en el método falla en ty y en runtime
from typing import Protocol


class PaymentGateway(Protocol):
    def charge(self, account_id: str, amount_minor_units: int) -> bool: ...


class FakePaymentGateway:
    def __init__(self) -> None:
        self.recorded: list[tuple[str, int]] = []

    def charge(self, account_id: str, amount_minor_units: int) -> bool:
        self.recorded.append((account_id, amount_minor_units))
        return amount_minor_units > 0


def test_charge_with_typed_fake() -> None:
    gateway: PaymentGateway = FakePaymentGateway()
    assert gateway.charge("acc-01", 2500)
```

## Suprimir o estrechar

```python
# ❌ Oculta un TypeError real: con el ignore, ty no avisa; sin él, reporta unsupported-operator
def unsafe_parse(raw: object) -> int:
    return raw + 1  # ty: ignore
```

```python
# ✅ Estrechamiento real y fallo explícito del contrato
def safe_parse(raw: object) -> int:
    if not isinstance(raw, int) or isinstance(raw, bool):
        raise TypeError(f"Expected int, got {type(raw).__name__}")
    return raw + 1
```

## tracemalloc y lag del event loop

```python
import asyncio
import tracemalloc


def capture_memory_growth() -> list[tuple[str, int]]:
    tracemalloc.start(5)
    try:
        before = tracemalloc.take_snapshot()
        retained = [bytearray(1024) for _ in range(128)]
        after = tracemalloc.take_snapshot()
        diffs = after.compare_to(before, "lineno")[:3]
        assert len(retained) == 128
        return [(str(s.traceback[0]), s.size_diff) for s in diffs]
    finally:
        tracemalloc.stop()


async def sample_event_loop_lag(*, interval: float = 0.05, samples: int = 5) -> float:
    loop = asyncio.get_running_loop()
    worst = 0.0
    for _ in range(samples):
        expected = loop.time() + interval
        await asyncio.sleep(interval)
        worst = max(worst, loop.time() - expected)
    return max(worst, 0.0)


if __name__ == "__main__":
    print(capture_memory_growth())
    print(asyncio.run(sample_event_loop_lag()))
```

## Contraste de CI

```yaml
# ❌ Falta de permissions, concurrency y formato; acciones desfasadas
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - run: pip install -r requirements.txt && python -W error -m pytest
```

El ✅ completo está en [edd-ci-calidad.md](edd-ci-calidad.md).
