# AGENTS.md — agenthon-2026

## Roles
- **Grok Build is the primary writer and runner** by default. It edits files, runs commands/tests, and commits.
- **Codex is a callable tool** for heavy reasoning passes (architecture/plan review, hard debugging, code review, design tradeoffs) and delegated tasks. When invoked, **Codex has workspace-write and command-execution access**: it can write files inside this repo and run commands. It consumes Rick's Codex subscription, so call it sparingly and with a self-contained prompt that states clearly whether Codex should only advise or should make changes.

## How to call Codex
- MCP server `codex` (project config `.grok/config.toml`) exposes the tool `codex_reason` (args: `prompt`, optional `effort` low|medium|high|xhigh, `model`, `timeout_sec`).
- Server source: `tools/codex-mcp/server.py` (wraps `codex exec --sandbox workspace-write -c approval_policy="never"`, so no interactive approval prompts; uses the existing `codex login`).
- After Codex makes changes, review them in Grok Build (`git diff`) before committing.

## Rules
- Do not push to any remote unless Rick asks.
