"""Run, or give back, the command that puts a module into (or out of) the CLI's environment.

The environment is told apart by ``sys.prefix``: a ``uv-receipt.toml`` is uv, a
``pipx_metadata.json`` is pipx, anything else (pip, a development ``.venv``) is not touched.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess  # nosec B404
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from episteme.install import receipt as receipt_file
from episteme.install.receipt import CLI_DIST, Receipt, ReceiptError


class InstallError(Exception):
    """The command failed, or something stops it (running servers)."""


@dataclass(frozen=True)
class Environment:
    prefix: Path
    kind: str  # "uv", "pipx" or "other"
    receipt: Receipt | None = None  # uv: None when it could not be read
    problem: str = ""  # why ``receipt`` is None
    venv: str = CLI_DIST  # pipx: the name of the venv


def environment(prefix: Path | None = None) -> Environment:
    prefix = Path(prefix or sys.prefix)
    if (prefix / "uv-receipt.toml").is_file():
        try:
            return Environment(prefix, "uv", receipt_file.read(prefix))
        except ReceiptError as exc:
            return Environment(prefix, "uv", problem=str(exc))
    if (prefix / "pipx_metadata.json").is_file():
        return Environment(prefix, "pipx", venv=_pipx_venv(prefix))
    return Environment(prefix, "other")


def _pipx_venv(prefix: Path) -> str:
    try:
        data = json.loads((prefix / "pipx_metadata.json").read_text(encoding="utf-8"))
        return str(data["main_package"]["package"])
    except (OSError, ValueError, KeyError, TypeError):
        return CLI_DIST


def uv_install(receipt: Receipt, withs: dict[str, str]) -> list[str]:
    """``uv tool install`` of the CLI's source with exactly ``withs``: a reinstall replaces
    the tool, so whatever is not repeated here is gone.

    ``--no-sources``: a module's ``[tool.uv.sources]`` names a development source of the CLI,
    and uv refuses to install it next to a CLI that comes from any other URL or tag."""
    command = ["uv", "tool", "install", receipt.cli, "--no-sources"]
    if receipt.python:
        command += ["--python", receipt.python]
    if receipt.prerelease:
        command += ["--prerelease", receipt.prerelease]
    if receipt.link_mode:
        command += ["--link-mode", receipt.link_mode]
    for spec in withs.values():
        command += ["--with", spec]
    return command


def add_command(env: Environment, dist: str, spec: str) -> list[str] | None:
    """The command that adds ``spec`` (the install argument of ``dist``); None when unknown."""
    if env.kind == "pipx":
        return ["pipx", "inject", "--force", env.venv, spec]
    if env.kind == "uv" and env.receipt:
        return uv_install(env.receipt, {**env.receipt.withs, dist: spec})
    return None


def drop_command(env: Environment, dist: str) -> list[str] | None:
    """The command that removes ``dist``; None when unknown."""
    if env.kind == "pipx":
        return ["pipx", "uninject", env.venv, dist]
    if env.kind == "uv" and env.receipt:
        return uv_install(env.receipt, {k: v for k, v in env.receipt.withs.items() if k != dist})
    return None


def update_commands(env: Environment, cli: str, withs: dict[str, str]) -> list[list[str]]:
    """The commands that put the CLI at the install argument ``cli`` and each distribution of
    ``withs`` at its argument, keeping every other module; empty when unknown."""
    if env.kind == "pipx":
        injects = (["pipx", "inject", "--force", env.venv, spec] for spec in withs.values())
        return [["pipx", "upgrade", env.venv], *injects]
    if env.kind == "uv" and env.receipt:
        return [uv_install(replace(env.receipt, cli=cli), {**env.receipt.withs, **withs})]
    return []


def fallback(env: Environment, verb: str, dist: str, spec: str) -> str:
    """The best command to show when the exact one is unknown."""
    if env.kind == "uv":
        extra = f" --with {shlex.quote(spec)}" if verb == "add" else ""
        return (
            f"uv tool install <your {CLI_DIST} source> --no-sources"
            f" --with <each module already installed>"
            f"{extra}"
        )
    pip = [str(env.prefix / "bin" / "python"), "-m", "pip"]
    if verb == "update":
        return shlex.join([*pip, "install", "--upgrade", CLI_DIST]) + " <each module>"
    return shlex.join([*pip, "install", spec] if verb == "add" else [*pip, "uninstall", dist])


def processes() -> list[tuple[int, str]] | None:
    """``(pid, command line)`` of every process, or None when ``ps`` cannot say."""
    try:
        # ps from PATH, without a shell and with a fixed list of arguments
        done = subprocess.run(  # nosec B603 B607
            ["ps", "-eo", "pid=,args="], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    if done.returncode != 0:
        return None
    pairs = (line.strip().partition(" ") for line in done.stdout.splitlines())
    return [(int(pid), args) for pid, _, args in pairs if pid.isdigit()]


def servers_running(prefix: Path) -> list[int] | None:
    """Pids of other processes running from the environment at ``prefix`` (its servers), not
    this process nor its parent; None when that cannot be checked."""
    found = processes()
    if found is None:
        return None
    own = {os.getpid(), os.getppid()}
    return [pid for pid, args in found if str(prefix) + os.sep in args and pid not in own]


def execute(command: list[str]) -> None:
    """Run ``command``; ``InstallError`` with all it printed when it fails."""
    exe = shutil.which(command[0])
    if exe is None:
        raise InstallError(f"{command[0]} is not in the PATH.")
    # uv or pipx (resolved from PATH), without a shell, with the arguments built above
    done = subprocess.run(  # nosec B603
        [exe, *command[1:]],
        stdin=subprocess.DEVNULL,  # its output is captured: a question would hang unseen
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode != 0:
        raise InstallError(f"`{shlex.join(command)}` failed.\n{done.stdout}".rstrip())


def run_all(env: Environment, commands: list[list[str]], shown: str) -> str | None:
    """Run ``commands`` in order in the CLI's own environment and return None; or, when this must
    not (Windows, pip, an unknown receipt), return what to tell the person to run: them, or
    ``shown`` when there are none.

    It fails with ``InstallError`` when servers of this environment are running.
    """
    if not commands or _never_runs(env):
        return _manual(env, "\n  ".join(map(shlex.join, commands)) if commands else shown)
    _require_idle(env.prefix)
    for command in commands:
        execute(command)
    return None


def is_windows() -> bool:
    return sys.platform == "win32"


def _never_runs(env: Environment) -> bool:
    return env.kind == "other" or is_windows()


def _require_idle(prefix: Path) -> None:
    pids = servers_running(prefix)
    if pids is None or pids:
        listed = ", ".join(map(str, pids or ())) or "unknown"
        raise InstallError(f"servers of this environment are running (pid {listed}): close them.")


def _manual(env: Environment, command: str) -> str:
    why = ""
    if env.problem:
        why = f"The uv receipt {env.problem}; nothing was run.\n"
    elif is_windows():
        why = "episteme does not reinstall itself on Windows.\n"
    return f"{why}Run this yourself:\n  {command}"
