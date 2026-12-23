"""The one place where the CLI writes: colors, tables and spinners in a terminal, plain text
everywhere else (a pipe, CI, an agent, ``NO_COLOR``). The modules' own commands use it too.

Rich is imported only when something is styled. ``episteme hook`` and the stdout of ``episteme
serve`` are protocols and never come through here.
"""

from __future__ import annotations

import contextlib
import os
import sys
from typing import TYPE_CHECKING, TextIO

import typer

if TYPE_CHECKING:
    from collections.abc import Generator

    from rich.console import Console

PREFIX = "episteme: "  # starts every error


def styled(stream: TextIO) -> bool:
    """Whether ``stream`` gets styles and spinners. Rich alone would keep bold and spinners with
    ``NO_COLOR``, and color a pipe with ``FORCE_COLOR``."""
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") in ("dumb", "unknown"):
        return False
    return stream.isatty()


def _console(err: bool) -> Console:
    """A console for a stream ``styled`` accepted, so Rich must not judge it again."""
    from rich.console import Console

    return Console(stderr=err, force_terminal=True)


def _say(message: str, style: str, err: bool = False, prefix: str = "") -> None:
    if not styled(sys.stderr if err else sys.stdout):
        typer.echo(prefix + message, err=err)
        return
    from rich.text import Text

    # Text, not str: a path with [brackets] is not markup. soft_wrap: no line breaks of ours.
    text = Text.assemble((prefix, f"bold {style}"), (message, "" if prefix else style))
    _console(err).print(text, soft_wrap=True)


def info(message: str) -> None:
    _say(message, "")


def success(message: str) -> None:
    _say(message, "green")


def warning(message: str, err: bool = False) -> None:
    _say(message, "yellow", err)


def error(message: str) -> None:
    """``episteme: <message>`` on stderr; the caller decides the exit code."""
    _say(message, "red", err=True, prefix=PREFIX)


def plain_error(message: str) -> None:
    """``error`` without color even in a terminal: for ``serve``, whose stderr is a log."""
    typer.echo(PREFIX + message, err=True)


def data(text: str) -> None:
    """What a program reads (a setting, JSON): exactly ``text``, never styled."""
    typer.echo(text)


def fields(title: str, rows: list[tuple[str, str]]) -> None:
    """A title and its ``label: value`` rows, in aligned columns in a terminal."""
    if not styled(sys.stdout):
        typer.echo("\n".join([title, *(f"  {label}: {value}" for label, value in rows)]))
        return
    from rich.text import Text

    _say(title, "bold")
    width = max((len(label) for label, _ in rows), default=0)
    # Not a rich Table: it breaks a long path in lines, and then it cannot be copied whole.
    for label, value in rows:
        text = Text.assemble((f"  {label:<{width}}  ", "cyan"), value)
        _console(err=False).print(text, soft_wrap=True)


@contextlib.contextmanager
def working(message: str) -> Generator[None]:
    """A spinner on stderr while the block waits; nothing outside a terminal or without a
    ``message``. The block must not write nor ask anything: the spinner owns the line."""
    if not message or not styled(sys.stderr):
        yield
        return
    from rich.progress import Progress, SpinnerColumn, TextColumn

    # Without the redirects a stdout sent to a file stays there while the spinner turns.
    with Progress(
        SpinnerColumn(),
        TextColumn("{task.description}", markup=False),
        console=_console(err=True),
        transient=True,
        redirect_stdout=False,
        redirect_stderr=False,
    ) as progress:
        progress.add_task(message, total=None)
        yield
