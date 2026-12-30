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

import errno
import hashlib
import json
import os
import re
import stat
import tempfile
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, TypeGuard

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    import tomlkit

PROJECT_DIR = ".episteme"
PROJECT_FILE = "config.toml"
TRUST_FILE = "trust.json"
# No package: only a Claude Code plugin.
PLUGIN_ONLY = ("agentic", "python", "rust", "git", "channel")
COMPONENTS = ("memory", "docs", "messages", *PLUGIN_ONLY)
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
    """The project config is invalid, or a change to it is not allowed.

    ``path`` is the project's ``config.toml`` the message names, set only where that file is read
    or checked (``None`` otherwise: ``read_projects``, ``record_trust``, ``_writing``,
    ``write_project_setting`` and key validation leave it unset)."""

    def __init__(self, message: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.path = path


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

    def summary(self) -> str:
        """Everything the file sets or leaves out, for a person to review before trusting it."""
        lines = [
            f"project={self.project!r}, clients={list(self.clients)}, "
            f"components={list(self.components)}"
        ]
        lines += [f"[{name}] {table}" for name, table in self.tables.items()]
        if self.ignored:
            lines.append(f"ignored keys (not applied): {', '.join(self.ignored)}")
        return "\n".join(lines)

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
    """One edit: set ``path`` to ``value`` or, with ``add``, append ``value`` to the list there
    (with ``drop``, take it out of that list)."""

    path: tuple[str, ...]
    value: object
    add: bool = False
    drop: bool = False


def config_path(root: Path) -> Path:
    return root / PROJECT_DIR / PROJECT_FILE


def inside_vault(path: Path, vault: Path) -> bool:
    """True when ``path`` is the vault or lies inside it."""
    real, root = path.resolve(), vault.resolve()
    return real == root or root in real.parents


def check_outside_vault(vault: Path, root: Path) -> None:
    """Raise unless ``root``'s ``.episteme/`` lies outside the vault."""
    folder = config_path(root).parent
    if inside_vault(folder, vault):
        raise ProjectConfigError(
            f"{folder} is the vault or inside it, not a project. "
            "Run this from the project's folder."
        )


def _stat_config(root: Path) -> os.stat_result | None:
    """``config.toml``'s ``stat``, or None when it does not exist; raises when that cannot be
    told (``Path.exists`` says False there too)."""
    path = config_path(root)
    try:
        return path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise ProjectConfigError(f"cannot read {path}: {exc.strerror or exc}.", path) from exc


def _has_config(root: Path) -> bool | None:
    """Whether ``root`` has a ``config.toml`` entry, usable or not (a link, a folder or a pipe
    is one: reading it then says what is wrong); None when it cannot be told."""
    try:
        found = _stat_config(root)
    except ProjectConfigError:
        return None
    return found is not None or os.path.lexists(config_path(root))  # a broken link


def _is_project(folder: Path, start: Path) -> bool:
    """Whether ``folder`` is ``start``'s project. One whose config cannot be told is when it has
    a ``.episteme/`` and is not above the git repo (that one may be someone else's vault)."""
    has = _has_config(folder)
    if has is None:
        locked = os.path.lexists(folder / PROJECT_DIR)
        top = _repo_folder(start) or default_project_root(start)
        return locked and folder not in top.parents
    return has


def find_project_root(start: Path, exclude_vault: Path | None = None) -> Path | None:
    """The nearest folder, from ``start`` up, whose ``.episteme/`` has a ``config.toml`` (or may
    have it, when this user has no access: reading it then says so)."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if exclude_vault is not None and inside_vault(folder / PROJECT_DIR, exclude_vault):
            continue
        if _is_project(folder, start):
            return folder
    return None


def default_project_root(start: Path) -> Path:
    """Where a new config goes: the git root above ``start`` or, without one, ``start``."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return start


def _repo_folder(start: Path) -> Path | None:
    """The nearest folder with a ``.git`` folder: a worktree or a submodule has a ``.git`` file."""
    return next((f for f in (start, *start.parents) if (f / ".git").is_dir()), None)


def write_project_root(start: Path, exclude_vault: Path) -> tuple[Path, Path | None]:
    """The project a command run in ``start`` writes to, and the folder above its git repo whose
    config was passed over (reading does fall back to that one). Only a ``.git`` folder marks the
    repo: a worktree or a submodule, with a ``.git`` file, follows the repo that contains it."""
    start = start.resolve()
    found = find_project_root(start, exclude_vault)
    if found is None:
        return default_project_root(start), None
    repo = _repo_folder(start)
    if repo is not None and found in repo.parents:
        return repo, found
    return found, None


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


def _is_redirect(path: Path) -> bool:
    """A symlink or, on Windows, an NTFS junction (``is_symlink`` is false for those)."""
    return path.is_symlink() or path.is_junction()


def _is_link(path: Path) -> bool:
    return _is_redirect(path) or _is_redirect(path.parent)


def _read_capped(path: Path) -> bytes:
    """Up to one byte over ``MAX_BYTES`` of ``path``, enough to tell that it is too big."""
    try:
        with path.open("rb") as fh:
            return fh.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ProjectConfigError(f"cannot read {path}: {exc.strerror or exc}.", path) from exc


def read_project_bytes(root: Path) -> bytes | None:
    """The bytes of the project's ``config.toml`` (``None`` when absent).

    It has to be a regular file under ``MAX_BYTES``: links are refused and a bigger file is
    never read whole.
    """
    path = config_path(root)
    if _is_link(path):
        raise ProjectConfigError(f"{path} must be a regular file, not a link.", path)
    found = _stat_config(root)
    if found is None:
        return None
    if not stat.S_ISREG(found.st_mode):
        kind = ", not a folder" if stat.S_ISDIR(found.st_mode) else ""
        raise ProjectConfigError(f"{path} must be a regular file{kind}.", path)
    data = _read_capped(path)
    if len(data) > MAX_BYTES:
        raise ProjectConfigError(f"{path} is larger than {MAX_BYTES} bytes.", path)
    return data


def _load_toml(root: Path, data: bytes) -> dict:
    try:
        return tomllib.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as exc:  # not UTF-8, not TOML or beyond a parser limit
        path = config_path(root)
        raise ProjectConfigError(f"cannot read {path}: {exc}.", path) from exc


def parse_project_config(root: Path, data: bytes, component: str | None = None) -> ProjectConfig:
    """Parse and validate ``data``, the bytes of the project's ``config.toml``.

    With ``component``, that table is validated strictly; the others are returned as written.
    """
    parsed = _load_toml(root, data)
    ignored = validate_data(parsed, component)
    tables = {key: parsed[key] for key in COMPONENTS if isinstance(parsed.get(key), dict)}
    return ProjectConfig(
        root=root,
        project=parsed.get("project"),
        clients=tuple(parsed.get("clients", ())),
        components=tuple(parsed.get("components", ())),
        tables=tables,
        ignored=tuple(key for key in ignored if key not in tables),
    )


def load_project_config(root: Path, component: str | None = None) -> ProjectConfig | None:
    """Read, parse and validate the project config (``None`` when there is none).

    It does not check the trust: call ``trust_state`` first.
    """
    data = read_project_bytes(root)
    return None if data is None else parse_project_config(root, data, component)


# Trust registry ---------------------------------------------------------------------------


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _trust_path(vault: Path) -> Path:
    return vault / ".index" / TRUST_FILE


def _trust_key(root: Path) -> str:
    return os.path.normcase(str(root.resolve()))


def _can_be_root(key: str) -> bool:
    """Whether ``key`` can be the path of a project: ``stat`` refuses a NUL with a ValueError, and
    a relative path would mean another folder on every run."""
    return os.path.isabs(key) and "\0" not in key


def _well_formed(projects: object, fits: Callable[[object], bool]) -> TypeGuard[dict]:
    return isinstance(projects, dict) and all(
        _can_be_root(key) and fits(value) for key, value in projects.items()
    )


def read_projects(path: Path, fits: Callable[[object], bool], loss: str) -> dict:
    """The ``projects`` of the registry at ``path``, each value checked with ``fits``; empty when
    there is no file. One that is damaged or cannot be read raises: taken for empty, the next
    write would lose what it holds. ``loss`` tells the person what deleting it costs."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except OSError as exc:
        raise ProjectConfigError(f"cannot read {path}: {exc.strerror or exc}.") from exc
    except (ValueError, RecursionError):  # not JSON, not UTF-8 or nested too deep
        data = None
    projects = data.get("projects") if isinstance(data, dict) else None
    if not _well_formed(projects, fits):
        raise ProjectConfigError(f"{path} is damaged: restore it, or delete it ({loss}).")
    return projects


def _read_trust(vault: Path) -> dict[str, str]:
    loss = "each project then has to be confirmed again with `episteme init`"
    return read_projects(_trust_path(vault), lambda value: isinstance(value, str), loss)


def _prepare_registry(vault: Path) -> None:
    """Raise unless the registry can be read and written; its folder is created when missing."""
    from episteme.core.perms import make_private_dir

    path = _trust_path(vault)
    with _writing(path):
        make_private_dir(path.parent)
        _probe(path)
    _read_trust(vault)


def _write_trust(vault: Path, projects: dict[str, str]) -> None:
    from episteme.core.perms import make_private_dir

    path = _trust_path(vault)
    text = json.dumps({"version": 1, "projects": projects}, indent=2, sort_keys=True)
    with _writing(path):
        make_private_dir(path.parent)
        atomic_write(path, text + "\n")


def _state(vault: Path, root: Path, data: bytes | None) -> Trust:
    if data is None:
        return Trust.ABSENT
    known = _read_trust(vault).get(_trust_key(root))
    if known is None:
        return Trust.UNKNOWN
    return Trust.TRUSTED if known == fingerprint(data) else Trust.CHANGED


def read_trusted(vault: Path, root: Path) -> tuple[Trust, bytes | None]:
    """One read of ``config.toml``: its trust and the very bytes that were judged.

    A project folder that is the vault (or inside it) is never trusted. A link or an
    oversized file raises ``ProjectConfigError``.
    """
    data = read_project_bytes(root)
    if inside_vault(config_path(root).parent, vault):
        return (Trust.ABSENT if data is None else Trust.UNKNOWN), data
    return _state(vault, root, data), data


def trust_state(vault: Path, root: Path) -> Trust:
    """Whether ``config.toml`` is trusted; a link or an oversized file never is."""
    try:
        return read_trusted(vault, root)[0]
    except ProjectConfigError:
        return Trust.UNKNOWN


def record_trust(vault: Path, root: Path, data: bytes | None = None) -> None:
    """Trust ``data``, the bytes of ``config.toml`` that were validated (and shown).

    Without ``data``, the file as it is now. A link or an oversized file is refused. If the
    file changes after ``data`` was read, it shows up as ``changed`` and is asked again.
    """
    check_outside_vault(vault, root)
    current = read_project_bytes(root)
    if data is None:
        data = current
    if data is None:
        raise ProjectConfigError(f"{config_path(root)} does not exist.")
    projects = _read_trust(vault)
    projects[_trust_key(root)] = fingerprint(data)
    _write_trust(vault, projects)


def trusted_config(vault: Path, root: Path) -> ProjectConfig | None:
    """``root``'s ``config.toml`` parsed, or None when it is absent, not trusted or invalid.
    Standard library only, so ``episteme hook`` can call it."""
    try:
        state, data = read_trusted(vault, root)
        if state is not Trust.TRUSTED or data is None:
            return None
        return parse_project_config(root, data)
    except ProjectConfigError:
        return None


def trusted_projects(vault: Path) -> list[Path]:
    """The project folders in the trust registry; none when it cannot be read (the modules call
    this without a guard; ``prune_trust`` raises)."""
    try:
        return [Path(key) for key in _read_trust(vault)]
    except ProjectConfigError:
        return []


def prune_trust(vault: Path) -> tuple[list[Path], list[Path]]:
    """Forget the projects whose ``config.toml`` no longer exists; ``(forgotten, kept)``. One
    that this user has no access to is kept."""
    projects = _read_trust(vault)
    gone = [key for key in projects if _has_config(Path(key)) is False]
    if gone:
        for key in gone:
            del projects[key]
        _write_trust(vault, projects)
    return [Path(key) for key in gone], [Path(key) for key in projects]


def new_project_text(root: Path) -> str:
    """The starting ``config.toml``: the folder name as ``project`` and no components."""
    name = re.sub(r"[^A-Za-z0-9._-]", "-", root.resolve().name)[:64].lstrip(".-")
    head = f"project = {json.dumps(name)}\n" if name else ""
    return f"{head}components = []\n"


def _make_project_dir(folder: Path) -> None:
    """Create the project's ``.episteme/``; a link or a file with that name is refused."""
    if _is_redirect(folder):
        raise ProjectConfigError(f"{folder} must be a folder, not a link.")
    if folder.exists() and not folder.is_dir():
        raise ProjectConfigError(f"{folder} must be a folder, not a file.")
    folder.mkdir(exist_ok=True)


def _write_project_file(root: Path, text: str) -> None:
    """Write the project's ``config.toml``, with its folder when missing."""
    path = config_path(root)
    with _writing(path):
        _make_project_dir(path.parent)
        atomic_write(path, text)


def create_project_config(vault: Path, root: Path) -> bytes:
    """Write the starting ``config.toml`` of ``root`` (which must not have one), trust it and
    return it."""
    text = new_project_text(root)
    _write_trusted(vault, root, text)
    return text.encode("utf-8")


# Writing ----------------------------------------------------------------------------------


@contextmanager
def _writing(path: Path) -> Generator[None]:
    """Turn an ``OSError`` into a ``ProjectConfigError`` that says ``path`` cannot be written."""
    try:
        yield
    except OSError as exc:
        raise ProjectConfigError(f"cannot write {path}: {exc.strerror or exc}.") from exc


def _locked(path: Path) -> bool:
    """Whether the kernel refuses writes to ``path`` though its owner is us and its mode allows
    them (``chattr +i``, ``chflags uchg``): ``os.replace`` then fails with ``EPERM``."""
    if os.name == "nt":
        return False
    try:
        found = path.stat()
    except FileNotFoundError:
        return False
    owned = found.st_uid == os.geteuid() and found.st_mode & stat.S_IWUSR
    return bool(owned) and not os.access(path, os.W_OK)


def _probe(path: Path) -> None:
    """Raise ``OSError`` unless ``atomic_write`` can replace ``path`` (mode bits do not tell): its
    folder takes a new file and ``path`` is not a folder or, on Windows, a read-only file."""
    with tempfile.TemporaryFile(dir=path.parent):
        pass
    if _locked(path):
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
    replaceable = os.name != "nt" or not path.exists()
    if path.is_dir() or not replaceable:
        path.open("r+b").close()


def check_writable(vault: Path, root: Path) -> None:
    """Raise unless ``root``'s ``config.toml`` and the registry can be written: for a command
    that changes other files first."""
    path = config_path(root)
    with _writing(path):
        _probe(path)
    _prepare_registry(vault)


def _write_trusted(vault: Path, root: Path, text: str) -> None:
    """Write ``config.toml`` and trust it. The registry goes first: a file written and not
    recorded would be taken for someone else's."""
    _prepare_registry(vault)
    _write_project_file(root, text)
    record_trust(vault, root, text.encode("utf-8"))


def atomic_write(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` through a temporary file in its folder.

    ``mkstemp`` creates the file owner-only (0600) and that is the mode the result keeps.
    """
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _descend(doc: tomlkit.TOMLDocument, parents: tuple[str, ...]) -> dict:
    """The table at ``parents`` in ``doc``, created when missing."""
    import tomlkit

    node = doc
    for part in parents:
        if part not in node:
            node[part] = tomlkit.table()
        node = node[part]
        if not isinstance(node, dict):
            raise ProjectConfigError(f'"{part}" is not a table.')
    return node


def _drop_item(node: dict, key: str, value: object) -> None:
    if isinstance(node.get(key), list) and value in node[key]:
        node[key].remove(value)


def apply_setting(doc: tomlkit.TOMLDocument, change: Change) -> None:
    """Apply ``change`` to ``doc``; an ``add`` leaves a value already in the list alone."""
    node = _descend(doc, change.path[:-1])
    last = change.path[-1]
    if change.drop:
        _drop_item(node, last, change.value)
        return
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
    import tomlkit

    _check_settable(change.path)
    target = config_path(root)
    check_outside_vault(vault, root)
    data = read_project_bytes(root)
    if _state(vault, root, data) in (Trust.UNKNOWN, Trust.CHANGED):
        raise UntrustedProjectError(f"{target} is not trusted on this machine.")
    data = data or b""
    _load_toml(root, data)  # tomlkit's own errors have no common type
    doc = tomlkit.parse(data.decode("utf-8"))
    apply_setting(doc, change)
    text = tomlkit.dumps(doc)
    first = change.path[0]
    validate_data(tomllib.loads(text), first if first in COMPONENTS else None)
    _write_trusted(vault, root, text)
