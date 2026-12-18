"""What a project's MCP config may start (a cloned repo writes that config).

A server entry is trusted when its command is episteme itself, or uv/uvx naming it, with only
known arguments: ``episteme serve <component> [--vault V] [--project P]`` under the keys
``episteme-<component>``, or the pre-CLI form ``episteme [--vault V] [--project P]`` under
``episteme`` (kept while machines run v0.42). ``EPISTEME_HOOK_COMMANDS`` (``os.pathsep``-separated)
lists commands that pass with any arguments.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Any, TypeGuard

SERVER_NAMES = {"episteme", "episteme.exe"}
RUNNERS = {"uv", "uv.exe", "uvx", "uvx.exe"}
PACKAGES = {"episteme", "episteme-cli", "episteme-memory"}  # programs a trusted source provides
OWN_PACKAGES = PACKAGES - {"episteme"}  # what uv may download without ``--from`` (not PyPI's own)
VALUE_FLAGS = {"--vault", "--project", "--from", "--directory"}
NO_CWD = "NoDefaultCurrentDirectoryInExePath"  # Windows' own spelling
PROJECT_NAME = re.compile(r"\w[\w.-]*")
COMPONENT = re.compile(r"[a-z][a-z0-9-]*")
SERVER_KEY = re.compile(r"episteme(?:-[a-z][a-z0-9-]*)?")
FROM_SOURCE = re.compile(  # the only ``--from``: episteme-cli's repo (HTTPS or SSH) or its package
    r"git\+(?:https://|ssh://git@)github\.com/Bajmein/episteme-cli(?:\.git)?(?:@[\w./-]+)?"
    r"|episteme-(?:cli|memory)(?:[<>=!~][<>=!~\w.*+,-]*)?"
)
PROJECT_ENV = {"EPISTEME_VAULT"}  # the only variables a project's server entry may set


def project_env(env: object, root: Path) -> dict[str, str]:
    """Of the project's own ``env``, only the whitelisted keys (uv needs the user's PATH).

    ``EPISTEME_VAULT`` must be absolute and outside ``root``, like ``--vault``.
    """
    items = env.items() if isinstance(env, dict) else ()
    return {
        k: v
        for k, v in items
        if isinstance(v, str) and k in PROJECT_ENV and _vault_ok(v, root)
    }


def _vault_ok(value: str, root: Path) -> bool:
    return os.path.isabs(value) and not _within(value, root)


def trusted_entry(servers: object, root: Path) -> tuple[str, dict[str, Any]] | None:
    """The first ``episteme`` or ``episteme-<c>`` entry of ``mcpServers`` that is trusted."""
    if not isinstance(servers, dict):
        return None
    for key, server in servers.items():
        if _is_entry(key, server) and trusted_server(
            server.get("command"), server.get("args", []), root
        ):
            return key, server
    return None


def _is_entry(key: object, server: object) -> bool:
    """Whether ``key`` is ``episteme`` or ``episteme-<c>`` and ``server`` is an object."""
    if not isinstance(server, dict):
        return False
    return isinstance(key, str) and SERVER_KEY.fullmatch(key) is not None


def trusted_server(command: object, args: object, root: Path) -> bool:
    """Whether ``command`` and ``args`` start episteme: its binary, or uv/uvx naming it.

    A command is a bare name or absolute path, found outside ``root`` (the project, maybe a cloned
    repo). ``--from`` names only episteme-cli's repo or package; ``--directory`` and ``--vault``
    stay outside ``root``; ``uv run`` needs ``--directory``.
    """
    if not isinstance(command, str) or not _strings(args):
        return False
    if _listed(command):
        return True
    if not _outside(command, root):
        return False
    name = _program(command)
    if name in SERVER_NAMES:
        return _known_args(args, root, name)
    return name in RUNNERS and _known_args(args, root, name)


def _listed(command: str) -> bool:
    """Whether ``EPISTEME_HOOK_COMMANDS`` names ``command``."""
    listed = os.environ.get("EPISTEME_HOOK_COMMANDS", "").split(os.pathsep)
    return bool(command) and command in listed


def _strings(args: object) -> TypeGuard[list[str]]:
    return isinstance(args, list) and all(isinstance(arg, str) for arg in args)


def _program(command: str) -> str | None:
    """The command's file name, lower case on Windows; None for a path relative to the cwd."""
    name = os.path.basename(command)
    if command != name and not os.path.isabs(command):
        return None
    return os.path.normcase(name)


def _outside(command: str, root: Path) -> bool:
    """Whether ``command`` runs a program outside ``root``: an absolute path, or a bare name found
    on PATH. A path relative to the cwd is None here (``_program`` rejects it)."""
    if os.path.isabs(command):
        return not _within(command, root)
    found = _which(command) if command == os.path.basename(command) else None
    return found is not None and not _within(found, root)


def _which(name: str) -> str | None:
    """``shutil.which`` over PATH's absolute entries, never the cwd (Windows tries it first)."""
    path = os.pathsep.join(
        entry for entry in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(entry)
    )
    saved = os.environ.get(NO_CWD)
    os.environ[NO_CWD] = "1"
    try:
        return shutil.which(name, path=path)
    finally:
        if saved is None:
            del os.environ[NO_CWD]
        else:
            os.environ[NO_CWD] = saved


def _within(path: str, root: Path) -> bool:
    """Whether ``path`` (relative to ``root``) resolves to ``root`` or below it."""
    base = os.path.normcase(os.path.realpath(root))
    target = os.path.normcase(os.path.realpath(os.path.join(root, path)))
    try:
        return os.path.commonpath([base, target]) == base
    except ValueError:  # another drive
        return False


def _known_args(args: list[str], root: Path, program: str) -> bool:
    """Only the server's flags with allowed values and the words of ``_words_ok``."""
    parsed = _flags(args, root)
    return parsed is not None and _words_ok(*parsed, program)


def _words_ok(words: list[str], flags: set[str], program: str) -> bool:
    """The positions of the words: episteme takes ``[serve <c>]``; uvx and ``uv tool run`` a
    package first, then ``[serve <c>]``; ``uv run`` needs ``--directory``."""
    name = program.removesuffix(".exe")
    if name == "episteme":
        return _serve_tail_ok(words)
    if name == "uvx":
        return _package_ok(words, "--from" in flags)
    if words[:2] == ["tool", "run"]:
        return _package_ok(words[2:], "--from" in flags)
    return words[:1] == ["run"] and "--directory" in flags and _package_ok(words[1:], True)


def _package_ok(words: list[str], sourced: bool) -> bool:
    """The first word is a program of episteme (any with ``--from``/``--directory``, else only
    the own packages); what follows is ``[serve <c>]``."""
    allowed = PACKAGES if sourced else OWN_PACKAGES
    return bool(words) and words[0] in allowed and _serve_tail_ok(words[1:])


def _serve_tail_ok(words: list[str]) -> bool:
    """Nothing, or ``serve`` and one component name."""
    if not words:
        return True
    return len(words) == 2 and words[0] == "serve" and COMPONENT.fullmatch(words[1]) is not None


def _flags(args: list[str], root: Path) -> tuple[list[str], set[str]] | None:
    """The words of ``args`` and the flags that took a value; None if a value is not allowed."""
    words: list[str] = []
    flags: set[str] = set()
    index = 0
    while index < len(args):
        flag, equals, value = args[index].partition("=")
        index += 1
        if flag not in VALUE_FLAGS:
            words.append(args[index - 1])
            continue
        if not equals and index >= len(args):
            return None
        if not equals:
            value, index = args[index], index + 1
        if not _flag_value_ok(flag, value, root):
            return None
        flags.add(flag)
    return words, flags


def _flag_value_ok(flag: str, value: str, root: Path) -> bool:
    if flag == "--from":
        return FROM_SOURCE.fullmatch(value) is not None
    if flag == "--project":  # a name for episteme, never a folder for uv
        return PROJECT_NAME.fullmatch(value) is not None
    return not _within(value, root)  # --directory, --vault
