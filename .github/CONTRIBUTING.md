# Contribuir a episteme

episteme es un proyecto personal. Los PR se agradecen, pero no hay compromiso de plazo de revisión. Para un cambio grande, abre antes un issue y lo hablamos.

## Entorno

Hace falta [uv](https://docs.astral.sh/uv/). El paquete pide Python 3.14 o superior; el repo se desarrolla con 3.15 (`.python-version`).

```sh
uv sync
```

## Antes de abrir un PR

Los mismos comandos que corre el CI, todos en verde:

```sh
uv run ruff check
uv run ty check
uv run pytest -n auto
uv run bandit -c pyproject.toml -r src scripts -q
uv run vulture
uv run deptry .
uv run zizmor .github/workflows
```

CodeScene revisa además cada PR. El check de CodeScene del PR (quality gate «The Bare Minimum») tiene que pasar. En `src/` y `scripts/`: 9 o más por archivo, y un archivo tocado no baja su code health; en los archivos nuevos, también en los tests, el check exige 10.00. `@CodeScene(disable:"<regla>")` solo con una línea que diga por qué.

## Commits y ramas

- Commits en inglés, con [Conventional Commits](https://www.conventionalcommits.org/): `feat(add): …`, `fix(hooks): …`, `docs: …`. Los tipos y el formato, en la skill `/episteme-agentic:git-convenciones`.
- Ramas con la forma `tipo/descripcion`, por ejemplo `fix/search-empty-query`.
- Un PR por cambio, sin mezclar temas.

## Tests

- `tests/fixtures/vault/` no se modifica: los tests lo copian a `tmp_path` antes de escribir.
- Rutas con `pathlib` u `os.path`, nunca comparando contra `"/"` fijo (el CI corre también en Windows).
- Lecturas con `encoding="utf-8"` y escrituras con `newline=""`.
- Un test que solo tiene sentido en POSIX lleva `skipif(sys.platform == "win32", reason=…)`.

## Documentación y registro de cambios

- Un cambio que note quien usa episteme (tools, hooks, skills, scripts, instalación) se anota en [`.github/CHANGELOG.md`](CHANGELOG.md), en «Sin publicar».
- Si cambia el contrato de un componente (entry points, `episteme hook`, la CLI), revisa también `README.md` y `docs/`. Los tools, skills, agentes y reglas de los plugins viven en los repos de cada módulo (`episteme-memory`, `-docs`, `-messages`, `-agentic`): el cambio que los afecte lleva allí su PR.
- `README.md` y `docs/` van en español; `README.en.md` es la traducción del `README.md` y se actualiza en el mismo PR; el código, los docstrings y los commits, en inglés.

## Licencia

Las contribuciones entran bajo la licencia MIT del proyecto.
