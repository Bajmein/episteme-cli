"""The Claude Code session this process serves, as its hooks passed it."""

from __future__ import annotations

# "session" (its id), "transcript" (its path) and "project_dir"; plus "replaces", the id a /clear
# released, until the welcome links it to the new one in the message store
# (tools/messages.register_session); a later SessionStart(clear) hook may leave the current id
# there, which links nothing. Four keys at most; per process.
IDS: dict[str, str] = {}
