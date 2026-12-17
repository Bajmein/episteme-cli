"""Vault resolution and the stdio server start, shared by ``python -m episteme`` and the CLI.

Only the standard library at import time: ``episteme --version`` and ``episteme hook`` stay light.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

# episteme.core.errors pulls in mcp: import it (and the vault) inside the functions, so that
# ``episteme --version`` stays light.

DEFAULT_TOML = """\
# Vault global de episteme, creado al arrancar sin --vault ni EPISTEME_VAULT.
# Una ruta que no está en ninguna zona es de solo lectura.

[zones."memory"]
mode = "memory"

# Estado de la sesión: solo lo escribe el tool session (se añade aunque no se declare).
[zones."sesiones"]
mode = "session"

# Estado de la sesión (descomenta para cambiar).
# [session]
# extract = true                # orden de extracción tras /clear, compact sin gate y al retomar
# compact_state = true          # el resumen de compactación escribe el estado de la sesión
# archive_days = 7              # días sin guardar antes de archivar el estado (entero >= 1)
# nudge_every = 0               # mensajes sin guardar antes del aviso (entero >= 0; 0 lo apaga)

# Mantención al abrir la primera sesión del periodo (descomenta para cambiar).
# [maintenance]
# every_days = 1           # periodo en días (entero >= 1)
# notify = true            # avisa de pendientes de review (solo lectura)
# archive_expired = false  # archiva las memorias vencidas

# Respaldo .tar.gz del vault; sin esta tabla no hay respaldo (dir es obligatorio).
# [backup]
# dir = "~/backups/episteme"   # ruta absoluta, fuera del vault
# keep = 14                    # respaldos que se conservan (entero >= 1)
"""


def _check_fts5() -> None:
    from episteme.core.errors import StartupError

    try:
        with contextlib.closing(sqlite3.connect(":memory:")) as conn:
            conn.execute("create virtual table t using fts5(x)")
    except sqlite3.OperationalError as exc:
        raise StartupError(
            "this Python's SQLite has no FTS5 support. Use a Python build with FTS5."
        ) from exc


def default_vault() -> Path:
    return Path.home() / ".episteme"


def resolve_vault(arg: str | None) -> Path:
    """Return the vault from ``--vault``, ``EPISTEME_VAULT`` or ``~/.episteme``.

    An explicit path must already be a vault; only the default one is created when missing.
    """
    raw = arg or os.environ.get("EPISTEME_VAULT") or _default_vault_raw()
    return _check_vault_path(raw)


def _default_vault_raw() -> str:
    """The default vault path as a string, set up (owner-only) when missing or incomplete."""
    path = default_vault()
    if not path.exists() or path.is_dir():  # a file there: _check_vault_path reports it
        ensure_vault(path)
    return str(path)


def ensure_vault(path: Path) -> bool:
    """Make ``path`` a vault: create the folder and its ``episteme.toml`` when missing.

    An existing folder without ``episteme.toml`` is completed; an existing ``episteme.toml`` is
    never touched. Returns True when the file was written.
    """
    from episteme.core.perms import FILE_MODE, make_private_dir
    from episteme.core.vault import CONFIG_FILE

    make_private_dir(path)
    try:
        fd = os.open(path / CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        fh.write(DEFAULT_TOML)
    return True


def _check_vault_path(raw: str) -> Path:
    """The vault at ``raw`` once it is absolute, an existing directory and has the config."""
    from episteme.core.errors import StartupError
    from episteme.core.vault import CONFIG_FILE

    path = Path(raw)
    if not path.is_absolute():
        raise StartupError(f'vault path "{raw}" is not absolute. Pass an absolute path.')
    if not path.is_dir():
        raise StartupError(f'vault path "{raw}" does not exist or is not a directory.')
    if not (path / CONFIG_FILE).is_file():
        raise StartupError(
            f'"{raw}" has no {CONFIG_FILE}. '
            "Create it at the vault root to mark the folder as a vault."
        )
    return path


def _find_server(component: str | None) -> Any:
    """The ``episteme.servers`` entry point of ``component`` without importing it; ``None`` for
    the legacy monolith."""
    from episteme.core import components
    from episteme.core.errors import StartupError

    if component is None:
        return None
    entry = components.find(components.SERVERS, component)
    if entry is None:
        raise StartupError(
            f'component "{component}" is not installed. Run: episteme add {component}'
        )
    return entry


def _component_api(module: str) -> Any:
    """``API_VERSION`` of the entry point's module or, failing that, of its root package."""
    api = getattr(sys.modules[module], "API_VERSION", None)
    if api is None:
        api = getattr(sys.modules.get(module.partition(".")[0]), "API_VERSION", None)
    return api


def _load_factory(entry: Any, component: str | None) -> Callable[[Path, str | None], Any]:
    """``build_server`` of the entry point, or the legacy one when ``entry`` is ``None``. The
    component must export an ``API_VERSION`` equal to ``episteme.core.API_VERSION``."""
    from episteme.core import components
    from episteme.core.errors import StartupError

    if entry is None:
        from episteme.server import build_server

        return build_server
    factory = entry.load()
    api = _component_api(entry.module)
    if api != components.API_VERSION:
        raise StartupError(
            f'component "{component}" speaks API {api}, this episteme speaks '
            f"{components.API_VERSION}. Upgrade episteme or the component."
        )
    return factory


def serve_stdio(vault_arg: str | None, project: str | None, component: str | None = None) -> None:
    """Validate the vault and run the stdio server of ``component`` (``None``: the legacy
    monolith); a startup error exits with 2. The component is found before the vault is
    resolved and loaded after, so a bad vault imports nothing heavy."""
    from episteme.core.errors import StartupError

    try:
        entry = _find_server(component)
        vault = resolve_vault(vault_arg)
        _check_fts5()
        server = _load_factory(entry, component)(vault, project)
    except StartupError as exc:
        print(f"episteme: {exc}", file=sys.stderr)
        sys.exit(2)
    server.run("stdio")
