---
name: post-codegen-audit-fix
description: >-
  Standard post-code-generation security, syntax, SAST, and regression audit-and-fix workflow.
  Activate automatically after generating, modifying, or refactoring source code files to audit
  changed files (AST/syntax, SAST, secrets, optional CodeMender diff scan, unit tests), remediate
  CRITICAL/HIGH defects safely, and verify zero regressions before finishing.
license: Apache-2.0
metadata:
  author: "Julien MIQUEL <julienmiquel@google.com>"
  owner: "julienmiquel@google.com"
  team: agent-platform
  version: "1.0.0"
  last_reviewed: "2026-12-02"
  lifecycle: active
  trigger_type: post_codegen
---

# Post-Codegen Audit & Fix (`post-codegen-audit-fix`)

Execute this workflow at the end of every code generation or refactoring turn before presenting final results to the user. Keep remediation surgical, deterministic, and bounded (maximum 2 fix cycles).

## 1. Discover Changed Scope & Run Fast Audit
1. Run `python3 scripts/audit_and_fix.py --changed --format json` to audit all modified, staged, and untracked source files (Python AST/compile, JS/JSON/YAML syntax, SAST, hardcoded secrets, and unsafe execution patterns).
2. Read `references/audit_checklist.md` whenever a `CRITICAL` or `HIGH` finding involves authentication, SSRF, path traversal, or cryptographic verification.
3. Never suppress security findings with blanket ignore comments or disable TLS/auth checks to make a scan pass.

## 2. Optional Deep Security Scan & Regression Tests
1. Run `python3 scripts/audit_and_fix.py --changed --run-tests --sarif-out .cache/post-codegen-audit.sarif` to execute project unit tests alongside the static audit and export a SARIF v2.1.0 report.
- **IF** CodeMender (`cm`) is installed and a GCP project is configured:
  1. Run `python3 scripts/audit_and_fix.py --changed --codemender --format json` to combine LLM-backed diff vulnerability discovery with fast local checks.
- **ELSE**:
  1. Proceed directly with local AST, SAST, secrets, and regression test diagnostics.

## 3. Conditional Triage, Safe Remediation & Verification
- **IF** the audit reports any `CRITICAL` or `HIGH` finding, syntax error, or failing test:
  1. Apply safe formatting/hygiene fixes via `python3 scripts/audit_and_fix.py --changed --fix-hygiene` and patch each root cause surgically (or invoke `cm fix <finding-id>` for CodeMender findings).
  2. Pause for explicit Human-in-the-Loop approval before altering authentication boundaries, RBAC policies, cryptographic signature verification, or deleting existing files.
  3. Re-run `python3 scripts/audit_and_fix.py --changed --run-tests` to confirm zero `CRITICAL`/`HIGH` findings and 100% passing tests (stop after 2 cycles and escalate remaining blockers to the user).
- **ELSE**:
  1. Summarize audited files, security score, SARIF output path (if generated), and test pass status in the final response.

## 4. Automatic Post-Codegen Activation (Optional Hooks & Rules)
1. Copy `examples/hooks.json` into your customization root (`~/.gemini/config/hooks.json` or `_agents/hooks.json`) to enforce this skill automatically via the Jetski `Stop` lifecycle hook (`python3 scripts/audit_and_fix.py --jetski-stop-hook`).
2. Copy `examples/post-codegen-audit.rule.md` into `rules/` (`~/.gemini/config/rules/` or `.agents/rules/`) to trigger the workflow automatically whenever source files are edited.
