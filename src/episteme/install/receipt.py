"""The ``uv-receipt.toml`` of the tool environment the CLI runs from (an undocumented format).

``uv tool install`` replaces the whole tool with what the command says, so a reinstall has to
repeat the CLI's source, its ``--python``, its options and every ``--with``. This reads them
back. Anything it does not know fails closed (``ReceiptError``): the caller prints the command
instead of running one that could drop something.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CLI_DIST = "episteme-cli"
_TOOL_KEYS = {"requirements", "python", "entrypoints", "options"}
_REQUIREMENT_KEYS = {"name", "git", "specifier"}
_OPTION_KEYS = {"prerelease", "link-mode", "no-sources"}  # every reinstall passes --no-sources
_REFS = ("rev", "tag", "branch")


class ReceiptError(Exception):
    """The receipt is missing, unreadable or has something this code does not know."""


@dataclass(frozen=True)
class Receipt:
    """What to repeat in a reinstall. ``cli`` and each of ``withs`` are ``uv tool install``
    arguments (``name``, ``name>=1`` or ``git+<url>@<ref>``); ``withs`` maps a distribution to
    its argument, in install order."""

    cli: str
    withs: dict[str, str] = field(default_factory=dict)
    python: str | None = None
    prerelease: str | None = None
    link_mode: str | None = None

    @property
    def via_ssh(self) -> bool:
        """Whether the CLI came from a git source over ssh (its modules then do too)."""
        return self.cli.startswith("git+ssh://")


def _git_argument(url: str) -> str:
    """``git+<url>@<ref>`` from the ``git`` value of a requirement (``<url>?rev=<ref>``)."""
    parts = urlsplit(url)
    if parts.fragment:
        raise ReceiptError(f"the git source {url!r} has a fragment")
    query = parse_qs(parts.query, strict_parsing=bool(parts.query))
    if not set(query) <= set(_REFS) or sum(len(v) for v in query.values()) > 1:
        raise ReceiptError(f"the git source {url!r} has an option this code does not know")
    base = parts._replace(query="").geturl()
    ref = next((values[0] for values in query.values()), None)
    return f"git+{base}" + (f"@{ref}" if ref else "")


def _argument(requirement: object) -> tuple[str, str]:
    """``(distribution, install argument)`` of one entry of ``requirements``."""
    if not isinstance(requirement, dict) or not isinstance(requirement.get("name"), str):
        raise ReceiptError("a requirement without a name")
    unknown = set(requirement) - _REQUIREMENT_KEYS
    if unknown:
        raise ReceiptError(f"a requirement with {', '.join(sorted(unknown))}")
    name = requirement["name"]
    if "git" in requirement:
        return name, _git_argument(str(requirement["git"]))
    return name, name + str(requirement.get("specifier", ""))


def _known(table: object, allowed: set[str], what: str) -> dict:
    """``table`` when it is a table with no key outside ``allowed``; otherwise fail closed."""
    if not isinstance(table, dict) or set(table) - allowed:
        raise ReceiptError(f"{what} this code does not know")
    return table


def parse(text: str) -> Receipt:
    """The ``Receipt`` of the receipt's text; ``ReceiptError`` for anything unknown."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ReceiptError(f"unreadable: {exc}") from exc
    tool = _known(data.get("tool"), _TOOL_KEYS, "it has keys")
    if set(data) != {"tool"}:
        raise ReceiptError("it has keys this code does not know")
    options = _known(tool.get("options", {}), _OPTION_KEYS, "it has options")
    requirements = dict(_argument(item) for item in tool.get("requirements", ()))
    cli = requirements.pop(CLI_DIST, None)
    if cli is None:
        raise ReceiptError(f"{CLI_DIST} is not among its requirements")
    return Receipt(
        cli, requirements, tool.get("python"), options.get("prerelease"), options.get("link-mode")
    )


def read(prefix: Path) -> Receipt:
    """The receipt of the environment at ``prefix`` (``sys.prefix``)."""
    try:
        text = (prefix / "uv-receipt.toml").read_text(encoding="utf-8")
    except OSError as exc:
        raise ReceiptError(f"cannot read it: {exc}") from exc
    return parse(text)
