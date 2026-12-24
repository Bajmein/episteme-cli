"""Pieces shared by ``init``, ``status`` and ``config``. Only typer and the standard library."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, NoReturn

import typer

from episteme.cli import output
from episteme.core.project_config import COMPONENTS

if TYPE_CHECKING:
    from episteme.core.project_config import ProjectConfig
    from episteme.install.manager import Environment

ALL_COMPONENTS = ", ".join(COMPONENTS)

# P10: the order clients are offered in.
CLIENT_BINARIES = (("claude", "claude"), ("agy", "agy"), ("copilot", "copilot"))

VaultOption = Annotated[
    str | None,
    typer.Option("--vault", help="Absolute vault path (or EPISTEME_VAULT; default ~/.episteme)."),
]

YesOption = Annotated[
    bool, typer.Option("--yes", help="Trust an unknown .episteme/ without asking.")
]


def fail(message: str) -> NoReturn:
    output.error(message)
    raise typer.Exit(1)


def install(env: Environment, commands: list[list[str]], shown: str, doing: str) -> None:
    """Run what changes the CLI's own environment, behind the spinner ``doing``. Exit 1 when it
    fails, or when the person has to run it (the command, or ``shown``, is printed)."""
    from episteme.install import manager

    try:
        with output.working(doing):
            manual = manager.run_all(env, commands, shown)
    except manager.InstallError as exc:
        fail(str(exc))
    if manual is not None:
        output.warning(manual)
        raise typer.Exit(1)


def check_component(name: str) -> str:
    """``name`` when it is one of the components; otherwise fail and list them."""
    if name not in COMPONENTS:
        fail(f'"{name}" is not a component; they are: {ALL_COMPONENTS}.')
    return name


def interactive() -> bool:
    """True when a person can answer a question (tests patch this)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def detect_clients() -> list[tuple[str, str | None]]:
    """``(client, path to its binary or None)`` for each supported client, in P10 order."""
    return [(client, shutil.which(binary)) for client, binary in CLIENT_BINARIES]


def client_rows() -> list[tuple[str, str]]:
    """``detect_clients`` as rows of ``output.fields``."""
    return [(client, found or "not found") for client, found in detect_clients()]


def vault_path(arg: str | None) -> Path:
    """The vault from ``--vault``, ``EPISTEME_VAULT`` or ``~/.episteme``; never creates one."""
    from episteme.startup import default_vault

    raw = arg or os.environ.get("EPISTEME_VAULT") or str(default_vault())
    path = Path(raw)
    if not path.is_absolute():
        fail(f'vault path "{raw}" is not absolute. Pass an absolute path.')
    return path


def write_root(vault: Path) -> Path:
    """The project folder to write to; says when the config of a containing folder is left alone."""
    from episteme.core.project_config import config_path, write_project_root

    root, above = write_project_root(Path.cwd(), vault)
    if above is not None:
        output.warning(
            f"note: {config_path(above)} belongs to another project; using {root}", err=True
        )
    return root


def existing_vault(arg: str | None) -> Path:
    """``vault_path`` once it is a vault; otherwise fail and point to ``episteme init``."""
    from episteme.core.vault import CONFIG_FILE

    path = vault_path(arg)
    if not (path / CONFIG_FILE).is_file():
        fail(f'"{path}" is not a vault (no {CONFIG_FILE}). Run `episteme init` first.')
    return path


def approved_config(vault: Path, root: Path) -> ProjectConfig:
    """``root``'s trusted config; otherwise fail with the reason."""
    from episteme.core.project_config import (
        ProjectConfigError,
        Trust,
        config_path,
        parse_project_config,
        read_trusted,
    )

    try:
        state, data = read_trusted(vault, root)
        if state is Trust.TRUSTED and data is not None:
            return parse_project_config(root, data)
    except ProjectConfigError as exc:
        fail(str(exc))
    fail(f"{config_path(root)} is missing or not trusted: run `episteme init`.")


def editable_config(vault: Path, root: Path) -> ProjectConfig:
    """``approved_config``, once it is known that it can be changed; otherwise fail with the
    reason, before the command touches anything."""
    from episteme.core.project_config import ProjectConfigError, check_writable

    config = approved_config(vault, root)
    check_applied(vault)
    try:
        check_writable(vault, root)
    except ProjectConfigError as exc:
        fail(str(exc))
    return config


def check_applied(vault: Path) -> None:
    """Fail with the reason when the record of what ``add`` wrote is damaged or unreadable."""
    from episteme.clients.applied import read_applied
    from episteme.core.project_config import ProjectConfigError

    try:
        read_applied(vault)
    except ProjectConfigError as exc:
        fail(str(exc))


def registered(vault: Path) -> list[Path]:
    """The projects in the trust registry, after forgetting the ones whose config is gone."""
    from episteme.core.project_config import ProjectConfigError, prune_trust, trusted_projects

    try:
        for gone in prune_trust(vault):
            output.info(f"forgot {gone}: its .episteme/config.toml is gone")
    except ProjectConfigError as exc:
        fail(str(exc))
    return trusted_projects(vault)


def confirm_trust(vault: Path, root: Path, judged: tuple[str, bytes | None], yes: bool) -> None:
    """Ask before applying a ``.episteme/`` this machine did not write; record the answer.

    ``judged`` is the trust and the bytes the caller read once: those bytes are what is
    validated, shown and trusted.
    """
    from episteme.core.project_config import config_path, parse_project_config, record_trust

    state, data = judged
    config = None if data is None else parse_project_config(root, data)
    output.warning(f"{config_path(root)} is {state} on this machine.", err=True)
    if config is not None:
        output.warning(f"It sets {config.summary()}", err=True)
    if not yes:
        if not interactive():
            fail("not applied: it is not trusted and there is no terminal to confirm. "
                 "Review it, then rerun in a terminal (or with --yes).")
        if not typer.confirm("Apply it?", default=False, err=True):
            fail("not applied.")
    record_trust(vault, root, data)
