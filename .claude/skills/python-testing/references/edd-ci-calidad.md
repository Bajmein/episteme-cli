# EDD, calidad canónica y CI

Versiones verificadas en diciembre de 2026: uv 0.14.0, ruff 0.17.8, ty 1.5.0, bandit 1.9.4, pip-audit 2.10.0, coverage 7.18.0, pytest 9.2.0, `actions/checkout` v7 (7.0.1), `astral-sh/setup-uv` v10 (10.4.2). Confirma la versión actual de cada una antes de fijarla.

## Ciclo EDD (Eval-Driven Design)

Un agente que trabaja contra requisitos en prosa ambigua tiende a racionalizar errores o a hacer cambios especulativos. EDD convierte cada criterio de aceptación en un contrato ejecutable antes de implementar:

1. **Especificación estructurada**: `GIVEN <estado inicial> WHEN <acción> THEN <invariante observable>`.
2. **Evals ejecutables**: cada regla pasa a un test mínimo con aserciones precisas sobre valores y excepciones de dominio.
3. **RED verificada**: corre `pytest` y confirma que falla por la lógica ausente, no por `ImportError` ni `SyntaxError` del arnés.
4. **GREEN mínima**: la solución más simple que cumple el contrato y respeta los límites de arquitectura.
5. **Escalera barato → caro**: ninguna tarea termina sin superarla en orden.

| Peldaño | Comando | Latencia típica |
|---|---|---|
| 1. Lint y formato | `uv run ruff check . && uv run ruff format --check .` | <200 ms |
| 2. Tipos | `uv run ty check` | <500 ms |
| 3. Focalizadas | `uv run pytest tests/unit/test_target.py -q` | <1 s |
| 4. Suite y cobertura | `uv run coverage run -m pytest && uv run coverage report` | 2-15 s |
| 5. Seguridad e higiene | `uv run bandit -c pyproject.toml -r src && uv run deptry . && uv run vulture && uv run pip-audit` | 2-10 s |

Las latencias son orientativas de una base de código pequeña.

## Hooks de agente

- `PostToolUse` tras editar `.py`: `uv run ruff check <archivo>` y `uv run ty check <archivo>`; diagnósticos por `stderr` y salida con código 2: en Claude Code un `PostToolUse` no puede bloquear (la herramienta ya corrió), pero con exit 2 el agente ve el `stderr` y corrige antes de acumular deuda.
- `Stop` antes de cerrar el turno: la suite focalizada o completa, y bloquea el cierre si falla. Lee `stop_hook_active` del payload y, si es verdadero, no vuelvas a bloquear: sin esa guarda el hook entra en bucle. El contrato de los hooks (payload, códigos de salida) está en `python-cli` y en https://code.claude.com/docs/en/hooks.
- Regla anti-evasión: no «poner en verde» con `# noqa`, `# ty: ignore`, `@pytest.mark.skip`, `pragma: no cover` injustificado ni aserciones más débiles. Toda supresión lleva código de regla explícito y justificación revisable por una persona.

## Calidad en `pyproject.toml`

- **uv**: para Python puro, `uv_build>=0.14.0,<0.15` (acota a la serie menor de uv y cámbialo a mano al subir de serie). Fija `exclude-newer` en `[tool.uv]` con una fecha posterior al lanzamiento de las versiones de tu matriz.
- **ruff**: activa `T20` si ignoras `T201` en `scripts/`; `ANN` coherente con `ty`; `TC`; `TID253` y `PLC0415` para imports locales pesados; `ASYNC`, `S`, `B`, `SIM`, `PERF`, `FURB`, `RUF`, `PT`. Verifica el formato en CI con `ruff format --check .` además de `ruff check`.
- **ty** (la guía de origen lo da por estable desde diciembre de 2026; sin verificar): `[tool.ty.environment]` y `[tool.ty.rules]`; migración progresiva con `--update-baseline` (`ty-baseline.json`); la regla preview `missing-direct-dependency` requiere `project-manager.project = "uv"` y entorno sincronizado. La configuración de tipos es de `python-typing`.
- **bandit**: complementa las reglas `S` de ruff con dos ejes (severidad y confianza) para políticas de bloqueo. **deptry**: imports reales frente a `[project.dependencies]`. **vulture**: código muerto por AST, útil con alta cadencia de edición asistida. **pip-audit**: entorno o lockfile contra OSV y PyPA Advisory Database.
- **coverage** con `core = "sysmon"` (PEP 669) sustituye a `sys.settrace()` (200 a 400 % de sobrecarga) por eventos de la VM con menos del 5 %, y hace viable `branch = true` en cada ejecución de CI.
- **Avisos**: en vez de `python -W error`, `filterwarnings` acotado en `[tool.pytest]` (`"error"` más excepciones `ignore::DeprecationWarning:paquete` con fecha de revisión).

Config mínima de pytest, cobertura y ruff, verificada con pytest 9.2.0 y ruff 0.17.8:

```toml
[tool.pytest]
minversion = "9.0"
testpaths = ["tests"]
addopts = ["-ra", "--quiet"]
strict = true
filterwarnings = [
    "error",
    # "ignore::DeprecationWarning:third_party_pkg",  # excepción fechada
]

[tool.coverage.run]
branch = true
source = ["src"]
core = "sysmon"

[tool.coverage.report]
fail_under = 90
show_missing = true
exclude_lines = [
    "pragma: no cover",
    "if TYPE_CHECKING:",
    "raise NotImplementedError",
    "if __name__ == .__main__.:",
]

[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "UP", "ANN", "SIM", "TC", "T20", "PTH", "PL", "S", "PT", "PERF", "ASYNC", "FURB", "RUF"]

[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["S101"]
"scripts/**/*.py" = ["T201"]
```

Grupos de desarrollo (PEP 735) para que CI sincronice todo con `--all-groups`:

```toml
[dependency-groups]
lint = ["ruff>=0.17.8"]
typing = ["ty>=1.4.0"]
security = ["bandit[toml]>=1.9.4", "pip-audit>=2.10.0"]
hygiene = ["deptry>=0.23.0", "vulture>=2.14"]
test = ["anyio>=4.16.0", "coverage[toml]>=7.18.0", "hypothesis>=6.170.28", "pytest>=9.2.0"]
dev = [
    { include-group = "lint" },
    { include-group = "typing" },
    { include-group = "security" },
    { include-group = "hygiene" },
    { include-group = "test" },
]
```

## Workflow de CI

Estructura de GitHub Actions; acciones verificadas en diciembre de 2026. `pip-audit --strict --locked` y `ruff check --output-format=github` existen en las versiones indicadas.

```yaml
name: Quality and Compatibility Matrix

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  static-quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10
        with:
          version: "0.14.0"
          enable-cache: true
      - run: uv sync --frozen --all-groups
      - run: uv run ruff check --output-format=github .
      - run: uv run ruff format --check .
      - run: uv run ty check
      - run: uv run bandit -c pyproject.toml -r src
      - run: uv run vulture
      - run: uv run deptry .
      - run: uv run pip-audit --strict --locked

  test-matrix:
    needs: static-quality
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.14", "3.14t", "3.15", "3.15t"]
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10
        with:
          version: "0.14.0"
          enable-cache: true
      - run: uv python install ${{ matrix.python-version }}
      - run: uv sync --frozen --all-groups --python ${{ matrix.python-version }}
      - run: |
          uv run --no-sync --python ${{ matrix.python-version }} coverage run -m pytest
          uv run --no-sync --python ${{ matrix.python-version }} coverage report
```

- Las entradas `t` son las builds free-threaded (PEP 779 en 3.14; en 3.15, con `abi3t`, PEP 803). Quítalas si el proyecto no declara soporte free-threaded.
- Pasa `permissions` más amplios solo por job y con motivo (p. ej. `pull-requests: write` para comentar).

## Verificación recomendada de punta a punta

```text
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run coverage run -m pytest && uv run coverage report && uv run bandit -c pyproject.toml -r src && uv run deptry . && uv run vulture
```
