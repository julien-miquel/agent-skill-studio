---
id: ADR-0001
title: "Zero-CDN Single-File Architecture & Strict Content-Security-Policy"
status: accepted
owner: julienmiquel@google.com
area: [security, ui, airgap]
related_files: [app/portal_ui.py, app/portal_styles.py, app/portal_script.py, app/enterprise_integrations.py, app/app.py]
updated: 2026-12-02
summary: "Inline all CSS, SVG icons, and JS with zero external CDN dependencies and enforce strict CSP headers plus an air-gap CLI bundler."
---

# ADR-0001: Zero-CDN Single-File Architecture & Strict CSP

## Context
Enterprise AI platform teams deploy Agent Skill Studio behind Identity-Aware Proxy (IAP), restricted VPCs, and air-gapped environments where external CDNs (`unpkg`, `jsdelivr`, Google Fonts) are blocked by corporate firewalls or forbidden by security policies.

## Decision
1. Render the entire web UI (CSS design tokens, SVG icons, DAG canvas, Mermaid compiler, Sprawl and SkillOps workbenches) inline via Python template modules with **zero external URLs**.
2. Enforce `STRICT_CSP_HEADER` (`default-src 'none'; connect-src 'self'; font-src 'none'; object-src 'none'; frame-ancestors 'none'`) plus `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on all HTML responses.
3. Provide `--strict-csp` on `export` (`connect-src 'none'`) and a dedicated `airgap` CLI command that generates a SHA-256 verified offline bundle (`airgap-manifest.json`) verified by `audit_zero_cdn_and_csp` and `node --check`.

## Consequences
- **Pros**: Works 100% offline/air-gapped; zero supply-chain exposure to third-party JS CDNs; deterministic single-file HTML export.
- **Trade-offs**: Client JS lives in Python raw string modules (`portal_*_js.py`), requiring `node --check` in `tests/test_skill_studio.py` and CI to guarantee JS syntax validity.
