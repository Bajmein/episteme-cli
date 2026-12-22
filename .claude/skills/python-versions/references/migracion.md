# Migración de 3.12/3.13 a 3.14, 3.15 y 3.15t

Verificado en diciembre de 2026 con uv 0.14.0, ruff 0.17.8, ty 1.4.0 y pytest 9.2.0. Confirma las versiones actuales antes de fijarlas. Aplica los pasos con herramientas, no con edición manual ad hoc.

## Secuencia por pasos

1. **Preparar sobre la rama actual (3.12/3.13).** Actualiza las herramientas y corre `uv run python -W error::SyntaxWarning -W error::DeprecationWarning -m pytest`. Corrige los `SyntaxWarning` de `finally` (PEP 765, `B012`), las llamadas a `PurePath.is_reserved()` y los usos de políticas de event loop.
2. **Fijar objetivo.** `requires-python = ">=3.14"` (o `">=3.15"`) y `target-version = "py314"` en `[tool.ruff]`. Luego `ruff check --select UP --fix`: `UP040` (`TypeAlias`), `UP046` (clase genérica) y `UP047` (función genérica) migran a PEP 695, y `UP037` quita comillas redundantes. `UP043` solo quita argumentos de tipo por defecto redundantes (`Generator[int, None, None]`).
3. **Quitar `from __future__ import annotations`.** Con base `≥3.14` fuerza anotaciones `str`, impide `__annotate__` y degrada la resolución en Pydantic `≥2.12`.
4. **Auditar la introspección de anotaciones.** Busca `obj.__annotations__` y `getattr(obj, "__annotations__")` (el auditor de `ejemplos.md` lo hace) y sustitúyelos por `annotationlib.get_annotations(obj, format=Format.FORWARDREF)`.
5. **Corregir rupturas antes de cambiar de intérprete.** `B012`, `sqlite3.connect()` con más de un posicional, `PurePath.is_reserved()` por `ntpath.isreserved()`, `set_event_loop_policy` por `asyncio.Runner(loop_factory=...)`.
6. **Puente de tipado con base 3.14.** Declara `typing-extensions>=4.16.0` para `TypedDict(closed=True)`, `extra_items`, `TypeForm` y `@disjoint_base`; al subir a 3.15 pasan a `typing` sin más cambios.
7. **Imports locales y perezosos.** Activa `PLC0415` y aplica la política del proyecto: subir al nivel de módulo, o `lazy import` en `≥3.15`.
8. **Matriz de CI con advertencias estrictas.** `pytest` y `ty check` sobre `3.14`, `3.15`, `3.14t` y `3.15t`, sin `SyntaxWarning`, sin `DeprecationWarning` propios y sin carreras bajo free-threading.

## Por salto

- **A 3.14:** añade 3.14 a la CI (`uv sync --python 3.14 --frozen --all-groups`), audita `.__annotations__`, retira el `__future__` de anotaciones en módulos nuevos, verifica `encoding="utf-8"` (`ruff check --preview --select PLW1514` y `-X warn_default_encoding`) y revisa `multiprocessing` por el cambio a `forkserver` en Linux.
- **A 3.15:** añade 3.15 a la CI, pasa `sqlite3.connect()` a argumentos por nombre (salvo `database`), cambia `math.gcd/isqrt/comb` por `math.integer` si `requires-python >= 3.15`, migra a `lazy import` los módulos pesados medidos (antes `TID253` más import local) y adopta `profiling.sampling` para diagnosticar.
- **A 3.15t (opcional):** job de CI con `python3.15t` y `PYTHON_GIL=0`; `assert sys._is_gil_enabled() is False` tras importar todas las dependencias (incluidas las de Rust con PyO3); `-X context_aware_warnings`; pruebas de contención con `threading.Barrier`.
- **Cierre de higiene:** actualiza `requires-python`, `uv lock`, y corre `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check --python-version 3.14 && uv run ty check --python-version 3.15`, `uv run pytest`, `uv run pip-audit --strict --locked` y `uv run bandit -c pyproject.toml -r src/`.

## Comandos de auditoría de versiones

```bash
uv run ruff check --preview --select UP,B012,PLW1514 .
uv run ty check --python-version 3.14 .
python3.15 -W error::SyntaxWarning -m compileall -q src/
python3.15 -W error::SyntaxWarning -W error::DeprecationWarning -m pytest
uv sync --frozen --all-groups
```

## Madurez al 2026-12-21

| Capacidad | Estado | Si necesitas 3.14 |
|---|---|---|
| `annotationlib`, `t-strings`, `concurrent.interpreters`, `compression.zstd`, `pdb -p` | Estable `≥3.14` | En 3.12/3.13, PEP 563 con cuidado y consultas parametrizadas |
| `lazy import` | Estable `≥3.15`, solo a nivel de módulo (`if`, `for`, `with`, `match` sí; `def`, `class`, `try`, `import *` dan `SyntaxError`) | `TID253` e import local |
| `frozendict`, `sentinel`, `math.integer`, unpacking en comprensiones, UTF-8 por defecto | Estable `≥3.15` | `MappingProxyType`, centinela propio, `math.*`, bucles, `encoding="utf-8"` |
| Tachyon y frame pointers | Estable `≥3.15` | `py-spy`, `scalene`, `cProfile` |
| `TypedDict` cerrado, `TypeForm`, `@disjoint_base` | Estable `≥3.15` | `typing_extensions>=4.16.0` |
| C-API moderna (`abi3t`, `PyModExport_*`, `PySlot`, `PyBytesWriter`, `PyInterpreterGuard`) | Estable `≥3.15`; `abi3t` **[opt-in]** al compilar | PyO3 0.30.1 o C-API de 3.14 con `Py_MOD_GIL_NOT_USED` |
| Free-threading | Oficial y **[opt-in]** | `InterpreterPoolExecutor` o `forkserver` |
| JIT | **[experimental]** | Sin alternativa: no activar sin benchmark |
| Rasgos de `[3.16 alpha]` | Alpha | `x if x is not None else default`, `re` estándar |

PEP 2026 (CalVer) quedó rechazada y PEP 759 (wheels externos) retirada: usa PEP 708 e índices seguros.
