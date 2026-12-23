"""Which tag to install: the highest ``vX.Y.Z`` of a minor (``X.Y``), and which minor is common."""

from __future__ import annotations

import re
import time
from importlib.metadata import version

from episteme.hooks.update import GitError, read_tags

OWNER = "Bajmein"
_FINAL = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)", re.ASCII)
SCHEMES = ("https://", "ssh://", "file://")
TIMEOUT = 60  # seconds: the person is waiting, and an SSH handshake alone can take 5
RETRY_PAUSE = 2  # seconds before asking again: a dropped connection is often back by then


class TagError(Exception):
    """No usable tag: the repo did not answer or has none of the CLI's minor."""


def module_dist(component: str) -> str:
    return f"episteme-mod-{component}"


def repo_url(component: str, ssh: bool = False) -> str:
    host = "ssh://git@github.com" if ssh else "https://github.com"
    return f"{host}/{OWNER}/episteme-{component}"


def cli_minor() -> tuple[int, int]:
    """``(X, Y)`` of the installed CLI's version."""
    found = re.match(r"(\d+)\.(\d+)", version("episteme-cli"))
    if found is None:
        raise TagError(f"cannot read the version of episteme-cli: {version('episteme-cli')}")
    return int(found[1]), int(found[2])


def highest(tags: list[str], minor: tuple[int, int]) -> str | None:
    """The highest final ``vX.Y.Z`` of ``tags`` with the given ``(X, Y)`` (the tag as it is
    named); None without one."""
    found = [(int(m[3]), tag) for tag in tags if (m := _FINAL.fullmatch(tag))
             and (int(m[1]), int(m[2])) == minor]
    return max(found)[1] if found else None


def ssh_twin(url: str) -> str | None:
    """The ssh URL of one of our GitHub repos given by https; None for any other URL."""
    prefix = f"https://github.com/{OWNER}/"
    if not url.startswith(prefix):
        return None
    return f"ssh://git@github.com/{OWNER}/{url.removeprefix(prefix)}"


def _first_answer(
    places: list[str], protected: bool, errors: dict[str, GitError]
) -> tuple[str, list[str]] | None:
    """The first URL that answers and its tags; None, with each failure in ``errors``, if none."""
    for place in places:
        try:
            return place, read_tags(place, protected, TIMEOUT)
        except GitError as exc:
            errors[place] = exc
    return None


def published(url: str, protected: bool = True) -> tuple[str, list[str]]:
    """The URL that answered and its ``v*`` tags; ``TagError`` when git fails.

    A private repo of ours never answers over https, because ``git_env`` leaves out the person's
    credential helper: then its ssh URL is asked, and that is the one to install from.
    When no URL answers, all are asked once more; the error has what git said of each.
    """
    places = [place for place in (url, ssh_twin(url)) if place]
    errors: dict[str, GitError] = {}
    answer = _first_answer(places, protected, errors)
    if answer is None:
        time.sleep(RETRY_PAUSE)
        answer = _first_answer(places, protected, errors)
    if answer is not None:
        return answer
    said = "".join(f"\n  {place}: {error}" for place, error in errors.items())
    raise TagError(
        f"could not list the tags of {url} (asked twice): is it reachable and, if it is private, "
        f"do you have an SSH key with access? git said:{said}"
    )


def minors(tags: list[str]) -> set[tuple[int, int]]:
    """The ``(X, Y)`` of every final ``vX.Y.Z`` of ``tags``."""
    return {(int(m[1]), int(m[2])) for tag in tags if (m := _FINAL.fullmatch(tag))}


def common_minor(
    cli: set[tuple[int, int]], modules: dict[str, set[tuple[int, int]]]
) -> tuple[tuple[int, int] | None, list[str]]:
    """The highest minor the CLI and every module have (None without one) and the modules
    that lack the CLI's highest minor, which is what holds the others back."""
    target = max(cli.intersection(*modules.values()), default=None)
    top = max(cli, default=None)
    held = [name for name, found in modules.items() if target != top and top not in found]
    return target, held


def git_source(argument: str) -> tuple[str, str | None] | None:
    """``(url, ref)`` of a ``git+<url>[@<ref>]`` install argument; None when it is not git."""
    if not argument.startswith("git+"):
        return None
    url, _, ref = argument.removeprefix("git+").rpartition("@")
    if not url or "/" in ref:  # no ref: that "@" is the user of an ssh URL
        return argument.removeprefix("git+"), None
    return url, ref


def module_tag(url: str, minor: tuple[int, int], protected: bool = True) -> tuple[str, str]:
    """``(url, tag)`` to install from (see ``published``); ``TagError`` when git fails or no tag
    matches."""
    url, listed = published(url, protected)
    tag = highest(listed, minor)
    if tag is None:
        raise TagError(f"{url} has no v{minor[0]}.{minor[1]}.* tag (the CLI is that minor).")
    return url, tag
