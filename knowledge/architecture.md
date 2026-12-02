---
id: ARCH-0001
title: "Agent Skill Studio Living Architecture Map"
status: accepted
owner: julienmiquel@google.com
area: [architecture, overview]
related_files: [app/app.py, app/dag_engine.py, app/connectors.py, app/sprawl_engine.py, app/skillops_engine.py, app/enterprise_integrations.py, app/portal_ui.py, app/portal_styles.py, app/portal_script.py, app/portal_sprawl_js.py, app/portal_skillops_js.py]
updated: 2026-12-02
summary: "Concise module map, architectural invariants, and extension boundaries for Agent Skill Studio."
---

# Agent Skill Studio — Living Architecture Map

## Module Responsibilities

| Module | Role | Key Exports / Responsibilities |
| :--- | :--- | :--- |
| `app/app.py` | HTTP Server, REST API & CLI | `PortalHandler`, `compile_skill_workflow`, CLI (`serve`, `check`, `security`, `eval`, `sprawl`, `airgap`, `git`, `export`) |
| `app/dag_engine.py` | Acyclic DAG & Serialization | Kahn topological waves, 3-color DFS cycle guard, lossless `SKILL.md` serializer, `.zip` builder |
| `app/connectors.py` | Cloud & GitHub Connectors | Google Cloud Agent Registry (`v1alpha`), Gemini Enterprise Skills Store, recursive GitHub Trees API, SSRF guard, MCP discovery |
| `app/sprawl_engine.py` | 4-Pillar Governance Engine | Overlap collisions (TF-IDF + Jaccard), cross-source/tool drift, ownership/HITL audits, 1-click remediations |
| `app/skillops_engine.py` | SkillOps Core & SQLite Store | Multi-file static security scanner (AST/SAST/secrets/prompt-injection), GitOps PRs, Agent Packs, Eval Suite, `CatalogIndex`, Telemetry, `SkillOpsStore` (SQLite WAL) |
| `app/enterprise_integrations.py` | Enterprise Integrations | `FirestoreSkillOpsStore` (REST v1), SARIF v2.1.0 + `.zip` signing (SHA-256/in-toto/HMAC/Cosign), Promptfoo/OTLP interop, Strict-CSP/Air-Gap bundler, Git SemVer & Change Management |
| `app/portal_ui.py` | Zero-CDN HTML Shell | Standalone/server HTML shell, Strict-CSP `<meta>` option, native `<dialog>` & `[popover]` controls |
| `app/portal_styles.py` | Design System CSS | Light/Dark `light-dark()` tokens, accessible scrolling tablists, `@container` responsive tables |
| `app/portal_script.py` | Main Client JS Engine | SVG DAG canvas, Zoom HUD, Wave Dry-Run Simulator, zero-CDN Mermaid compiler, dependency graph |
| `app/portal_sprawl_js.py` | Governance Client JS | 4-pillar Skill Sprawl UI, prompt routing simulator, 1-click remediation flows |
| `app/portal_skillops_js.py` | SkillOps Client JS | Multi-file editor, SARIF/signing, 6-subtab SkillOps workbench (Packs, Eval/Promptfoo, Git Versions & Changes, Revisions, Telemetry/OTLP, RBAC/Air-Gap) |

## Non-Negotiable Architectural Invariants
1. **Zero-CDN & Strict-CSP**: Never add external `<script>`, `<link>`, or CDN font/asset URLs. Every HTML response carries `STRICT_CSP_HEADER`; static air-gap exports enforce `connect-src 'none'`.
2. **Minimal Python Dependencies**: Keep `app/requirements.txt` strictly limited to `PyYAML`, `google-auth`, and `requests`. Prefer Python 3.11+ stdlib and REST over compiled native extensions.
3. **Acyclic DAG & Security Gates**: Publishing to Cloud or opening a GitOps PR must pass Kahn acyclicity validation and static security scanning (blocking CRITICAL findings).
4. **4-Eyes Separation of Duties**: Requesters cannot self-approve their own release or breaking-change approval requests (enforced identically in SQLite and Firestore backends).
5. **Resource Hygiene**: Always close SQLite connections cleanly via context managers (`-W default` must produce zero `ResourceWarning`s).
