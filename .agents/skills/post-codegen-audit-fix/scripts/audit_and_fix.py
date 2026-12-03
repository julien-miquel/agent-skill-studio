#!/usr/bin/env python3
"""Zero-dependency Post-Codegen Audit & Fix engine (stdlib only).

Supports:
  - Automatic changed-file discovery (`--changed`, `--staged`, or `--paths`)
  - Multi-language syntax & compilation checks (Python AST+compile, JS node --check, JSON, YAML)
  - Python AST SAST (dangerous dynamic exec, shell=True, verify=False, unsafe yaml.load, SQL formatting)
  - Cross-language secret & shell/JS SAST detection
  - Deterministic safe hygiene autofix (`--fix-hygiene`: trailing whitespace, CRLF->LF, final newline)
  - Optional CodeMender diff integration (`--codemender`) & auto-detected test runner (`--run-tests`)
  - SARIF v2.1.0 export (`--sarif-out`)
  - Native Jetski `Stop` lifecycle hook mode (`--jetski-stop-hook`) with anti-loop fingerprint tracking
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any

SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".cache",
        "dist",
        "build",
    }
)
CODE_EXTS = frozenset(
    {
        ".py",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".sh",
        ".bash",
        ".zsh",
        ".json",
        ".yaml",
        ".yml",
        ".go",
        ".java",
        ".rb",
        ".rs",
        ".sql",
        ".tf",
    }
)
SEVERITY_WEIGHTS = {"CRITICAL": 30, "HIGH": 15, "MEDIUM": 6, "LOW": 2}
SARIF_LEVEL = {"CRITICAL": "error", "HIGH": "error", "MEDIUM": "warning", "LOW": "note"}

PLACEHOLDER_HINTS = (
    "example",
    "placeholder",
    "dummy",
    "changeme",
    "your_",
    "replace_me",
    "sample",
    "test_",
    "fake_",
    "redacted",
    "xxxx",
    "000000",
    "1234567890",
)

DANGEROUS_PY_CALLS: dict[str, tuple[str, str, str, str]] = {
    "eval": ("SAST_PY_EVAL", "CRITICAL", "Dynamic eval() execution enables arbitrary code execution.", "Replace with ast.literal_eval() or an explicit parser."),
    "exec": ("SAST_PY_EXEC", "CRITICAL", "Dynamic exec() execution enables arbitrary code execution.", "Refactor into static functions or data-driven dispatch."),
    "os.system": ("SAST_PY_OS_SYSTEM", "CRITICAL", "os.system() invokes a shell and risks command injection.", "Use subprocess.run([...], shell=False) with an argument list."),
    "os.popen": ("SAST_PY_OS_POPEN", "CRITICAL", "os.popen() invokes a shell and risks command injection.", "Use subprocess.run([...], capture_output=True, shell=False)."),
    "pickle.loads": ("SAST_PY_PICKLE", "CRITICAL", "Untrusted pickle.loads() deserialization enables RCE.", "Use JSON or a schema-validated serializer instead."),
    "pickle.load": ("SAST_PY_PICKLE", "CRITICAL", "Untrusted pickle.load() deserialization enables RCE.", "Use JSON or a schema-validated serializer instead."),
    "marshal.loads": ("SAST_PY_MARSHAL", "HIGH", "marshal.loads() is unsafe on untrusted input.", "Use JSON or structured data formats."),
}

# Patterns constructed cleanly to avoid self-matching static secret scanners
SECRET_RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    ("SEC_GCP_API_KEY", "CRITICAL", re.compile(r"\bAI" + r"za[0-9A-Za-z_-]{35,40}\b"), "Hardcoded Google Cloud API key detected."),
    ("SEC_AWS_KEY", "CRITICAL", re.compile(r"\b(?:AK" + r"IA|AS" + r"IA)[0-9A-Z]{16}\b"), "Hardcoded AWS access key ID detected."),
    ("SEC_GITHUB_TOKEN", "CRITICAL", re.compile(r"\b(?:gh" + r"p_[0-9A-Za-z]{36}|github_" + r"pat_[0-9A-Za-z_]{22,82})\b"), "Hardcoded GitHub token detected."),
    ("SEC_GITLAB_TOKEN", "CRITICAL", re.compile(r"\bgl" + r"pat-[0-9A-Za-z_-]{20,}\b"), "Hardcoded GitLab token detected."),
    ("SEC_PRIVATE_KEY", "CRITICAL", re.compile(r"-----" + r"BEGIN\s+(?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"), "Embedded PEM private key detected."),
    (
        "SEC_HARDCODED_CRED",
        "HIGH",
        re.compile(r"(?i)\b(?:api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token|passwd|password)\s*[:=]\s*['\"]([A-Za-z0-9+/=._-]{14,})['\"]"),
        "Potential hardcoded credential literal detected.",
    ),
]

MULTI_LANG_SAST_RULES: list[tuple[str, str, set[str], re.Pattern[str], str, str]] = [
    (
        "SAST_SHELL_PIPE",
        "CRITICAL",
        {".sh", ".bash", ".zsh"},
        re.compile(r"(?i)\b(?:curl|wget)\b[^\n|]{0,160}\|\s*(?:ba)?sh\b"),
        "Remote script piped directly into shell.",
        "Download, verify SHA-256 checksum, then execute explicitly.",
    ),
    (
        "SAST_JS_DYN_EXEC",
        "HIGH",
        {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"},
        re.compile(r"\b(?:ev" + r"al\s*\(|new\s+Function\s*\(|child_process\.exec\s*\()"),
        "Dynamic JS/TS code or shell execution detected.",
        "Use static parsing or child_process.execFile with an argument array.",
    ),
]


def find_repo_root(start: pathlib.Path | None = None) -> pathlib.Path:
    cur = (start or pathlib.Path.cwd()).resolve()
    for cand in (cur, *cur.parents):
        if (cand / ".git").exists() or (cand / "pyproject.toml").is_file() or (cand / "package.json").is_file():
            return cand
    return cur


def _is_skipped(rel_path: pathlib.Path) -> bool:
    return any(part in SKIP_DIRS for part in rel_path.parts)


def discover_changed_files(repo_root: pathlib.Path, staged_only: bool = False) -> list[pathlib.Path]:
    """Discovers modified/untracked source files via Git."""
    repo_root = repo_root.resolve()
    if not (repo_root / ".git").exists():
        return []
    cmd = ["git", "-C", str(repo_root), "diff", "--cached", "--name-only"] if staged_only else [
        "git",
        "-C",
        str(repo_root),
        "status",
        "--porcelain",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
    if proc.returncode != 0:
        return []
    out: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for raw_line in proc.stdout.splitlines():
        if not raw_line.strip():
            continue
        if staged_only:
            rel_str = raw_line.strip()
        else:
            if len(raw_line) < 4:
                continue
            status_code = raw_line[:2]
            if "D" in status_code:
                continue
            rel_str = raw_line[3:].strip()
            if " -> " in rel_str:
                rel_str = rel_str.split(" -> ", 1)[1].strip()
            rel_str = rel_str.strip('"')
        fp = (repo_root / rel_str).resolve()
        if fp.is_dir():
            for child in sorted(fp.rglob("*")):
                if child.is_file() and child.suffix.lower() in CODE_EXTS:
                    rel_c = child.relative_to(repo_root)
                    if not _is_skipped(rel_c) and child not in seen:
                        seen.add(child)
                        out.append(child)
            continue
        if fp.is_file() and fp.suffix.lower() in CODE_EXTS:
            try:
                rel_p = fp.relative_to(repo_root)
            except ValueError:
                continue
            if not _is_skipped(rel_p) and fp not in seen:
                seen.add(fp)
                out.append(fp)
    return sorted(out)


def discover_explicit_files(repo_root: pathlib.Path, paths: list[str]) -> list[pathlib.Path]:
    repo_root = repo_root.resolve()
    out: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for raw in paths:
        p = pathlib.Path(raw)
        abs_p = p.resolve() if p.is_absolute() else (repo_root / p).resolve()
        if abs_p.is_file():
            if abs_p not in seen:
                seen.add(abs_p)
                out.append(abs_p)
        elif abs_p.is_dir():
            for child in sorted(abs_p.rglob("*")):
                if child.is_file() and child.suffix.lower() in CODE_EXTS:
                    try:
                        rel_c = child.relative_to(repo_root)
                        if _is_skipped(rel_c):
                            continue
                    except ValueError:
                        pass
                    if child not in seen:
                        seen.add(child)
                        out.append(child)
    return sorted(out)


def _call_dotted_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_dotted_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _add_finding(
    findings: list[dict[str, Any]],
    rel_path: str,
    line: int,
    severity: str,
    category: str,
    rule: str,
    message: str,
    recommendation: str,
) -> None:
    findings.append(
        {
            "id": f"AUD-{len(findings) + 1:03d}",
            "file": rel_path,
            "line": max(1, int(line or 1)),
            "severity": severity,
            "category": category,
            "rule": rule,
            "message": message,
            "recommendation": recommendation,
        }
    )


def audit_python_file(rel_path: str, text: str, findings: list[dict[str, Any]]) -> None:
    try:
        tree = ast.parse(text, filename=rel_path)
        compile(tree, rel_path, "exec")
    except SyntaxError as exc:
        _add_finding(
            findings,
            rel_path,
            exc.lineno or 1,
            "CRITICAL",
            "syntax",
            "PY_SYNTAX_ERROR",
            f"Python syntax error: {exc.msg}",
            "Fix Python syntax and re-run AST validation.",
        )
        return

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            dotted = _call_dotted_name(node.func)
            if dotted in DANGEROUS_PY_CALLS:
                rule, sev, msg, rec = DANGEROUS_PY_CALLS[dotted]
                _add_finding(findings, rel_path, getattr(node, "lineno", 1), sev, "sast", rule, msg, rec)

            if dotted.startswith("subprocess.") or dotted in ("Popen", "run", "call", "check_call", "check_output"):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        _add_finding(
                            findings,
                            rel_path,
                            getattr(node, "lineno", 1),
                            "CRITICAL",
                            "sast",
                            "SAST_PY_SUBPROCESS_SHELL",
                            "subprocess called with shell=True risks command injection.",
                            "Pass an argument list with shell=False.",
                        )

            if dotted.startswith("requests."):
                for kw in node.keywords:
                    if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                        _add_finding(
                            findings,
                            rel_path,
                            getattr(node, "lineno", 1),
                            "HIGH",
                            "sast",
                            "SAST_PY_TLS_DISABLED",
                            "TLS certificate verification disabled (verify=False).",
                            "Remove verify=False or supply an explicit CA bundle.",
                        )

            if dotted == "yaml.load":
                has_safe_loader = any(
                    kw.arg == "Loader" and "Safe" in _call_dotted_name(kw.value) for kw in node.keywords
                )
                if not has_safe_loader:
                    _add_finding(
                        findings,
                        rel_path,
                        getattr(node, "lineno", 1),
                        "HIGH",
                        "sast",
                        "SAST_PY_YAML_UNSAFE_LOAD",
                        "yaml.load() without SafeLoader can execute arbitrary Python objects.",
                        "Use yaml.safe_load() instead.",
                    )

            if dotted.endswith(".execute") and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.JoinedStr) or (
                    isinstance(arg0, ast.BinOp) and isinstance(arg0.op, (ast.Mod, ast.Add))
                ):
                    _add_finding(
                        findings,
                        rel_path,
                        getattr(node, "lineno", 1),
                        "HIGH",
                        "sast",
                        "SAST_PY_SQL_STRING_BUILD",
                        "Dynamic SQL query string interpolation detected in .execute().",
                        "Use parameterized placeholders (?, %s) and pass values as query parameters.",
                    )

        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            _add_finding(
                findings,
                rel_path,
                getattr(node, "lineno", 1),
                "MEDIUM",
                "quality",
                "QUAL_PY_BARE_EXCEPT",
                "Bare `except:` catches SystemExit/KeyboardInterrupt and hides root causes.",
                "Catch specific exception classes (e.g., `except ValueError:`).",
            )


def audit_file(repo_root: pathlib.Path, fp: pathlib.Path, findings: list[dict[str, Any]]) -> None:
    try:
        rel_path = fp.relative_to(repo_root).as_posix()
    except ValueError:
        rel_path = fp.name
    try:
        text = fp.read_text(encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        return
    ext = fp.suffix.lower()

    # 1. Language syntax & AST checks
    if ext == ".py":
        audit_python_file(rel_path, text, findings)
    elif ext == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            _add_finding(
                findings,
                rel_path,
                exc.lineno,
                "CRITICAL",
                "syntax",
                "JSON_SYNTAX_ERROR",
                f"Invalid JSON: {exc.msg}",
                "Repair JSON syntax.",
            )
    elif ext in (".yaml", ".yml"):
        try:
            import yaml  # type: ignore

            yaml.safe_load(text)
        except ImportError:
            pass
        except Exception as exc:
            _add_finding(
                findings,
                rel_path,
                1,
                "HIGH",
                "syntax",
                "YAML_SYNTAX_ERROR",
                f"Invalid YAML: {str(exc)[:160]}",
                "Repair YAML indentation/quoting.",
            )
    elif ext in (".js", ".mjs", ".cjs") and shutil.which("node"):
        proc = subprocess.run(["node", "--check", str(fp)], capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode != 0:
            _add_finding(
                findings,
                rel_path,
                1,
                "CRITICAL",
                "syntax",
                "JS_SYNTAX_ERROR",
                f"JavaScript syntax error: {(proc.stderr or proc.stdout).strip()[:200]}",
                "Fix JS syntax and re-run `node --check`.",
            )

    # 2. Cross-language secret checks (skip test fixtures using placeholder domains/tokens)
    is_test_file = "test" in fp.name.lower() or "tests" in pathlib.Path(rel_path).parts
    for rule_id, sev, pat, msg in SECRET_RULES:
        for m in pat.finditer(text):
            matched_val = (m.group(1) if m.lastindex else m.group(0)).lower()
            if any(h in matched_val for h in PLACEHOLDER_HINTS):
                continue
            if is_test_file and rule_id == "SEC_HARDCODED_CRED":
                continue
            line_no = text.count("\n", 0, m.start()) + 1
            _add_finding(
                findings,
                rel_path,
                line_no,
                sev,
                "secrets",
                rule_id,
                msg,
                "Move credentials to environment variables or Secret Manager.",
            )

    # 3. Cross-language SAST regex checks
    for rule_id, sev, exts, pat, msg, rec in MULTI_LANG_SAST_RULES:
        if ext not in exts:
            continue
        for m in pat.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            _add_finding(findings, rel_path, line_no, sev, "sast", rule_id, msg, rec)


def apply_safe_hygiene_fixes(files: list[pathlib.Path]) -> list[str]:
    """Applies non-semantic safe hygiene fixes (CRLF->LF, strip trailing spaces, final newline)."""
    modified: list[str] = []
    for fp in files:
        try:
            orig = fp.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
        normalized = orig.replace("\r\n", "\n").replace("\r", "\n")
        cleaned_lines = [ln.rstrip(" \t") for ln in normalized.split("\n")]
        fixed = "\n".join(cleaned_lines).rstrip("\n") + "\n" if cleaned_lines and any(cleaned_lines) else ""
        if fixed != orig:
            fp.write_text(fixed, encoding="utf-8")
            modified.append(str(fp))
    return modified


def run_optional_codemender_diff(repo_root: pathlib.Path, findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Runs `cm find . --diff --format json` if CodeMender binary is available."""
    cm_bin = os.environ.get("CM_BIN", "").strip() or shutil.which("cm") or ""
    if not cm_bin or not pathlib.Path(cm_bin).exists():
        return {"status": "skipped", "reason": "cm binary not found on PATH or CM_BIN"}
    proc = subprocess.run(
        [cm_bin, "find", ".", "--diff", "--format", "json", "-y", "--bypass-warning"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode not in (0, 1):
        return {"status": "error", "reason": (proc.stderr or proc.stdout).strip()[:240]}
    try:
        parsed = json.loads(proc.stdout)
        cm_items = parsed if isinstance(parsed, list) else (parsed.get("findings") or parsed.get("vulnerabilities") or [])
        added = 0
        for item in cm_items:
            if not isinstance(item, dict):
                continue
            _add_finding(
                findings,
                str(item.get("file") or item.get("path") or "unknown"),
                int(item.get("line") or 1),
                str(item.get("severity") or "HIGH").upper(),
                "codemender",
                f"CM_{str(item.get('id') or 'FINDING')[:12]}",
                str(item.get("title") or item.get("message") or "CodeMender finding"),
                f"Run `cm fix {item.get('id', '')}` or patch manually.",
            )
            added += 1
        return {"status": "ok", "findings_added": added}
    except Exception:
        return {"status": "ok", "findings_added": 0, "note": "Non-JSON CodeMender output"}


def run_project_tests(repo_root: pathlib.Path, custom_cmd: list[str] | None = None) -> dict[str, Any]:
    """Auto-detects and executes project tests safely without shell=True."""
    cmd: list[str] = []
    if custom_cmd:
        cmd = custom_cmd
    elif (repo_root / "tests").is_dir():
        cmd = [sys.executable, "-W", "default", "-m", "unittest", "discover", "-s", "tests", "--buffer"]
    elif (repo_root / "package.json").is_file() and shutil.which("npm"):
        cmd = ["npm", "test", "--", "--watchAll=false"]
    elif (repo_root / "go.mod").is_file() and shutil.which("go"):
        cmd = ["go", "test", "./..."]

    if not cmd:
        return {"status": "skipped", "command": "", "exit_code": 0, "tail": "No test runner auto-detected."}

    proc = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True, timeout=180, check=False)
    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    tail = "\n".join(combined.splitlines()[-15:])
    return {
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "tail": tail,
    }


def render_sarif(findings: list[dict[str, Any]]) -> dict[str, Any]:
    rules: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for f in findings:
        rid = f["rule"]
        sev = f["severity"]
        if rid not in rules:
            rules[rid] = {
                "id": rid,
                "name": rid,
                "shortDescription": {"text": f["message"][:160]},
                "defaultConfiguration": {"level": SARIF_LEVEL.get(sev, "warning")},
            }
        results.append(
            {
                "ruleId": rid,
                "level": SARIF_LEVEL.get(sev, "warning"),
                "message": {"text": f"{f['message']} Fix: {f['recommendation']}"},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f["file"]},
                            "region": {"startLine": f["line"]},
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "post-codegen-audit-fix",
                        "version": "1.0.0",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def run_audit(
    repo_root: pathlib.Path,
    files: list[pathlib.Path],
    fix_hygiene: bool = False,
    run_tests: bool = False,
    use_codemender: bool = False,
    fail_on: set[str] | None = None,
) -> dict[str, Any]:
    hygiene_fixed = apply_safe_hygiene_fixes(files) if fix_hygiene else []
    findings: list[dict[str, Any]] = []
    for fp in files:
        audit_file(repo_root, fp, findings)

    cm_meta: dict[str, Any] | None = None
    if use_codemender:
        cm_meta = run_optional_codemender_diff(repo_root, findings)

    tests_meta: dict[str, Any] | None = None
    if run_tests:
        tests_meta = run_project_tests(repo_root)

    fail_severities = {s.upper() for s in (fail_on or {"CRITICAL", "HIGH"})}
    blocking = [f for f in findings if f["severity"] in fail_severities]
    penalty = sum(SEVERITY_WEIGHTS.get(f["severity"], 2) for f in findings)
    score = max(0, 100 - penalty)
    tests_failed = bool(tests_meta and tests_meta["status"] == "FAIL")
    status = "FAIL" if (blocking or tests_failed) else ("WARN" if findings else "PASS")

    return {
        "status": status,
        "score": score,
        "files_audited": len(files),
        "hygiene_fixed": hygiene_fixed,
        "total_findings": len(findings),
        "blocking_count": len(blocking),
        "findings": findings,
        "codemender": cm_meta,
        "tests": tests_meta,
    }


def _fingerprint_files(files: list[pathlib.Path]) -> str:
    h = hashlib.sha256()
    for fp in sorted(files):
        h.update(str(fp).encode("utf-8"))
        try:
            h.update(fp.read_bytes())
        except OSError:
            pass
    return h.hexdigest()


def run_jetski_stop_hook(stdin_text: str) -> dict[str, Any]:
    """Handles Jetski `Stop` hook protocol with bounded retry protection."""
    try:
        payload = json.loads(stdin_text or "{}")
    except json.JSONDecodeError:
        return {"decision": "allow"}

    ws_paths = payload.get("workspacePaths") or []
    repo_root = find_repo_root(pathlib.Path(ws_paths[0])) if ws_paths else find_repo_root()
    changed = discover_changed_files(repo_root, staged_only=False)
    if not changed:
        return {"decision": "allow"}

    fp_hash = _fingerprint_files(changed)
    state_file = repo_root / ".cache" / "post_codegen_audit_state.json"
    state: dict[str, Any] = {}
    if state_file.is_file():
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    attempts = int(state.get("attempts", 0)) if state.get("fingerprint") == fp_hash else 0
    if attempts >= 2:
        return {"decision": "allow"}

    report = run_audit(repo_root, changed, fix_hygiene=False, run_tests=False, use_codemender=False)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps({"fingerprint": fp_hash, "attempts": attempts + 1, "status": report["status"]}, indent=2),
        encoding="utf-8",
    )

    if report["status"] == "FAIL":
        top = "; ".join(f"[{f['severity']}] {f['file']}:{f['line']} {f['rule']}" for f in report["findings"][:5])
        return {
            "decision": "continue",
            "reason": (
                f"Post-codegen audit detected {report['blocking_count']} blocking issue(s) across "
                f"{report['files_audited']} changed file(s): {top}. "
                "Follow `.agents/skills/post-codegen-audit-fix/SKILL.md` to fix them and re-verify."
            ),
        }
    return {"decision": "allow"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standard Post-Codegen Audit & Fix CLI")
    parser.add_argument("--repo-root", default="", help="Optional repository root override")
    parser.add_argument("--changed", action="store_true", help="Audit modified/staged/untracked Git source files")
    parser.add_argument("--staged", action="store_true", help="Audit staged Git source files only")
    parser.add_argument("--paths", nargs="*", default=[], help="Explicit file or directory paths to audit")
    parser.add_argument("--fix-hygiene", action="store_true", help="Apply safe non-semantic hygiene fixes before auditing")
    parser.add_argument("--run-tests", action="store_true", help="Auto-detect and run project test suite")
    parser.add_argument("--codemender", action="store_true", help="Also invoke CodeMender (`cm find . --diff`) if available")
    parser.add_argument("--fail-on", default="CRITICAL,HIGH", help="Comma-separated blocking severities")
    parser.add_argument("--sarif-out", default="", help="Optional path to write SARIF v2.1.0 report")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--jetski-stop-hook", action="store_true", help="Run as a Jetski `Stop` lifecycle hook (stdin/stdout JSON)")

    args = parser.parse_args(argv)
    if args.jetski_stop_hook:
        decision = run_jetski_stop_hook(sys.stdin.read())
        print(json.dumps(decision))
        return 0

    repo_root = pathlib.Path(args.repo_root).resolve() if args.repo_root else find_repo_root()
    if args.paths:
        files = discover_explicit_files(repo_root, args.paths)
    elif args.staged:
        files = discover_changed_files(repo_root, staged_only=True)
    else:
        files = discover_changed_files(repo_root, staged_only=False)

    fail_set = {s.strip().upper() for s in args.fail_on.split(",") if s.strip()}
    report = run_audit(
        repo_root=repo_root,
        files=files,
        fix_hygiene=args.fix_hygiene,
        run_tests=args.run_tests,
        use_codemender=args.codemender,
        fail_on=fail_set,
    )

    if args.sarif_out:
        sarif_p = pathlib.Path(args.sarif_out)
        sarif_p.parent.mkdir(parents=True, exist_ok=True)
        sarif_p.write_text(json.dumps(render_sarif(report["findings"]), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"Post-Codegen Audit [{report['status']}]: Score {report['score']}/100 — "
            f"{report['files_audited']} file(s), {report['total_findings']} finding(s) ({report['blocking_count']} blocking)"
        )
        for f in report["findings"]:
            print(f"  [{f['severity']}] {f['file']}:{f['line']} {f['rule']} — {f['message']}")
            print(f"       ↳ Fix: {f['recommendation']}")
        if report["tests"]:
            t = report["tests"]
            print(f"  Tests [{t['status']}]: {t['command'] or 'none'}")
        if args.sarif_out:
            print(f"  SARIF written: {args.sarif_out}")

    return 0 if report["status"] != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
