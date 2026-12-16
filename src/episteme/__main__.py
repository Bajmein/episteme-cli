"""Entry point: ``--version``, ``hook``, the pre-CLI ``--vault``/``--project`` start or the CLI."""

from __future__ import annotations

import argparse
import sys

from episteme.startup import serve_stdio


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="episteme", description="MCP server for an episteme Markdown vault."
    )
    parser.add_argument(
        "--vault", help="absolute path of the vault (or EPISTEME_VAULT; default ~/.episteme)"
    )
    parser.add_argument("--project", help="default project for memory tools, e.g. fabrik")
    return parser.parse_args(argv)


def _print_version() -> None:
    from importlib.metadata import version

    print(f"episteme {version('episteme-cli')}")


def _hook_noop() -> None:
    """Stub of ``episteme hook`` until M2.5: drain stdin, print ``{}`` and exit 0."""
    sys.stdin.read()
    print("{}")


def _is_legacy(argv: list[str]) -> bool:
    """True for ``episteme [--vault X] [--project P]``, the pre-CLI way to start the server."""
    return not argv or argv[0] in ("--vault", "--project") or argv[0].startswith(
        ("--vault=", "--project=")
    )


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--version"], ["-V"]):
        _print_version()
        return
    if argv[:1] == ["hook"]:
        _hook_noop()
        return
    if _is_legacy(argv):
        args = parse_args(argv)
        serve_stdio(args.vault, args.project)
        return
    from episteme.cli import app

    app(args=argv, prog_name="episteme")


if __name__ == "__main__":
    main()
