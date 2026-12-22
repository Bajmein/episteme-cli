# Empaquetado, lockfiles, workspaces y publicación

Versiones verificadas en diciembre de 2026 (uv 0.14.0, ruff 0.17.8, ty 1.4.0, pytest 9.2.0): confirma la actual antes de fijarlas.

## Layout

```text
billing-service/
├── pyproject.toml
├── uv.lock
├── src/billing/
│   ├── __init__.py      # fachada pública mínima con __all__
│   ├── py.typed         # vacío; PEP 561, en toda biblioteca tipada distribuida
│   ├── domain/          # entidades, Decimal, errores, puertos Protocol
│   ├── application/     # casos de uso (solo importan domain/)
│   └── infrastructure/  # adaptadores SQL, HTTP, CLI
└── tests/{unit,integration}/
```

Organiza por capacidad de negocio (vertical slices), no por carpetas técnicas sueltas. Con layout plano, `pytest` desde la raíz mete `.` en `sys.path` y pasa aunque el wheel instalado no tenga submódulos, datos o `py.typed`.

## `pyproject.toml` raíz con workspace

```toml
[tool.uv]
default-groups = ["dev"]
exclude-newer = "2026-12-01T00:00:00Z"   # fecha reciente y coherente con tu matriz de Python

[tool.uv.workspace]
members = ["packages/*"]

[dependency-groups]
lint = ["ruff>=0.17.8"]
typing = ["ty>=1.4.0"]
security = ["bandit>=1.9.4", "pip-audit>=2.10.0"]
test = ["pytest>=9.2.0", "hypothesis>=6.170.28", "coverage>=7.18.0"]
dev = [
    { include-group = "lint" },
    { include-group = "typing" },
    { include-group = "security" },
    { include-group = "test" },
]

[tool.ruff.lint]
extend-select = ["PLC0415", "TID253"]

[tool.ruff.lint.flake8-tidy-imports]
banned-module-level-imports = []   # solo con medición real de -X importtime
```

## Miembro distribuible

```toml
[project]
name = "billing-api"
version = "1.2.0"
requires-python = ">=3.14"
license = "Apache-2.0"                      # expresión SPDX (PEP 639)
license-files = ["LICENSE*", "NOTICE*"]
dependencies = [
    "billing-domain>=1.2.0,<2.0.0",         # rango semver para cuando se publique suelto
    "pydantic>=2.14.4",
]

[project.optional-dependencies]
postgres = ["psycopg[binary]>=3.3.10"]      # capacidad de runtime que instala el consumidor

[tool.uv.sources]
billing-domain = { workspace = true }       # en desarrollo resuelve al hermano local

[build-system]
requires = ["uv_build>=0.14.0,<0.15"]
build-backend = "uv_build"
```

Workspace: un solo `uv.lock` para todos los miembros (`packages/<nombre>/{pyproject.toml,src/<nombre>/}`).

## Extras frente a grupos

| Criterio | `[project.optional-dependencies]` | `[dependency-groups]` (PEP 735) |
|---|---|---|
| Propósito | Capacidades opcionales de runtime | Desarrollo, QA, CI |
| En metadatos del wheel/sdist | Sí (`Provides-Extra`) | No |
| `pip install paquete[x]` | Sí | No |
| Exige `[project]` | Sí | No (sirve en repos de scripts) |
| Componer sin duplicar | Autorreferencia frágil | `{ include-group = "lint" }` |
| Flags de uv | `--extra`, `--all-extras` | `--group`, `--only-group`, `--all-groups`, `--no-dev` |

## Build backends

| Backend | Para | `[build-system].requires` |
|---|---|---|
| `uv_build` | Python puro con uv (defecto) | `["uv_build>=0.14.0,<0.15"]`: acota a la serie menor de uv y súbela a mano al actualizar uv |
| `hatchling` | Versionado dinámico por VCS, plugins, archivos generados | `["hatchling>=1.27"]` |
| `maturin` | Extensiones Rust/PyO3 (wheels `abi3`, `abi3t`) | `["maturin>=1.16,<2.0"]` |
| `scikit-build-core`, `meson-python` | C/C++/Cython/Fortran | según el proyecto |

## Lockfiles y metadatos

- `uv lock` produce `uv.lock`: universal (varias plataformas y Pythons), con hashes, grupos PEP 735 y workspaces.
- Interoperabilidad entre gestores o auditorías: `uv export --format pylock.toml --locked --no-dev -o pylock.toml` (PEP 751).
- SBOM CycloneDX: `uv export --format cyclonedx1.5 --locked --no-dev -o sbom.cdx.json`. PEP 770 permite además incrustar SBOM en `.dist-info/sboms/`, útil con dependencias vendoreadas o C estático.
- `exclude-newer` a una fecha anterior al lanzamiento de un Python nuevo (3.15.0: 2026-10-09) impide resolver sus wheels `cp315`/`cp315t`.
- PEP 794 (`import-names`, `import-namespaces` en `[project]`): declara los nombres de import de la distribución (`PyYAML` → `yaml`) para `ty`, `deptry` y editores. Úsalo cuando el nombre en PyPI difiera del import; sin verificar que `uv_build` 0.14 lo escriba en los metadatos.
- Licencias: SPDX en `license` más `license-files`; los classifiers `License :: ...` y las tablas `{ text = ... }`/`{ file = ... }` están deprecados.

## Publicar en PyPI (Trusted Publishing, OIDC)

Configura el Trusted Publisher en PyPI (repositorio, workflow y entorno exactos). Nunca `PYPI_API_TOKEN` de larga vida ni firmas PGP (PEP 761). `uv publish` y `pypa/gh-action-pypi-publish` generan y suben las atestaciones PEP 740.

```yaml
name: Publish to PyPI
on:
  release:
    types: [published]

permissions: {}

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10
        with:
          enable-cache: true
      - run: uv build --package billing-api
      - run: uv export --format pylock.toml --locked --no-dev -o dist/pylock.toml
      - run: uv export --format cyclonedx1.5 --locked --no-dev -o dist/sbom.cdx.json
      - uses: actions/upload-artifact@v7
        with:
          name: release-dists
          path: dist/

  publish:
    needs: build
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      id-token: write   # lo único que necesita el job de publicación
    steps:
      - uses: actions/download-artifact@v7
        with:
          name: release-dists
          path: dist/
      - uses: astral-sh/setup-uv@v10
      - run: uv publish dist/*.whl dist/*.tar.gz
```

Fija las acciones por SHA si la política del repo lo pide, y valida con `zizmor`. En contenedores de producción, `uv sync --frozen --no-dev`: sin `--no-dev` entran `pytest`, `ruff` y `ty` en la imagen.

## Comandos de verificación

```bash
uv run deptry src/                                            # dependencias fantasma, sin uso, transitivas
uv run ruff check --select PLC0415,TID253,F401,F403 src/      # imports locales, pesados, reexportaciones
python -X importtime=2 -m billing.application.use_cases       # mide arranque (≥3.14; =2 marca cacheados)
```
