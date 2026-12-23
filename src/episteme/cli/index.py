"""``episteme index clean --legacy``: delete the ``.index/index.db`` of v0.42 (P3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from episteme.cli import output
from episteme.cli._common import existing_vault, fail, interactive

index_app = typer.Typer(help="Maintain the vault's search indexes.", no_args_is_help=True)

LEGACY = "index.db"  # v0.42's shared index; each component now has its own (memory.db, ...)
SUFFIXES = ("", "-wal", "-shm", "-journal")


def confirm_delete(listed: str, folder: Path) -> None:
    """Ask in a terminal before deleting; fail when it cannot ask or the answer is no."""
    if not interactive():
        fail("not deleted: confirm in a terminal, or pass --yes.")
    if not typer.confirm(f"Delete {listed} in {folder}? v0.42 rebuilds it if still used."):
        fail("not deleted.")


def delete_all(found: list[Path]) -> None:
    """Unlink each path; fail naming the one that cannot be deleted."""
    for path in found:
        try:
            path.unlink()
        except OSError as exc:
            fail(f"cannot delete {path}: {exc}. Close the servers using it.")


@index_app.command("clean")
def clean(
    legacy: Annotated[
        bool, typer.Option("--legacy", help="Delete .index/index.db of v0.42.")
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask first.")] = False,
) -> None:
    """Delete the .index/index.db of v0.42 (and its -wal/-shm files); nothing else.

    v0.42 rebuilds it on its next start if it is still in use.
    """
    if not legacy:
        fail("nothing to clean: pass --legacy (the .index/index.db of v0.42).")
    folder = existing_vault(None) / ".index"
    found = [p for p in (folder / (LEGACY + s) for s in SUFFIXES) if os.path.lexists(p)]
    if not found:
        output.info(f"nothing to delete: {folder / LEGACY} does not exist.")
        return
    listed = ", ".join(p.name for p in found)
    if not yes:
        confirm_delete(listed, folder)
    delete_all(found)
    output.success(f"deleted {listed} from {folder}")
