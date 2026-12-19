# Desarrollo

[← Volver al README](../README.md)

```bash
uv sync
uv run ruff check
uv run pytest -n auto   # suite completa; un archivo o un test suelto, sin -n
# lo que además corre el job lint del CI:
uv run ty check
uv run bandit -c pyproject.toml -r src scripts -q
uv run vulture
uv run deptry .
uv run zizmor .github/workflows
# arrancar un componente a mano con el vault de prueba (no lo corre el CI; hace falta el
# componente instalado en el entorno, p. ej. episteme-mod-memory):
uv run python -m episteme serve memory --vault "$PWD/tests/fixtures/vault" --project fabrik
```

Qué correr según lo que cambias:

| Cambias | Corres |
|---|---|
| Python de `src/`, `scripts/` o `tests/` | `ruff check`, `ty check`, `pytest -n auto`, `bandit` |
| Borras código | lo anterior + `vulture` |
| Dependencias (`pyproject.toml`, `uv.lock`) | lo anterior + `deptry .` |
| `.github/workflows/` | `zizmor` |
| Solo Markdown o `docs/` | nada local (el CI salta `test`, pero `lint` corre siempre) |
| Tipos | `ty check` |

`-n auto` va en los comandos y no en `addopts` de `pyproject.toml`: con `addopts`, `pdb` deja de funcionar y un test suelto arranca más lento (levanta los workers de xdist). `lint` corre siempre, también con solo Markdown: `zizmor` y `deptry` miran lo que no es Python, y `lint` y `test` son los checks obligatorios del ruleset de `main`. `ruff format` no se usa: reformatearía decenas de archivos.

Los tests copian `tests/fixtures/vault/` a un directorio temporal antes de escribir. Los de la CLI y del arranque usan un componente falso (`tests/fake_component.py`: un paquete con sus entry points, registrado con `install_fake_component`), porque los módulos reales viven en sus repos; arrancan su servidor por stdio con el cliente del SDK de MCP.

El paquete pide Python 3.14 o superior (`requires-python`); el repo se desarrolla y se prueba en 3.15, fijado en `.python-version`, que es la versión que `uv` usa aquí y en el CI (Linux y Windows).

Dependabot solo abre PR de seguridad. `.github/dependabot.yml` cubre los ecosistemas `uv` y `github-actions` con `open-pull-requests-limit: 0`: eso apaga los PR de versión, que molestaban al CI, y deja los de seguridad, que tienen su propio límite. Las actualizaciones de seguridad de cada ecosistema llegan juntas en un solo PR (`groups` con `applies-to: security-updates`), con las etiquetas `dependencias` y `seguridad` y el prefijo `fix(deps)` (Python) o `ci(deps)` (acciones). Las alertas están activas desde que el repo es público (16-11-2026) y los PR corren en `ubuntu-latest`.

Imgbot comprime las imágenes de `static/` según `.imgbotconfig`: una vez al mes, sin pérdida y solo si ahorra 20 KB o más. El PR sale como `[ImgBot] Optimize images`: el título personalizado (`prTitle`) es solo de los planes de pago, así que al mezclarlo con squash se pone a mano `chore: optimize images`.

El CI tiene cuatro workflows: `ci.yml`, `ci-windows.yml`, `dependency-review.yml` y `release.yml`, que publica en PyPI o TestPyPI solo a mano, con `workflow_dispatch`; un tag ya no publica (ver «Publicar una versión»). `ci.yml` (`lint` y `test` en Linux) corre en `ubuntu-latest`; en un repo público los runners estándar de GitHub no gastan cuota. `setup-uv` guarda en la caché de Actions las dependencias de uv (lo hace por defecto en los runners de GitHub) y el Python de `.python-version` (`cache-python: true`). Los dos jobs `test` (Linux y Windows) corren `uv run pytest -n auto --cov --cov-report=xml` y suben el informe a [Codecov](https://app.codecov.io/gh/Bajmein/episteme) por OIDC (`codecov/codecov-action` con `use_oidc: true`; `id-token: write` va solo en el job `test`), sin token ni secreto, con los flags `linux` y `windows`; Codecov comenta en cada PR la cobertura de las líneas cambiadas, y sus checks son informativos (`codecov.yml`): no bloquean el merge. La configuración de la cobertura está en `[tool.coverage.run]` de `pyproject.toml`: mide `episteme` con ramas y también el servidor que arrancan los tests de integración en un subproceso (`patch = ["subprocess"]`). Para eso, `mcp_client` de `tests/conftest.py` le pasa las variables `COVERAGE_*` y también `TZ`, que el SDK no pasa: sin ella, el servidor usa `/etc/localtime`. En local: `uv run pytest --cov` (o `--cov-report=term-missing` para ver las líneas sin cubrir). `-n auto` (de `pytest-xdist`) reparte los tests entre los núcleos: en CI es lo que baja `test` de unos 9 minutos en Windows y 4,5 en Linux a una fracción; en local sirve para la suite completa (`uv run pytest -n auto`), no para un solo archivo. En Windows, además, se apaga el escaneo en tiempo real de Defender durante el job, porque los tests crean miles de archivos temporales. En un PR, el job `changes` de `ci.yml` salta `test` si solo cambian Markdown, `docs/`, `static/` o `LICENSE` fuera de `src/` y `tests/`: un job saltado cuenta como aprobado para el check obligatorio, y en `main` los tests corren siempre. El job `lint` corre además `zizmor` sobre los workflows. `ci-windows.yml` corre los tests en `windows-latest` (en un repo público no gasta cuota) en `main` y en los PR que cambian `src/`, `tests/`, `scripts/`, `pyproject.toml`, `uv.lock`, `.python-version` o el propio workflow (y a mano, con `workflow_dispatch`), solo cuando el repo es público (lo es): en un repo privado se saltaría, igual que `dependency-review`. `dependency-review.yml` revisa las dependencias de cada PR (`actions/dependency-review-action`, falla con severidad alta o más) y también corre solo en un repo público. En `ci.yml` y `ci-windows.yml`, un push nuevo cancela la ejecución anterior de la misma rama.

El banner es `static/banner-episteme.jpg` (1600 px de ancho, JPEG progresivo). El badge de versión de la cabecera es estático: se cambia en cada release, junto con la versión fijada (`episteme-memory==X.Y.Z`) de los ejemplos de instalación.

Los diagramas del README y de `docs/` están en `static/diagrams/`: cada uno es un HTML (la fuente, hecho con el plugin diagram-design en su variante oscura) y el PNG que se incrusta, exportado del HTML a 2x. Si cambia el HTML, se vuelve a exportar el PNG.

## Publicar una versión

Con CI en verde, el PR de release (también pasa por PR) cambia:

- `version` en `pyproject.toml` (luego `uv lock`). Los plugins ya no están en este repo (M3.5): su versión se cambia en `episteme-marketplace`.
- En `README.md` y `README.en.md`, el badge de versión (estático), la línea «**Versión actual: vX.Y.Z.**» («**Current version: vX.Y.Z.**») y la versión fijada (`episteme-memory==X.Y.Z`) de los ejemplos de instalación. En `docs/instalacion.md`, la versión de los ejemplos. El badge de cobertura no se toca.
- En `.github/CHANGELOG.md`, «Sin publicar» pasa a ser la versión con su fecha.

Tras mezclarlo, el tag se crea en local (`git tag vX.Y.Z && git push --tags`). Un tag ya no publica en PyPI: la publicación es solo a mano, con `workflow_dispatch` de `release.yml` (`gh workflow run release.yml -f target=pypi`, o desde la pestaña Actions), que construye y publica con trusted publishing (environment `pypi`, sin tokens). El trigger por tag vuelve en M5.5, cuando `episteme-cli` llegue a PyPI (D3: es el único paquete que se publica). Los tags `v*` no se pueden mover ni borrar.

Antes conviene probar en TestPyPI: `release.yml` con `target=testpypi` (environment `testpypi`) y luego `uv tool install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ episteme-memory`. Una versión subida no se puede volver a subir, ni en PyPI ni en TestPyPI. Los pending publishers de PyPI y TestPyPI y los environments del repo los crea kenno.

## Salud del código

CodeScene Cloud analiza `main` cada día y revisa cada PR: el check «CodeScene Code Health Review (main)» aplica el perfil de quality gates «The Bare Minimum» y deja un comentario con el code health de cada archivo tocado, antes y después. Ese check tiene que pasar. El perfil está versionado en `.codescene/custom-quality-gates.json` (una regla `bare_minimum` para `**/*`; sin regla que coincida, CodeScene no aplica ningún gate) y la revisión de cada PR lee el archivo de su rama. Para que mande el archivo, en la configuración del proyecto en CodeScene (PR Integration) hay que elegir la opción de config-as-code; si se elige y falta el archivo, el análisis del PR da error. La meta es 9 o más por archivo de `src/` y `scripts/`; un archivo nuevo o tocado no baja de 9 ni baja su code health. `@CodeScene(disable:"<regla>")` solo con una línea que diga por qué. Si el code health baja, se corrige en el mismo PR.

Para bajar la complejidad sin cambiar lo que ve el agente:

- Se extraen funciones privadas en el mismo módulo, se nombran las condiciones compuestas con un predicado (`_is_…`, `_wants_…`) y se usan retornos anticipados o `continue` en vez de anidar.
- No se tocan las firmas de los tools ni las funciones que las reflejan (`Engine.search`, `Engine.read`, `memory.remember`…): el SDK saca el esquema de la firma.
- Cada módulo de `tools/` tiene un `register(...)` corto que llama a un `_register_<tool>(...)` por tool, en el orden de `list_tools`. El tool se define dentro de su `_register_<tool>`, con su docstring, porque el SDK saca de la función el nombre, la descripción y el esquema. Los argumentos con `Annotated` van como alias privados del módulo (`_LimitArg`…).
- Los tests no se modifican: son la red del refactor. CodeScene avisa entonces «Absence of Expected Change Pattern», que en un refactor es esperable.
- Se compara la foto del contrato antes y después: arrancar el servidor por stdio, volcar las instrucciones y `list_tools` a JSON con las claves ordenadas y comprobar con `cmp` que no cambió.

El refactor de noviembre de 2026 (PR #63 a #75, como los de abajo y los commits citados, del repo anterior, hoy archivado en `Bajmein/episteme-archive`) partió de 8,73 de code health y 8,02 en hotspots (análisis sobre `266ab09`). Por archivo, según la revisión de cada PR:

| Archivo | Antes | Después |
| :-- | --: | --: |
| `engine.py` | 6,07 | 8,42 |
| `memory/reviewing.py` | 6,98 | 9,69 |
| `index/text.py` | 7,11 | 10,00 |
| `memory/writing.py` | 7,32 | 9,39 |
| `vault.py` | 7,40 | 9,10 |
| `memory/schema.py` | 7,65 | 9,84 |
| `prompting.py` | 7,87 | 8,74 |
| `markdown.py` | 7,90 | 9,69 |
| `memory/task.py` | 8,03 | 9,39 |
| `memory/files.py` | 8,16 | 9,54 |
| `memory/welcoming.py` | 8,43 | 9,69 |
| `tools/hooks.py` | 8,46 | 8,99 |
| `index/store.py` | 8,47 | 9,36 |
| `memory/revising.py` | 8,62 | 9,10 |
| `index/ingest.py` | 8,82 | 9,69 |
| `server.py` | 9,14 | 9,54 |

Tras ese refactor, el análisis 8419179 sobre `0dd494b` dio 9,29 de code health y 8,99 en hotspots. Una segunda ronda (PR #77 a #84) llevó a 9 o más los archivos que quedaban por debajo, incluidos los scripts. En esa ronda, los `register(...)` de `tools/` dejaron de ser un método largo y se partieron en un `_register_<tool>` por tool:

| Archivo | Antes | Después |
| :-- | --: | --: |
| `scripts/bench_calls.py` | 6,75 | 9,24 |
| `scripts/migrate_omega.py` | 7,20 | 9,24 |
| `scripts/measure_uptake.py` | 8,11 | 9,69 |
| `engine.py` | 8,42 | 9,69 |
| `prompting.py` | 8,74 | 9,69 |
| `core/reading.py` | 8,88 | 10,00 |
| `tools/memories.py` | 8,99 | 10,00 |
| `tools/hooks.py` | 8,99 | 9,69 |

### MCP de CodeScene

El MCP `codescene` deja medir el code health en local, sin esperar al check del PR. Si está disponible:

- Tras cambiar código, `code_health_review` de los archivos tocados.
- Si el code health baja, se corrige y se confirma con `code_health_score`.
- Antes de terminar, `pre_commit_code_health_safeguard` en verde.
- Sin el MCP, basta el check del PR.

Instalación (opcional, es de cada persona: el MCP no es una dependencia del repo): el binario `cs-mcp` se instala siguiendo la documentación de [codehealth-mcp](https://github.com/codescene-oss/codehealth-mcp). Se registra por proyecto: un `.mcp.json` en la raíz del repo, que no se versiona (añádelo a `.git/info/exclude`), con el servidor `codescene` que lanza `cs-mcp` y `CS_DISABLE_VERSION_CHECK=1` en su `env`. Claude Code lo carga cuando está aprobado en `enabledMcpjsonServers` de `.claude/settings.local.json`. Así sirve a todas las cuentas de Claude Code que abran el repo, sin registrarlo en cada una. La primera vez hay que iniciar sesión con la tool `login`, que abre el navegador. Las instrucciones originales (en inglés) están en [AGENTS-standalone.md](https://github.com/codescene-oss/codehealth-mcp/blob/main/docs/AGENTS-standalone.md).

## Medir variantes de búsqueda

Para decidir con números si conviene un lematizador de español o los trigramas de SQLite, corre el script sobre tu vault. Es de solo lectura: recorre las notas con el parser, no abre ni crea el índice y no escribe nada en el vault.

```bash
uv run scripts/measure_recall.py --vault ~/.episteme [--zone memory] [--terms a,b,c] [--terms-file t.txt] [--top 200] [--min-len 4] [--examples 15]
```

Sin `--terms`, mide los `--top` tokens alfabéticos de `--min-len` letras o más con más documentos. Por término compara cuatro conjuntos de documentos: `exact` (el token), `prefix` (tokens que empiezan por él), `stem` (misma raíz según `snowballstemmer` en español) y `trigram` (el texto plegado lo contiene como subcadena). La salida trae las familias de raíz, la tabla de los términos con mayor ganancia, la ganancia relativa media y mediana de cada estrategia y el «ruido estimado del trigrama» (documentos que solo añade el trigrama, con ejemplos `término → token que lo contiene` para juzgar a ojo).

Criterio: adoptar el lematizador si une variantes que hoy se pierden (ganancia de `stem` sobre `exact`) sin el ruido del trigrama; si casi todo lo que añade el trigrama son coincidencias dentro de otras palabras, no compensa. Para usar los backlinks, además, las lecturas vecinas «solo por backlink» tienen que ser una parte visible de las búsquedas reales.

## Medir si las memorias entregadas se leen

Para saber si lo que los hooks entregan (`context` en sus modos `welcome`, `task`, `surface` y `constraints`) llega a leerse, el script cruza el registro de actividad con las lecturas del agente. Es de solo lectura: abre `.index/activity.db` con `mode=ro` y lee la fecha `created` de las memorias desde las notas; no abre ni crea el índice.

```bash
uv run scripts/measure_uptake.py --vault ~/.episteme [--project <proyecto>] [--days 30] [--min-deliveries 3] [--old-days 90]
```

Imprime una tabla por memoria (entregas por hook, lecturas del agente, las que ocurren en la misma sesión después de una entrega y apariciones en `search`) y un resumen: (a) porcentaje de entregas seguidas de lectura, (b) memorias entregadas `--min-deliveries` veces o más y nunca leídas, (c) memorias de más de `--old-days` días con y sin lectura, (d) sesiones con lecturas y sin ninguna llamada a `remember` o `revise`, (e) búsquedas del agente sin resultados agrupadas por consulta, `match` y `zone`, por frecuencia (es el dato que decide el reintento con prefijo).

Límites: una fila de `context` no distingue la bienvenida del recall, así que se cuentan juntas (`welcome` es solo el subconjunto con `mode=welcome`); las entregas sin sesión no se pueden emparejar con una lectura y cuentan como no seguidas.

## Medir el indexador

`scripts/measure_index.py` mide cuánto tarda el indexador antes de decidir si hay que tocarlo. Nunca escribe en el vault: `Index` crea `<vault>/.index/index.db`, así que el script copia el vault (sin lo que empieza por punto, como `.index` u `.obsidian`) a un directorio temporal y mide sobre la copia.

```bash
uv run scripts/measure_index.py --vault ~/.episteme [--runs 5]
```

Mide, con la mediana de `--runs` repeticiones:

| Medida | Qué es |
|---|---|
| Indexado completo | Abrir `Index` y el primer `refresh()` sin `.index` |
| `refresh()` sin cambios | Lo que paga cada llamada de tool |
| `refresh()` con 1 y con 10 notas cambiadas | El incremental, moviendo el `mtime` de esas notas |

El informe trae además el número de notas y el tamaño de `index.db`. El criterio: tocar el indexador solo si, en el vault real, el `refresh()` sin cambios pasa de unos 20 ms o el indexado completo, de unos 3 s.

### Qué guarda `index.db`

El texto de cada nota se guarda una sola vez, en `notes.search_text` (todas las líneas del archivo, con el frontmatter y los comentarios `%%` en blanco), que es de donde salen los fragmentos de `search`. La tabla `fts` es *contentless* (`content=''`, `contentless_delete=1`, SQLite 3.43 o posterior): guarda solo el índice invertido, y `bm25` y `match` funcionan igual; con un SQLite anterior, `fts_schema` (`src/episteme/core/index/schema.py`) la crea con su propia copia, como antes. `notes.body` (el cuerpo sin frontmatter) solo se llena en las memorias, que son las únicas filas que lo leen. Un cambio de esquema sube `SCHEMA_VERSION`: el índice se rehace al abrirlo y, si venía de otra versión, `vacuum` devuelve al disco las páginas libres (si otro proceso lo tiene abierto, se salta y el índice solo queda más grande).
