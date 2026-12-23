# CLAUDE.md

CLI y núcleo común (`episteme.core`) de episteme en Python: base sin módulos que instala, arranca y despacha los componentes (memory, docs, messages) sobre un vault Markdown compatible con Obsidian. El contrato de cada comando está en su docstring; el detalle para personas, en `docs/`.

Este repo es `episteme-cli` (antes `episteme`): la CLI `episteme` y el núcleo común (`episteme.core`), sin módulos, y lo único que va a PyPI. Los servidores MCP `memory`, `docs` y `messages` viven en `episteme-memory`, `episteme-docs` y `episteme-messages`, y se registran por entry points (`episteme.servers`, `episteme.cli`, `episteme.hooks`); los plugins de skills `agentic`, `python`, `rust` y `git` viven en `episteme-agentic`, sin paquete Python. `episteme` sin subcomando es un alias temporal de `episteme serve memory`, pendiente de retirar. El plan y su estado están en `ROADMAP.md` (local, fuera de git).

## Comandos

```sh
uv sync                                  # dependencias solo con uv (uv add), nunca pip
uv run ruff check && uv run pytest -n auto   # antes de cada commit (un archivo o un test suelto, sin -n)
uv run ty check                          # job lint del CI: si tocas tipos
uv run bandit -c pyproject.toml -r src scripts -q
uv run vulture && uv run deptry .        # si borras código o cambias dependencias
uv run zizmor .github/workflows          # si tocas .github/workflows
```

| Cambias | Corres |
|---|---|
| Python de `src/`, `scripts/` o `tests/` | `ruff check`, `ty check`, `pytest -n auto`, `bandit` |
| Borras código | lo anterior + `vulture` |
| `pyproject.toml` o `uv.lock` | lo anterior + `deptry .` |
| `.github/workflows/` | `zizmor` |
| Solo Markdown o `docs/` | nada local (el CI salta `test`, pero `lint` corre siempre) |
| Tipos | `ty check` |

Sin `ruff format`.

Python: el paquete pide `>=3.14` (`requires-python`, ruff `py314`); aquí y en el CI, 3.15 (`.python-version`).

## Invariantes

- **Alcance cerrado.** El agente llega al vault solo por tools MCP o por los subcomandos administrativos de la CLI (`episteme config`, `episteme memory recall`, `episteme docs remove`), siempre con aprobación: van con `Bash(episteme <sub> *)` en `ask`, nunca en `allow` ni con `Bash(episteme *)`, y se documentan en una skill bajo demanda. Nunca toca el vault directo (ni Bash, ni Read/Edit/Write sobre `~/.episteme`); `scripts/` es de la persona, en local. Los tools MCP y su alcance (zonas con tool propio, sin mover, renombrar, borrar, sync, web, HTTP ni embeddings) los define cada módulo en su repo; `recall` y el borrado de suites son de la CLI (`episteme memory recall list|add|remove`, `episteme docs remove <suite> [--yes]`), que aportan `episteme-memory` y `episteme-docs`. Nada de comandos, parámetros u opciones sin pedido.
- **Paquetes.** `core/index/` reexporta en `__init__.py`. El núcleo común está en `episteme.core` (`from episteme.core import vault`) y no importa ningún módulo: ni `episteme_memory`, ni `episteme_docs`, ni `episteme_messages`. Los módulos solo se cargan por entry point (`episteme.core.components`).
- **SDK de MCP 2.x** (`mcp>=2.3,<3`). La clase es `MCPServer`; `instructions=` siempre por keyword (por posición acaba en `title`). Los tipos de `mcp.types` son pydantic en snake_case (`input_schema`, `structured_content`, `is_error`); el camelCase solo sale con `model_dump(by_alias=True)`. Si algo no cuadra, manda el código del SDK en `.venv`.
- **Tests.** `tests/fixtures/vault/` no se modifica: los tests lo copian a `tmp_path`. Los de integración arrancan el servidor por stdio (`stdio_client`, `ClientSession`).
- **Multiplataforma.**
  - Rutas con `pathlib` u `os.path`, nunca comparando con `"/"`.
  - Lee con `encoding="utf-8"`; escribe con `newline=""`.
  - Test solo POSIX: `skipif(sys.platform == "win32", reason=…)`. Windows en Linux: `monkeypatch.setattr(os, "path", ntpath)`.
  - Los subprocesos de los tests heredan `os.environ` (sin `SYSTEMROOT`, Python no arranca en Windows).
- **Cambio de interfaz.** Si cambian un tool, la instalación, los hooks o los permisos, actualiza en el mismo PR `README.md`, `README.en.md`, su documento de `docs/` y lo que lo nombra en el repo del módulo o en `episteme-agentic`.
- **`uv_build`** va acotado a la serie menor de uv en `[build-system]`: al subir de serie, cambia la cota a mano.

## PR y calidad

- `main` solo recibe cambios por PR, también el de release. Los tags `v*` no se mueven ni se borran.
- CI: `ci.yml` (`lint`, `test` y `changes`, que salta `test` si solo cambian docs), `ci-windows.yml` y `dependency-review.yml` (revisa las dependencias de cada PR). Cobertura a Codecov, informativa.
- CodeScene revisa cada PR y su check (gate «The Bare Minimum») tiene que pasar. En `src/` y `scripts/`: 9 o más por archivo, y un archivo tocado no baja su code health; en los archivos nuevos, también en los tests, el check exige 10.00. `@CodeScene(disable:"<regla>")` solo con una línea que diga por qué.
- MCP `codescene`, si está: `code_health_review` de lo tocado → si baja, corrige y confirma con `code_health_score` → `pre_commit_code_health_safeguard` en verde. Si falta el login o falla, dilo en una línea: basta el check del PR.
- `.github/CHANGELOG.md` (español, Keep a Changelog): lo que nota quien usa episteme (tools, hooks, skills, scripts, instalación) va en «Sin publicar», en el mismo PR.
- Release: tag en local con CI en verde. Qué archivos cambian: «Publicar una versión» en `docs/desarrollo.md`.

## Al cambiar código

- **Piensa antes.** Di los supuestos; si el pedido admite varias lecturas, nómbralas. Antes de decidir algo que quizá ya se decidió: `search` en episteme con `project="episteme"`.
- **Lo mínimo.** Sin abstracciones de un solo uso ni manejo de errores para casos imposibles.
- **Quirúrgico.** Cada línea del diff responde a la tarea; no reformatees lo de al lado. El código muerto ajeno se menciona en el PR; lo que tu cambio dejó huérfano se borra (`vulture`). Única excepción: si CodeScene baja un archivo tocado, refactoriza solo esa función.
- **Verificable.** Bug → test que lo reproduce. Cambio de tool → test de integración por stdio. Refactor → `pytest` igual antes y después.

## Convenciones

- Código, identificadores, docstrings, descripciones de tools y commits en inglés (Conventional Commits: `feat:`, `fix:`, `docs:`).
- `README.md` y `docs/` en español; `README.en.md` se traduce en el mismo PR. Estilo y cabecera: regla `readme.md`.

## Dónde está el resto

| Qué | Dónde |
|---|---|
| Invariantes por módulo (se cargan al tocar sus archivos) | `.claude/rules/`: `hookmode`, `readme`, `tools`, `vault` (se cargan con los archivos de `src/episteme/core/` que nombran) |
| CI, cobertura, Dependabot, Imgbot, CodeScene, scripts de medición, release | [`docs/desarrollo.md`](docs/desarrollo.md) |
| Plugins e instalación | [`docs/instalacion.md`](docs/instalacion.md) |
| Por qué se decidió cada cosa | memorias de episteme (`search` con `project="episteme"`) |
| Skills (`/episteme-agentic:<grupo>-<skill>`, con los grupos `agentic`, `python`, `rust` y `git`); los módulos del plan los ejecuta `/episteme-agentic:agentic-build` | plugins del repo `episteme-agentic`; se activan con `episteme add <componente>` |
| Instrucciones para agy | `GEMINI.md`, que remite aquí: revísalo si cambian `.claude/rules/` o lo que aquí es solo de Claude Code |
| Ramas, commits y cómo se mezcla un PR | [`.github/CONTRIBUTING.md`](.github/CONTRIBUTING.md) |
| Instrucciones para Copilot | `.github/copilot-instructions.md`, que remite aquí: revísalo si cambia lo que nombra |
