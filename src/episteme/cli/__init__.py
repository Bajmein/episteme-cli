"""The ``episteme`` command line: a Typer app with the apps of the installed components."""

from __future__ import annotations

import typer

from episteme.cli._activate import activate_command
from episteme.cli.add import add
from episteme.cli.config import config_app
from episteme.cli.index import index_app
from episteme.cli.init import init
from episteme.cli.lazy import LazyGroup
from episteme.cli.remove import remove
from episteme.cli.serve import serve
from episteme.cli.status import status
from episteme.cli.update import update

app = typer.Typer(
    cls=LazyGroup,
    help="episteme: memory and documentation vault for agents.",
    no_args_is_help=True,
)
app.command("serve")(serve)
app.add_typer(config_app, name="config")
app.command("init")(init)
app.command("add")(add)
app.command("remove")(remove)
app.command("_activate", hidden=True)(activate_command)
app.command("status")(status)
app.command("update")(update)
app.add_typer(index_app, name="index")

__all__ = ["app"]
