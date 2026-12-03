---
trigger: glob
globs: "*.py,*.js,*.mjs,*.cjs,*.ts,*.tsx,*.sh,*.go,*.java"
---

# Post-Codegen Audit & Fix Gate

After generating, editing, or refactoring source code files — and before ending the turn — activate and follow the `post-codegen-audit-fix` skill (`.agents/skills/post-codegen-audit-fix/SKILL.md`):

1. Run `python3 .agents/skills/post-codegen-audit-fix/scripts/audit_and_fix.py --changed --run-tests`.
2. Fix all `CRITICAL` / `HIGH` security findings, syntax errors, and test regressions (max 2 fix cycles).
3. Request explicit user confirmation before modifying auth/RBAC/crypto boundaries or deleting files.
4. Report audited file count, security score, and test status concisely.
