"""Text that Claude Code itself puts in a prompt, as opposed to what the person typed."""

from __future__ import annotations

# Messages Claude Code itself puts in ${prompt}: background task results, messages from
# other sessions or subagents, and the summary that continues a compacted conversation.
HARNESS_PREFIXES = (
    "<task-notification>",
    "Another Claude session sent a message:",
    "This session is being continued from a previous conversation",
    "<cross-session-message",
    "Stop hook blocking error from command",
    "episteme · messages:",
)
