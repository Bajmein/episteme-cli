"""The common output: styles and spinners in a terminal, plain text anywhere else (M5.14)."""

from __future__ import annotations

import ast
import contextlib
import importlib
import io
import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from cli_env import Env, make_env
from test_cli_add_remove import (  # noqa: F401  (fixtures)
    FakeClaude,
    Machine,
    fake,
    machine,
    module_repo,
)
from test_cli_update import Box, build

from episteme.cli import output

SRC = Path(output.__file__).parents[1]
ESC = "\x1b"
CLEAN = ("NO_COLOR", "FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE", "EPISTEME_VAULT")


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def terminal(monkeypatch: pytest.MonkeyPatch) -> tuple[Tty, Tty]:
    """Both streams as terminals: ``(stdout, stderr)``. Not a fixture: pytest puts its own
    capture back between the setup and the test."""
    for name in CLEAN:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm")
    out, err = Tty(), Tty()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    return out, err


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return make_env(tmp_path, monkeypatch)


def say_everything() -> None:
    output.info("info")
    output.success("success")
    output.warning("warning")
    output.error("error")
    output.fields("title", [("label", "value")])
    with output.working("waiting"):
        pass


def test_a_terminal_gets_styles_and_a_spinner(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    say_everything()
    out, err = (stream.getvalue() for stream in tty)
    assert f"{ESC}[32msuccess" in out and f"{ESC}[33mwarning" in out
    assert f"{ESC}[1;31mepisteme: " in err and "waiting" in err
    assert "waiting" not in out


@pytest.mark.parametrize(
    ("name", "value"), [("NO_COLOR", "1"), ("TERM", "dumb"), ("TERM", "unknown")]
)
def test_the_environment_turns_every_escape_off(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    tty = terminal(monkeypatch)
    monkeypatch.setenv(name, value)
    say_everything()
    assert [stream.getvalue() for stream in tty] == [
        "info\nsuccess\nwarning\ntitle\n  label: value\n", "episteme: error\n",
    ]  # fmt: skip


def test_text_is_not_markup_and_is_not_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    line = "[red]/home/x[/red] " + "word " * 60
    output.info(line)
    assert tty[0].getvalue() == line + "\n"


def test_data_and_plain_errors_are_never_styled(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    output.data('{"a": [1]}')
    output.plain_error("bad vault")
    assert tty[0].getvalue() == '{"a": [1]}\n'
    assert tty[1].getvalue() == "episteme: bad vault\n"


def test_a_spinner_leaves_a_redirected_stdout_alone(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    terminal(monkeypatch)
    log = io.StringIO()
    monkeypatch.setattr(sys, "stdout", log)
    with output.working("waiting"):
        assert sys.stdout is log
        output.info("kept")
    assert log.getvalue() == "kept\n"


def test_a_long_value_keeps_its_line(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    monkeypatch.setenv("COLUMNS", "40")
    path = "/home/someone/projects/" + "long-name/" * 10
    output.fields("title", [("vault", path), ("a", "[b] c")])
    lines = tty[0].getvalue().splitlines()
    assert len(lines) == 3 and path in lines[1]  # broken in lines, it could not be copied
    assert "  a      " in lines[2] and lines[2].endswith("[b] c")


def test_no_message_means_no_spinner(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    with output.working(""):
        pass
    assert tty[1].getvalue() == ""


def test_the_spinner_goes_away_when_the_block_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    tty = terminal(monkeypatch)
    with pytest.raises(ValueError, match="boom"), output.working("waiting"):
        raise ValueError("boom")
    assert tty[1].getvalue().rstrip().endswith(f"{ESC}[2K")  # its line is erased
    assert f"{ESC}[?25h" in tty[1].getvalue()  # and the cursor is back


# the commands ----------------------------------------------------------------------------


def _environ(home: Path, **extra: str) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k not in CLEAN}
    return {**base, "HOME": str(home), "USERPROFILE": str(home), "TERM": "xterm", **extra}


COMMANDS = (
    ("init",),
    ("status",),
    ("config", "set", "messages.enabled", "true"),
    ("config", "get", "messages.enabled"),
    ("index", "clean", "--legacy"),
    ("remove", "nothing"),
)


def _in_a_terminal(args: tuple[str, ...], cwd: Path, env: dict[str, str]) -> str:
    import pty

    parent, child = pty.openpty()
    proc = subprocess.Popen(
        [sys.executable, "-m", "episteme", *args],
        cwd=cwd, env=env, stdin=child, stdout=child, stderr=child,
    )  # fmt: skip
    os.close(child)
    chunks = []
    with contextlib.suppress(OSError):  # Linux: EIO once the child is gone
        while chunk := os.read(parent, 4096):
            chunks.append(chunk)
    proc.wait(timeout=60)
    os.close(parent)
    return b"".join(chunks).decode()


@pytest.mark.skipif(sys.platform == "win32", reason="needs a pty")
def test_real_commands_color_a_terminal_but_not_with_no_color(env: Env) -> None:
    colored = {a: _in_a_terminal(a, env.project, _environ(env.home)) for a in COMMANDS}
    assert colored.pop(("config", "get", "messages.enabled")) == "true\r\n"
    colored.pop(("index", "clean", "--legacy"))  # nothing to delete: a neutral line
    assert [args for args, text in colored.items() if ESC not in text] == []
    for args in COMMANDS:
        assert ESC not in _in_a_terminal(args, env.project, _environ(env.home, NO_COLOR="1"))


def test_real_commands_are_plain_through_a_pipe_even_with_force_color(env: Env) -> None:
    for args in COMMANDS:
        done = subprocess.run(
            [sys.executable, "-m", "episteme", *args],
            cwd=env.project, env=_environ(env.home, FORCE_COLOR="1"), check=False,
            capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL,
        )  # fmt: skip
        assert done.stdout + done.stderr, args
        assert ESC not in done.stdout + done.stderr, args


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The spinners shown; writing anything while one turns is a failure."""
    shown: list[str] = []

    @contextlib.contextmanager
    def working(message: str) -> Generator[None]:
        shown.append(message)
        with monkeypatch.context() as during:
            during.setattr(output, "_say", lambda *a, **k: pytest.fail(f"wrote during {message}"))
            yield

    monkeypatch.setattr(output, "working", working)
    return shown


def test_add_and_remove_spin_at_every_wait(
    env: Env,
    machine: Machine,  # noqa: F811
    module_repo: str,  # noqa: F811
    waits: list[str],
) -> None:
    assert env.run("init")[0] == 0
    assert env.run("add", "docs", "--source", module_repo)[0] == 0
    assert waits == ["docs: reading its tags", "docs: installing v0.42.2"]
    waits.clear()
    machine.installed.add("docs")
    assert env.run("add", "docs", "--client", "claude")[0] == 0
    assert waits == ["docs: installing the Claude Code plugin"]
    waits.clear()
    assert env.run("remove", "docs", "--uninstall")[0] == 0
    assert waits == ["docs: removing the Claude Code plugin", "docs: uninstalling"]


def test_update_does_not_spin_without_a_git_source(waits: list[str]) -> None:
    update = importlib.import_module("episteme.cli.update")
    assert update.pieces({"cli": "episteme-cli>=0.42"}) == [] and waits == []


def test_update_spins_at_every_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, waits: list[str]
) -> None:
    sandbox: tuple[Env, Box] = build(tmp_path, monkeypatch, ("0.42.0", "0.42.1"), ("0.42.0",))
    code, out = sandbox[0].run("update")
    assert code == 0 and "installed the new versions." in out
    assert waits == ["reading the tags of cli, memory", "installing the new versions"]


# nothing writes on its own ---------------------------------------------------------------

ALLOWED = {"cli/output.py", "__main__.py"}  # __main__: only --version, checked below


def _writes(tree: ast.AST) -> list[int]:
    """Lines that call ``print``, ``typer.echo``/``secho`` or ``sys.stdout/stderr.write``."""
    names = {"print", "typer.echo", "typer.secho", "sys.stdout.write", "sys.stderr.write"}
    calls = (node for node in ast.walk(tree) if isinstance(node, ast.Call))
    return [node.lineno for node in calls if ast.unparse(node.func) in names]


def test_only_the_common_output_the_hooks_and_version_write() -> None:
    found = {
        path.relative_to(SRC).as_posix(): lines
        for path in SRC.rglob("*.py")
        if (lines := _writes(ast.parse(path.read_text(encoding="utf-8"))))
    }
    own = {name: lines for name, lines in found.items() if not name.startswith("hooks/")}
    assert set(own) == ALLOWED
    version = importlib.import_module("episteme.__main__")._print_version.__code__
    assert set(own["__main__.py"]) <= {line for *_, line in version.co_lines()}
