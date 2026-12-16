"""The per-project config ``<project>/.episteme/config.toml`` and its trust registry.

A repo can ship its own ``.episteme/``, so the file is untrusted until this machine's CLI wrote
it (or the person confirmed it). The registry lives in the vault, in ``.index/trust.json``:
``{"version": 1, "projects": {"<absolute project path>": "<sha256 of config.toml>"}}``, owner-only.
A project is trusted when its path is there and the file still has that hash.

Only a closed list of keys is accepted: ``project`` (a name), ``clients``, ``components`` and
``<component>.hooks``. Zones, paths, ``private``, ``isolated`` and the backup target are global.
Each component validates its own table strictly and ignores the others; a write touches only the
key it sets and keeps the rest of the file (comments included).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import tomlkit

PROJECT_DIR = ".episteme"
PROJECT_FILE = "config.toml"
TRUST_FILE = "trust.json"
COMPONENTS = ("memory", "docs", "messages", "agentic")
CLIENTS = ("claude", "agy", "copilot")
MAX_BYTES = 65536
_LIST_KEYS = {"clients": CLIENTS, "components": COMPONENTS}
_COMPONENT_KEYS = ("hooks",)
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}")
_ALLOWED = (
    "project, clients, components, "
    + ", ".join(f"{name}.hooks" for name in COMPONENTS)
)


class ProjectConfigError(Exception):
    """The project config is invalid, or a change to it is not allowed."""


class UntrustedProjectError(ProjectConfigError):
    """The project's ``.episteme/config.toml`` is not trusted: confirm it, then retry."""


class Trust(StrEnum):
    ABSENT = "absent"  # no config.toml yet
    TRUSTED = "trusted"
    UNKNOWN = "unknown"  # a file this machine never recorded (e.g. it came with a clone)
    CHANGED = "changed"  # recorded, but the file changed since


@dataclass(frozen=True)
class ProjectConfig:
    root: Path
    project: str | None
    clients: tuple[str, ...]
    components: tuple[str, ...]
    tables: dict[str, dict]  # the component tables, as written
    ignored: tuple[str, ...]  # keys outside the closed list, not applied

    def as_dict(self) -> dict:
        """The applied settings, without the empty ones."""
        values = {
            "project": self.project,
            "clients": list(self.clients),
            "components": list(self.components),
            **self.tables,
        }
        return {key: value for key, value in values.items() if value not in (None, [])}


@dataclass(frozen=True)
class Change:
    """One edit: set ``path`` to ``value`` or, with ``add``, append ``value`` to the list there."""

    path: tuple[str, ...]
    value: object
    add: bool = False


def config_path(root: Path) -> Path:
    return root / PROJECT_DIR / PROJECT_FILE


def find_project_root(start: Path, exclude_vault: Path | None = None) -> Path | None:
    """The nearest folder, from ``start`` up, whose ``.episteme/`` has a ``config.toml``."""
    start = start.resolve()
    skip = exclude_vault.resolve() if exclude_vault else None
    for folder in (start, *start.parents):
        if skip is not None and (folder / PROJECT_DIR).resolve() == skip:
            continue
        if config_path(folder).is_file():
            return folder
    return None


def default_project_root(start: Path) -> Path:
    """Where a new config goes: the git root above ``start`` or, without one, ``start``."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return start


def parse_key(key: str) -> tuple[str, ...]:
    """``"memory.hooks"`` (TOML key syntax, quotes allowed) as ``("memory", "hooks")``."""
    try:
        node: object = tomllib.loads(f"{key} = 0")
    except tomllib.TOMLDecodeError as exc:
        raise ProjectConfigError(f'invalid key "{key}": {exc}.') from exc
    path: list[str] = []
    while isinstance(node, dict):
        if len(node) != 1:
            raise ProjectConfigError(f'invalid key "{key}": use one dotted key.')
        ((name, node),) = node.items()
        path.append(name)
    return tuple(path)


def parse_value(raw: str) -> object:
    """``raw`` as a TOML value (``true``, ``7``, ``["a"]``, ``"x"``); anything else is text."""
    try:
        data = tomllib.loads(f"v = {raw}")
    except tomllib.TOMLDecodeError:
        return raw
    return data["v"] if len(data) == 1 else raw


def _validate_table(component: str, table: object) -> None:
    if not isinstance(table, dict):
        raise ProjectConfigError(f"[{component}] must be a table.")
    for key, value in table.items():
        if key not in _COMPONENT_KEYS:
            raise ProjectConfigError(
                f'[{component}] has unknown key "{key}"; valid keys are '
                f"{', '.join(_COMPONENT_KEYS)}."
            )
        if not isinstance(value, bool):
            raise ProjectConfigError(f"{component}.{key} must be true or false.")


def _validate_name(value: object) -> None:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ProjectConfigError(
            "project must be a name of letters, digits, '.', '_' or '-' (up to 64)."
        )


def _validate_list(key: str, value: object) -> None:
    allowed = _LIST_KEYS[key]
    if not isinstance(value, list) or any(item not in allowed for item in value):
        raise ProjectConfigError(f"{key} must be a list with values from: {', '.join(allowed)}.")


def _validate_item(key: str, value: object) -> None:
    if key == "project":
        _validate_name(value)
    else:
        _validate_list(key, value)


def validate_data(data: dict, component: str | None = None) -> tuple[str, ...]:
    """Check the safe keys of ``data`` and the table of ``component``; return the ignored keys.

    The other components' tables and any key outside the closed list are not applied.
    """
    ignored = []
    for key, value in data.items():
        if key == component:
            _validate_table(key, value)
        elif key in ("project", *_LIST_KEYS):
            _validate_item(key, value)
        else:
            ignored.append(key)
    return tuple(ignored)


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.parent.is_symlink()


def _read_regular(path: Path) -> str:
    """The text of a regular file under the size cap; symlinks are refused."""
    if _is_link(path) or not path.is_file():
        raise ProjectConfigError(f"{path} must be a regular file, not a link.")
    if path.stat().st_size > MAX_BYTES:
        raise ProjectConfigError(f"{path} is larger than {MAX_BYTES} bytes.")
    return path.read_text(encoding="utf-8")


def load_project_config(root: Path, component: str | None = None) -> ProjectConfig | None:
    """Parse and validate the project config (``None`` when there is none).

    It does not check the trust: call ``trust_state`` first. With ``component``, that table is
    validated strictly; the others are returned as written and never validated.
    """
    path = config_path(root)
    if not path.exists():
        return None
    try:
        data = tomllib.loads(_read_regular(path))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ProjectConfigError(f"cannot read {path}: {exc}.") from exc
    ignored = validate_data(data, component)
    tables = {key: data[key] for key in COMPONENTS if isinstance(data.get(key), dict)}
    return ProjectConfig(
        root=root,
        project=data.get("project"),
        clients=tuple(data.get("clients", ())),
        components=tuple(data.get("components", ())),
        tables=tables,
        ignored=tuple(key for key in ignored if key not in tables),
    )


# Trust registry ---------------------------------------------------------------------------


def _fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _trust_path(vault: Path) -> Path:
    return vault / ".index" / TRUST_FILE


def _trust_key(root: Path) -> str:
    return os.path.normcase(str(root.resolve()))


def _read_trust(vault: Path) -> dict[str, str]:
    """The registry's ``projects``; a missing or damaged file is an empty registry."""
    try:
        data = json.loads(_trust_path(vault).read_text(encoding="utf-8"))
        projects = data["projects"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return projects if isinstance(projects, dict) else {}


def trust_state(vault: Path, root: Path) -> Trust:
    path = config_path(root)
    if not path.is_file():
        return Trust.ABSENT
    known = _read_trust(vault).get(_trust_key(root))
    if known is None:
        return Trust.UNKNOWN
    return Trust.TRUSTED if known == _fingerprint(path) else Trust.CHANGED


def record_trust(vault: Path, root: Path) -> None:
    """Trust the project's current ``config.toml`` (the CLI wrote it, or the person confirmed)."""
    from episteme.core.perms import make_private_dir

    projects = _read_trust(vault)
    projects[_trust_key(root)] = _fingerprint(config_path(root))
    make_private_dir(vault / ".index")
    text = json.dumps({"version": 1, "projects": projects}, indent=2, sort_keys=True)
    atomic_write(_trust_path(vault), text + "\n")


# Writing ----------------------------------------------------------------------------------


def atomic_write(path: Path, text: str, mode: int | None = None) -> None:
    """Replace ``path`` with ``text`` through a temporary file in its folder.

    The file keeps its mode, or gets ``mode`` (default owner-only) when new.
    """
    if mode is None:
        mode = (path.stat().st_mode & 0o777) if path.exists() else 0o600
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _descend(doc: tomlkit.TOMLDocument, parents: tuple[str, ...]) -> dict:
    """The table at ``parents`` in ``doc``, created when missing."""
    node = doc
    for part in parents:
        if part not in node:
            node[part] = tomlkit.table()
        node = node[part]
        if not isinstance(node, dict):
            raise ProjectConfigError(f'"{part}" is not a table.')
    return node


def apply_setting(doc: tomlkit.TOMLDocument, change: Change) -> None:
    """Apply ``change`` to ``doc``; an ``add`` leaves a value already in the list alone."""
    node = _descend(doc, change.path[:-1])
    last = change.path[-1]
    if not change.add:
        node[last] = change.value
        return
    current = node.get(last)
    if current is None:
        node[last] = [change.value]
    elif not isinstance(current, list):
        raise ProjectConfigError(f'"{".".join(change.path)}" is not a list: use set.')
    elif change.value not in current:
        current.append(change.value)


def _settable(path: tuple[str, ...]) -> bool:
    if len(path) == 1:
        return path[0] in ("project", *_LIST_KEYS)
    return len(path) == 2 and path[0] in COMPONENTS and path[1] in _COMPONENT_KEYS


def _check_settable(path: tuple[str, ...]) -> None:
    if not _settable(path):
        raise ProjectConfigError(
            f'"{".".join(path)}" is not allowed in a project config; valid keys are '
            f"{_ALLOWED}. Zones, paths, private, isolated and the backup target only go in "
            "the global episteme.toml."
        )


def write_project_setting(vault: Path, root: Path, change: Change) -> None:
    """Apply ``change`` to the project's ``config.toml`` and trust the result.

    Raises ``UntrustedProjectError`` for a file this machine does not trust, and
    ``ProjectConfigError`` for a key outside the closed list or a value that does not fit. The
    file is written only after the whole result validates, and only the touched key changes.
    """
    _check_settable(change.path)
    target = config_path(root)
    if trust_state(vault, root) in (Trust.UNKNOWN, Trust.CHANGED):
        raise UntrustedProjectError(f"{target} is not trusted on this machine.")
    doc = tomlkit.parse(_read_regular(target) if target.exists() else "")
    apply_setting(doc, change)
    text = tomlkit.dumps(doc)
    first = change.path[0]
    validate_data(tomllib.loads(text), first if first in COMPONENTS else None)
    if target.parent.is_symlink():
        raise ProjectConfigError(f"{target.parent} must be a folder, not a link.")
    target.parent.mkdir(exist_ok=True)
    atomic_write(target, text, None if target.exists() else 0o644)
    record_trust(vault, root)
