"""``episteme status``: report the vault, the clients and the project (module M4.1)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from episteme.cli import output
from episteme.cli._common import VaultOption, client_rows, fail, vault_path

if TYPE_CHECKING:
    from episteme.core.project_config import ProjectConfig

Section = tuple[str, list[tuple[str, str]]]  # a title and its rows, for output.fields


def _vault_section(root: Path) -> Section:
    """What the global vault looks like; fails (exit 1) when its episteme.toml is invalid."""
    from episteme.core.errors import StartupError
    from episteme.core.vault import CONFIG_FILE, load_config

    if not (root / CONFIG_FILE).is_file():
        return f"Vault: {root} (not initialized: run `episteme init`)", []
    try:
        config = load_config(root)
    except StartupError as exc:
        fail(f"{root / CONFIG_FILE} is invalid: {exc}")
    return f"Vault: {root}", [
        ("zones", ", ".join(zone.path for zone in config.zones)),
        ("backup", str(config.backup.dir or "off")),
        ("messages", "on" if config.messages.enabled else "off"),
    ]


def _config_rows(config: ProjectConfig) -> list[tuple[str, str]]:
    rows = [
        ("project", config.project or "-"),
        ("components", ", ".join(config.components) or "-"),
        ("clients", ", ".join(config.clients) or "-"),
    ]
    if config.ignored:
        rows.append(("ignored keys", ", ".join(config.ignored)))
    return rows


def _project_section(root: Path | None, vault: Path) -> Section:
    from episteme.core.project_config import (
        ProjectConfigError,
        Trust,
        load_project_config,
        read_project_bytes,
        read_trusted,
    )

    if root is None:
        return "Project: none (no .episteme/config.toml here or above)", []
    title = f"Project: {root}"
    try:
        read_project_bytes(root)  # the file itself first: its problem is not the registry's
    except ProjectConfigError as exc:
        return title, [("not applied", str(exc))]
    try:
        state, _ = read_trusted(vault, root)
    except ProjectConfigError as exc:  # only the trust registry is left to fail
        return title, [
            ("config", ".episteme/config.toml (trust unknown)"),
            ("not applied", f"cannot tell if it is trusted: {exc}"),
        ]
    rows = [("config", f".episteme/config.toml ({state})")]
    if state in (Trust.UNKNOWN, Trust.CHANGED):
        return title, [*rows, ("not applied", "confirm it with `episteme init`")]
    try:
        config = load_project_config(root)
    except ProjectConfigError as exc:
        return title, [*rows, ("invalid", str(exc))]
    return title, rows if config is None else [*rows, *_config_rows(config)]


def status(
    vault: VaultOption = None,
    component: Annotated[
        str | None,
        typer.Option(help="Only check whether COMPONENT is installed: exit 0 if so, else 1."),
    ] = None,
    quiet: Annotated[bool, typer.Option(help="With --component, print nothing.")] = False,
) -> None:
    """Show the global vault, the detected clients and this project's config."""
    if component is not None:
        from episteme.core.components import installed

        found = installed(component)
        if not quiet:
            say = output.success if found else output.warning
            say(f"{component}: {'installed' if found else 'not installed'}")
        raise typer.Exit(0 if found else 1)
    from episteme.core.project_config import find_project_root

    root = vault_path(vault)
    vault_section = _vault_section(root)
    project = _project_section(find_project_root(Path.cwd(), root), root)
    for title, rows in (vault_section, ("Clients:", client_rows()), project):
        output.fields(title, rows)
