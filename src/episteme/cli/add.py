"""``episteme add``: install a component into the CLI's environment and switch it on here (M4.2)."""

from __future__ import annotations

import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Annotated

import typer

from episteme.cli._activate import ClientOption, ScopeOption, activate
from episteme.cli._common import (
    VaultOption,
    YesOption,
    check_component,
    existing_vault,
    fail,
    interactive,
)
from episteme.cli.init import link_project

SourceOption = Annotated[
    str | None,
    typer.Option("--source", help="Git URL of the module instead of GitHub (for tests)."),
]
MessagesOption = Annotated[
    bool | None,
    typer.Option(
        "--messages/--no-messages",
        help="With messages: turn messaging between sessions on or off (default: ask).",
    ),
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
    typer.echo(f"warning: taking {component} from {source}, not from GitHub (only for tests).")
    return source, False


def install_module(component: str, source: str | None) -> bool:
    """Put the module into the CLI's environment; True when that ran (and a new process must
    take over), False when it is already there."""
    from episteme.core.components import installed
    from episteme.install import manager, tags

    if component == "agentic" or installed(component):
        return False
    url, protected = _url(component, source)
    env = manager.environment()
    try:
        tag = tags.module_tag(url, tags.cli_minor(), protected)
        dist, spec = tags.module_dist(component), f"git+{url}@{tag}"
        command = manager.add_command(env, dist, spec)
        if not manager.run_or_print(env, command, manager.fallback(env, "add", dist, spec)):
            raise typer.Exit(1)
    except (tags.TagError, manager.InstallError) as exc:
        fail(str(exc))
    return True


def _spawn(args: list[str]) -> int:
    # the installed episteme (a path under sys.prefix), without a shell
    return subprocess.run(args, check=False).returncode  # nosec B603


def _relaunch(component: str, options: list[str]) -> None:
    """Run ``episteme _activate`` from the environment that now has the module."""
    exe = Path(sys.prefix) / ("Scripts" if sys.platform == "win32" else "bin") / "episteme"
    if _spawn([str(exe), "_activate", component, *options]) != 0:
        raise typer.Exit(1)


def _messages(vault: Path, choice: bool | None) -> None:
    """``[messages] enabled`` of the vault: asked, or given; installing does not turn it on."""
    from episteme.cli.config import global_set
    from episteme.core.project_config import Change

    if choice is None:
        choice = interactive() and typer.confirm("Turn messaging between sessions on?")
    if choice:
        global_set(vault, Change(("messages", "enabled"), True))
    typer.echo(f"messages: enabled = {str(bool(choice)).lower()} in the vault's episteme.toml")


def _names(component: str | None, declared: list[str], root: Path, yes: bool) -> list[str]:
    if component:
        return [check_component(component)]
    if not declared:
        fail("name a component (memory, docs, messages, agentic): the project lists none.")
    listed = ", ".join(declared)
    if not (yes or _asked(f"Install and activate {listed}?")):
        fail(f"not applied: {listed} are listed in {root}/.episteme/config.toml. Use --yes.")
    return declared


def _asked(question: str) -> bool:
    return interactive() and typer.confirm(question)


# @CodeScene(disable:"Excess Number of Function Arguments") one parameter per Typer option
def add(
    component: Annotated[
        str | None,
        typer.Argument(help="memory, docs, messages or agentic (default: the project's)."),
    ] = None,
    scope: ScopeOption = "local",
    client: ClientOption = None,
    source: SourceOption = None,
    messages: MessagesOption = None,
    vault: VaultOption = None,
    yes: YesOption = False,
) -> None:
    """Install COMPONENT (if missing) and activate it in this project.

    It registers the MCP server and the hooks for each client (Claude Code, agy, Copilot CLI),
    installs the Claude plugin and lists the component in .episteme/config.toml.
    """
    vault_dir = existing_vault(vault)
    root, declared = link_project(vault_dir, yes)
    options = ["--root", str(root), "--scope", scope, "--vault", str(vault_dir)]
    options += ["--client", client] if client else []
    for name in _names(component, declared, root, yes):
        if name == "messages":
            _messages(vault_dir, messages)
        if install_module(name, source):
            _relaunch(name, options)
        else:
            activate(vault_dir, root, name, client, scope)
