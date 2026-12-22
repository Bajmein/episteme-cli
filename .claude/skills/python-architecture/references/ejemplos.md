# Ejemplos verificados

Snippets compilados o ejecutados con Python 3.15.0 (diciembre de 2026). Los marcados ❌ muestran el defecto; los ✅ son la forma recomendada.

## Puerto Protocol, caso de uso y raíz de composición (≥3.14)

```python
# hexagonal.py: el dominio no importa infraestructura; la raíz de composición cablea.
from dataclasses import dataclass
from decimal import Decimal
from typing import NewType, Protocol

InvoiceId = NewType("InvoiceId", str)


class DomainValidationError(Exception): ...


@dataclass(frozen=True, slots=True)
class MonetaryAmount:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        if not self.amount.is_finite() or self.amount < Decimal(0):
            msg = f"invalid amount: {self.amount!r}"
            raise DomainValidationError(msg)
        if len(self.currency) != 3 or not self.currency.isalpha() or not self.currency.isupper():
            msg = f"invalid ISO-4217 code: {self.currency!r}"
            raise DomainValidationError(msg)
        object.__setattr__(self, "amount", self.amount.quantize(Decimal("0.01")))


@dataclass(slots=True)
class CustomerInvoice:
    invoice_id: InvoiceId
    customer_id: str
    total: MonetaryAmount
    is_settled: bool = False

    def settle(self) -> None:
        if self.is_settled:
            raise DomainValidationError(f"invoice {self.invoice_id} already settled")
        self.is_settled = True


class InvoiceRepositoryPort(Protocol):
    def find_by_id(self, invoice_id: InvoiceId) -> CustomerInvoice | None: ...
    def save(self, invoice: CustomerInvoice) -> None: ...


class PaymentGatewayPort(Protocol):
    def charge_customer(self, customer_id: str, amount: MonetaryAmount) -> bool: ...


class SettleInvoiceUseCase:
    def __init__(self, repository: InvoiceRepositoryPort, gateway: PaymentGatewayPort) -> None:
        self._repository = repository
        self._gateway = gateway

    def execute(self, invoice_id: InvoiceId) -> CustomerInvoice:
        invoice = self._repository.find_by_id(invoice_id)
        if invoice is None:
            msg = f"missing invoice {invoice_id!r}"
            raise LookupError(msg)
        if not self._gateway.charge_customer(invoice.customer_id, invoice.total):
            msg = f"charge rejected for {invoice_id!r}"
            raise RuntimeError(msg)
        invoice.settle()
        self._repository.save(invoice)
        return invoice


class InMemoryInvoiceRepositoryAdapter:  # satisfies the port structurally, no inheritance
    def __init__(self) -> None:
        self._storage: dict[InvoiceId, CustomerInvoice] = {}

    def find_by_id(self, invoice_id: InvoiceId) -> CustomerInvoice | None:
        return self._storage.get(invoice_id)

    def save(self, invoice: CustomerInvoice) -> None:
        self._storage[invoice.invoice_id] = invoice


class RecordingPaymentGatewayAdapter:
    def __init__(self, *, accept_charges: bool = True) -> None:
        self._accept = accept_charges
        self.charges: list[tuple[str, MonetaryAmount]] = []

    def charge_customer(self, customer_id: str, amount: MonetaryAmount) -> bool:
        self.charges.append((customer_id, amount))
        return self._accept


def make_invoice_use_case(
    *, gateway: PaymentGatewayPort | None = None
) -> tuple[SettleInvoiceUseCase, InvoiceRepositoryPort]:
    """Composition root: the only place that names concrete adapters."""
    repository: InvoiceRepositoryPort = InMemoryInvoiceRepositoryAdapter()
    active = gateway or RecordingPaymentGatewayAdapter()
    return SettleInvoiceUseCase(repository=repository, gateway=active), repository


if __name__ == "__main__":
    gateway = RecordingPaymentGatewayAdapter()
    use_case, repo = make_invoice_use_case(gateway=gateway)
    repo.save(
        CustomerInvoice(InvoiceId("INV-1"), "cust-42", MonetaryAmount(Decimal("129.99"), "EUR"))
    )
    assert use_case.execute(InvoiceId("INV-1")).is_settled
    assert gateway.charges == [("cust-42", MonetaryAmount(Decimal("129.99"), "EUR"))]
```

## Auditor AST de fronteras (≥3.14)

Cubre imports absolutos, relativos (`node.level`), `if TYPE_CHECKING:`, dinámicos y, en ≥3.15, `lazy` (`is_lazy`).

```python
# audit.py
import ast
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Violation:
    source_file: Path
    line_number: int
    target: str
    kind: str


def module_parts(file_path: Path, src_root: Path) -> list[str]:
    # Keep "__init__": resolve_relative drops the last part, so a package's own
    # __init__.py resolves "from . import x" to the package itself.
    return list(file_path.relative_to(src_root).with_suffix("").parts)


def resolve_relative(current: list[str], level: int, module: str | None) -> str:
    package = current[:-1]
    ascend = level - 1
    if ascend >= len(package):
        msg = f"relative import beyond the top-level package: {'.'.join(current)}"
        raise ValueError(msg)
    base = package[: len(package) - ascend]
    if module:
        base.extend(module.split("."))
    return ".".join(base)


def is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


class BoundaryVisitor(ast.NodeVisitor):
    def __init__(
        self, file_path: Path, parts: list[str], forbidden: Sequence[str], *, allow_tc: bool = True
    ) -> None:
        self.file_path = file_path
        self._parts = parts
        self._forbidden = tuple(forbidden)
        self._allow_tc = allow_tc
        self._in_tc = False
        self._importlib_names: set[str] = {"importlib"}
        self._import_module_names: set[str] = set()
        self.violations: list[Violation] = []

    def _hit(self, target: str, line: int, kind: str) -> bool:
        if self._in_tc and self._allow_tc:
            return False
        for prefix in self._forbidden:
            if target == prefix or target.startswith(f"{prefix}."):
                self.violations.append(Violation(self.file_path, line, target, kind))
                return True
        return False

    def visit_If(self, node: ast.If) -> None:
        if is_type_checking(node.test):
            previous, self._in_tc = self._in_tc, True
            for stmt in node.body:
                self.visit(stmt)
            self._in_tc = previous
            for stmt in node.orelse:
                self.visit(stmt)
            return
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        kind = "lazy-import" if getattr(node, "is_lazy", 0) else "import"
        for alias in node.names:
            if alias.name == "importlib":
                self._importlib_names.add(alias.asname or alias.name)
            self._hit(alias.name, node.lineno, kind)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        kind = "lazy-from" if getattr(node, "is_lazy", 0) else "from-import"
        if node.level > 0:
            resolved = resolve_relative(self._parts, node.level, node.module)
            if resolved and self._hit(resolved, node.lineno, f"relative-{kind}"):
                return
            for alias in node.names:
                candidate = f"{resolved}.{alias.name}" if resolved else alias.name
                self._hit(candidate, node.lineno, f"relative-{kind}")
        elif node.module:
            if node.module == "importlib":
                self._import_module_names.update(
                    a.asname or a.name for a in node.names if a.name == "import_module"
                )
            if not self._hit(node.module, node.lineno, kind):
                for alias in node.names:  # `from billing import infrastructure`
                    self._hit(f"{node.module}.{alias.name}", node.lineno, kind)

    def visit_Call(self, node: ast.Call) -> None:
        dynamic = (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "import_module"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in self._importlib_names
        ) or (
            isinstance(node.func, ast.Name)
            and (node.func.id == "__import__" or node.func.id in self._import_module_names)
        )
        keyword_name = next((k.value for k in node.keywords if k.arg == "name"), None)
        first = node.args[0] if node.args else keyword_name
        if dynamic and first is not None:
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                self._hit(first.value, node.lineno, "dynamic-import")
            elif not (self._in_tc and self._allow_tc):
                self.violations.append(Violation(self.file_path, node.lineno, "<dynamic>", "dynamic-import"))
        self.generic_visit(node)


def audit(src_root: Path, domain_dir: Path, forbidden: Sequence[str]) -> list[Violation]:
    found: list[Violation] = []
    for file_path in sorted(domain_dir.rglob("*.py")):
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        visitor = BoundaryVisitor(file_path, module_parts(file_path, src_root), forbidden)
        visitor.visit(tree)
        found.extend(visitor.violations)
    return found


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        domain = src / "billing" / "domain"
        domain.mkdir(parents=True)
        (src / "billing" / "__init__.py").write_text("", encoding="utf-8")
        (domain / "__init__.py").write_text("from . import infra_leak\nfrom .. import infrastructure\n", encoding="utf-8")
        (domain / "orders.py").write_text(
            "from typing import TYPE_CHECKING\n"
            "import importlib\n"
            "import sqlite3\n"
            "from ..infrastructure import sqlite_repo\n"
            "if TYPE_CHECKING:\n"
            "    from billing.infrastructure.sqlite_repo import SqliteRepo\n"
            "def bad(name: str) -> object:\n"
            "    importlib.import_module('billing.infrastructure.http')\n"
            "    return importlib.import_module(name)\n",
            encoding="utf-8",
        )
        (domain / "extra.py").write_text(
            "from billing import infrastructure\n"
            "import importlib as il\n"
            "from importlib import import_module as im\n"
            "il.import_module('sqlite3')\n"
            "im(name='billing.infrastructure.db')\n",
            encoding="utf-8",
        )
        found = audit(src, domain, ["sqlite3", "billing.infrastructure"])
        targets = [(v.target, v.kind) for v in found]
        assert ("sqlite3", "import") in targets
        assert ("billing.infrastructure", "relative-from-import") in targets
        assert ("billing.infrastructure.http", "dynamic-import") in targets
        assert ("<dynamic>", "dynamic-import") in targets
        assert ("billing.infrastructure", "from-import") in targets  # from billing import infrastructure
        assert ("sqlite3", "dynamic-import") in targets  # aliased importlib
        assert ("billing.infrastructure.db", "dynamic-import") in targets  # alias + name= keyword
        # 4 in orders.py + 1 in __init__.py + 3 in extra.py; TYPE_CHECKING is no false positive
        assert len(found) == 8, targets
        assert sum(v.source_file.name == "__init__.py" for v in found) == 1
```

## `lazy import` a nivel de módulo (≥3.15)

```python
# lazy_demo.py: requiere 3.15; en 3.14 es SyntaxError (usa __lazy_modules__ para código dual).
import ast
import sys

lazy import decimal

if sys.platform != "unsupported-os":
    lazy import fractions


def verify() -> None:
    assert "decimal" not in sys.modules
    assert "fractions" not in sys.modules
    total = decimal.Decimal("19.95") + decimal.Decimal("0.05")
    assert total == decimal.Decimal("20.00")
    assert fractions.Fraction(1, 4).denominator == 4
    assert "decimal" in sys.modules
    tree = ast.parse("lazy import json\nimport os\n")
    first, second = tree.body
    assert isinstance(first, ast.Import) and first.is_lazy == 1
    assert isinstance(second, ast.Import) and second.is_lazy == 0


if __name__ == "__main__":
    verify()
```

Lo que es `SyntaxError` en ≥3.15 (comprobado con `compile`):

```python
# lazy_errors.py
CASES = [
    "def f():\n    lazy import json\n",
    "class C:\n    lazy import json\n",
    "try:\n    lazy import json\nexcept ImportError:\n    pass\n",
    "lazy from os import *\n",
    "lazy from __future__ import annotations\n",
]
for source in CASES:
    try:
        compile(source, "<case>", "exec")
    except SyntaxError:
        continue
    raise SystemExit(f"expected SyntaxError for: {source!r}")
```

## Contrastes

```python
# ❌ Service locator: import local que oculta la dependencia real (PLC0415) y SQL en el dominio
class BillingDomainServiceUnsafe:
    def reset_account(self, account_id: str) -> None:
        import sqlite3

        conn = sqlite3.connect("prod.db")
        conn.execute("UPDATE accounts SET balance = '0.00' WHERE id = ?", (account_id,))
        conn.commit()
        conn.close()
```

```python
# ✅ Puerto Protocol e inyección explícita
from typing import Protocol


class AccountLedgerPort(Protocol):
    def reset_balance(self, account_id: str) -> None: ...


class BillingDomainService:
    def __init__(self, ledger: AccountLedgerPort) -> None:
        self._ledger = ledger

    def reset_account(self, account_id: str) -> None:
        self._ledger.reset_balance(account_id)
```

```python
# ❌ Import local para «esquivar» un ciclo: el ciclo sigue ahí, solo estalla más tarde
class OrderEntityUnsafe:
    def emit(self) -> None:
        from billing.domain.events import EventBus

        EventBus().publish("order.emitted")
```

```python
# ✅ TYPE_CHECKING sin comillas (anotaciones diferidas, ≥3.14) y puerto inyectado
# (billing.domain.ports es ilustrativo: no existe aquí, así que el snippet solo se compila)
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from billing.domain.ports import EventPublisherPort


class OrderEntity:
    def emit(self, publisher: EventPublisherPort) -> None:
        publisher.publish("order.emitted")
```

```toml
# ❌ Herramientas de desarrollo como extra de runtime: acaban en Provides-Extra de PyPI
[project.optional-dependencies]
dev = ["ruff>=0.17.8", "pytest>=9.2.0"]

# ✅ PEP 735: no se publica ni se instala con paquete[extra]
[dependency-groups]
dev = ["ruff>=0.17.8", "pytest>=9.2.0"]
```
