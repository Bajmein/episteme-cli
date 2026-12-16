# Instrucciones para agentes

`episteme` (el repo es `episteme-cli`; la carpeta local se renombrará) es un servidor MCP en Python, con CLI, que sirve un vault Markdown compatible con Obsidian (documentación y memoria de proyectos). El detalle está en `CLAUDE.md`, `.claude/rules/` y `docs/`; esto es solo lo que aplica a cualquier agente.

## Comandos

```sh
uv sync
uv run ruff check
uv run ty check
uv run pytest -n auto
uv run bandit -c pyproject.toml -r src scripts plugin plugin-docs -q
uv run vulture
uv run deptry .
uv run zizmor .github/workflows
```

Dependencias solo con `uv` (`uv add`), nunca `pip install`.

## Estructura de `src/episteme/`

- `core/`: el núcleo común de los servidores y la CLI. `vault.py`, `engine.py`, `activity.py` (registro de actividad, con la columna `server`), `backup.py`, `hookmode.py` (modo hook), `worktree.py` (resolver `project_dir` y comparar el worktree de estados y planes), `errors.py` (errores de los tools), `filters.py` (filtros de `search`), `links.py` (wikilinks y grafo), `markdown.py` (frontmatter, encabezados y enlaces), `names.py`, `perms.py` (permisos de `.index/`), `secrets.py` (credenciales), `untrusted.py`, `harness.py` (prefijos de los mensajes de Claude Code), `args.py` (anotaciones compartidas de los tools y los `ContextVar` `CLIENT` y `CALLER`), `sessionids.py` (la sesión de Claude Code que pasaron los hooks) y `server.py` (la base `EpistemeServer`, con `call_tool` y el formato de errores, y `caller_identity`). `core/index/` es el índice; su `__init__.py` reexporta lo que se usa desde fuera.
- `server.py`: instrucciones, formato de errores y `build_server`. `servers/{memory,docs,messages}.py` y `cli/{init,status,config}.py` son esqueletos (solo docstring) de los módulos M2.2 a M2.4 y M4.1 del rediseño; `cli/serve.py` tiene el comando `serve`.
- `tools/`: los 10 tools MCP (`search`, `read`, `remember`, `revise`, `review`, `context`, `session`, `plan`, `recall` y `docs`, este solo con zonas docs; `reading`, `memories`, `hooks`, `docs`, `session`, `plans` y `recall`); cada módulo define `register(server, engine…)`.
- `memory/`, `docs/`, `session/` y `plans/`: paquetes cuyo `__init__.py` reexporta lo que se usa desde fuera.
- `prompting.py` (inyección por mensaje), `maintenance.py` (mantención) `__main__.py` (punto de entrada: `--version`, `hook`, arranque con `--vault` y `--project` o la CLI) y `startup.py` (resolver el vault y arrancar el servidor por stdio).

`plugin/` es el plugin de Claude Code (y de agy y Copilot CLI): skills, el agente `extractor`, sus hooks (`plugin/hooks/`) y la regla `plugin/rules/AGENTS.md`. `plugin-docs/` es el plugin opcional `episteme-docs` (la skill `/episteme-docs:docs` y su `docs_check.py`). Ninguno trae el servidor.

## Reglas

- La interfaz del agente son los tools MCP y, siempre con aprobación de la persona, los subcomandos administrativos de la CLI (`episteme config`, `episteme memory recall`, `episteme docs remove`); nunca toca el vault directo. El alcance es cerrado: fuera de `memory/`, los tools solo escriben en zonas con un tool propio (`docs` con `docs(action="write")`, `sesiones` con `session` y `planes` con `plan`), y `recall`, que solo escribe `[recall] groups` de `episteme.toml`. No hay tools para mover, renombrar ni borrar notas, ni sync, web, HTTP o embeddings; la única excepción es `docs(action="remove")`, que mueve una suite entera a `.index/trash/` y quita su zona de `episteme.toml`. (Hoy `recall` y `docs(action="remove")` son tools MCP; por P9 pasan a la CLI.)
- `tests/fixtures/` no se modifica: los tests copian el vault a `tmp_path` antes de escribir.
- Portabilidad a Windows: rutas con `pathlib` u `os.path`, lecturas con `encoding="utf-8"` y escrituras con `newline=""`.
- Un cambio que note quien usa episteme se anota en [`.github/CHANGELOG.md`](CHANGELOG.md), en «Sin publicar».
- Si cambia un tool que nombran las skills, revisa sus `SKILL.md` (también `plugin-docs/skills/docs/SKILL.md`), `plugin/agents/extractor.md` y `plugin/rules/AGENTS.md`.
- Commits y código en inglés, con Conventional Commits; `README.md` y `docs/` en español; `README.en.md` es la traducción del `README.md` y se actualiza en el mismo PR.
