"""``LazyGroup``: the root command group, which mounts the ``episteme.cli`` components on demand."""

from __future__ import annotations

import typer
import typer.core
import typer.main
from typer.core import _click

from episteme.core import components


class LazyGroup(typer.core.TyperGroup):
    """Own commands plus the apps of the ``episteme.cli`` entry points, imported only when asked
    for, so ``--help``, ``CliRunner`` and dispatch need no global state."""

    def list_commands(self, ctx: _click.Context) -> list[str]:
        own = super().list_commands(ctx)
        return [*own, *(name for name in components.names(components.CLI) if name not in own)]

    def get_command(self, ctx: _click.Context, cmd_name: str) -> _click.Command | None:
        own = super().get_command(ctx, cmd_name)
        entry = None if own else components.find(components.CLI, cmd_name)
        if entry is None:
            return own
        group = typer.main.get_group(entry.load()())
        group.name = cmd_name
        return group
