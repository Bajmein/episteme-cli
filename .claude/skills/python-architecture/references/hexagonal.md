# Hexagonal y gobernanza de fronteras

Las dependencias internas apuntan siempre hacia el dominio. La frontera pública de un paquete es un contrato semver: lo que no está en `__all__` (o empieza por `_`) puede cambiar sin romperlo.

## Capas

- `domain/`: entidades, value objects inmutables (`@dataclass(frozen=True, slots=True)`), `Decimal` para dinero, `NewType` para identificadores, errores de dominio y puertos como `typing.Protocol`. Cero imports de `sqlite3`, `psycopg`, `httpx`, frameworks web ni variables de entorno.
- `application/`: casos de uso que reciben los puertos por constructor y orquestan reglas y transacciones; no instancian adaptadores.
- `infrastructure/`: adaptadores que cumplen los puertos estructuralmente, sin heredar. Los adaptadores en memoria sirven de fakes deterministas en tests unitarios.
- Raíz de composición: una única función o módulo (`bootstrap.py`, `make_invoice_use_case(...)`) que lee configuración y cablea adaptadores a casos de uso. Sin service locators globales ni contenedores por reflexión: el constructor explícito hace el grafo auditable y verificable por `ty`.

Código completo en [ejemplos.md](ejemplos.md).

## Auditor AST en CI

Un test que parsea `src/<pkg>/domain/**/*.py` con `ast` (sin importar ni ejecutar) y falla si hay un import prohibido. Casos que un script ingenuo deja escapar:

1. Imports absolutos: `import pkg.infra`, `from pkg.infra import db` y `from pkg import infra` (comprueba también `modulo.nombre` de cada alias).
2. Relativos (`node.level > 0`): `from ..infrastructure.sqlite_repo import X` dentro de `billing/domain/orders.py` trae `node.module == "infrastructure.sqlite_repo"`, sin el prefijo `billing.`. Resuelve el paquete real desde la ruta del archivo respecto a `src/` y `level`.
3. Bloques `if TYPE_CHECKING:`: referencias solo estáticas; se controlan con un flag `allow_type_checking`.
4. Dinámicos: `importlib.import_module("...")` y `__import__("...")` con literales prohibidos; en dominio puro, prohíbe también los argumentos no literales. El ejemplo sigue alias de `importlib` y `from importlib import import_module as x`, y lee `name=`. Límite: no sigue reasignaciones (`f = importlib.import_module`) ni `getattr`.
5. `lazy` (≥3.15): `lazy import` y `lazy from` producen los mismos nodos con `is_lazy == 1`; el mismo visitante los intercepta.

Complementos: `uv run ruff check --select PLC0415,TID253,TC`, `deptry`, y `__all__` explícito en cada `__init__.py` público (sin él, los símbolos importados se confunden con API pública y fallan `F401`/`F403` y `ty`).
