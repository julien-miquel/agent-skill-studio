# Agent Skill Studio

**Visual Acyclic DAG Editor, Dry-Run Simulator, and 4-Pillar Governance Workbench for [`agentskills.io`](https://agentskills.io) (`SKILL.md` + `.zip`) and Google Cloud Agent Registry.**

Zero external CDNs. Strict CSP safe. Built with a clean light and dark interface for authoring, inspecting, simulating, and governing enterprise agent skills.

![Agent Skill Studio — Flow View (Light Mode)](assets/ui_flow_light.png)

---

## Why Agent Skill Studio?

Teams scaling AI agent skills across local repositories, GitHub, **Google Cloud Agent Registry**, and **Gemini Enterprise Skills Store** quickly hit three bottlenecks:
1. **Invisible execution topology** — `SKILL.md` markdown obscures parallel Fan-Out / Fan-In waves, conditional branches, delegated `@sub-skills`, and Human-in-the-Loop (HITL) approval gates.
2. **Manual authoring & cycle risks** — hand-editing DAG steps across Markdown, Mermaid, and `.zip` archives causes broken references, invalid schemas, and accidental cycles.
3. **Skill Sprawl** — overlapping trigger descriptions cause ambiguous routing collisions, cross-source copies drift silently (even dropping HITL safety gates), and prompt-only skills dilute agent routing accuracy.

**Agent Skill Studio** solves all three in one standalone, zero-CDN workbench that runs locally, on **Cloud Run** (with IAP identity awareness), in **CI/CD pipelines**, or as an exported static single-file HTML portal.

---

## Workspace Overview

| Light & Dark Modes | Visual DAG Studio |
| :---: | :---: |
| ![Dark Mode](assets/ui_flow_dark.png) | ![Visual DAG Studio](assets/ui_studio_light.png) |
| **Native Light & Dark Themes** with instant switching and persisted user preference. | **3-Pane Visual DAG Studio** with color-coded block palette, Kahn's cycle guard, Undo/Redo, Auto-layout, and live node/edge inspector. |

| Governance & Prompt Routing Simulator | Live Zero-CDN Mermaid Compiler |
| :---: | :---: |
| ![Governance Center](assets/ui_governance_light.png) | ![Mermaid Compiler](assets/ui_mermaid_light.png) |
| **4-Pillar Skill Sprawl Center** detecting overlap collisions, cross-source/tool drift, unowned/stale specs, and prompt-only bloat with 1-click remediations. | **Bidirectional Mermaid & `SKILL.md` Editor** compiling `TD`/`LR` flowcharts to downloadable `.svg` and syncing directly into the DAG Studio. |

---

## Key Capabilities

- **Multi-Source Runtime Hub** (accessible from the `Connect` menu):
  - **Google Cloud Agent Registry (`v1alpha`)** — live discovery of locations & catalogs (Private Org, Gemini Enterprise Store, Google Cloud Official) with parallel `.zip` hydration.
  - **Gemini Enterprise Skills Store** — regional routing (`global`, `eu`, `us`) and live Discovery Engine app attachment inspection.
  - **GitHub & HTTPS URLs** — recursive repository/subfolder import via Git Trees API with strict SSRF protection.
  - **Local Folder & Drag-and-Drop** — browser folder picker, server directory loader, `.zip` bundles, or raw `SKILL.md` paste.
- **Acyclic DAG Flow & Wave-by-Wave Dry-Run Simulator**:
  - Topological execution waves via Kahn's algorithm + 3-color DFS Cycle Guard.
  - Interactive step-by-step dry-run highlighting parallel waves (`×2`, `×3`), interactive `IF / ELSE` branch routing, and transparent Human Validation Gate Approve/Reject pauses.
  - Smooth `10%–200%` floating Zoom HUD (`Fit`, presets, slider, `Ctrl/Cmd + Wheel`).
- **Clustered Multi-Chain Dependency Graph**:
  - Sugiyama layered layout grouping inter-skill `@sub-skill` chains by source and domain, with click-to-spotlight upstream callers and downstream delegations.
- **4-Pillar Skill Sprawl & Governance Center**:
  - **Overlap & Routing Collisions** — TF-IDF cosine + keyword/tool Jaccard + Live Prompt Routing Stress-Test Simulator + 1-click Disambiguate / Merge & Deprecate.
  - **Cross-Source & Internal Drift** — side-by-side SHA & line diffs, HITL gate regression alerts, shadow/unused `allowed-tools` 1-click sync.
  - **Ownership, Staleness & HITL Safety** — owner/team roster, configurable review SLA, unguarded mutation detection, bulk metadata stamping.
  - **Tool-Disconnected & Broken Refs** — flags prompt-only skills, missing bundled scripts, broken `@sub-skills`, and unregistered MCP tools with 1-click tool binding.
- **Dual-Plane Cloud Publishing, GitOps & Portable Exports**:
  - Publish or update directly to **Agent Registry** (immutable `.zip` revision) and/or **Gemini Enterprise Skills Store** (`skillAgentDefinition`) after strict acyclic and static security validation.
  - **GitOps PR / MR Write-Back** — create a feature branch, commit `SKILL.md` + companion files, and open a **GitHub PR** or **GitLab MR** (with offline `dry_run` preview).
  - Export compliant `.zip` archives, `SKILL.md`, `.svg` Mermaid graphs, `.md`/`.json` governance audits, or a standalone static `.html` portal.
- **Enterprise SkillOps Workbench (`Files & Security` + `SkillOps` tabs)**:
  - **Multi-File Companion Editor & Static Security Gate** — edit `SKILL.md`, `scripts/`, `references/`, and `assets/` with Python AST/bytecode checks, SAST, hardcoded secret detection, and prompt-injection heuristics.
  - **Agent Registry Revisions & Multi-Env Promotion** — list immutable revisions, unified diff, 1-click `defaultRevision` rollback, lifecycle state transitions (`ACTIVE` / `DEPRECATED` / `DISABLED` / `DECOMMISSIONED`), and cross-project promotion (`dev` → `staging` → `prod`).
  - **Agent Skill Packs & Context Token Budget** — group skills per agent/engine/domain/custom pack, monitor system-prompt token budget, and isolate intra-pack routing collisions.
  - **Golden Eval Suite** — automated prompt-routing, tool-contract, HITL, and DAG regression tests (`deterministic` CI/offline mode + optional **Vertex AI Gemini** semantic routing benchmark).
  - **IAP RBAC, 4-Eyes Approval Queue, Custom Taxonomy & MCP Registry** — SQLite-backed roles (`viewer` / `author` / `approver` / `admin`), strict anti-self-approval 4-eyes workflow, persistent audit trail, configurable business domains, and dynamic GCP MCP tool discovery.
  - **Inverted-Index Paginated Search & Runtime Telemetry** — sub-50ms paginated search (`/api/skills/search`) plus Cloud Logging / webhook telemetry ingestion with zombie-skill and HITL friction analytics.

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources["1. Multi-Source Skill Connectors"]
        AR["Google Cloud Agent Registry\n(v1alpha · Private & Official)"]
        GE["Gemini Enterprise Skills Store\n(Discovery Engine · Global/EU/US)"]
        GH["GitHub Repos & HTTPS URLs\n(Recursive Tree · SSRF-Guarded)"]
        LOC["Local Workspace & Uploads\n(.zip Bundles · SKILL.md · Folders)"]
    end

    subgraph Core["2. Agent Skill Studio Backend (Zero-CDN Python)"]
        API["HTTP & CLI Engine (app.py)\n• serve · check · sprawl · export\n• Cloud Run IAP Identity Aware"]
        DAG["Acyclic DAG Engine\n• Kahn Topological Waves\n• 3-Color DFS Cycle Guard\n• Lossless SKILL.md Serializer"]
        SPRAWL["4-Pillar Governance Engine\n• TF-IDF Overlap & Routing Sim\n• Cross-Source & Tool Drift\n• Ownership & HITL Audits"]
    end

    subgraph UI["3. Interactive Studio UI (Zero-CDN / Strict CSP)"]
        FLOW["Flow & Dry-Run Simulator\n• 10%-200% Zoom · Parallel Waves\n• IF/ELSE & Human Gate Approval"]
        STUDIO["Visual DAG Studio & Mermaid\n• Drag/Wire Blocks · Undo/Redo\n• Live Zero-CDN Mermaid Compiler"]
        GOV["Governance & Remediation Center\n• Routing Collision Stress-Test\n• 1-Click Merge, Disambiguate, Bind"]
    end

    subgraph Publish["4. Publish & CI/CD Targets"]
        PUB_AR["Agent Registry\n(Immutable .zip Revision)"]
        PUB_GE["Gemini Enterprise\n(Live skillAgentDefinition)"]
        EXPORT["Portable Artifacts\n(.zip · SKILL.md · Static HTML)"]
    end

    AR & GE & GH & LOC <-->|"Connect & Hydrate"| API
    API <--> DAG
    API <--> SPRAWL
    API <-->|"JSON API + Zero-CDN HTML"| FLOW & STUDIO & GOV
    API -->|"Acyclic-Validated Push"| PUB_AR & PUB_GE
    FLOW & STUDIO & GOV --> EXPORT
```

![Agent Skill Studio Architecture Infographic](README_architecture_infographic.jpg)

<details>
<summary>View exact Mermaid diagram PNG render</summary>

![Agent Skill Studio Mermaid Diagram](README_architecture_mermaid.png)

</details>

---

## Quick Start

### 1. Run Locally (Zero Setup Beyond Python 3.11+)

```bash
git clone https://github.com/julien-miquel/agent-skill-studio.git
cd agent-skill-studio

# Optional: install dependencies for YAML & Google Cloud connectors
python3 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt

# Launch interactive studio with bundled DAG examples
python3 app/app.py serve --skills-dir examples --port 8080
```

Open **http://localhost:8080** in your browser.

### 2. Install as a CLI (`skill-studio`)

```bash
pip install -e .
skill-studio serve --skills-dir examples --port 8080
```

### 3. CLI Compliance, Security, Eval, Governance & Static Export

```bash
# Audit agentskills.io compliance, DAG acyclicity, and static security
python3 app/app.py check --skills-dir examples --security

# Run multi-file static security scan (Python AST, SAST, secrets, prompt-injection)
python3 app/app.py security --skills-dir examples --strict

# Run Golden Eval Suite (deterministic CI/offline or --mode vertex_llm)
python3 app/app.py eval --skills-dir examples --min-pass-rate 95

# Run 4-pillar Skill Sprawl governance audit (CI/CD gate)
python3 app/app.py sprawl --skills-dir examples --fail-below 90 --strict

# Export a zero-CDN static HTML portal (safe for air-gapped / strict CSP hosts)
python3 app/app.py export --skills-dir examples --out dist/skill-studio-portal.html
```

### 4. Deploy to Google Cloud Run

```bash
gcloud run deploy agent-skill-studio \
  --source . \
  --region europe-west9 \
  --set-env-vars "GCP_PROJECT=<YOUR_PROJECT_ID>,GCP_LOCATION=global,READ_ONLY=true"
```

When fronted by **Identity-Aware Proxy (IAP)**, Agent Skill Studio automatically reads `X-Goog-Authenticated-User-Email` to enforce RBAC (`viewer` / `author` / `approver` / `admin`), 4-eyes release approvals, persistent SQLite audit logging, and governance ownership stamps.

---

## Repository Layout

```text
agent-skill-studio/
├── app/
│   ├── __init__.py
│   ├── app.py                 # HTTP server, REST API & CLI (serve, check, security, eval, sprawl, export)
│   ├── connectors.py          # Agent Registry (CRUD, revisions, rollback, state, promote), GE Store, GitHub & MCP discovery
│   ├── dag_engine.py          # Kahn topological waves, 3-color DFS cycle guard, SKILL.md serializer
│   ├── sprawl_engine.py       # 4-pillar Skill Sprawl analysis, routing simulator & remediations
│   ├── skillops_engine.py     # Static security scanner, GitOps PRs, Agent Packs, Eval Suite, CatalogIndex, Telemetry & SQLite RBAC/Audit
│   ├── portal_ui.py           # Zero-CDN HTML shell, popovers, and modal dialogs (incl. GitOps PR dialog)
│   ├── portal_styles.py       # Light and dark CSS design system (`light-dark()`), scrolling tabs & responsive tables
│   ├── portal_script.py       # Interactive SVG DAG canvas, Zoom HUD, Dry-Run, Mermaid compiler
│   ├── portal_sprawl_js.py    # Client-side Sprawl & Governance workbench
│   ├── portal_skillops_js.py  # Client-side Multi-File Editor, Security Gate & Enterprise SkillOps workbench
│   └── requirements.txt       # Minimal pinned dependencies (PyYAML, google-auth, requests)
├── examples/                  # Bundled acyclic DAG skill examples
│   ├── enterprise-dag-orchestrator/
│   ├── fx-reconciliation/
│   └── monthly-ebit-flash-close/
├── references/                # Agent Registry & specification benchmark notes
├── tests/
│   └── test_skill_studio.py   # Hermetic unit test suite + JS syntax verification (`node --check`)
├── assets/                    # UI screenshots (Light & Dark modes)
├── README_architecture_infographic.jpg
├── README_architecture_mermaid.png
├── .github/workflows/ci.yml   # Automated CI: tests, JS check, compliance, security, eval & sprawl gates
├── Dockerfile                 # Non-root Python 3.12 Cloud Run container
├── pyproject.toml             # Packaging & `skill-studio` CLI entry point
├── SKILL.md                   # agentskills.io self-descriptor
└── LICENSE                    # Apache-2.0
```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## License

Licensed under the [Apache License 2.0](LICENSE).
