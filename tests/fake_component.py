"""A fake installed component for the entry-point contract (D11): ``fake`` and ``solo``.

``install_fake_component(tmp_path, monkeypatch)`` writes ``episteme_fake`` plus its dist-info
under ``tmp_path`` and puts it on ``sys.path`` and ``PYTHONPATH`` (subprocesses inherit it).
It registers ``fake`` in the three groups and ``solo`` (a CLI app with a single command) in
``episteme.cli``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

SERVER = '''\
from mcp.server.mcpserver import MCPServer

API_VERSION = {api}


def build_server(vault, project=None):
    server = MCPServer("fake")

    @server.tool()
    def ping() -> str:
        """Answer pong."""
        return "pong"

    return server
'''

CLI = '''\
import typer


def build_app():
    app = typer.Typer(help="The fake component.")

    @app.command()
    def hello() -> None:
        """Say hello."""
        typer.echo("hello from fake")

    @app.command()
    def bye() -> None:
        """Say bye."""
        typer.echo("bye from fake")

    return app


def build_solo():
    app = typer.Typer(help="A component with one command.")

    @app.command()
    def only() -> None:
        """The only command."""
        typer.echo("only from solo")

    return app
'''

HOOK = '''\
def handle(payload):
    return {"fake": True}
'''

ENTRY_POINTS = """\
[episteme.servers]
fake = episteme_fake.server:build_server

[episteme.cli]
fake = episteme_fake.cli:build_app
solo = episteme_fake.cli:build_solo

[episteme.hooks]
fake = episteme_fake.hook:handle
"""


def install_fake_component(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api_version: int = 1
) -> Path:
    """Write the fake component under ``tmp_path/site`` and make it importable; returns that dir."""
    site = tmp_path / "site"
    package = site / "episteme_fake"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8", newline="")
    (package / "server.py").write_text(SERVER.format(api=api_version), encoding="utf-8", newline="")
    (package / "cli.py").write_text(CLI, encoding="utf-8", newline="")
    (package / "hook.py").write_text(HOOK, encoding="utf-8", newline="")
    dist = site / "episteme_fake-0.0.0.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: episteme-fake\nVersion: 0.0.0\n", encoding="utf-8", newline=""
    )
    (dist / "entry_points.txt").write_text(ENTRY_POINTS, encoding="utf-8", newline="")
    monkeypatch.syspath_prepend(str(site))
    old = os.environ.get("PYTHONPATH")
    monkeypatch.setenv("PYTHONPATH", str(site) + (os.pathsep + old if old else ""))
    return site
