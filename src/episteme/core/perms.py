"""Owner-only permissions for the vault's folders and databases (POSIX; a no-op on Windows)."""

from __future__ import annotations

import os
import stat
from itertools import takewhile
from pathlib import Path

DIR_MODE = 0o700
FILE_MODE = 0o600
_OWNER_USE = stat.S_IRUSR | stat.S_IXUSR
_SIDE_SUFFIXES = ("", "-wal", "-shm")


def _kept_mode(path: Path) -> int:
    """``path``'s mode without group and other bits, and with the owner's ``r`` and ``x``."""
    return DIR_MODE & (stat.S_IMODE(path.stat().st_mode) | _OWNER_USE)


def make_private_dir(path: Path) -> None:
    """Create ``path`` (and parents) and restrict it, and the parents it created, to its owner.

    A ``path`` that already existed loses its group and other bits and keeps the owner's ``w``
    as it is (closing it, say 0500, is on purpose); ``r`` and ``x`` are guaranteed, since
    without them the folder cannot be used. ``chmod`` follows a symlink at ``path`` and the
    0700 mask also clears setgid."""
    existed = path.exists()
    created = list(takewhile(lambda p: not p.exists(), path.parents))
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        return
    for each in (path, *created):
        try:
            os.chmod(each, _kept_mode(each) if existed and each == path else DIR_MODE)
        except OSError:
            continue  # Not ours to change (shared mount): the databases are restricted anyway.


def restrict_db(path: Path) -> None:
    """Restrict a SQLite file and its WAL side files to their owner."""
    if os.name == "nt":
        return
    for suffix in _SIDE_SUFFIXES:
        try:
            os.chmod(f"{path}{suffix}", FILE_MODE)
        except OSError:
            continue  # Absent side file, or not ours to change.
