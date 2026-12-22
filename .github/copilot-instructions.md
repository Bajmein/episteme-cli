# Instrucciones para agentes

`episteme` (el repo es `episteme-cli`) es la CLI y el núcleo (`episteme.core`) que montan los módulos de episteme: servidores MCP que sirven un vault Markdown compatible con Obsidian (documentación y memoria de proyectos). El detalle está en `CLAUDE.md`, `.claude/rules/` y `docs/`; esto es solo lo que aplica a cualquier agente.

## Comandos

```sh
uv sync
uv run ruff check
uv run ty check
uv run pytest -n auto
uv run bandit -c pyproject.toml -r src scripts -q
uv run vulture
uv run deptry .
uv run zizmor .github/workflows
```

Dependencias solo con `uv` (`uv add`), nunca `pip install`.

## Estructura de `src/episteme/`

- `core/`: el núcleo común de los servidores y la CLI. `vault.py`, `engine.py`, `activity.py` (registro de actividad, con la columna `server`), `backup.py`, `hookmode.py` (modo hook), `worktree.py` (resolver `project_dir` y comparar el worktree de estados y planes), `errors.py` y `startup_error.py` (errores de los tools y del arranque), `components.py` (contrato de componentes), `project_config.py` (config del proyecto y su confianza), `reading.py` (`search` y `read`, comunes a los servidores), `filters.py` (filtros de `search`), `links.py` (wikilinks y grafo), `markdown.py` (frontmatter, encabezados y enlaces), `names.py`, `perms.py` (permisos de `.index/`), `secrets.py` (credenciales), `untrusted.py`, `harness.py` (prefijos de los mensajes de Claude Code), `args.py` (anotaciones compartidas de los tools y los `ContextVar` `CLIENT` y `CALLER`), `sessionids.py` (la sesión de Claude Code que pasaron los hooks) y `server.py` (la base `EpistemeServer`, con `call_tool` y el formato de errores, y `caller_identity`). `core/index/` es el índice; su `__init__.py` reexporta lo que se usa desde fuera.
- `cli/`: los comandos `init`, `add`, `remove`, `update`, `status`, `config`, `index` y `serve`, el oculto `_activate` y `lazy`, que monta los `episteme.cli` de los componentes.
- `install/`: instalar y quitar módulos en el entorno de la CLI (uv o pipx) y elegir el tag.
- `clients/`: lo que `add` escribe en los archivos de Claude Code, agy y Copilot CLI de un proyecto, y el registro (`applied.py`) con el que `remove` lo deshace.
- `hooks/`: despachador de `episteme hook`, solo biblioteca estándar.
- `__main__.py` (punto de entrada: `--version`, `hook`, el alias legacy `--vault`/`--project` de `serve memory` o la CLI) y `startup.py` (resolver el vault y arrancar por stdio el servidor de un componente de `episteme.servers`).

Los módulos (`memory`, `docs`, `messages`) no están en este repo: viven en `episteme-memory`, `episteme-docs` y `episteme-messages`, y se registran por entry points (`episteme.servers`, `episteme.cli`, `episteme.hooks`). Los plugins de skills (`agentic`, `python`, `rust`, `git`) viven en `episteme-agentic`, sin paquete Python. Los tests usan el componente falso de `tests/fake_component.py`.

## Reglas

- La interfaz del agente son los tools MCP y, siempre con aprobación de la persona, los subcomandos administrativos de la CLI (`episteme config`, `episteme memory recall`, `episteme docs remove`); nunca toca el vault directo. El alcance es cerrado y lo definen los servidores de cada módulo en su repo; la base solo aporta `episteme.core`.
- `tests/fixtures/` no se modifica: los tests copian el vault a `tmp_path` antes de escribir.
- Portabilidad a Windows: rutas con `pathlib` u `os.path`, lecturas con `encoding="utf-8"` y escrituras con `newline=""`.
- Un cambio que note quien usa episteme se anota en [`.github/CHANGELOG.md`](CHANGELOG.md), en «Sin publicar».
- Commits y código en inglés, con Conventional Commits; `README.md` y `docs/` en español; `README.en.md` es la traducción del `README.md` y se actualiza en el mismo PR.
