"""The ``episteme`` command line: Typer app, version fast-path and the legacy start."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest
from fake_component import install_fake_component

from episteme.__main__ import _is_legacy

HEAVY = ("typer", "rich", "mcp")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _run(*args: str, code: str | None = None) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if k != "EPISTEME_VAULT"}
    cmd = [sys.executable, "-c", code] if code else [sys.executable, "-m", "episteme", *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        env=base,
    )
    # Rich emits ANSI (and splits "--vault" across styles) when CI forces colour.
    proc.stdout = ANSI.sub("", proc.stdout)
    return proc


def test_help_lists_serve() -> None:
    proc = _run("--help")
    assert proc.returncode == 0
    assert "serve" in proc.stdout


def test_serve_help_shows_its_options() -> None:
    proc = _run("serve", "--help")
    assert proc.returncode == 0
    assert "--vault" in proc.stdout
    assert "--project" in proc.stdout


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_prints_the_installed_version(flag: str) -> None:
    proc = _run(flag)
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"episteme {metadata.version('episteme-cli')}"


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_does_not_import_typer_rich_or_mcp(flag: str) -> None:
    code = (
        "import sys\n"
        "from episteme.__main__ import main\n"
        f"main([{flag!r}])\n"
        f"loaded = [m for m in {HEAVY!r} if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    proc = _run(code=code)
    assert proc.returncode == 0, proc.stderr


def test_serve_relative_vault_fails(fake_component: Path) -> None:
    proc = _run("serve", "fake", "--vault", "relative" + os.sep + "vault")
    assert proc.returncode == 2
    assert "not absolute" in proc.stderr


@pytest.mark.anyio
async def test_serve_starts_with_valid_vault(fake_component: Path, vault: Path) -> None:
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "episteme", "serve", "fake", "--vault", str(vault)],
        env={"PYTHONPATH": os.environ["PYTHONPATH"]},
    )
    with open(os.devnull, "w") as errlog:
        async with (
            stdio_client(params, errlog=errlog) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            info = await session.list_tools()
    assert info.tools


@pytest.mark.parametrize(
    ("argv", "legacy"),
    [([], True), (["--vault", "/x"], True), (["--vault=/x"], True), (["--project=p"], True),
     (["--vault-foo"], False), (["serve", "memory"], False), (["--help"], False)],
)
def test_is_legacy(argv: list[str], legacy: bool) -> None:
    assert _is_legacy(argv) is legacy


def test_legacy_start_without_memory_exits_2_and_suggests_add() -> None:
    proc = _run("--vault", os.sep + "nowhere")
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "episteme add memory" in proc.stderr


@pytest.mark.anyio
async def test_legacy_start_serves_memory_and_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: Path
) -> None:
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    install_fake_component(tmp_path, monkeypatch, as_memory=True)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "episteme", "--vault", str(vault), "--project", "p"],
        env={"PYTHONPATH": os.environ["PYTHONPATH"]},
    )
    log = tmp_path / "stderr.txt"
    with open(log, "w", encoding="utf-8") as errlog:
        async with (
            stdio_client(params, errlog=errlog) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
    assert [tool.name for tool in tools.tools] == ["ping"]
    assert "episteme serve memory" in log.read_text(encoding="utf-8")
