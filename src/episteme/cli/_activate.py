"""``episteme _activate``: switch a component on in a project (hidden).

``add`` and ``update`` call it.

It runs in the environment the module was just installed into, which the process that installed
it cannot import. It is idempotent: on a project that already has the component it writes the
same files again, so ``update`` can use it to resync every registered project.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

import typer

from episteme.cli import output
from episteme.cli._common import check_component, detect_clients, existing_vault, fail

if TYPE_CHECKING:
    from episteme.clients.applied import Applied
    from episteme.core.project_config import Change, ProjectConfig

ScopeOption = Annotated[
    Literal["local", "project"] | None,
    typer.Option("--scope", help="Claude Code plugin scope: local (default) or project."),
]
ClientOption = Annotated[
    str | None, typer.Option("--client", help="Only this client: claude, agy or copilot.")
]
RootOption = Annotated[
    Path | None, typer.Option("--root", help="The project's folder (default: the current one).")
]


def choose_clients(configured: tuple[str, ...], requested: str | None) -> list[str]:
    """``--client``, else the project's ``clients``, else the ones found on this machine (P10)."""
    from episteme.core.project_config import CLIENTS

    if requested is not None:
        if requested not in CLIENTS:
            fail(f'client "{requested}" is not one of: {", ".join(CLIENTS)}.')
        return [requested]
    found = [client for client, path in detect_clients() if path]
    chosen = [client for client in CLIENTS if client in (configured or found)]
    return chosen or fail("no client found: pass --client claude, agy or copilot.")


@dataclass(frozen=True)
class Target:
    """Where and what to switch on: the project at ``root`` of ``vault``, for ``component``.
    ``client`` limits it to one client; ``scope`` is the one of the Claude Code plugin (None:
    the one the component already has, else local)."""

    vault: Path
    root: Path
    component: str
    client: str | None = None
    scope: str | None = None


def _scope(applied: Applied, target: Target) -> str:
    """The plugin scope to use; a component active with another one must be removed first."""
    has = applied.scopes.get(target.component)
    if has and target.scope not in (None, has):
        fail(
            f"{target.component} is active with --scope {has}: "
            f"run `episteme remove {target.component}` before using --scope {target.scope}."
        )
    return next(scope for scope in (target.scope, has, "local") if scope)


def _write_clients(applied: Applied, target: Target, project: str, clients: list[str]) -> None:
    from episteme.clients import agy, claude, copilot
    from episteme.core.project_config import PLUGIN_ONLY

    packaged = target.component not in PLUGIN_ONLY
    if "claude" in clients:
        scope = _scope(applied, target)
        with output.working(f"{target.component}: installing the Claude Code plugin"):
            claude.activate(applied, target.component, project, scope)
    if packaged and "agy" in clients:
        agy.activate(applied, target.component, project)
    if packaged and "copilot" in clients:
        copilot.activate(applied, target.component, project)


def activate(target: Target) -> None:
    """Write the component's files for the project and list it in its config."""
    from episteme.clients.applied import Applied
    from episteme.clients.claude import ClaudeError
    from episteme.clients.jsonfile import JsonFileError
    from episteme.core.project_config import ProjectConfigError, write_project_setting

    config = _trusted_config(target.vault, target.root)
    clients = choose_clients(config.clients, target.client)
    applied = Applied(target.vault, target.root)
    try:
        _write_clients(applied, target, config.project or target.root.name, clients)
        for change in _changes(target.component, target.client):
            write_project_setting(target.vault, target.root, change)
    except (ClaudeError, JsonFileError, ProjectConfigError) as exc:
        applied.save()  # keep what was written, so `remove` can undo it
        fail(str(exc))
    applied.save()
    output.success(f"{target.component}: active in {target.root} ({', '.join(clients)})")


def _changes(component: str, requested: str | None) -> list[Change]:
    from episteme.core.project_config import Change

    changes = [Change(("components",), component, add=True)]
    if requested is not None:
        changes.append(Change(("clients",), requested, add=True))
    return changes


def _trusted_config(vault: Path, root: Path) -> ProjectConfig:
    from episteme.core.project_config import trusted_config

    config = trusted_config(vault, root)
    if config is None:
        fail(f"{root}/.episteme/config.toml is missing or not trusted: run `episteme init`.")
    return config


def _project_root(vault: Path, root: Path | None) -> Path:
    from episteme.core.project_config import find_project_root

    return (root or find_project_root(Path.cwd(), vault) or Path.cwd()).resolve()


def _installed(name: str) -> bool:
    """Whether ``name`` can be switched on here (a plugin-only one has no package); says why not."""
    from episteme.core.components import installed
    from episteme.core.project_config import PLUGIN_ONLY

    ready = name in PLUGIN_ONLY or installed(name)
    if not ready:
        output.warning(f"{name}: not installed here; run `episteme add {name}`", err=True)
    return ready


def activate_command(
    component: Annotated[
        str | None, typer.Argument(help="Default: each one the project lists.")
    ] = None,
    root: RootOption = None,
    client: ClientOption = None,
    scope: ScopeOption = None,
) -> None:
    """Switch COMPONENT on in the project, or resync all it lists (``add`` relaunches this)."""
    vault_dir = existing_vault(None)  # the environment (EPISTEME_VAULT) is the one `add` had
    project = _project_root(vault_dir, root)
    listed = _trusted_config(vault_dir, project).components
    names = [check_component(component)] if component else list(listed)
    for name in filter(_installed, names):
        activate(Target(vault_dir, project, name, client, scope))
