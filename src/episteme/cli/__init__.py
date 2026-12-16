"""The ``episteme`` command line: a Typer app with one sub-app per component."""

from __future__ import annotations

import typer

from episteme.cli.config import config_app
from episteme.cli.init import init
from episteme.cli.serve import serve_app
from episteme.cli.status import status

app = typer.Typer(help="episteme: memory and documentation vault for agents.", no_args_is_help=True)
app.add_typer(serve_app, name="serve")
app.add_typer(config_app, name="config")
app.command("init")(init)
app.command("status")(status)

__all__ = ["app"]
