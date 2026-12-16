"""``episteme serve``: run an MCP server over stdio."""

from __future__ import annotations

from typing import Annotated

import typer

from episteme.startup import serve_stdio

serve_app = typer.Typer(help="Run an MCP server over stdio.", no_args_is_help=True)


@serve_app.callback()
def _serve_group() -> None:
    """Run an MCP server over stdio."""


@serve_app.command("memory")
def serve_memory(
    vault: Annotated[
        str | None,
        typer.Option(help="Absolute path of the vault (or EPISTEME_VAULT; default ~/.episteme)."),
    ] = None,
    project: Annotated[
        str | None, typer.Option(help="Default project for memory tools, e.g. fabrik.")
    ] = None,
) -> None:
    """Serve the memory vault as an MCP server."""
    serve_stdio(vault, project, "memory")


__all__ = ["serve_app"]
