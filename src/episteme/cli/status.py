"""``episteme status``: report the vault, the clients and the project (module M4.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from episteme.cli._common import VaultOption, detect_clients, fail, vault_path


def _vault_lines(root: Path) -> list[str]:
    """What the global vault looks like; fails (exit 1) when its episteme.toml is invalid."""
    from episteme.core.errors import StartupError
    from episteme.core.vault import CONFIG_FILE, load_config

    if not (root / CONFIG_FILE).is_file():
        return [f"Vault: {root} (not initialized: run `episteme init`)"]
    try:
        config = load_config(root)
    except StartupError as exc:
        fail(f"{root / CONFIG_FILE} is invalid: {exc}")
    zones = ", ".join(zone.path for zone in config.zones)
    backup = config.backup.dir or "off"
    return [
        f"Vault: {root}",
        f"  zones: {zones}",
        f"  backup: {backup}",
        f"  messages: {'on' if config.messages.enabled else 'off'}",
    ]


def _project_lines(root: Path | None, vault: Path) -> list[str]:
    from episteme.core.project_config import (
        ProjectConfigError,
        Trust,
        load_project_config,
        trust_state,
    )

    if root is None:
        return ["Project: none (no .episteme/config.toml here or above)"]
    state = trust_state(vault, root)
    lines = [f"Project: {root}", f"  config: .episteme/config.toml ({state})"]
    if state in (Trust.UNKNOWN, Trust.CHANGED):
        return [*lines, "  not applied: confirm it with `episteme config get --local <key>`"]
    try:
        config = load_project_config(root)
    except ProjectConfigError as exc:
        return [*lines, f"  invalid: {exc}"]
    if config is None:
        return lines
    lines += [
        f"  project: {config.project or '-'}",
        f"  components: {', '.join(config.components) or '-'}",
        f"  clients: {', '.join(config.clients) or '-'}",
    ]
    if config.ignored:
        lines.append(f"  ignored keys: {', '.join(config.ignored)}")
    return lines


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
            typer.echo(f"{component}: {'installed' if found else 'not installed'}")
        raise typer.Exit(0 if found else 1)
    from episteme.core.project_config import find_project_root

    root = vault_path(vault)
    lines = _vault_lines(root)
    lines.append("Clients:")
    lines += [f"  {client}: {found or 'not found'}" for client, found in detect_clients()]
    lines += _project_lines(find_project_root(Path.cwd(), root), root)
    typer.echo("\n".join(lines))
