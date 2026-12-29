"""Newer-release check: the last ``v*`` tag of episteme-cli's GitHub repo, cached a day.

It asks GitHub (``git ls-remote``), never PyPI. ``git`` runs without a shell, without the
person's or the repo's config, and with only the https and ssh transports.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess  # nosec B404
import tempfile
import threading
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


def install_hint(tag: str | None) -> str:
    """``INSTALL_HINT`` pinned to ``tag`` (a ``vX.Y.Z``), as ``episteme update`` and ``add`` pin
    their git sources; without a tag, the repo's default branch."""
    return f"{INSTALL_HINT}@{tag}" if tag else INSTALL_HINT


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
        # ssh gives up before the subprocess timeout, so a slow connect is a timeout, not "denied"
        "GIT_SSH_COMMAND": f"ssh -o BatchMode=yes -o ConnectTimeout={connect_timeout(timeout)}",
    }


def connect_timeout(timeout: int) -> int:
    """Seconds ssh waits to connect: two thirds of ``timeout``, so that it ends first."""
    return max(1, timeout * 2 // 3)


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


_running: set[subprocess.Popen[str]] = set()  # the git processes in flight, for ``stop_running``
_running_lock = threading.Lock()
_stopped = threading.Event()  # set by ``stop_running``: no git is launched until ``resume``


def stop_running() -> None:
    """Terminate every ``git`` still running and refuse to launch another: an interrupt (SIGINT)
    reaches only this process, and its children would go on until their timeout. The flag and
    the registry share a lock, so no git slips in between."""
    with _running_lock:
        _stopped.set()
        children = list(_running)
    for child in children:
        with contextlib.suppress(OSError):  # already gone
            child.terminate()


def resume() -> None:
    """Allow ``git`` again (a new batch of reads after ``stop_running``)."""
    _stopped.clear()


def is_stopped() -> bool:
    return _stopped.is_set()


def _launch(command: list[str], timeout: int) -> subprocess.Popen[str]:
    """Start ``command`` and register it, unless ``stop_running`` was called; ``GitError`` then."""
    with _running_lock:
        if _stopped.is_set():
            raise GitError("interrupted")
        try:
            # git from PATH, without a shell and with a fixed list of arguments
            child = subprocess.Popen(  # nosec B603
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=git_env(timeout),
                cwd=tempfile.gettempdir(),
            )
        except OSError as exc:
            raise GitError(f"could not run git: {exc}") from exc
        _running.add(child)
    return child


def _git_output(command: list[str], timeout: int) -> str:
    """What ``command`` (a git one) prints; ``GitError`` when it fails or takes too long."""
    child = _launch(command, timeout)
    try:
        stdout, stderr = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        child.kill()
        child.communicate()
        raise GitTimeoutError(f"no answer in {timeout} s") from None
    finally:
        with _running_lock:
            _running.discard(child)
    if child.returncode != 0:
        raise GitError(" ".join(stderr.split()) or f"git exited with code {child.returncode}")
    return stdout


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


def _update_command(latest: str) -> str:
    """The command the notice suggests.

    ``episteme update`` where it can rebuild the install (uv, pipx). Elsewhere (pip, uvx) it only
    prints a pip line that does not apply, so the notice gives ``INSTALL_HINT`` at
    ``latest``. Never suggest ``uv tool install --force`` for uv: it drops the installed modules.
    """
    from episteme.install.manager import environment

    return "episteme update" if environment().kind != "other" else install_hint(latest)


def update_notice(installed: str) -> str:
    """The newer-release notice for the person, or "" when up to date or the check failed."""
    try:
        latest = latest_tag()
    except OSError:  # a failed check (or cache write) only costs the notice
        return ""
    if not latest or not newer(installed, latest):
        return ""
    hint = os.environ.get("EPISTEME_UPDATE_HINT") or _update_command(latest)
    return f"episteme {latest} disponible (tienes v{installed.removeprefix('v')}): {hint}"
