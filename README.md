# Agent Skill Studio

**Visual Acyclic DAG Editor, Dry-Run Simulator, and 4-Pillar Governance Workbench for [`agentskills.io`](https://agentskills.io) (`SKILL.md` + `.zip`) and Google Cloud Agent Registry.**

Zero external CDNs. Strict CSP safe. Designed in a calm, content-first Google Material Design 3 light & dark interface without sacrificing a single enterprise workflow or governance capability.

![Agent Skill Studio — Flow View (Light Mode)](assets/ui_flow_light.png)

---

## Why Agent Skill Studio?

Teams scaling AI agent skills across local repositories, GitHub, **Google Cloud Agent Registry**, and **Gemini Enterprise Skills Store** quickly hit three bottlenecks:
1. **Invisible execution topology** — `SKILL.md` markdown obscures parallel Fan-Out / Fan-In waves, conditional branches, delegated `@sub-skills`, and Human-in-the-Loop (HITL) approval gates.
2. **Manual authoring & cycle risks** — hand-editing DAG steps across Markdown, Mermaid, and `.zip` archives causes broken references, invalid schemas, and accidental cycles.
3. **Skill Sprawl** — overlapping trigger descriptions cause ambiguous routing collisions, cross-source copies drift silently (even dropping HITL safety gates), and prompt-only skills dilute agent routing accuracy.

**Agent Skill Studio** solves all three in one standalone, zero-CDN workbench that runs locally, on **Cloud Run** (with IAP identity awareness), in **CI/CD pipelines**, or as an exported static single-file HTML portal.

---

## Interface Highlights (Simplified Google Material 3, 100% Feature Parity)

| Light & Dark Google Aesthetic | Visual DAG Studio |
| :---: | :---: |
| ![Dark Mode](assets/ui_flow_dark.png) | ![Visual DAG Studio](assets/ui_studio_light.png) |
| **Native Light (`#FFFFFF`) & Google Dark (`#131314`)** with instant toggle and zero flash of unstyled content. | **3-Pane Visual DAG Studio** with color-coded block palette, Kahn's cycle guard, Undo/Redo, Auto-layout, and live node/edge inspector. |

| Governance & Prompt Routing Simulator | Live Zero-CDN Mermaid Compiler |
| :---: | :---: |
| ![Governance Center](assets/ui_governance_light.png) | ![Mermaid Compiler](assets/ui_mermaid_light.png) |
| **4-Pillar Skill Sprawl Center** detecting overlap collisions, cross-source/tool drift, unowned/stale specs, and prompt-only bloat with 1-click remediations. | **Bidirectional Mermaid & `SKILL.md` Editor** compiling `TD`/`LR` flowcharts to downloadable `.svg` and syncing directly into the DAG Studio. |

---

## Key Capabilities

- **Multi-Source Runtime Hub** (accessible from the single-row `Connect` popover menu):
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
- **Dual-Plane Cloud Publishing & Portable Exports**:
  - Publish or update directly to **Agent Registry** (immutable `.zip` revision) and/or **Gemini Enterprise Skills Store** (`skillAgentDefinition`) after strict acyclic validation.
  - Export compliant `.zip` archives, `SKILL.md`, `.svg` Mermaid graphs, `.md`/`.json` governance audits, or a standalone static `.html` portal.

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

    subgraph UI["3. Google Material 3 Studio UI (Zero-CDN / Strict CSP)"]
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

# Launch interactive studio with bundled flagship DAG examples
python3 app/app.py serve --skills-dir examples --port 8080
```

Open **http://localhost:8080** in your browser.

### 2. Install as a CLI (`skill-studio`)

```bash
pip install -e .
skill-studio serve --skills-dir examples --port 8080
```

### 3. CLI Compliance, Governance & Static Export

```bash
# Audit agentskills.io compliance and strict DAG acyclicity
python3 app/app.py check --skills-dir examples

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

When fronted by **Identity-Aware Proxy (IAP)**, Agent Skill Studio automatically reads `X-Goog-Authenticated-User-Email` to display the signed-in identity and pre-fill governance ownership stamps.

---

## Repository Layout

```text
agent-skill-studio/
├── app/
│   ├── __init__.py
│   ├── app.py                 # HTTP server, REST API & CLI (serve, check, sprawl, export)
│   ├── connectors.py          # Agent Registry, GE Skills Store, GitHub, Upload & Cloud Publishers
│   ├── dag_engine.py          # Kahn topological waves, 3-color DFS cycle guard, SKILL.md serializer
│   ├── sprawl_engine.py       # 4-pillar Skill Sprawl analysis, routing simulator & remediations
│   ├── portal_ui.py           # Zero-CDN Google Material 3 HTML shell + popovers + dialogs
│   ├── portal_styles.py       # Google Light/Dark CSS design system (`light-dark()`)
│   ├── portal_script.py       # Interactive SVG DAG canvas, Zoom HUD, Dry-Run, Mermaid compiler
│   ├── portal_sprawl_js.py    # Client-side Sprawl & Governance workbench
│   └── requirements.txt       # Minimal pinned dependencies (PyYAML, google-auth, requests)
├── examples/                  # Flagship Acyclic DAG skill bundles (100% PASS)
│   ├── enterprise-dag-orchestrator/
│   ├── fx-reconciliation/
│   └── monthly-ebit-flash-close/
├── references/                # Agent Registry & specification benchmark notes
├── tests/
│   └── test_skill_studio.py   # Hermetic unit test suite + JS syntax verification (`node --check`)
├── assets/                    # UI screenshots (Light & Dark modes)
├── README_architecture_infographic.jpg
├── README_architecture_mermaid.png
├── .github/workflows/ci.yml   # Automated CI: tests, JS check, compliance & sprawl gates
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
