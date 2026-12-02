---
id: ADR-0004
title: "Supply-Chain Security (SARIF + Signed .zip), Git SemVer & Eval/OTLP Interop"
status: accepted
owner: julienmiquel@google.com
area: [security, git, eval, telemetry]
related_files: [app/enterprise_integrations.py, app/app.py, app/portal_skillops_js.py, .github/workflows/ci.yml]
updated: 2026-12-02
summary: "Standardize security outputs on SARIF v2.1.0 + in-toto/SHA-256/HMAC/Cosign signing, per-skill Git SemVer tags, and Promptfoo/OTLP interop."
---

# ADR-0004: Supply-Chain Security, Git SemVer & Eval/OTLP Interop

## Context
To integrate cleanly into enterprise CI/CD and observability ecosystems without vendor lock-in, Agent Skill Studio needs open standards for SAST reporting, bundle provenance, semantic versioning, eval datasets, and runtime trace ingestion.

## Decision
1. **Security & Provenance**: Export static scan findings as **SARIF v2.1.0** (GitHub Code Scanning / GitLab SAST) and emit deterministic `.zip.sha256` + in-toto `.attestation.json` statements with optional HMAC-SHA256 and `cosign sign-blob` support.
2. **Git Version Governance**: Use per-skill annotated tags (`skill/<slug>/vX.Y.Z`), dereferencing annotated tags via `%(*objectname:short)` in `get_git_skill_history`, inheriting repo `git config user.name`/`user.email`, and coupling releases/rollbacks to persistent Change Requests (`CR-...`).
3. **Eval & Observability Interop**: Support bidirectional **Promptfoo YAML/JSON** import/export and **OTLP/HTTP JSON (`resourceSpans`)** ingestion/export so Langfuse, Arize Phoenix (OpenInference), and Cloud Trace spans flow into Runtime Telemetry and can be promoted into Golden Eval regression cases.

## Consequences
- **Pros**: Native drop-in compatibility with existing DevSecOps and LLMOps stacks while keeping zero mandatory SaaS lock-in.
- **Trade-offs**: Keyless Cosign signing requires the `cosign` binary on `PATH`; otherwise the CLI cleanly falls back to SHA-256 + in-toto/HMAC attestations.
