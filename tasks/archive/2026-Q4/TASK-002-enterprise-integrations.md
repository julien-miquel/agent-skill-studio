---
id: TASK-002
title: "Add Firestore HA Adapter, SARIF/Cosign Signing, Promptfoo/OTLP Interop, Air-Gap CLI & Git Version Governance"
status: archived
priority: P0
owner: julienmiquel@google.com
area: [storage, security, eval, telemetry, airgap, git]
related_files: [app/enterprise_integrations.py, app/skillops_engine.py, app/app.py, app/portal_ui.py, app/portal_script.py, app/portal_skillops_js.py, .github/workflows/ci.yml, tests/test_skill_studio.py]
related_adrs: [ADR-0001, ADR-0002, ADR-0003, ADR-0004]
updated: 2026-12-02
summary: "Added Cloud Firestore REST v1 HA storage, SARIF v2.1.0 + .zip signing, Promptfoo/OTLP bridge, Strict-CSP/Air-Gap bundler, and Git SemVer + Change Management governance."
---

# TASK-002 — Enterprise Integrations & Git Version Governance

## Scope Delivered
1. `FirestoreSkillOpsStore` (Cloud Firestore REST v1 HA) + `create_skillops_store()` factory (`--storage sqlite|firestore`).
2. `render_security_sarif()` (SARIF v2.1.0) + `sign_skill_zip_bundle()` / `verify_skill_zip_signature()` (SHA-256, in-toto, HMAC-SHA256, optional Cosign).
3. Bidirectional Promptfoo YAML/JSON dataset interop + OTLP/HTTP JSON (`resourceSpans`) trace ingestion/export and promotion to Golden Eval cases.
4. Strict-CSP HTTP headers (`STRICT_CSP_HEADER`), `export --strict-csp`, `airgap` CLI bundler (`airgap-manifest.json`), and UI Air-Gap self-audit.
5. Git-backed skill version governance (`history`, semantic breaking/HITL diff, SemVer release/annotated tag `skill/<slug>/vX.Y.Z`, approver-gated rollback, Markdown changelog, and persistent Change Requests linked to 4-eyes approvals).

## Archival Outcome
- **Archived on**: 2026-12-02
- **Verification**: 24/24 hermetic unit tests (0 warnings), all CLI gates PASS, Playwright headless Chrome E2E 0 console/page errors under Strict-CSP.
