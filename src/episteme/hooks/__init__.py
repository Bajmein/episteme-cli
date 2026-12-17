"""``episteme hook``: the hook dispatcher. Only the standard library (no mcp, typer, rich, click
or pydantic), so a hook costs one light process.

``episteme hook --client <claude|agy|copilot> <event>`` reads the client's JSON from stdin,
finds the components active in ``<project>/.episteme/config.toml`` (trusted config only) and
calls the ``handle`` of each one registered in the ``episteme.hooks`` entry-point group.

The contract of ``handle`` (component packages implement it as is)::

    handle(payload: dict) -> dict | None

``payload`` has at least:

- ``client``: ``"claude"``, ``"agy"`` or ``"copilot"``.
- ``event``: the event name the client gave (``SessionStart``, ``UserPromptSubmit``, ``Stop``...).
- ``input``: the JSON of stdin, already parsed (``{}`` when it was empty or not an object).
- ``project_dir``: the project root, as a string.

It returns ``None`` (nothing to say) or a dict with the optional keys ``context`` (text for the
model) and ``notice`` (one line for the person). Other keys are ignored. The dispatcher joins
what every component returned and renders it in the client's format. A component that raises
is skipped (one line on stderr) and the others go on. The hook always exits 0 and prints valid
JSON (``{}`` when there is nothing to say). A hook never blocks the client.
"""

from __future__ import annotations

from episteme.hooks.dispatch import main

__all__ = ["main"]
