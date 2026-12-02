---
id: ADR-0005
title: "Git-First Knowledge & Task Memory with Ephemeral SQLite FTS5 CLI"
status: accepted
owner: julienmiquel@google.com
area: [knowledge, workflow, agents]
related_files: [.agents/skills/repo-memory/SKILL.md, .agents/skills/repo-memory/scripts/kb.py, tasks/INDEX.md, .github/workflows/ci.yml]
updated: 2026-12-02
summary: "Store durable knowledge and active/archived tasks as Git Markdown with YAML frontmatter, indexed via a zero-dependency SQLite FTS5 CLI."
---

# ADR-0005: Git-First Knowledge & Task Memory (SQLite FTS5 Progressive Disclosure)

## Context
As the repository scales, keeping architectural decisions and task status inside chat transcripts leads to lost context, while loading every documentation file at session start wastes context tokens. Running a standalone Vector DB / RAG service adds unnecessary infrastructure complexity for a single repository.

## Decision
Adopt a 3-tier scalable memory architecture rooted in a single Git-versioned Markdown source of truth:
1. **Tier 1 (Implemented)**: `knowledge/` (`architecture.md`, `adr/`, `runbooks/`) + `tasks/` (`active/`, `archive/YYYY-QN/`, auto-generated `INDEX.md`), queried via a zero-dependency Python stdlib CLI (`.agents/skills/repo-memory/scripts/kb.py`) backed by an ephemeral `.cache/kb.sqlite` **SQLite FTS5 (BM25)** index and exposed to agents through `.agents/skills/repo-memory/SKILL.md`.
2. **Tier 2 (Optional future evolution — `TASK-004`)**: Wrap `kb.py` behind a thin `stdio` MCP facade for shell-less IDE/agent clients without changing the Markdown storage.
3. **Tier 3 (Optional > 2,000 docs)**: Add hybrid vector reranking (`sqlite-vec` or Firestore Vector Search) alongside BM25 only for archival/conceptual queries, keeping active task queries strictly deterministic.

## Consequences
- **Pros**: Zero infrastructure, 100% air-gap safe, PR-reviewable knowledge, sub-50ms BM25 lookup, minimal token usage via `--summary-only` and `--section`, CI-enforced integrity (`kb.py lint --check-index`).
- **Trade-offs**: Lexical BM25 depends on clear `summary` and `area` metadata tags; mitigated by CI lint rules.
