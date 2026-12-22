# Imports: cabecera, TYPE_CHECKING, locales y `lazy import`

## Política

Imports al inicio del archivo (`PLC0415` activo). Un import local no resuelve ciclos: solo oculta cuándo estallan. Si el módulo ya está en `sys.modules` y terminó de inicializarse, el import local no toma locks, pero sí dificulta el mantenimiento y un solo import accidental a nivel de módulo lo anula. `deptry` detecta imports locales (salvo bajo `TYPE_CHECKING`).

Excepciones tasadas:

1. Ciclo solo de tipos: `if TYPE_CHECKING:` sin comillas ni `from __future__ import annotations` (anotaciones diferidas, ≥3.14). Ciclo de runtime: extrae contratos a un submódulo común o invierte la dependencia.
2. Módulo pesado medido: mide con `python -X importtime=2 -c "import <entrypoint>"` (≥3.14). Recomendación por defecto: lista `banned-module-level-imports` vacía hasta tener mediciones; cuando un módulo supere ~20 ms acumulados en un punto de entrada sensible a latencia (CLI, hook, worker efímero), regístralo. En 3.14: import local más `TID253`. En ≥3.15: `lazy import`. En un servidor de larga vida el arranque se amortiza: no lo apliques.
3. Dependencia opcional o de plataforma: `try`/`except ImportError` o `if sys.platform == ...:` a nivel de módulo.
4. Submódulos perezosos de una biblioteca: `__getattr__` de módulo (PEP 562) en 3.14; `lazy from` en ≥3.15.

No registres un módulo con efectos al importarse (plugins, codecs): la carga diferida los rompe.

## Tabla

| Contexto | ¿Local? | ≥3.14 | ≥3.15 |
|---|---|---|---|
| Romper un ciclo | No | Reestructurar; `TYPE_CHECKING` si es solo de tipos | Igual: `lazy` no elimina ciclos reales |
| Subcomando CLI con dependencia pesada medida | Sí, con `TID253` | Import local + `banned-module-level-imports` | `lazy import` a nivel de módulo (o `__lazy_modules__`) |
| Dependencia opcional con fallback | No | `try`/`except ImportError` a nivel de módulo | Igual (`lazy` en `try` es `SyntaxError`) |
| Código por sistema operativo | No | `if sys.platform == ...:` | `if sys.platform == ...: lazy import ...` |
| Submódulos perezosos en `__init__.py` | No | `__getattr__` (PEP 562) | `lazy from pkg import sub` |

`importlib.util.LazyLoader` queda descartado: la documentación oficial advierte de errores fuera de contexto y no admite `from paquete import simbolo`.

## `lazy import` (PEP 810, ≥3.15)

- `lazy import mod` y `lazy from pkg import name` vinculan un proxy `types.LazyImportType`; la carga ocurre, de forma atómica, en el primer acceso al nombre.
- Permitido: ámbito de módulo y dentro de `if`, `for`, `with`, `match` a nivel de módulo.
- `SyntaxError`: dentro de `def`/`async def`, `class`, `try`/`except`/`finally`; `lazy from mod import *`; `lazy from __future__ import ...`.
- Puente 3.14 → 3.15: `__lazy_modules__ = ["json", "csv"]` al principio del archivo; perezoso en ≥3.15, inmediato y sin error en 3.14. No difiere nada en 3.14.
- Global: `-X lazy_imports=all` o `PYTHON_LAZY_IMPORTS=all` (defecto `normal`). API: `sys.set_lazy_imports()`, `sys.get_lazy_imports()`, `sys.set_lazy_imports_filter(callable)`, `sys.lazy_modules`. En el AST, `ast.Import` y `ast.ImportFrom` traen `is_lazy` (0 o 1).
- Un nombre mal escrito o un error de inicialización salta en el primer uso (el traceback cita la declaración `lazy` y el acceso). Ejercita todas las rutas en tests o fuerza la carga con un test de importación explícita.
- Para pasar de `TID253` a `lazy import`, sube `requires-python` a `">=3.15"` y retira el módulo de la lista.
