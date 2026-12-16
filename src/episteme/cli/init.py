"""``episteme init``: create the global vault and detect the installed clients (module M4.1)."""

from __future__ import annotations

import os

import typer

from episteme.cli._common import VaultOption, detect_clients, fail, vault_path


def init(vault: VaultOption = None) -> None:
    """Create the vault (default ~/.episteme) with its episteme.toml and detect the clients.

    Safe to repeat: an existing episteme.toml is never touched. It registers nothing: that is
    `episteme enable`.
    """
    from episteme.core.perms import FILE_MODE, make_private_dir
    from episteme.core.vault import CONFIG_FILE
    from episteme.startup import DEFAULT_TOML

    root = vault_path(vault)
    if root.exists() and not root.is_dir():
        fail(f'"{root}" exists and is not a directory.')
    make_private_dir(root)
    try:
        fd = os.open(root / CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    except FileExistsError:
        typer.echo(f"Vault already set up: {root}")
    else:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(DEFAULT_TOML)
        typer.echo(f"Vault created: {root}")
    typer.echo("Clients:")
    for client, found in detect_clients():
        typer.echo(f"  {client}: {found or 'not found'}")
