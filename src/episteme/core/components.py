"""The component contract (D11): three entry-point groups, found without importing the component.

Only the standard library, so ``episteme hook`` and ``episteme status --quiet`` stay light.
A component ``<c>`` registers any of: a server (``episteme_<c>.server:build_server``), a CLI app
factory (``episteme_<c>.cli:build_app``) and a hook (``episteme_<c>.hook:handle``).
"""

from __future__ import annotations

from importlib.metadata import EntryPoint, entry_points

API_VERSION = 1
"""Version of the contract. A module that exports its own ``API_VERSION`` must match this one."""

SERVERS = "episteme.servers"
CLI = "episteme.cli"
HOOKS = "episteme.hooks"
GROUPS = (SERVERS, CLI, HOOKS)


def find(group: str, name: str) -> EntryPoint | None:
    """The entry point ``name`` of ``group``, not imported."""
    return next((ep for ep in entry_points(group=group) if ep.name == name), None)


def names(group: str) -> list[str]:
    """Sorted component names registered in ``group``."""
    return sorted({ep.name for ep in entry_points(group=group)})


def installed(name: str) -> bool:
    """True when ``name`` is registered in any of the three groups."""
    return any(find(group, name) for group in GROUPS)
