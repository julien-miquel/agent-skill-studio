---
id: RUN-0001
title: "Local Development, Unit Tests, CLI Gates & Playwright E2E Verification"
status: accepted
owner: julienmiquel@google.com
area: [dev, testing, ci]
related_files: [app/app.py, tests/test_skill_studio.py, .github/workflows/ci.yml]
updated: 2026-12-02
summary: "Standard commands to run the local studio server, Python AST/unit test suite with warnings enabled, CLI governance gates, and headless Chrome E2E verification."
---

# Runbook: Local Development & Verification

## 1. Launch Local Studio Server
```bash
python3 app/app.py serve --skills-dir examples --port 8080
```
- Uses local SQLite WAL persistence by default (`--storage sqlite`).
- Pass `--read-only` to disable local filesystem writes while keeping Studio exports and Cloud connectors active.

## 2. Syntax & Hermetic Unit Test Suite (Zero Warnings)
```bash
python3 -m py_compile app/*.py tests/*.py .agents/skills/repo-memory/scripts/kb.py
python3 -W default -m unittest discover -s tests -v --buffer
```
- The suite includes `node --check` verification on all rendered inline JavaScript blocks.
- Keep `ResourceWarning` count strictly at `0` (all SQLite connections must use context managers).

## 3. CLI Governance & Repo Memory Gates
```bash
python3 app/app.py check --skills-dir examples --security
python3 app/app.py security --skills-dir examples --strict --sarif-out dist/skill-security.sarif --sign-out dist/signed
python3 app/app.py eval --skills-dir examples --min-pass-rate 95 --export-promptfoo dist/promptfooconfig.yaml
python3 app/app.py sprawl --skills-dir examples --fail-below 90 --strict
python3 app/app.py airgap --skills-dir examples --out-dir dist/airgap-bundle
python3 .agents/skills/repo-memory/scripts/kb.py lint --check-index
```

## 4. Headless Chrome Smoke Test (Playwright)
- On macOS with system Chrome installed, launch Playwright via `p.chromium.launch(channel="chrome", headless=True)`.
- Assert zero console errors and zero uncaught page errors under live `Content-Security-Policy` headers.
