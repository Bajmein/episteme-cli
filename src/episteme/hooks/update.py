"""Newer-release check: the last ``v*`` tag of episteme-cli's GitHub repo, cached a day.

It asks GitHub (``git ls-remote``), never PyPI. ``git`` runs without a shell, without the
person's or the repo's config, and with only the https and ssh transports.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404
import tempfile
import time
from pathlib import Path

UPDATE_REPOS = (
    "https://github.com/Bajmein/episteme-cli",
    "git@github.com:Bajmein/episteme-cli.git",
)
UPDATE_TIMEOUT = 5  # seconds per git ls-remote of the notice, which runs in a hook
UPDATE_TTL = 24 * 3600  # seconds a check, or a failed one, is cached
GIT_SAFE = ("git", "-c", "core.fsmonitor=false")  # never a repo's fsmonitor command
GIT_PROTOCOLS = (  # only the transports of UPDATE_REPOS
    "-c", "protocol.allow=never", "-c", "protocol.https.allow=always",
    "-c", "protocol.ssh.allow=always",
)
GIT_URL = "git+https://github.com/Bajmein/episteme-cli"
INSTALL_HINT = f"uv tool install {GIT_URL}"


class GitError(Exception):
    """``git ls-remote`` failed; the message is what git said, on one line."""


class GitTimeoutError(GitError):
    """``git ls-remote`` did not answer in time."""


def remote_tag() -> str | None:
    """The newest ``v*`` tag of episteme-cli's repo, or None when no remote answers.

    ``EPISTEME_UPDATE_REPO`` replaces the repos (for tests): then every protocol is allowed.
    """
    override = os.environ.get("EPISTEME_UPDATE_REPO")
    for repo in (override,) if override else UPDATE_REPOS:
        tags = ls_tags(repo, protected=not override)
        if tags is not None:
            return tags[0] if tags else None
    return None


def git_env(timeout: int = UPDATE_TIMEOUT) -> dict[str, str]:
    """The environment of every ``git`` call here: no prompt, no person or repo config."""
    return {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "",  # empty, not unset: git would fall back to SSH_ASKPASS, a window
        "SSH_ASKPASS": "",  # and on Windows an empty variable may count as unset
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_DIR": os.devnull,  # no repo: its .git/config (insteadOf, helpers) is never read
        "GIT_SSH_COMMAND": f"ssh -o BatchMode=yes -o ConnectTimeout={timeout}",
    }


def ls_tags(repo: str, protected: bool = True) -> list[str] | None:
    """``read_tags`` for the notice, which does not say why git failed: then, None."""
    try:
        return read_tags(repo, protected)
    except GitError:
        return None


def read_tags(repo: str, protected: bool = True, timeout: int = UPDATE_TIMEOUT) -> list[str]:
    """The ``v*`` tags of ``repo``, newest first ([] when it has none); ``GitError`` if git fails.

    ``protected`` limits git to the https and ssh transports; without it (a ``--source`` the
    person gave, or a test) every protocol is allowed.
    """
    command = [
        *GIT_SAFE, *(GIT_PROTOCOLS if protected else ()),
        "ls-remote", "--tags", "--refs", "--sort=-v:refname", "--", repo, "v*",
    ]
    listed = _git_output(command, timeout)
    return [line.rpartition("refs/tags/")[2] for line in listed.splitlines() if line]


def _git_output(command: list[str], timeout: int) -> str:
    """What ``command`` (a git one) prints; ``GitError`` when it fails or takes too long."""
    try:
        # git from PATH, without a shell and with a fixed list of arguments
        run = subprocess.run(  # nosec B603
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=git_env(timeout),
            cwd=tempfile.gettempdir(),
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise GitTimeoutError(f"no answer in {timeout} s") from None
    except OSError as exc:
        raise GitError(f"could not run git: {exc}") from exc
    if run.returncode != 0:
        raise GitError(" ".join(run.stderr.split()) or f"git exited with code {run.returncode}")
    return run.stdout


def cache_path() -> Path:
    folder = os.environ.get("EPISTEME_UPDATE_CACHE")
    return (Path(folder) if folder else Path.home() / ".cache" / "episteme") / "update.json"


def latest_tag() -> str | None:
    """``remote_tag``, asked at most once a day: the answer, even None, is cached."""
    path = cache_path()
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - cached["checked"] < UPDATE_TTL:
            return cached["latest"]
    except (OSError, ValueError, KeyError, TypeError):
        pass  # no cache yet, or a broken one: ask GitHub
    latest = remote_tag()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"checked": time.time(), "latest": latest}), "utf-8", newline="")
    return latest


def newer(installed: str, latest: str) -> bool:
    """Whether ``latest`` is a higher ``X.Y.Z`` than ``installed``; False if one is unreadable."""
    try:
        return _numbers(latest) > _numbers(installed)
    except ValueError:
        return False


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.removeprefix("v").split("."))


def _update_command() -> str:
    """The command the notice suggests.

    ``episteme update`` where it can rebuild the install (uv, pipx). Elsewhere (pip, uvx) it only
    prints a pip line that does not apply, so the notice gives ``INSTALL_HINT``. Never suggest
    ``uv tool install --force`` for uv: it drops the installed modules.
    """
    from episteme.install.manager import environment

    return "episteme update" if environment().kind != "other" else INSTALL_HINT


def update_notice(installed: str) -> str:
    """The newer-release notice for the person, or "" when up to date or the check failed."""
    try:
        latest = latest_tag()
    except OSError:  # a failed check (or cache write) only costs the notice
        return ""
    if not latest or not newer(installed, latest):
        return ""
    hint = os.environ.get("EPISTEME_UPDATE_HINT") or _update_command()
    return f"episteme {latest} disponible (tienes v{installed.removeprefix('v')}): {hint}"
