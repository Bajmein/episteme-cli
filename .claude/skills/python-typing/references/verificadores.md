# Verificadores de tipos y auditoría

Versiones verificadas en diciembre de 2026; confirma la versión actual antes de fijarla (`uvx ty --version` dio 1.5.0 al comprobarlo).

## ty (verificador principal recomendado)

- De Astral, escrito en Rust sobre Salsa. Sirve de CLI de CI (`ty check`) y de servidor LSP (`ty server`), con paridad entre editor y CI. La versión 1.0.0 existe; la fecha y el estado «estable» no los pude confirmar (sin verificar).
- Sin sistema de plugins. Soporte integrado (documentación oficial): Django y Pydantic; para pytest, solo comportamiento del servidor de lenguaje. attrs y PEP 649/749 sobre AST estático: sin verificar.
- Scripts PEP 723: opt-in y en preview (`project-manager.script = "uv"` o `uv check --script`), desactivado por defecto.
- Configuración en `pyproject.toml`: `[tool.ty.environment]` (versión de Python, raíces) y `[tool.ty.rules]` (severidad). Sube a `"error"` las críticas: `import-not-found`, `invalid-argument-type`, `invalid-explicit-return`, `possibly-missing-attribute`. En CI verifica todas las versiones objetivo.
- Adopción incremental: `ty check --fix`, `--add-ignore` (inserta supresiones con la regla concreta), `--baseline <ruta>` y `--update-baseline` (`ty-baseline.json`, marcado preview en 1.5; se activa con `baseline = "ty-baseline.json"` en `[tool.ty]`).
- `missing-direct-dependency` es una regla preview, opt-in con `project-manager.project = "uv"`.
- Supresión: `# ty: ignore[invalid-argument-type]  # motivo`. Si una regla se renombra, ty avisa con `renamed-rule-in-ignore-comment` (visto con `invalid-return-type` → `invalid-explicit-return`).

## Comparativa (dic. 2026)

| Verificador | Versión | Implementación | Nota |
|---|---|---|---|
| ty | 1.4.0 (1.5.0 al comprobar) | Rust | LSP + CLI, ~95 % de la suite de conformidad, baseline |
| Pyrefly | 1.5.2 (Meta) | Rust | `pyrefly init` migra desde mypy |
| basedpyright | 1.40.2 | TypeScript | Fork estricto de Pyright |
| Pyright | 1.1.414 | TypeScript | Referencia histórica de Pylance |
| mypy | 2.5.0 | Python/mypyc | Plugins heredados (`pydantic.mypy`, SQLAlchemy); más lento en monorepos |

Soporte de PEP 728 (`closed=`, `extra_items=`): ty ambos; Pyright completo; mypy `closed=True` sí y `extra_items` parcial. Scripts PEP 723: ty los soporta como opt-in en preview; no comprobé los demás. Mantener dos verificadores dispares sin regla clara duplica supresiones.

## Auditoría

```bash
uv run ty check --python-version 3.14 .
uv run ty check --python-version 3.15 .
uv run ruff check --select UP006,UP007,UP035,UP040,UP043,UP045,UP046,UP047
uv run ruff check --select TC          # imports solo de tipos bajo TYPE_CHECKING
rg -P '#\s*(ty|type):\s*ignore(?!\[)' src/
```

Los códigos `UP` de la lista cubren `List`/`Dict` (`UP006`), `Optional` y uniones (`UP007`, `UP045`), imports obsoletos (`UP035`), alias `type` (`UP040`), argumentos por defecto redundantes (`UP043`) y genéricos PEP 695 (`UP046`, `UP047`). Ojo: `UP041` y `UP042` no son de tipado (alias de `TimeoutError` y enums de `str`).
