---
name: repo-memory
description: Progressive-disclosure knowledge and task memory workflow for this repository. Queries active tasks, Architecture Decision Records (ADRs), runbooks, and quarterly archives via a zero-dependency SQLite FTS5 CLI (`scripts/kb.py`) without bloating context.
license: Apache-2.0
metadata:
  author: "Julien MIQUEL <julienmiquel@google.com>"
  owner: "julienmiquel@google.com"
  team: agent-platform
  version: "1.0.0"
  last_reviewed: "2026-12-02"
  lifecycle: active
---

# Repository Knowledge & Task Memory (`repo-memory`)

Use this skill at the start and end of any engineering task in this repository to keep context lean, preserve architectural decisions, and maintain clean active/archived task records in Git. (Invoke from repository root via `.agents/skills/repo-memory/scripts/kb.py`, or from the skill directory via `scripts/kb.py`.)

## 1. Session Bootstrap (Read Active State First)
1. Run `python3 scripts/kb.py active` to inspect active and blocked tasks deterministically without scanning archived files.
2. Run `python3 scripts/kb.py search "<topic>" --scope knowledge` to retrieve relevant ADRs, runbooks, and architecture summaries via SQLite FTS5 BM25 ranking.
3. Never bulk-read `tasks/archive/` during session startup; query archives only on demand with `--scope archive`.

## 2. Progressive Disclosure Lookup
1. Run `python3 scripts/kb.py show <ID> --summary-only` to inspect metadata, related files, and section headings first.
- **IF** detailed design rationale or operational steps are needed:
  1. Run `python3 scripts/kb.py show <ID> --section "<Heading>"` to load only the required Markdown section.
- **ELSE**:
  1. Proceed directly with implementation using the concise summary.

## 3. Record Decisions & Track Active Work
1. Run `python3 scripts/kb.py new-task --title "<title>" --priority P1 --area "<areas>" --summary "<summary>" --related-files "<paths>"` when starting a multi-step feature or bug fix.
2. Run `python3 scripts/kb.py new-adr --title "<title>" --area "<areas>" --summary "<summary>" --related-files "<paths>"` whenever introducing or changing a durable architectural decision.

## 4. Archive & Validate Integrity Before Commit
1. When a task is complete, pause for explicit Human-in-the-Loop approval before finalizing archival if the scope changed, then run `python3 scripts/kb.py archive <TASK-ID> --outcome "<concise result>"`.
2. Run `python3 scripts/kb.py sync` to refresh the ephemeral `.cache/kb.sqlite` index and regenerate `tasks/INDEX.md`.
3. Run `python3 scripts/kb.py lint --check-index` to verify frontmatter schemas, unique IDs, valid `related_files` paths, and synchronized index state.
