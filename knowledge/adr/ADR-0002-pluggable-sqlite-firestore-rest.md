---
id: ADR-0002
title: "Pluggable Governance Persistence: SQLite WAL Default + Cloud Firestore REST v1 HA"
status: accepted
owner: julienmiquel@google.com
area: [storage, cloud-run, ha]
related_files: [app/skillops_engine.py, app/enterprise_integrations.py, app/app.py, app/requirements.txt]
updated: 2026-12-02
summary: "Default to zero-setup local SQLite WAL and support multi-replica Cloud Run HA via Cloud Firestore REST v1 without adding gRPC dependencies."
---

# ADR-0002: Pluggable Governance Persistence (SQLite WAL + Firestore REST v1)

## Context
Local workstation and single-container deployments need zero-config persistence for RBAC, 4-eyes approvals, audit trails, custom packs, telemetry, and Change Requests. Conversely, multi-replica Cloud Run deployments cannot share an ephemeral container SQLite file across instances.

## Decision
1. Keep `SkillOpsStore` (SQLite WAL mode) as the zero-setup default (`--storage sqlite`).
2. Provide `FirestoreSkillOpsStore` implementing the exact same Python contract via **Cloud Firestore REST v1** using `google-auth` ADC tokens and `requests` (already in `app/requirements.txt`).
3. Select the backend via `create_skillops_store()` using `--storage firestore` or `SKILL_STUDIO_STORAGE=firestore`, supporting Standard databases, Enterprise named databases (`FIRESTORE_DATABASE`), and `FIRESTORE_EMULATOR_HOST`.

## Consequences
- **Pros**: Zero new compiled dependencies (`grpcio`/`protobuf` avoided); fast Cloud Run cold starts; works identically across Standard and Enterprise Firestore editions; 100% unit-testable hermetically.
- **Trade-offs**: `_list_docs()` currently fetches a single page (`pageSize <= 1000`); multi-page `nextPageToken` iteration is tracked in `TASK-003`.
