"""The ``episteme`` command line: a Typer app with one sub-app per component."""

from __future__ import annotations

import typer

from episteme.cli.serve import serve_app

app = typer.Typer(help="episteme: memory and documentation vault for agents.", no_args_is_help=True)
app.add_typer(serve_app, name="serve")

__all__ = ["app"]
