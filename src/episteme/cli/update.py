"""``episteme update``: the CLI and each module to the highest tag of one common minor (M4.4)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from episteme.cli._common import existing_vault, fail

if TYPE_CHECKING:
    from episteme.install.manager import Environment

CLI = "cli"  # the name of the CLI among the pieces; the modules go by component


@dataclass(frozen=True)
class Piece:
    """One thing that comes from a git repo: its tag now and the tags of the repo."""

    name: str
    url: str
    ref: str | None
    tags: list[str]


def arguments(env: Environment) -> dict[str, str]:
    """The install argument now of the CLI (``cli``) and of each module installed, by name."""
    from episteme.core.components import installed
    from episteme.core.project_config import COMPONENTS
    from episteme.install import tags

    packaged = [name for name in COMPONENTS if name != "agentic"]
    if env.receipt:  # uv: what it was installed from, which may be a --source
        found = {tags.module_dist(name): name for name in packaged}
        modules = {found[dist]: arg for dist, arg in env.receipt.withs.items() if dist in found}
        return {CLI: env.receipt.cli, **modules}
    # pipx records no source: GitHub's
    modules = {name: f"git+{tags.repo_url(name)}" for name in packaged if installed(name)}
    return {CLI: f"git+{tags.repo_url(CLI)}", **modules}


def pieces(wanted: dict[str, str]) -> list[Piece]:
    """The tags of every argument that is a git source; the others are left as they are."""
    from episteme.install import tags

    found = []
    for name, argument in wanted.items():
        source = tags.git_source(argument)
        if source is None:
            typer.echo(f"{name}: not installed from git ({argument}); it stays as it is.")
            continue
        url, ref = source
        if url not in (tags.repo_url(name), tags.repo_url(name, True)):
            typer.echo(f"warning: {name} comes from {url}, not GitHub (set by `add --source`).")
        try:
            listed = tags.published(url, protected=not url.startswith("file://"))
        except tags.TagError as exc:
            fail(str(exc))
        found.append(Piece(name, url, ref, listed))
    return found


def target_minor(found: list[Piece]) -> tuple[int, int]:
    """The highest minor the CLI and every module have, never below the installed one; says
    what holds it back."""
    from episteme.install import tags

    cli = next((p for p in found if p.name == CLI), None)
    here = tags.cli_minor()
    cli_minors = tags.minors(cli.tags) if cli else {here}
    modules = {p.name: tags.minors(p.tags) for p in found if p is not cli}
    target, held = tags.common_minor(cli_minors, modules)
    if target is None or target < here:
        fail(f"the CLI and its modules share no v{here[0]}.{here[1]}.* or newer final tag.")
    if held:
        top = max(cli_minors)
        typer.echo(
            f"staying on v{target[0]}.{target[1]}: {', '.join(held)} has no "
            f"v{top[0]}.{top[1]}.* tag yet."
        )
    return target


def changes(found: list[Piece], minor: tuple[int, int]) -> dict[str, str]:
    """``{name: new install argument}`` of the pieces not yet at the highest tag of ``minor``."""
    from episteme.install import tags

    new = {}
    for piece in found:
        tag = tags.highest(piece.tags, minor)
        if tag and tag != piece.ref:
            new[piece.name] = f"git+{piece.url}@{tag}"
            typer.echo(f"{piece.name}: {piece.ref or 'no tag'} -> {tag}")
    return new


def reinstall(env: Environment, wanted: dict[str, str], new: dict[str, str]) -> None:
    """Rebuild the environment with ``new`` over ``wanted``; exit 1 when it only printed."""
    from episteme.install import manager, tags

    withs = {tags.module_dist(name): arg for name, arg in new.items() if name != CLI}
    commands = manager.update_commands(env, new.get(CLI, wanted[CLI]), withs)
    try:
        if not manager.run_all(env, commands, manager.fallback(env, "update", "", "")):
            raise typer.Exit(1)
    except manager.InstallError as exc:
        fail(str(exc))


def resync(vault: Path) -> None:
    """``episteme _activate`` of the rebuilt environment on every project in the trust registry."""
    from episteme.cli.add import relaunch
    from episteme.core.project_config import prune_trust, trusted_projects

    for gone in prune_trust(vault):
        typer.echo(f"forgot {gone}: its .episteme/config.toml is gone")
    failed = [p for p in trusted_projects(vault) if not relaunch(["_activate", "--root", str(p)])]
    for project in failed:
        typer.echo(f"episteme: could not resync {project}", err=True)
    if failed:
        raise typer.Exit(1)


def update() -> None:
    """Bring the CLI and its modules to the highest tag of the newest minor all of them have.

    Then resync every project registered on this machine. A module that has not published the
    CLI's newest minor holds the others back and is named. A source set by `add --source` (a
    local file:// repo) is kept, with a warning.
    """
    from episteme.install import manager

    vault = existing_vault(None)
    env = manager.environment()
    if env.kind == "other" or (env.kind == "uv" and env.receipt is None):
        manager.run_all(env, [], manager.fallback(env, "update", "", ""))
        raise typer.Exit(1)
    wanted = arguments(env)
    found = pieces(wanted)
    new = changes(found, target_minor(found))
    if new:
        reinstall(env, wanted, new)
    else:
        typer.echo("already at the highest tags.")
    resync(vault)
