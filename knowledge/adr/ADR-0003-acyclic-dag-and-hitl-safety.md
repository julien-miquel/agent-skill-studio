---
id: ADR-0003
title: "Acyclic DAG Validation (Kahn + 3-Color DFS) & HITL Regression Guard"
status: accepted
owner: julienmiquel@google.com
area: [dag, governance, security]
related_files: [app/dag_engine.py, app/app.py, app/sprawl_engine.py, app/enterprise_integrations.py]
updated: 2026-12-02
summary: "Enforce strict DAG acyclicity via Kahn waves + 3-color DFS and automatically require 4-eyes approval when a skill change drops HITL gates."
---

# ADR-0003: Acyclic DAG Validation & HITL Regression Guard

## Context
Hand-edited `SKILL.md` workflows can accidentally introduce execution cycles or silently strip Human-in-the-Loop (HITL) approval gates before mutating ERP/CRM actions.

## Decision
1. Validate every workflow graph with Kahn topological sorting (to compute parallel execution waves) plus 3-color DFS cycle detection (`validate_dag_acyclic`) in both Python and client JS. Block cloud publish (`HTTP 422`) when a cycle exists.
2. Recognize explicit human validation patterns (`HITL_RE`) during workflow compilation and flag unguarded mutating tools in `sprawl_engine.py`.
3. In `analyze_semantic_change_impact()` (Git version governance), treat any drop in `hitl_gates` (`hitl_after < hitl_before`) as a `CRITICAL` breaking change recommending a `MAJOR` SemVer bump and automatically opening a linked 4-eyes approval request (`PENDING_APPROVAL`).

## Consequences
- **Pros**: Prevents infinite agent loops and silent governance regressions across local edits, Git releases, and Cloud Registry promotions.
- **Trade-offs**: Requires clear phrasing or explicit `(type: hitl)` annotations in `SKILL.md` steps for deterministic detection.
