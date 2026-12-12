# AGENTS.md — agenthon-2026

## Roles
- **Grok Build is the primary writer and runner.** It edits files, runs commands/tests, and commits.
- **Codex is a callable tool for heavy reasoning passes only** (architecture/plan review, hard debugging, code review, design tradeoffs). It runs read-only and never edits files. It consumes Rick's Codex subscription, so call it sparingly and with a self-contained prompt.

## How to call Codex
- MCP server `codex` (project config `.grok/config.toml`) exposes the tool `codex_reason` (args: `prompt`, optional `effort` low|medium|high|xhigh, `model`, `timeout_sec`).
- Server source: `tools/codex-mcp/server.py` (wraps `codex exec --sandbox read-only`; uses the existing `codex login`).
- Apply any changes Codex suggests yourself in Grok Build.

## Rules
- Do not push to any remote unless Rick asks.
