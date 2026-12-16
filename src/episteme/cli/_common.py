"""Pieces shared by ``init``, ``status`` and ``config``. Only typer and the standard library."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Annotated, NoReturn

import typer

# P10: the order clients are offered in.
CLIENT_BINARIES = (("claude", "claude"), ("agy", "agy"), ("copilot", "copilot"))

VaultOption = Annotated[
    str | None,
    typer.Option("--vault", help="Absolute vault path (or EPISTEME_VAULT; default ~/.episteme)."),
]


def fail(message: str) -> NoReturn:
    typer.echo(f"episteme: {message}", err=True)
    raise typer.Exit(1)


def interactive() -> bool:
    """True when a person can answer a question (tests patch this)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def detect_clients() -> list[tuple[str, str | None]]:
    """``(client, path to its binary or None)`` for each supported client, in P10 order."""
    return [(client, shutil.which(binary)) for client, binary in CLIENT_BINARIES]


def vault_path(arg: str | None) -> Path:
    """The vault from ``--vault``, ``EPISTEME_VAULT`` or ``~/.episteme``; never creates one."""
    from episteme.startup import default_vault

    raw = arg or os.environ.get("EPISTEME_VAULT") or str(default_vault())
    path = Path(raw)
    if not path.is_absolute():
        fail(f'vault path "{raw}" is not absolute. Pass an absolute path.')
    return path


def existing_vault(arg: str | None) -> Path:
    """``vault_path`` once it is a vault; otherwise fail and point to ``episteme init``."""
    from episteme.core.vault import CONFIG_FILE

    path = vault_path(arg)
    if not (path / CONFIG_FILE).is_file():
        fail(f'"{path}" is not a vault (no {CONFIG_FILE}). Run `episteme init` first.')
    return path
