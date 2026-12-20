"""What the CLI writes in each client's files of a project (Claude Code, agy, Copilot CLI).

Every write is a merge that is recorded, so ``remove`` takes out exactly what ``add`` put in and
leaves the person's own entries (and, as far as the JSON allows, their bytes) as they were.
"""
