"""Shared fixtures: a writable copy of the test vault and an MCP stdio client."""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = "2026-10-19"


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    """A copy of tests/fixtures/vault; the fixture itself is never written."""
    dst = tmp_path / "vault"
    shutil.copytree(FIXTURES / "vault", dst)
    return dst


@pytest.fixture
def locked() -> Iterator[Callable[[Path, int], None]]:
    """``chmod`` for a test, undone at the end so that ``tmp_path`` can be removed."""
    changed: list[tuple[Path, int]] = []

    def lock(path: Path, mode: int) -> None:
        changed.append((path, path.stat().st_mode))
        path.chmod(mode)

    yield lock
    for path, mode in reversed(changed):
        path.chmod(mode)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class Client:
    """Thin wrapper over ClientSession that decodes tool results."""

    def __init__(self, session: Any) -> None:
        self.session = session

    async def call(self, name: str, **arguments: Any) -> tuple[bool, str]:
        result = await self.session.call_tool(name, arguments)
        text = "".join(getattr(block, "text", "") for block in result.content)
        return bool(result.is_error), text

    async def ok(self, name: str, **arguments: Any) -> Any:
        is_error, text = await self.call(name, **arguments)
        assert not is_error, text
        return json.loads(text) if text and "hook_event" not in arguments else text


@asynccontextmanager
async def mcp_client(
    vault: Path, project: str | None = "fabrik", today: str = TODAY, *, server: str
) -> AsyncGenerator[Client]:
    """Start a server over stdio: ``episteme serve <server>``."""
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    args = ["-m", "episteme", "serve", server, "--vault", str(vault)]
    if project:
        args += ["--project", project]
    params = StdioServerParameters(
        command=sys.executable,
        args=args,
        env={
            "EPISTEME_TODAY": today,
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
            # The SDK does not pass TZ on; without it the server falls back to /etc/localtime.
            **({"TZ": os.environ["TZ"]} if "TZ" in os.environ else {}),
            # With --cov, coverage's subprocess patch measures the server through these.
            **{k: v for k, v in os.environ.items() if k.startswith("COVERAGE_")},
            # The root a transcript path must lie under (Claude Code config of the account).
            **{k: v for k, v in os.environ.items() if k == "CLAUDE_CONFIG_DIR"},
        },
    )
    with open(os.devnull, "w") as errlog:
        async with (
            stdio_client(params, errlog=errlog) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield Client(session)


@pytest.fixture(autouse=True)
def _no_retry_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    from episteme.install import tags

    monkeypatch.setattr(tags, "RETRY_PAUSE", 0)


@pytest.fixture(autouse=True)
def _forget_fake_component() -> Iterator[None]:
    """Drop ``episteme_fake*`` from ``sys.modules`` after each test (see ``fake_component.py``)."""
    yield
    from fake_component import purge_fake_modules

    purge_fake_modules()


@pytest.fixture
def fake_component(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The fake component of ``fake_component.py`` (API_VERSION 1), installed in ``tmp_path``."""
    from fake_component import install_fake_component

    return install_fake_component(tmp_path, monkeypatch)
