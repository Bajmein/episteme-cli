---
name: python-architecture
description: "Estructura de proyectos Python: layout src/, __all__, imports locales y lazy import, pyproject, uv_build, dependency-groups, workspaces, hexagonal con Protocol, auditor AST y publicar en PyPI con OIDC. No cubre versiones (python-versions), tipos (python-typing) ni CI de tests (python-testing)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-architecture

Layout, imports, `pyproject.toml`, uv, workspaces, arquitectura hexagonal y publicación de paquetes Python (baseline ≥3.14; novedades ≥3.15; uv 0.14).
Modelo mental: la frontera pública de un paquete es un contrato semver y las dependencias internas apuntan siempre hacia el dominio.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-21** (todas las versiones). Al organizar un paquete o diseñar su núcleo de negocio: layout `src/`, `__all__` en cada frontera pública y dominio aislado de adaptadores I/O y frameworks mediante puertos `Protocol`, con un auditor AST en CI. Motivo: sin `src/`, `pytest` importa el árbol de trabajo y oculta fallos de empaquetado; sin auditor, las capas se erosionan.
- **R-22** (≥3.14, ≥3.15). Al importar dentro de un módulo: imports en cabecera (`PLC0415`); `if TYPE_CHECKING:` solo para tipos, sin comillas; import local (`TID253`, 3.14) o `lazy import` (PEP 810, ≥3.15) únicamente para módulos pesados medidos con `-X importtime=2`. Motivo: un import local nunca resuelve un ciclo, solo lo esconde.
- **R-23** (uv 0.14). Al declarar dependencias de desarrollo o elegir backend: `lint`, `typing`, `security`, `test` y `dev` en `[dependency-groups]` (PEP 735); `[project.optional-dependencies]` solo para extras de runtime; `uv_build>=0.14.0,<0.15` en Python puro. Motivo: los extras se publican en los metadatos del wheel; los grupos no.
- **R-24** (uv 0.14). Al fijar metadatos y resolución: licencia SPDX (`license` y `license-files`, PEP 639), `import-names` (PEP 794) cuando el import difiera del nombre en PyPI y `exclude-newer` en `[tool.uv]`. Motivo: auditoría legal y de nombres, y ventana de enfriamiento ante paquetes recién comprometidos.
- **R-25** (todas las versiones). Al publicar a PyPI desde CI: solo Trusted Publishing (OIDC) con atestaciones PEP 740 y SBOM CycloneDX; nunca tokens estáticos ni firmas PGP (PEP 761). Motivo: sin secretos persistentes y con procedencia verificable.

## Decidir

Elige por el tipo de proyecto primero, luego por el contexto de import:

| Situación | Usa | Por qué |
|---|---|---|
| Python puro con uv | `src/` + `uv_build>=0.14.0,<0.15` | Sin sombreado en tests, sin configuración extra |
| Versionado por VCS, plugins o archivos generados | `hatchling>=1.27` | `uv_build` no los admite |
| Extensión nativa Rust/PyO3 | `maturin>=1.16,<2.0` | Wheels `abi3` y `abi3t` |
| C, C++, Cython, Fortran | `scikit-build-core` o `meson-python` | CMake o Meson nativos |
| Monorepo con librería, API y CLI | `[tool.uv.workspace]` + `{ workspace = true }` | Un `uv.lock`, entorno editable coherente |
| Herramientas de CI/lint/test | `[dependency-groups]` | No contaminan PyPI |
| Driver o capacidad opcional del consumidor | `[project.optional-dependencies]` | `pip install paquete[extra]` |
| Lockfile entre herramientas o auditorías | `uv export --format pylock.toml --locked --no-dev` | Estándar PEP 751 |
| Publicar desde GitHub Actions | OIDC + `uv publish`, `id-token: write` solo en el job de publicación | Sin tokens, con atestaciones |
| CLI o hook con módulo pesado medido | 3.14: import local + `TID253`; ≥3.15: `lazy import` | Arranque en frío sin romper `PLC0415` |
| Dependencia opcional con fallback | `try`/`except ImportError` a nivel de módulo | `lazy` dentro de `try` es `SyntaxError` |
| Ciclo de importación | Extrae contratos o invierte la dependencia; `TYPE_CHECKING` si es solo de tipos | Ni local ni `lazy` lo eliminan |
| Evitar que el dominio importe infraestructura | Test con auditor AST | Falla el build ante imports absolutos, relativos o dinámicos |

## Gotchas

- `lazy import` es `SyntaxError` en `def`, `class`, `try`/`except`/`finally`, `lazy from m import *` y `lazy from __future__ import`. Solo es perezoso en ámbito de módulo (y dentro de `if`, `for`, `with`, `match` a ese nivel).
- `__lazy_modules__ = [...]` es perezoso en ≥3.15 e inmediato en 3.14: sirve para una base dual, no para diferir carga en 3.14.
- Un typo en `lazy from pkg import typo` salta al usar el nombre, no al importar. Ejercita todas las rutas o fuerza la carga en un test.
- `lazy import` no rompe ciclos reales: si el ciclo se recorre durante la inicialización, falla igual.
- En un import relativo, `node.module` no lleva el prefijo del paquete: `from ..infrastructure.x import Y` en `billing/domain/o.py` da `"infrastructure.x"`. El auditor AST debe resolverlo con `node.level` y la ruta bajo `src/`.
- Sin `__all__`, lo importado en `__init__.py` se toma por API pública y rompe `F401`, `F403` y `ty`.
- `exclude-newer` anterior al lanzamiento de un Python nuevo (3.15.0: 2026-10-09) impide resolver sus wheels `cp315` y `cp315t`: usa una fecha reciente.
- `uv sync --frozen` sin `--no-dev` mete `pytest`, `ruff` y `ty` en la imagen de producción.
- `uv_build` va acotado a la serie menor de uv: al subir de serie, cambia la cota a mano.
- Los classifiers `License :: ...` y las tablas `{ text = ... }` o `{ file = ... }` de `license` están deprecados por PEP 639.
- Cada miembro de un workspace mantiene su rango semver en `[project.dependencies]` y apunta al hermano con `[tool.uv.sources]`; sin el rango, publicarlo suelto deja una dependencia sin versión.
- Una biblioteca tipada distribuida lleva un `py.typed` vacío dentro del paquete; sin él, los consumidores no ven sus tipos.
- El job de publicación pide solo `id-token: write`; construir y exportar (`uv build`, `uv export`) va en otro job con `contents: read`.
- `uv export --format cyclonedx1.5 --locked --no-dev` da el SBOM del entorno bloqueado; PEP 770 sirve para incrustarlo en el wheel cuando hay dependencias vendoreadas.
- `importlib.util.LazyLoader` no admite `from paquete import simbolo` y falla fuera de contexto: no lo uses en vez de `lazy import`.
- En un servidor de larga vida el coste de importar se amortiza: no registres módulos en `banned-module-level-imports` sin una captura de `-X importtime=2` de un punto de entrada sensible a latencia.

## Checklist

Cinco puntos, de arquitectura a publicación:

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-ARQ-01 | CRITICAL | Tests AST de fronteras (`uv run pytest`); el layout, a mano: ¿existe `src/<paquete>/`? | El dominio importa frameworks web, clientes HTTP o drivers de base de datos, o un paquete distribuible no tiene layout `src/` |
| CR-ARQ-02 | WARNING | `uv run ruff check --select PLC0415,TID253,TC` | Hay un import local fuera de la lista medida, o un ciclo de tipos resuelto con import local en vez de `if TYPE_CHECKING:` |
| CR-ARQ-03 | WARNING | Revisión manual: mira `[project.optional-dependencies]` y `[build-system].requires` | Hay herramientas de desarrollo en `[project.optional-dependencies]` en vez de `[dependency-groups]`, o `uv_build` sin cota `<0.15` |
| CR-ARQ-04 | WARNING | Revisión manual: mira `license`, `[tool.uv]` y el `__all__` de cada `__init__.py` público | Falta la licencia SPDX, falta `exclude-newer` en `[tool.uv]`, o un paquete público no declara `__all__` en su frontera |
| CR-ARQ-05 | CRITICAL | Revisión manual: busca `PYPI_API_TOKEN`, `password:` y `id-token: write` en `.github/workflows/` | Se publica a PyPI con un token estático (`PYPI_API_TOKEN`) en vez de Trusted Publishing OIDC con atestaciones PEP 740 |

Complementos: `uv run deptry src/` y `python -X importtime=2 -m <paquete>.<entrada>`.

Antes de dar por buena una estructura nueva: layout `src/`, `py.typed`, `__all__`, grupos PEP 735, cota de `uv_build`, SPDX, `exclude-newer` y un test de fronteras en verde.

## Referencias

- [references/empaquetado.md](references/empaquetado.md): `pyproject.toml` de workspace y de miembro, extras frente a grupos, backends, lockfiles, SBOM y workflow de publicación OIDC con versiones de paquetes. Ábrelo al crear o cambiar un `pyproject.toml` o un workflow de release.
- [references/imports.md](references/imports.md): política de imports locales, tabla por contexto y detalle de `lazy import` (sintaxis, API, puente 3.14 a 3.15). Ábrelo ante un ciclo, un arranque lento o una migración a PEP 810.
- [references/hexagonal.md](references/hexagonal.md): capas, raíz de composición y los cinco casos del auditor AST. Ábrelo al diseñar el núcleo o escribir el test de fronteras.
- [references/ejemplos.md](references/ejemplos.md): hexagonal ejecutable, auditor AST completo, `lazy import` y contrastes ❌/✅. Ábrelo para copiar código.

## Skills hermanas

- `python-versions`: `requires-python`, novedades 3.14 y 3.15, migración.
- `python-functions-classes`: dataclass, Protocol o ABC, firmas.
- `python-typing`: `TYPE_CHECKING`, anotaciones diferidas, ty.
- `python-testing`: pytest, CI, cobertura y el test de fronteras.
