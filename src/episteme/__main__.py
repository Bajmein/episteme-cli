"""Entry point: ``--version``, ``hook``, the pre-CLI ``--vault``/``--project`` start or the CLI."""

from __future__ import annotations

import sys

LEGACY_NOTICE = (
    "starting without a command is an alias of `episteme serve memory`: it serves "
    "neither docs nor messages."
)


def _print_version() -> None:
    from importlib.metadata import version

    print(f"episteme {version('episteme-cli')}")


def _status_quiet(argv: list[str]) -> int | None:
    """Exit code of ``episteme status --component <c> --quiet`` (0 installed, 1 not), or ``None``
    for any other ``status`` call. Only ``importlib.metadata``: no typer, rich or mcp."""
    rest = argv[1:]
    if "--quiet" not in rest:
        return None
    rest.remove("--quiet")
    if len(rest) == 2 and rest[0] == "--component":
        name = rest[1]
    elif len(rest) == 1 and rest[0].startswith("--component="):
        name = rest[0].partition("=")[2]
    else:
        return None
    from episteme.core.components import installed

    return 0 if installed(name) else 1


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
    if argv[:1] == ["status"] and (code := _status_quiet(argv)) is not None:
        sys.exit(code)
    if argv[:1] == ["hook"]:
        from episteme.hooks import main as hook_main

        if code := hook_main(argv[1:]):
            sys.exit(code)
        return
    from episteme.cli import app, output

    if _is_legacy(argv):
        output.plain_error(LEGACY_NOTICE)
        argv = ["serve", "memory", *argv]
    app(args=argv, prog_name="episteme")


if __name__ == "__main__":
    main()
