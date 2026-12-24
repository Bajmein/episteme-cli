"""What ``add`` wrote in each project, kept in the vault so ``remove`` can undo exactly that.

``<vault>/.index/applied.json`` (next to ``trust.json``, owner-only): per project, ``files``
(``{"<relative file>": {"file_created": bool, "style": {...}, "created": [[path]], "owners":
{"<owner>": <record of jsonfile.merge>}}}``) and ``scopes`` (the Claude plugin scope of each
component). ``style`` is how the file was laid out before ``add``.
The owners are ``base`` (the CLI's own block) and each component.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from episteme.clients import jsonfile
from episteme.clients.jsonfile import JsonFile, Record
from episteme.core.perms import make_private_dir
from episteme.core.project_config import atomic_write, read_projects

APPLIED_FILE = "applied.json"


def _applied_path(vault: Path) -> Path:
    return vault / ".index" / APPLIED_FILE


def _is_state(value: object) -> bool:
    """Whether ``value`` has the shape of one project's records."""
    return isinstance(value, dict) and all(
        isinstance(value.get(key, {}), dict) for key in ("files", "scopes")
    )


def read_applied(vault: Path) -> dict[str, Any]:
    """The records of every project; raises ``ProjectConfigError`` when the file is damaged or
    cannot be read."""
    loss = "`episteme remove` then leaves what earlier `add` runs wrote"
    return read_projects(_applied_path(vault), _is_state, loss)


class Applied:
    """The records of one project; ``save`` writes them."""

    def __init__(self, vault: Path, root: Path) -> None:
        self.vault, self.key = vault, os.path.normcase(str(root.resolve()))
        self.root = root
        self.projects = read_applied(vault)
        state = self.projects.setdefault(self.key, {})
        self.files: dict[str, Any] = state.setdefault("files", {})
        self.scopes: dict[str, str] = state.setdefault("scopes", {})

    def save(self) -> None:
        if not self.files and not self.scopes:
            self.projects.pop(self.key, None)
        path = _applied_path(self.vault)
        make_private_dir(path.parent)
        text = json.dumps({"version": 1, "projects": self.projects}, indent=2, sort_keys=True)
        atomic_write(path, text + "\n")

    def apply(
        self, rel: str, owner: str, fragment: dict[str, Any], before: JsonFile | None = None
    ) -> JsonFile:
        """Merge ``fragment`` into the project's ``rel`` as ``owner`` (undoing its earlier merge
        first, so it is idempotent) and save the file. ``before`` is the file as it was before a
        step that already wrote to it (``claude plugin install``): its state is what ``remove``
        restores."""
        target = JsonFile(self.root / rel)
        entry = self.files.setdefault(rel, _new_entry(before or target))
        target.style = _style(entry, target.style)
        old = entry["owners"].get(owner)
        trial, gone = copy.deepcopy(target.doc), []
        if old:
            jsonfile.unmerge(trial, old)
            gone = jsonfile.prune(trial, entry["created"])
        record = jsonfile.empty_record()
        jsonfile.merge(trial, fragment, record)
        if _unchanged(old, record, target.doc, fragment):
            return target  # exactly what is there already: its bytes (and list order) stay
        target.doc = trial
        made = record.pop("created") + _enabled_plugins(before)
        entry["created"] = [path for path in entry["created"] if path not in gone]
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
        target.style = _style(entry, target.style)
        if record := entry["owners"].pop(owner, None):
            jsonfile.unmerge(target.doc, record)
            jsonfile.prune(target.doc, entry["created"])
        if entry["owners"]:
            target.save()
            return
        del self.files[rel]
        self._finish(target, entry["file_created"])

    def components(self) -> set[str]:
        """The components that still own something in this project (not the CLI's ``base``)."""
        owners = {name for entry in self.files.values() for name in entry["owners"]}
        return {name.removeprefix("plugin:") for name in owners} - {"base"}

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


def _style(entry: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    """The recorded style of the file; ``fallback`` when what is stored is not one."""
    style = entry.get("style")
    return style if jsonfile.is_style(style) else fallback


def _is_empty_dir(folder: Path) -> bool:
    return folder.is_dir() and not any(folder.iterdir())


def _new_entry(file: JsonFile) -> dict[str, Any]:
    return {"file_created": not file.existed, "style": file.style, "created": [], "owners": {}}


def _same(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Whether two records of ``jsonfile.merge`` changed the same things (order aside)."""

    def canon(record: dict[str, Any]) -> list[str]:
        items = [("added", e) for e in record["added"]] + [("set", e) for e in record["set"]]
        return sorted(json.dumps(item, sort_keys=True) for item in items)

    return canon(old) == canon(new)


def _unchanged(
    old: dict[str, Any] | None, record: Record, doc: dict[str, Any], fragment: dict[str, Any]
) -> bool:
    """Whether ``fragment`` is already in ``doc`` exactly as ``old`` put it there."""
    return bool(old) and _same(old, record) and not _changes(doc, fragment)


def _changes(doc: dict[str, Any], fragment: dict[str, Any]) -> bool:
    """Whether merging ``fragment`` into ``doc`` would change anything."""
    record = jsonfile.empty_record()
    jsonfile.merge(copy.deepcopy(doc), fragment, record)
    return any(record.values())


def _enabled_plugins(before: JsonFile | None) -> list[list[str]]:
    """``enabledPlugins`` as a container this CLI's plugin install created, if it did."""
    return [["enabledPlugins"]] if before and "enabledPlugins" not in before.doc else []
