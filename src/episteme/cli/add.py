"""``episteme add``: install a component into the CLI's environment and switch it on here (M4.2)."""

from __future__ import annotations

import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Annotated

import typer

from episteme.cli import output
from episteme.cli._activate import ClientOption, ScopeOption, Target, activate
from episteme.cli._common import (
    ALL_COMPONENTS,
    check_applied,
    check_component,
    editable_config,
    existing_vault,
    fail,
    install,
    interactive,
)
from episteme.cli.init import link_project

SourceOption = Annotated[
    str | None,
    typer.Option("--source", help="Git URL of the module instead of GitHub (for tests)."),
]


def _url(component: str, source: str | None) -> tuple[str, bool]:
    """The repo to take the module from and whether git is limited to https and ssh."""
    from episteme.install import tags
    from episteme.install.manager import environment

    if source is None:
        env = environment()
        return tags.repo_url(component, bool(env.receipt and env.receipt.via_ssh)), True
    if not source.startswith(tags.SCHEMES):
        fail(f"--source must be a git URL starting with {', '.join(tags.SCHEMES)}.")
    output.warning(f"warning: taking {component} from {source}, not from GitHub (only for tests).")
    return source, False


def install_module(component: str, source: str | None) -> bool:
    """Put the module into the CLI's environment; True when that ran (and a new process must
    take over), False when it is already there."""
    from episteme.core.components import installed
    from episteme.core.project_config import PLUGIN_ONLY
    from episteme.install import manager, tags

    if component in PLUGIN_ONLY or installed(component):
        return False
    url, protected = _url(component, source)
    env = manager.environment()
    try:
        with output.working(f"{component}: reading its tags"):
            url, tag = tags.module_tag(url, tags.cli_minor(), protected)
    except tags.TagError as exc:
        fail(str(exc))
    dist, spec = tags.module_dist(component), f"git+{url}@{tag}"
    command = manager.add_command(env, dist, spec)
    shown = manager.fallback(env, "add", dist, spec)
    install(env, [command] if command else [], shown, f"{component}: installing {tag}")
    return True


def _spawn(args: list[str]) -> int:
    # the installed episteme (a path under sys.prefix), without a shell
    return subprocess.run(args, check=False).returncode  # nosec B603


def relaunch(args: list[str]) -> bool:
    """Run ``episteme <args>`` from the environment that was just rebuilt (this process cannot
    import what it now holds); False when it fails."""
    from episteme.install import manager

    exe = Path(sys.prefix) / ("Scripts" if manager.is_windows() else "bin") / "episteme"
    return _spawn([str(exe), *args]) == 0


def _messages(vault: Path) -> None:
    """``[messages] enabled`` of the vault: asked; installing does not turn it on. To set it
    without a terminal: ``episteme config set messages.enabled true``."""
    from episteme.cli.config import global_set
    from episteme.core.project_config import Change

    if _asked("Turn messaging between sessions on?"):
        global_set(vault, Change(("messages", "enabled"), True))
        output.success("messages: enabled = true in the vault's episteme.toml")
    else:
        output.info("messages: [messages] enabled left as it is (default false)")
    output.warning(
        "messages: restart the agent sessions already open here; until then they get none"
    )


def _names(component: str | None, declared: list[str], root: Path) -> list[str]:
    if component:
        return [check_component(component)]
    if not declared:
        fail(f"name a component ({ALL_COMPONENTS}): the project lists none.")
    listed = ", ".join(declared)
    if not _asked(f"Install and activate {listed}?"):
        fail(f"not applied: {root}/.episteme/config.toml lists {listed}; confirm in a terminal.")
    return declared


def _asked(question: str) -> bool:
    return interactive() and typer.confirm(question)


def add(
    component: Annotated[
        str | None,
        typer.Argument(help=f"{ALL_COMPONENTS} (default: the project's)."),
    ] = None,
    scope: ScopeOption = None,
    client: ClientOption = None,
    source: SourceOption = None,
) -> None:
    """Install COMPONENT (if missing) and activate it in this project.

    It registers the MCP server and the hooks for each client (Claude Code, agy, Copilot CLI),
    installs the Claude plugin and lists the component in .episteme/config.toml.
    """
    if source and not component:
        fail("--source needs the component it is for.")
    vault_dir = existing_vault(None)
    check_applied(vault_dir)  # before `link_project` writes the project's config
    root, declared = link_project(vault_dir, False)
    editable_config(vault_dir, root)  # before installing the module
    options = ["--root", str(root)]
    options += ["--scope", scope] if scope else []
    options += ["--client", client] if client else []
    for name in _names(component, declared, root):
        if install_module(name, source):
            if not relaunch(["_activate", name, *options]):
                raise typer.Exit(1)
        else:
            activate(Target(vault_dir, root, name, client, scope))
        if name == "messages":
            _messages(vault_dir)
