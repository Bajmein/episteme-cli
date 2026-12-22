# Patrones estructurales y de comportamiento

Verificado en diciembre de 2026 con Python 3.15.0 (corre sin error y pasa `ty check`).

- Adapter: el consumidor define el `Protocol` (`VCSGateway`); el adaptador traduce y captura errores de bajo nivel. En tests, un fake en memoria sin `mock.patch`.
- Facade: un método por caso de uso con precondiciones; si crece sin cohesión es un God Object.
- Decorador de instancia: envuelve un objeto que cumple un `Protocol` en runtime (auditoría, métricas, caché, reintentos). Emite a un logger o a un sink inyectado, nunca a `_ = f"..."`.
- Composite: hojas y contenedores bajo el mismo `Protocol`. Si las operaciones crecen más rápido que los tipos de nodo, funciones externas con `match`/`case` sobre una unión cerrada de dataclasses.
- Strategy: `type X = Callable[...]`; sube a `Protocol` solo con varios métodos coordinados o estado.
- CommandBus tipado sin `cast` ni `# ty: ignore`: `register[C]` envuelve el handler en un adaptador que hace `isinstance(command, command_type)`.
- Hooks (`Callable | None`) en lugar de Template Method.
- Máquina de estados: una sola función con `match` sobre el estado y `assert_never` en el `case _`. Con datos distintos por estado, unión cerrada `type S = Draft | Published` de dataclasses frozen.
- `ruff --select S` marca `S603` y `S607` en el adaptador de `git` (argumentos fijos, sin shell): confirma que no entra texto no confiable y suprime con motivo.

```python
"""Patrones estructurales y de comportamiento: Adapter/Facade, Auditing Decorator,
Composite, Strategy con Decimal, CommandBus tipado sin ignores, hooks y State Machine."""

import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum, auto
from typing import Protocol, assert_never

# --- 1. Adapter y Facade sobre Protocol ---

class VCSGateway(Protocol):
    def get_current_branch(self) -> str: ...
    def has_uncommitted_changes(self) -> bool: ...


class VCSError(Exception):
    """Error de dominio: el dominio no conoce subprocess."""


class GitCliAdapter:
    """Confina el binario git tras VCSGateway con subprocess seguro."""

    def __init__(self, workspace_path: str, timeout_seconds: float = 10.0) -> None:
        self._workspace = workspace_path
        self._timeout = timeout_seconds

    def _execute(self, arguments: list[str]) -> str:
        try:
            completed = subprocess.run(
                ["git", "-C", self._workspace, *arguments],
                shell=False,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self._timeout,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            msg = f"git {arguments[0]} falló: {exc}"
            raise VCSError(msg) from exc
        return completed.stdout.strip()

    def get_current_branch(self) -> str:
        return self._execute(["rev-parse", "--abbrev-ref", "HEAD"])

    def has_uncommitted_changes(self) -> bool:
        return bool(self._execute(["status", "--porcelain"]))


class ReleaseOrchestratorFacade:
    def __init__(self, vcs: VCSGateway) -> None:
        self._vcs = vcs

    def prepare_deployment_target(self) -> str:
        if self._vcs.has_uncommitted_changes():
            msg = "El árbol de trabajo presenta cambios pendientes sin confirmar"
            raise RuntimeError(msg)
        return self._vcs.get_current_branch()


# --- 2. Decorador estructural de instancia con sink real de auditoría ---

class StorageEngine(Protocol):
    def persist(self, key: str, payload: bytes) -> int: ...


@dataclass(slots=True)
class MemoryStorage:
    blobs: dict[str, bytes] = field(default_factory=dict)

    def persist(self, key: str, payload: bytes) -> int:
        self.blobs[key] = payload
        return len(payload)


@dataclass(frozen=True, slots=True)
class StorageAuditEvent:
    key: str
    bytes_written: int
    elapsed_ms: float


type AuditSink = Callable[[StorageAuditEvent], None]


class AuditingStorageDecorator:
    """Envuelve un StorageEngine en runtime y emite telemetría real a logger o sink."""

    def __init__(
        self,
        decorated: StorageEngine,
        *,
        sink: AuditSink | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._decorated = decorated
        self._sink = sink
        self._logger = logger or logging.getLogger(__name__)

    def persist(self, key: str, payload: bytes) -> int:
        start_ns = time.perf_counter_ns()
        bytes_written = self._decorated.persist(key, payload)
        elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
        event = StorageAuditEvent(
            key=key,
            bytes_written=bytes_written,
            elapsed_ms=elapsed_ms,
        )
        if self._sink is not None:
            self._sink(event)
        else:
            self._logger.info(
                "storage.persist key=%s bytes=%d elapsed_ms=%.3f",
                event.key,
                event.bytes_written,
                event.elapsed_ms,
            )
        return bytes_written


# --- 3. Composite polimórfico ejecutable ---

class ExecutionNode(Protocol):
    @property
    def estimated_seconds(self) -> float: ...
    def execute(self) -> list[str]: ...


@dataclass(frozen=True, slots=True)
class LeafTask:
    name: str
    duration_seconds: float
    action: Callable[[], str]

    @property
    def estimated_seconds(self) -> float:
        return self.duration_seconds

    def execute(self) -> list[str]:
        return [f"{self.name}:{self.action()}"]


@dataclass(slots=True)
class CompositeTaskGroup:
    group_name: str
    children: list[ExecutionNode] = field(default_factory=list)

    def append(self, node: ExecutionNode) -> None:
        self.children.append(node)

    @property
    def estimated_seconds(self) -> float:
        return sum(child.estimated_seconds for child in self.children)

    def execute(self) -> list[str]:
        results: list[str] = []
        for child in self.children:
            results.extend(child.execute())
        return results


# --- 4. Strategy funcional con Decimal para finanzas ---

type PricingStrategy = Callable[[Decimal, Decimal], Decimal]


def conservative_valuation(base_amount: Decimal, risk_factor: Decimal) -> Decimal:
    return (base_amount * (Decimal(1) - risk_factor)).quantize(Decimal("0.01"))


def aggressive_valuation(base_amount: Decimal, risk_factor: Decimal) -> Decimal:
    return (base_amount * (Decimal(1) + risk_factor)).quantize(Decimal("0.01"))


class ValuationCalculator:
    def __init__(self, strategy: PricingStrategy) -> None:
        self._strategy = strategy

    def compute(self, base_amount: Decimal, risk_factor: Decimal) -> Decimal:
        return self._strategy(base_amount, risk_factor)


# --- 5. Command y CommandBus tipado sin supresiones de tipo ni cast ---

class DomainCommand(Protocol):
    @property
    def command_id(self) -> str: ...


@dataclass(frozen=True, slots=True)
class CreateOrderCommand:
    command_id: str
    order_id: str
    amount: Decimal


class CommandHandler[C: DomainCommand](Protocol):
    def handle(self, command: C) -> None: ...


class CommandBus:
    """Despacha comandos por tipo exacto preservando seguridad estática y en runtime."""

    def __init__(self) -> None:
        self._routes: dict[type[object], Callable[[DomainCommand], None]] = {}

    def register[C: DomainCommand](
        self, command_type: type[C], handler: CommandHandler[C]
    ) -> None:
        if command_type in self._routes:
            msg = f"Ya existe un handler registrado para {command_type.__name__}"
            raise ValueError(msg)

        def invoke(command: DomainCommand) -> None:
            if not isinstance(command, command_type):
                msg = (
                    f"Se esperaba {command_type.__name__}, "
                    f"recibido {type(command).__name__}"
                )
                raise TypeError(msg)
            handler.handle(command)

        self._routes[command_type] = invoke

    def dispatch(self, command: DomainCommand) -> None:
        route = self._routes.get(type(command))
        if route is None:
            msg = f"No existe handler asociado para: {type(command).__name__}"
            raise LookupError(msg)
        route(command)


# --- 6. Composición de hooks frente a Template Method ---

type PipelineHook = Callable[[str], None]


@dataclass(slots=True)
class StreamProcessor:
    before_step: PipelineHook | None = None
    after_step: PipelineHook | None = None

    def execute(self, payload: str) -> str:
        if self.before_step is not None:
            self.before_step(payload)
        processed = payload.strip().upper()
        if self.after_step is not None:
            self.after_step(processed)
        return processed


# --- 7. Máquina de estados finitos con Enum + match exhaustivo ---

class DocumentState(Enum):
    DRAFT = auto()
    UNDER_REVIEW = auto()
    PUBLISHED = auto()
    ARCHIVED = auto()


class DocumentEvent(Enum):
    SUBMIT = auto()
    APPROVE = auto()
    REJECT = auto()
    ARCHIVE = auto()


class StateTransitionError(Exception):
    pass


def next_document_state(current: DocumentState, event: DocumentEvent) -> DocumentState:
    match current:
        case DocumentState.DRAFT:
            if event is DocumentEvent.SUBMIT:
                return DocumentState.UNDER_REVIEW
        case DocumentState.UNDER_REVIEW:
            if event is DocumentEvent.APPROVE:
                return DocumentState.PUBLISHED
            if event is DocumentEvent.REJECT:
                return DocumentState.DRAFT
        case DocumentState.PUBLISHED:
            if event is DocumentEvent.ARCHIVE:
                return DocumentState.ARCHIVED
        case DocumentState.ARCHIVED:
            pass
        case _ as unreachable:
            assert_never(unreachable)
    msg = f"Evento {event.name} no permitido desde el estado {current.name}"
    raise StateTransitionError(msg)


class ManagedDocument:
    def __init__(self, identifier: str) -> None:
        self.identifier = identifier
        self.state = DocumentState.DRAFT

    def apply(self, event: DocumentEvent) -> DocumentState:
        self.state = next_document_state(self.state, event)
        return self.state


def _verify_structural_behavioral() -> None:
    # Facade + fake en memoria (sin monkey-patching)
    class FakeVCS:
        def get_current_branch(self) -> str:
            return "release/2.4"

        def has_uncommitted_changes(self) -> bool:
            return False

    assert ReleaseOrchestratorFacade(FakeVCS()).prepare_deployment_target() == "release/2.4"

    # Decorador de instancia emitiendo a sink real
    audit_log: list[StorageAuditEvent] = []
    mem = MemoryStorage()
    audited = AuditingStorageDecorator(mem, sink=audit_log.append)
    assert audited.persist("snapshot.bin", b"\x01\x02\x03") == 3
    assert len(audit_log) == 1 and audit_log[0].bytes_written == 3

    # Composite
    root = CompositeTaskGroup("build")
    root.append(LeafTask("lint", 1.5, lambda: "ok"))
    sub = CompositeTaskGroup("verify")
    sub.append(LeafTask("types", 2.0, lambda: "clean"))
    sub.append(LeafTask("tests", 4.5, lambda: "passed"))
    root.append(sub)
    assert root.estimated_seconds == 8.0
    assert root.execute() == ["lint:ok", "types:clean", "tests:passed"]

    # Strategy con Decimal (exacto)
    calc = ValuationCalculator(conservative_valuation)
    assert calc.compute(Decimal("100.00"), Decimal("0.15")) == Decimal("85.00")

    # CommandBus tipado sin ignores
    processed_orders: list[tuple[str, Decimal]] = []

    class CreateOrderHandler:
        def handle(self, command: CreateOrderCommand) -> None:
            processed_orders.append((command.order_id, command.amount))

    bus = CommandBus()
    bus.register(CreateOrderCommand, CreateOrderHandler())
    bus.dispatch(CreateOrderCommand("cmd-1", "ord-99", Decimal("49.90")))
    assert processed_orders == [("ord-99", Decimal("49.90"))]

    # Hooks de pipeline
    trace: list[str] = []
    proc = StreamProcessor(
        before_step=lambda raw: trace.append(f"in:{raw}"),
        after_step=lambda out: trace.append(f"out:{out}"),
    )
    assert proc.execute("  hello ") == "HELLO"
    assert trace == ["in:  hello ", "out:HELLO"]

    # State machine
    doc = ManagedDocument("RFC-042")
    assert doc.apply(DocumentEvent.SUBMIT) is DocumentState.UNDER_REVIEW
    assert doc.apply(DocumentEvent.APPROVE) is DocumentState.PUBLISHED
    assert doc.apply(DocumentEvent.ARCHIVE) is DocumentState.ARCHIVED
    try:
        doc.apply(DocumentEvent.REJECT)
        raise AssertionError("Debió fallar transición desde ARCHIVED")
    except StateTransitionError:
        pass


if __name__ == "__main__":
    _verify_structural_behavioral()
```
