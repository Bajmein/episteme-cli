"""Which tag of a module to install: the highest ``vX.Y.Z`` of the CLI's own minor (``X.Y``)."""

from __future__ import annotations

import re
from importlib.metadata import version

from episteme.hooks.update import ls_tags

OWNER = "Bajmein"
_FINAL = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)", re.ASCII)
SCHEMES = ("https://", "ssh://", "file://")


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


def module_tag(url: str, minor: tuple[int, int], protected: bool = True) -> str:
    """The tag to install from ``url``; ``TagError`` when git fails or none matches."""
    tags = ls_tags(url, protected)
    if tags is None:
        raise TagError(f"could not list the tags of {url}: is it reachable and are you signed in?")
    tag = highest(tags, minor)
    if tag is None:
        raise TagError(f"{url} has no v{minor[0]}.{minor[1]}.* tag (the CLI is that minor).")
    return tag
