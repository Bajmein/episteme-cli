"""``episteme config``: read and change the global episteme.toml or a project's config (M4.1).

Global (default): ``<table>.<key>`` of the vault's ``episteme.toml``, checked by the server's own
``load_config`` before anything is written. ``--local``: the closed list of safe keys of
``<project>/.episteme/config.toml``, which is only applied once this machine trusts it.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from episteme.cli import _common
from episteme.cli._common import VaultOption, existing_vault, fail

if TYPE_CHECKING:
    from episteme.core.project_config import Change

config_app = typer.Typer(help="Read and change episteme's settings.", no_args_is_help=True)

# Tables a global key can live in. Zones, paths, private, isolated and the backup target are
# global-only; memory, docs and agentic are validated by their own component.
GLOBAL_TABLES = (
    "zones", "session", "maintenance", "backup", "plans", "recall", "messages",
    "memory", "docs", "agentic",
)  # fmt: skip

LocalOption = Annotated[
    bool, typer.Option("--local", help="Use the project's .episteme/config.toml, not the vault's.")
]
KeyArg = Annotated[str, typer.Argument(help='Dotted key, e.g. backup.keep or memory.hooks.')]


def _render(value: object) -> str:
    import tomlkit

    if isinstance(value, dict):
        return tomlkit.dumps(value).rstrip()
    return tomlkit.item(value).as_string()


def _check_global(vault: Path, text: str) -> None:
    """Raise unless ``load_config`` accepts ``text`` as the vault's episteme.toml."""
    import tempfile

    from episteme.core.errors import StartupError
    from episteme.core.vault import CONFIG_FILE, load_config

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / CONFIG_FILE).write_text(text, encoding="utf-8", newline="")
        try:
            backup = load_config(Path(tmp)).backup.dir
        except StartupError as exc:
            fail(f"{exc} Nothing was written.")
    # load_config checked the backup folder against the temporary root: check the real one.
    if backup is not None:
        real, root = (os.path.normcase(os.path.realpath(p)) for p in (backup, vault))
        if real == root or real.startswith(root + os.sep):
            fail("[backup] dir must be outside the vault. Nothing was written.")


def _global_get(vault: Path, path: tuple[str, ...]) -> object:
    from episteme.core.vault import CONFIG_FILE

    node: object = tomllib.loads((vault / CONFIG_FILE).read_text(encoding="utf-8"))
    for part in path:
        if not isinstance(node, dict) or part not in node:
            fail(f'"{".".join(path)}" is not set.')
        node = node[part]
    return node


def _global_set(vault: Path, change: Change) -> None:
    import tomlkit

    from episteme.core.project_config import ProjectConfigError, apply_setting, atomic_write
    from episteme.core.vault import CONFIG_FILE

    path = change.path
    file = vault / CONFIG_FILE
    if file.is_symlink():
        fail(f"{CONFIG_FILE} must be a regular file, not a symlink.")
    if path[0] not in GLOBAL_TABLES or len(path) < 2:
        tables = ", ".join(GLOBAL_TABLES)
        fail(f'"{".".join(path)}" must be <table>.<key>, with a table among {tables}.')
    doc = tomlkit.parse(file.read_text(encoding="utf-8"))
    try:
        apply_setting(doc, change)
    except ProjectConfigError as exc:
        fail(str(exc))
    text = tomlkit.dumps(doc)
    _check_global(vault, text)
    atomic_write(file, text)


def _project_root(vault: Path, create: bool) -> Path:
    from episteme.core.project_config import (
        ProjectConfigError,
        check_outside_vault,
        default_project_root,
        find_project_root,
    )

    root = find_project_root(Path.cwd(), vault)
    if root is None and create:
        root = default_project_root(Path.cwd())
    if root is None:
        fail("no .episteme/config.toml here or above. Set a key with --local to create it.")
    try:
        check_outside_vault(vault, root)
    except ProjectConfigError as exc:
        fail(f"{exc} Nothing was written.")
    return root


def _confirm_trust(vault: Path, root: Path, judged: tuple[str, bytes | None], yes: bool) -> None:
    """Ask before applying a ``.episteme/`` this machine did not write; record the answer.

    ``judged`` is the trust and the bytes the caller read once: those bytes are what is
    validated, shown and trusted.
    """
    from episteme.core.project_config import config_path, parse_project_config, record_trust

    state, data = judged
    config = None if data is None else parse_project_config(root, data)
    typer.echo(f"{config_path(root)} is {state} on this machine.", err=True)
    if config is not None:
        typer.echo(f"It sets {config.summary()}", err=True)
    if not yes:
        if not _common.interactive():
            fail("not applied: it is not trusted and there is no terminal to confirm. "
                 "Review it, then rerun in a terminal (or with --yes).")
        if not typer.confirm("Apply it?", default=False, err=True):
            fail("not applied.")
    record_trust(vault, root, data)


def _local_root(vault: Path, create: bool, assume_yes: bool) -> tuple[Path, bytes | None]:
    """The project folder and the bytes of its config, read once and trusted or confirmed."""
    from episteme.core.project_config import ProjectConfigError, Trust, read_trusted

    root = _project_root(vault, create)
    try:
        state, data = read_trusted(vault, root)
        if state in (Trust.UNKNOWN, Trust.CHANGED):
            _confirm_trust(vault, root, (state, data), assume_yes)
    except ProjectConfigError as exc:
        fail(str(exc))
    return root, data


def _parse_key(key: str) -> tuple[str, ...]:
    from episteme.core.project_config import ProjectConfigError, parse_key

    try:
        return parse_key(key)
    except ProjectConfigError as exc:
        fail(str(exc))


@config_app.command("get")
def config_get(key: KeyArg, local: LocalOption = False, vault: VaultOption = None) -> None:
    """Print a setting (a table prints whole). Exit 1 when it is not set."""
    from episteme.core.project_config import ProjectConfigError, parse_project_config

    root, path = existing_vault(vault), _parse_key(key)
    if not local:
        typer.echo(_render(_global_get(root, path)))
        return
    project, data = _local_root(root, create=False, assume_yes=False)
    try:
        config = None if data is None else parse_project_config(project, data)
    except ProjectConfigError as exc:
        fail(str(exc))
    node: object = config.as_dict() if config else {}
    for part in path:
        if not isinstance(node, dict) or part not in node:
            fail(f'"{key}" is not set.')
        node = node[part]
    typer.echo(_render(node))


@dataclass(frozen=True)
class _Options:
    local: bool
    vault: str | None
    add: bool
    yes: bool


def _change(key: str, raw: str, opts: _Options) -> None:
    from episteme.core.project_config import (
        Change,
        ProjectConfigError,
        parse_value,
        write_project_setting,
    )

    root = existing_vault(opts.vault)
    change = Change(_parse_key(key), parse_value(raw), opts.add)
    if not opts.local:
        _global_set(root, change)
    else:
        try:
            project, _ = _local_root(root, create=True, assume_yes=opts.yes)
            write_project_setting(root, project, change)
        except ProjectConfigError as exc:
            fail(f"{exc} Nothing was written.")
    typer.echo(f"{'Added to' if opts.add else 'Set'} {key}")


YesOption = Annotated[
    bool, typer.Option("--yes", help="Trust an unknown .episteme/ without asking.")
]


# @CodeScene(disable:"Excess Number of Function Arguments") one parameter per Typer option
@config_app.command("set")
def config_set(
    key: KeyArg,
    value: Annotated[str, typer.Argument(help='TOML value: true, 7, ["a"] or plain text.')],
    local: LocalOption = False,
    vault: VaultOption = None,
    yes: YesOption = False,
) -> None:
    """Set a setting. Global changes are checked by the server's own parser before writing."""
    _change(key, value, _Options(local, vault, add=False, yes=yes))


# @CodeScene(disable:"Excess Number of Function Arguments") one parameter per Typer option
@config_app.command("add")
def config_add(
    key: KeyArg,
    value: Annotated[str, typer.Argument(help="Item to append to the list (created if missing).")],
    local: LocalOption = False,
    vault: VaultOption = None,
    yes: YesOption = False,
) -> None:
    """Append an item to a list setting (no duplicates)."""
    _change(key, value, _Options(local, vault, add=True, yes=yes))
