# Claude Code entry point

Shared agent setup lives in `.agents/` (used by Claude, Cursor, Codex, and others).
Claude Code reads a generated copy in `.claude/`:

- `.agents/skills/` → `.claude/skills/`
- `.agents/agents/` → `.claude/agents/` (tool names translated for Claude Code)

**Edit `.agents/` only**, then run `python scripts/sync_claude.py`. CI fails if `.claude/` is stale.

@AGENTS.md
@.agents/rules/apms-core.md
@.agents/rules/architecture.md
@.agents/rules/development-standards.md
@.agents/rules/security.md
