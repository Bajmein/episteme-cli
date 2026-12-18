"""``episteme hook``: the hook dispatcher. Only the standard library (no mcp, typer, rich, click
or pydantic), so a hook costs one light process.

``episteme hook --client <claude|agy|copilot> <event>`` reads the client's JSON from stdin,
finds the components active in ``<project>/.episteme/config.toml`` (trusted config only) and
calls the ``handle`` of each one registered in the ``episteme.hooks`` entry-point group.

The contract of ``handle`` (component packages implement it as is)::

    handle(payload: dict) -> dict | None

``payload`` has:

- ``client``: ``"claude"``, ``"agy"`` or ``"copilot"``.
- ``event``: the event name the client gave (``SessionStart``, ``UserPromptSubmit``, ``Stop``...).
- ``input``: the JSON of stdin, already parsed (``{}`` when it was empty or not an object).
- ``project_dir``: the project root as a string: the nearest folder, from the client's cwd up,
  with a ``.episteme/config.toml`` (the cwd itself when there is none).
- ``args``: the argv words after the first positional (the event) that the dispatcher does not
  consume (e.g. ``["--wait"]``, ``["--timeout", "10"]``).
- ``session_id``: ``claude``: ``session_id`` of the input, else ``CLAUDE_CODE_SESSION_ID``;
  ``agy``: ``conversationId``; ``copilot``: ``sessionId``. Outside Claude there is no fallback to
  the environment. ``None`` when there is none.

It returns ``None`` (nothing to say) or a dict with these optional keys; others are ignored:

- ``context``: text for the model.
- ``notice``: one line for the person.
- ``response``: a dict merged into the client's output after ``output()`` and before the render.
  If two components give the same key, the first in name order wins and stderr gets a line. Against
  what the dispatcher generated from ``context`` (``hookSpecificOutput``, ``injectSteps``,
  ``additionalContext``): two dicts merge one level (``response`` wins inside), two lists
  concatenate, any other clash is won by ``response`` with a line on stderr.
- ``exit_code``: an int. The hook exits with the highest one. When it is not 0, the notices go
  to stderr (what Claude reads on exit 2) instead of ``systemMessage``.

The dispatcher joins what every component returned (components in name order) and renders it
in the client's format. A component that raises is skipped (one line on stderr) and the others
go on. There is no timeout: one that waits (the messages waiter) blocks inside ``handle``. The
hook prints valid JSON (``{}`` when there is nothing to say) and exits 0 unless a component asks
for another code. A hook never blocks the client.
"""

from __future__ import annotations

from episteme.hooks.dispatch import main

__all__ = ["main"]
