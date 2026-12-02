---
id: TASK-004
title: "Optional Tier-2 Thin MCP Stdio Facade over Repo Memory CLI"
status: active
priority: P2
owner: julienmiquel@google.com
area: [knowledge, mcp, agents]
related_files: [.agents/skills/repo-memory/scripts/kb.py, .agents/skills/repo-memory/SKILL.md]
related_adrs: [ADR-0005]
updated: 2026-12-02
summary: "Expose kb.py search/active/show/archive commands over a lightweight local MCP stdio server for shell-less IDE and agent clients without changing Markdown storage."
---

# TASK-004 — Optional Tier-2 Thin MCP Facade over `kb.py`

## Objective
Implement Tier 2 of `ADR-0005` when multi-IDE or shell-less agents need typed MCP access (`search_knowledge`, `list_active_tasks`, `show_document`, `archive_task`) backed directly by the existing Git Markdown + SQLite FTS5 layer.

## Acceptance Criteria
- [ ] Zero duplication of storage or indexing logic (reuses functions exported by `.agents/skills/repo-memory/scripts/kb.py`).
- [ ] Runs cleanly over `stdio` with JSON-RPC framing and zero third-party server frameworks.
- [ ] Covered by hermetic unit tests simulating JSON-RPC tool calls.

## Progress Log
- **2026-12-02**: Logged as Tier-2 evolution item per ADR-0005.
