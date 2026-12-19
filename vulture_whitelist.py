"""Names of ``episteme.core`` that only the component repos use.

``episteme-memory``, ``episteme-docs`` and ``episteme-messages`` import them; vulture, which
sees only this repo, would report them as unused. Referencing each one here keeps the rest of
the dead-code check intact.
"""

from episteme.core.activity import used_paths
from episteme.core.args import FileArg, HookEvent, NoteArg, ProjectArg, RelativePathArg
from episteme.core.engine import Engine, reject_shown_cut, shown_content
from episteme.core.errors import INVALID_SCHEMA
from episteme.core.harness import HARNESS_PREFIXES
from episteme.core.index.store import Hit, Index
from episteme.core.markdown import compose
from episteme.core.names import NOT_RESERVED
from episteme.core.secrets import _reject_secrets, has_new_secrets
from episteme.core.server import EpistemeServer
from episteme.core.sessionids import IDS
from episteme.core.vault import TOOL_MODES, Maintenance, Messages, Session, Vault
from episteme.core.worktree import normalized_dir, same_worktree

_ = (
    used_paths,
    FileArg,
    HookEvent,
    NoteArg,
    ProjectArg,
    RelativePathArg,
    reject_shown_cut,
    shown_content,
    INVALID_SCHEMA,
    HARNESS_PREFIXES,
    compose,
    NOT_RESERVED,
    _reject_secrets,
    has_new_secrets,
    EpistemeServer,
    IDS,
    TOOL_MODES,
    normalized_dir,
    same_worktree,
    Engine.need_project,
    Hit.priority,
    Index.reindex,
    Index.memories,
    Maintenance.every_days,
    Maintenance.notify,
    Maintenance.archive_expired,
    Session.compact_state,
    Session.nudge_every,
    Messages.isolated,
    Vault.docs_zones,
    Vault.session_zone,
    Vault.plan_zone,
    Vault.update_recall_groups,
    Vault.zone_removed_text,
    Vault.write_zones,
)
