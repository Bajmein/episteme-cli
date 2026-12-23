"""``episteme serve <component>``: run the MCP server of an installed component over stdio."""

from __future__ import annotations

from typing import Annotated

import typer

from episteme.cli import output
from episteme.core.startup_error import StartupError
from episteme.startup import serve_stdio


def serve(
    component: Annotated[str, typer.Argument(help="Component to serve, e.g. memory.")],
    vault: Annotated[
        str | None,
        typer.Option(help="Absolute path of the vault (or EPISTEME_VAULT; default ~/.episteme)."),
    ] = None,
    project: Annotated[
        str | None, typer.Option(help="Default project for memory tools, e.g. fabrik.")
    ] = None,
) -> None:
    """Run the MCP server of COMPONENT over stdio (a server of the episteme.servers group)."""
    try:
        serve_stdio(vault, project, component)
    except StartupError as exc:
        output.plain_error(str(exc))
        raise typer.Exit(2) from exc
