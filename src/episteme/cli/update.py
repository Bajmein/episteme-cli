"""``episteme update``: the CLI and each module to the highest tag of one common minor (M4.4)."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from episteme.cli import output
from episteme.cli._common import check_applied, existing_vault, fail, install, registered

if TYPE_CHECKING:
    from collections.abc import Mapping

    from episteme.cli.accounts import Account
    from episteme.clients.claude import Outdated
    from episteme.install.manager import Environment
    from episteme.install.receipt import Receipt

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
    return receipt_arguments(env.receipt) if env.receipt else github_arguments()


def receipt_arguments(receipt: Receipt) -> dict[str, str]:
    """uv: what it was installed from, which may be a ``--source``."""
    from episteme.core.project_config import COMPONENTS, PLUGIN_ONLY
    from episteme.install import tags

    found = {tags.module_dist(name): name for name in COMPONENTS if name not in PLUGIN_ONLY}
    modules = {found[dist]: arg for dist, arg in receipt.withs.items() if dist in found}
    return {CLI: receipt.cli, **modules}


def github_arguments() -> dict[str, str]:
    """pipx records no source: GitHub's."""
    from episteme.core.components import installed
    from episteme.core.project_config import COMPONENTS, PLUGIN_ONLY
    from episteme.install import tags

    packaged = [name for name in COMPONENTS if name not in PLUGIN_ONLY and installed(name)]
    return {CLI: f"git+{tags.repo_url(CLI)}", **{n: f"git+{tags.repo_url(n)}" for n in packaged}}


def source(name: str, argument: str) -> tuple[str, str | None] | None:
    """The URL and tag of one argument; None when it is not git (it stays as it is)."""
    from episteme.install import tags

    found = tags.git_source(argument)
    if found is None:
        output.info(f"{name}: not installed from git ({argument}); it stays as it is.")
    elif found[0] not in (tags.repo_url(name), tags.repo_url(name, True)):
        output.warning(
            f"warning: {name} comes from {found[0]}, not GitHub (set by `add --source`)."
        )
    return found


def pieces(wanted: dict[str, str]) -> list[Piece]:
    """The tags of every argument that is a git source; the others are left as they are."""
    from episteme.install import tags

    named = {name: source(name, argument) for name, argument in wanted.items()}
    sources = {name: found for name, found in named.items() if found is not None}
    if not sources:
        return []
    try:
        with output.working(f"reading the tags of {', '.join(sources)}"):
            answers = tags.published_all([url for url, _ in sources.values()])
    except tags.TagError as exc:
        fail(str(exc))
    return [
        Piece(name, url, ref, listed)
        for (name, (_, ref)), (url, listed) in zip(sources.items(), answers, strict=True)
    ]


def say_held(target: tuple[int, int], top: tuple[int, int], held: list[str]) -> None:
    """Name the modules without a tag of the CLI's newest minor."""
    output.warning(
        f"staying on v{target[0]}.{target[1]}: {', '.join(held)} has no "
        f"v{top[0]}.{top[1]}.* tag yet."
    )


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
        say_held(target, max(cli_minors), held)
    return target


def changes(found: list[Piece], minor: tuple[int, int]) -> dict[str, str]:
    """``{name: new install argument}`` of the pieces not yet at the highest tag of ``minor``."""
    from episteme.install import tags

    new = {}
    for piece in found:
        tag = tags.highest(piece.tags, minor)
        if tag and tag != piece.ref:
            new[piece.name] = f"git+{piece.url}@{tag}"
            output.info(f"{piece.name}: {piece.ref or 'no tag'} -> {tag}")
    return new


def reinstall(env: Environment, wanted: dict[str, str], new: dict[str, str]) -> None:
    """Rebuild the environment with ``new`` over ``wanted``; exit 1 when it did not run."""
    from episteme.install import manager, tags

    withs = {tags.module_dist(name): arg for name, arg in new.items() if name != CLI}
    commands = manager.update_commands(env, new.get(CLI, wanted[CLI]), withs)
    install(env, commands, manager.fallback(env, "update", "", ""), "installing the new versions")
    output.success("installed the new versions.")


def plugin_uses(vault: Path, projects: list[Path]) -> list[tuple[Path, str, str]]:
    """``(project, component, scope)`` of every episteme plugin Claude Code has for these
    projects; none without ``claude`` in the PATH. A folder that cannot be entered is left out:
    ``claude`` runs from it (``resync`` reports that project). Read before ``reinstall``, which
    replaces the modules this process would import later: ``update_plugins`` needs
    ``clients.claude`` loaded by then."""
    from episteme.clients import claude  # noqa: F401
    from episteme.clients.applied import Applied

    if not shutil.which("claude"):
        return []
    return [
        (project, component, scope)
        for project in projects
        if os.access(project, os.X_OK)
        for component, scope in Applied(vault, project).scopes.items()
    ]


def claude_dirs(vault: Path) -> tuple[Path, ...]:
    """``[claude] config_dirs`` of the vault's ``episteme.toml``; an invalid file stops the
    command here, before anything is installed."""
    from episteme.core.errors import StartupError
    from episteme.core.vault import load_config

    try:
        return load_config(vault).claude.config_dirs
    except StartupError as exc:
        fail(str(exc))


def plugin_accounts(
    vault: Path, projects: list[Path], listed: tuple[Path, ...]
) -> list[Account]:
    """The accounts to bring up. Without a list, the current one as ``plugin_uses`` reads it
    (``claude`` inherits our environment); with one, each folder's own install file. Read before
    ``reinstall`` too; none without ``claude`` in the PATH."""
    from episteme.cli import accounts

    if not listed:
        uses = plugin_uses(vault, projects)
        return [accounts.Account(accounts.claude.config_dir(), None, uses)] if uses else []
    return accounts.load(listed) if shutil.which("claude") else []


def _where(item: Outdated) -> str:
    return item.id if item.scope == "user" else f"{item.id} in {item.root}"


def _try_update(item: Outdated, env: Mapping[str, str] | None, tag: str) -> str | None:
    """What ``claude`` said while updating ``item``; None when it failed."""
    from episteme.clients import claude

    try:
        with output.working(f"{tag}{_where(item)}: updating"):
            return claude.update_plugin(item, env)
    except claude.ClaudeError as exc:
        output.error(f"{tag}could not update {_where(item)}: {exc}")
        return None


SAID_LIMIT = 300  # characters of what ``claude`` said that are shown


def _said(text: str) -> str:
    """``text`` on one line, without control characters (an ESC would drive the terminal) and cut
    at ``SAID_LIMIT``."""
    clean = "".join(c for c in text if c.isspace() or c.isprintable())
    words = " ".join(clean.split())
    return words if len(words) <= SAID_LIMIT else words[: SAID_LIMIT - 1] + "\u2026"


def _report(now: dict[Outdated, str], said: dict[Outdated, str], tag: str) -> tuple[bool, bool]:
    """Say what each plugin went to; a version that is not the catalog's is a failure, shown with
    what ``claude`` said. Returns whether all went well and whether a version really changed."""
    ok = True
    for item, version in now.items():
        if version != item.want:
            ok = False
            words = _said(said.get(item, ""))
            output.error(
                f"{tag}{_where(item)} is at {version} after the update, but the catalog "
                f"asks for {item.want}" + (f"; claude said: {words}" if words else "")
            )
        if version != item.have:
            output.success(f"{tag}{_where(item)}: {item.have} -> {version} (--scope {item.scope})")
    return ok, any(version != item.have for item, version in now.items())


def _stale(
    uses: list[tuple[Path, str, str]], env: Mapping[str, str] | None
) -> list[Outdated]:
    """The plugins of ``uses`` behind the refreshed catalog; none without the marketplace."""
    from episteme.clients import claude

    root = uses[0][0]
    if claude.marketplace_place(root, env) is None:
        return []
    claude.update_marketplace(root, env)
    return claude.outdated(uses, root, env)


def update_plugins(
    uses: list[tuple[Path, str, str]], env: Mapping[str, str] | None = None, tag: str = ""
) -> tuple[bool, bool]:
    """Bring the plugins of ``uses`` to the catalog's version (``activate`` only installs, which
    leaves the version there is), with ``claude`` running in ``env`` (None: ours) and each line
    starting with ``tag``. An account without the marketplace has none to update. Returns
    whether all went well and whether a version changed."""
    from episteme.clients import claude

    if not uses:
        return True, False
    root = uses[0][0]
    unusable = (claude.ClaudeError, ValueError, AttributeError, TypeError, KeyError)
    try:
        with output.working(f"{tag}checking the Claude Code plugins"):
            stale = _stale(uses, env)
    except unusable as exc:
        output.error(f"{tag}plugins not updated: {exc}")
        return False, False
    tried = {item: _try_update(item, env, tag) for item in stale}
    said = {item: text for item, text in tried.items() if text is not None}
    ran = list(said)
    try:
        with output.working(f"{tag}checking the new plugin versions"):
            now = claude.versions(ran, root, env) if ran else {}
    except unusable as exc:
        output.error(f"{tag}could not check the plugin versions: {exc}")
        return False, False
    ok, changed = _report(now, said, tag)
    return ok and len(ran) == len(stale), changed


def update_accounts(accounts: list[Account]) -> bool:
    """``update_plugins`` for each account, the restart notice once. A failing account is named
    and the others go on; runs before ``resync``, which merges the settings template of the
    installed plugin. False when something failed."""
    ok, changed = True, False
    for account in accounts:
        tag = account.tag
        if account.error:
            output.error(f"{tag}plugins not updated: {account.error}")
            ok = False
            continue
        done, moved = update_plugins(account.uses, account.env, tag)
        ok, changed = ok and done, changed or moved
    if changed:
        output.warning("restart Claude Code to load the new plugin versions (or /reload-plugins).")
    return ok


def resync(projects: list[Path]) -> None:
    """``episteme _activate`` of the rebuilt environment on every registered project."""
    from episteme.cli.add import relaunch

    failed = [p for p in projects if not relaunch(["_activate", "--root", str(p)])]
    for project in failed:
        output.error(f"could not resync {project}")
    if failed:
        raise typer.Exit(1)


def updatable(env: Environment) -> bool:
    """False when the install cannot be rebuilt from here: not uv or pipx, or a uv receipt gone."""
    return env.kind != "other" and (env.kind != "uv" or env.receipt is not None)


def update() -> None:
    """Bring the CLI and its modules to the highest tag of the newest minor all of them have.

    Then the Claude Code plugins to the catalog's version (those of this account; with
    `[claude] config_dirs` in episteme.toml, those of each listed account too, the current one
    first) and a resync of every project registered on this machine. A module that has not
    published the CLI's newest minor holds the others back and is named. A source set by
    `add --source` (a local file:// repo) is kept, with a warning.
    """
    from episteme.install import manager

    vault = existing_vault(None)
    env = manager.environment()
    if not updatable(env):
        install(env, [], manager.fallback(env, "update", "", ""), "")  # always exits
    listed = claude_dirs(vault)
    check_applied(vault)  # `resync` needs it: say so before anything changes
    projects = registered(vault)
    accounts = plugin_accounts(vault, projects, listed)
    wanted = arguments(env)
    found = pieces(wanted)
    new = changes(found, target_minor(found))
    if new:
        reinstall(env, wanted, new)
    else:
        output.success("already at the highest tags.")
    plugins_ok = update_accounts(accounts)
    resync(projects)
    if not plugins_ok:
        raise typer.Exit(1)
