---
id: TASK-003
title: "Add Firestore REST Multi-Page Pagination (nextPageToken) & Batch Telemetry Writes"
status: active
priority: P1
owner: julienmiquel@google.com
area: [storage, backend, scalability]
related_files: [app/enterprise_integrations.py, tests/test_skill_studio.py]
related_adrs: [ADR-0002]
updated: 2026-12-02
summary: "Support nextPageToken pagination in FirestoreSkillOpsStore._list_docs() and Firestore :batchWrite for high-volume OTLP telemetry ingestion."
---

# TASK-003 — Firestore Pagination & Batch Writes

## Objective
Extend `FirestoreSkillOpsStore._list_docs()` to loop over `nextPageToken` when collections exceed 1,000 documents (telemetry/audit logs), and batch telemetry inserts using Firestore REST `:commit` / `:batchWrite` to minimize HTTP round-trips on Cloud Run.

## Acceptance Criteria
- [ ] `_list_docs()` handles `nextPageToken` with a configurable safety ceiling (`max_docs`).
- [ ] `ingest_telemetry_events()` batches writes in chunks of up to 400 operations per request.
- [ ] Hermetic unit test in `tests/test_skill_studio.py` covers multi-page listing and batched writes.
- [ ] Archive task via `kb.py archive TASK-003`.

## Progress Log
- **2026-12-02**: Opened follow-up scalability task after ADR-0002 review.
