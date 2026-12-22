"""``episteme init``: set up the global vault and link the current project to it (M4.1, M4.1b)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from episteme.cli._common import (
    VaultOption,
    YesOption,
    confirm_trust,
    detect_clients,
    fail,
    vault_path,
)

GlobalOption = Annotated[
    bool, typer.Option("--global", help="Only the vault and the clients; no project.")
]


def _ensure_vault(vault: str | None) -> Path:
    """The vault, created or completed when needed; fails on a path that is not a folder."""
    from episteme.startup import ensure_vault

    root = vault_path(vault)
    if root.exists() and not root.is_dir():
        fail(f'"{root}" exists and is not a directory.')
    if ensure_vault(root):
        typer.echo(f"Vault created: {root}")
    else:
        typer.echo(f"Vault already set up: {root}")
    return root


def _project_root(vault: Path) -> Path:
    from episteme.core.project_config import (
        ProjectConfigError,
        check_outside_vault,
        default_project_root,
        find_project_root,
    )

    root = find_project_root(Path.cwd(), vault) or default_project_root(Path.cwd())
    try:
        check_outside_vault(vault, root)
    except ProjectConfigError as exc:
        fail(str(exc))
    return root


def link_project(vault: Path, assume_yes: bool) -> tuple[Path, list[str]]:
    """Create or validate the project's config.toml and trust it: the project's folder and the
    components it declares."""
    from episteme.core.project_config import (
        ProjectConfigError,
        Trust,
        config_path,
        create_project_config,
        parse_project_config,
        read_trusted,
        record_trust,
    )

    root = _project_root(vault)
    try:
        state, data = read_trusted(vault, root)
        if data is None:
            data = create_project_config(root)
            record_trust(vault, root, data)
            typer.echo(f"Project config created: {config_path(root)}")
        elif state in (Trust.UNKNOWN, Trust.CHANGED):
            confirm_trust(vault, root, (state, data), assume_yes)
        else:
            typer.echo(f"Project config already trusted: {config_path(root)}")
        return root, list(parse_project_config(root, data).components)
    except ProjectConfigError as exc:
        fail(str(exc))


def _report_components(declared: list[str]) -> None:
    from episteme.core.components import installed
    from episteme.core.project_config import PLUGIN_ONLY

    typer.echo(f"Components: {', '.join(declared) or '-'}")
    for name in declared:
        if name not in PLUGIN_ONLY and not installed(name):
            typer.echo(f"  {name}: not installed; run `episteme add {name}`")


def init(vault: VaultOption = None, glob: GlobalOption = False, yes: YesOption = False) -> None:
    """Create the vault (default ~/.episteme) and link this project to it.

    In a project it creates .episteme/config.toml when missing (or validates the one there),
    trusts it and lists the components it declares that are not installed. A config this
    machine did not write is shown and confirmed first. With --global only the vault is set up.
    It installs and registers nothing: that is `episteme add`.
    """
    root = _ensure_vault(vault)
    if not glob:
        _report_components(link_project(root, yes)[1])
    typer.echo("Clients:")
    for client, found in detect_clients():
        typer.echo(f"  {client}: {found or 'not found'}")
