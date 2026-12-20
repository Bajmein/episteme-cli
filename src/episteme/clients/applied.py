"""What ``add`` wrote in each project, kept in the vault so ``remove`` can undo exactly that.

``<vault>/.index/applied.json`` (next to ``trust.json``, owner-only):
``{"version": 1, "projects": {"<project path>": {"<relative file>": {"file_created": bool,
"created": [[path]], "owners": {"<owner>": <record of jsonfile.merge>}}}}}``.
The owners are ``base`` (the CLI's own block) and each component.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from episteme.clients import jsonfile
from episteme.clients.jsonfile import JsonFile
from episteme.core.perms import make_private_dir
from episteme.core.project_config import atomic_write

APPLIED_FILE = "applied.json"


class Applied:
    """The records of one project; ``save`` writes them."""

    def __init__(self, vault: Path, root: Path) -> None:
        self.vault, self.key = vault, os.path.normcase(str(root.resolve()))
        self.root = root
        self.projects: dict[str, Any] = {}
        try:
            data = json.loads(self._path().read_text(encoding="utf-8"))
            self.projects = data["projects"]
        except (OSError, ValueError, KeyError, TypeError):
            self.projects = {}
        if not isinstance(self.projects, dict):
            self.projects = {}
        state = self.projects.setdefault(self.key, {})
        self.files: dict[str, Any] = state.setdefault("files", {})
        self.scopes: dict[str, str] = state.setdefault("scopes", {})

    def _path(self) -> Path:
        return self.vault / ".index" / APPLIED_FILE

    def save(self) -> None:
        if not self.files and not self.scopes:
            self.projects.pop(self.key, None)
        make_private_dir(self._path().parent)
        text = json.dumps({"version": 1, "projects": self.projects}, indent=2, sort_keys=True)
        atomic_write(self._path(), text + "\n")

    def apply(
        self, rel: str, owner: str, fragment: dict[str, Any], before: JsonFile | None = None
    ) -> JsonFile:
        """Merge ``fragment`` into the project's ``rel`` as ``owner`` (undoing its earlier merge
        first, so it is idempotent) and save the file. ``before`` is the file as it was before a
        step that already wrote to it (``claude plugin install``): its state is what ``remove``
        restores."""
        target = JsonFile(self.root / rel)
        entry = self.files.setdefault(rel, _new_entry(before or target))
        old = entry["owners"].get(owner)
        if old and not _changes(target.doc, fragment):
            return target  # already there: its bytes (and the order of its lists) stay
        trial = copy.deepcopy(target.doc)
        if old:
            jsonfile.unmerge(trial, old)
        record = jsonfile.empty_record()
        jsonfile.merge(trial, fragment, record)
        target.doc = trial
        made = record.pop("created") + _enabled_plugins(before)
        entry["created"] += [path for path in made if path not in entry["created"]]
        entry["owners"][owner] = record
        target.save()
        return target

    def revert(self, rel: str, owner: str) -> None:
        """Undo ``owner``'s merge in ``rel``. A file this CLI created is deleted once the last
        owner is gone and it is empty."""
        entry = self.files.get(rel)
        target = JsonFile(self.root / rel)
        if entry is None or not target.existed:
            self.files.pop(rel, None)
            return
        if record := entry["owners"].pop(owner, None):
            jsonfile.unmerge(target.doc, record)
            jsonfile.prune(target.doc, entry["created"])
        if entry["owners"]:
            target.save()
            return
        del self.files[rel]
        self._finish(target, entry["file_created"])

    def _finish(self, target: JsonFile, created: bool) -> None:
        if created and not target.doc:
            target.delete()
            self._rmdirs(target.path.parent)
        else:
            target.save()

    def _rmdirs(self, folder: Path) -> None:
        """Remove ``folder`` and the empty ones above it, up to the project's root."""
        while folder != self.root and _is_empty_dir(folder):
            folder.rmdir()
            folder = folder.parent


def _is_empty_dir(folder: Path) -> bool:
    return folder.is_dir() and not any(folder.iterdir())


def _new_entry(file: JsonFile) -> dict[str, Any]:
    return {"file_created": not file.existed, "created": [], "owners": {}}


def _changes(doc: dict[str, Any], fragment: dict[str, Any]) -> bool:
    """Whether merging ``fragment`` into ``doc`` would change anything."""
    record = jsonfile.empty_record()
    jsonfile.merge(copy.deepcopy(doc), fragment, record)
    return any(record.values())


def _enabled_plugins(before: JsonFile | None) -> list[list[str]]:
    """``enabledPlugins`` as a container this CLI's plugin install created, if it did."""
    return [["enabledPlugins"]] if before and "enabledPlugins" not in before.doc else []
