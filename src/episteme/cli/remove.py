"""``episteme remove``: switch a component off here, and optionally uninstall it (M4.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from episteme.cli import output
from episteme.cli._common import (
    ALL_COMPONENTS,
    check_component,
    editable_config,
    existing_vault,
    fail,
    install,
    registered,
)

UninstallOption = Annotated[
    bool,
    typer.Option("--uninstall", help="Also uninstall it, if no registered project uses it."),
]


def _project(vault: Path) -> Path:
    from episteme.core.project_config import find_project_root

    root = find_project_root(Path.cwd(), vault)
    if root is None:
        fail("no .episteme/config.toml here or above: run `episteme init`.")
    editable_config(vault, root)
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
        write_project_setting,
    )

    applied = Applied(vault, root)
    try:
        if component in applied.scopes:
            with output.working(f"{component}: removing the Claude Code plugin"):
                claude.deactivate(applied, component)
        agy.deactivate(applied, component)
        copilot.deactivate(applied, component)
        write_project_setting(vault, root, Change(("components",), component, True, drop=True))
        if not applied.components():
            for client in (claude, agy, copilot):
                client.revert_base(applied)
    except (ClaudeError, JsonFileError, ProjectConfigError) as exc:
        applied.save()
        fail(str(exc))
    applied.save()


def _why_keep(vault: Path, project: Path, component: str) -> str | None:
    """Why ``component`` has to stay installed for ``project``; None when it does not. A config
    that cannot be read may list it."""
    from episteme.core.project_config import (
        ProjectConfigError,
        read_project_bytes,
        trusted_components,
    )

    try:
        read_project_bytes(project)
    except ProjectConfigError as exc:
        return str(exc).rstrip(".")
    return f"still active in {project}" if component in trusted_components(vault, project) else None


def _reasons_to_keep(vault: Path, component: str) -> list[str]:
    reasons = [_why_keep(vault, project, component) for project in registered(vault)]
    return [reason for reason in reasons if reason]


def uninstall_module(vault: Path, component: str) -> None:
    """Uninstall the module unless a registered project still activates it, or may do so."""
    from episteme.core.components import installed
    from episteme.core.project_config import PLUGIN_ONLY
    from episteme.install import manager, tags

    if component in PLUGIN_ONLY or not installed(component):
        return
    if reasons := _reasons_to_keep(vault, component):
        output.warning(f"{component} stays installed: {'; '.join(reasons)}")
        return
    env, dist = manager.environment(), tags.module_dist(component)
    command = manager.drop_command(env, dist)
    shown = manager.fallback(env, "remove", dist, "")
    install(env, [command] if command else [], shown, f"{component}: uninstalling")
    output.success(f"{component}: uninstalled")


def remove(
    component: Annotated[str, typer.Argument(help=ALL_COMPONENTS)],
    uninstall: UninstallOption = False,
) -> None:
    """Switch COMPONENT off in this project: its MCP entries, hooks, permissions and plugin.

    The files go back as they were (what the CLI added is taken out, the rest stays) and
    .episteme/config.toml keeps its other settings.
    """
    vault_dir = existing_vault(None)
    root = _project(vault_dir)
    deactivate(vault_dir, root, check_component(component))
    output.success(f"{component}: removed from {root}")
    if uninstall:
        uninstall_module(vault_dir, component)
