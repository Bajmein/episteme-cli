"""``episteme remove``: switch a component off here, and optionally uninstall it (M4.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from episteme.cli._common import VaultOption, check_component, existing_vault, fail

UninstallOption = Annotated[
    bool,
    typer.Option("--uninstall", help="Also uninstall it, if no registered project uses it."),
]


def _project(vault: Path) -> Path:
    from episteme.core.project_config import Trust, find_project_root, trust_state

    root = find_project_root(Path.cwd(), vault)
    if root is None or trust_state(vault, root) is not Trust.TRUSTED:
        fail("no trusted .episteme/config.toml here or above: run `episteme init`.")
    return root


def deactivate(vault: Path, root: Path, component: str) -> None:
    """Take ``component``'s files out of the project and its name out of the config; the CLI's
    own block goes with the last component."""
    from episteme.clients import agy, claude, copilot
    from episteme.clients.applied import Applied
    from episteme.clients.claude import ClaudeError
    from episteme.clients.jsonfile import JsonFileError
    from episteme.core.project_config import (
        Change,
        ProjectConfigError,
        trusted_config,
        write_project_setting,
    )

    applied = Applied(vault, root)
    try:
        if component in applied.scopes:
            claude.deactivate(applied, component)
        agy.deactivate(applied, component)
        copilot.deactivate(applied, component)
        write_project_setting(vault, root, Change(("components",), component, True, drop=True))
        config = trusted_config(vault, root)
        if config is not None and not config.components:
            for client in (claude, agy, copilot):
                client.revert_base(applied)
    except (ClaudeError, JsonFileError, ProjectConfigError) as exc:
        applied.save()
        fail(str(exc))
    applied.save()


def _others_use(vault: Path, component: str) -> list[Path]:
    from episteme.core.project_config import prune_trust, trusted_components, trusted_projects

    for gone in prune_trust(vault):
        typer.echo(f"forgot {gone}: its .episteme/config.toml is gone")
    return [p for p in trusted_projects(vault) if component in trusted_components(vault, p)]


def uninstall_module(vault: Path, component: str) -> None:
    """Uninstall the module unless a registered project still activates it."""
    from episteme.core.components import installed
    from episteme.install import manager, tags

    if component == "agentic" or not installed(component):
        return
    if users := _others_use(vault, component):
        listed = ", ".join(map(str, users))
        typer.echo(f"{component} stays installed: still active in {listed}")
        return
    env, dist = manager.environment(), tags.module_dist(component)
    try:
        command = manager.drop_command(env, dist)
        if not manager.run_or_print(env, command, manager.fallback(env, "remove", dist, "")):
            raise typer.Exit(1)
    except manager.InstallError as exc:
        fail(str(exc))
    typer.echo(f"{component}: uninstalled")


def remove(
    component: Annotated[str, typer.Argument(help="memory, docs, messages or agentic.")],
    uninstall: UninstallOption = False,
    vault: VaultOption = None,
) -> None:
    """Switch COMPONENT off in this project: its MCP entries, hooks, permissions and plugin.

    The files go back as they were (what the CLI added is taken out, the rest stays) and
    .episteme/config.toml keeps its other settings.
    """
    vault_dir = existing_vault(vault)
    root = _project(vault_dir)
    deactivate(vault_dir, root, check_component(component))
    typer.echo(f"{component}: removed from {root}")
    if uninstall:
        uninstall_module(vault_dir, component)
