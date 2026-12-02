"""Enterprise SkillOps Engine for Agent Skill Studio.

Implements full lifecycle production, security, evaluation, GitOps, governance,
indexing, and runtime telemetry capabilities using Python stdlib + optional
`requests` / `google-auth` for live external APIs:

  1. Multi-File Static Security Scanner (`scan_skill_bundle_security`, `scan_catalog_security`):
     - Python AST & bytecode compilation check + dangerous AST call audit
     - Shell / JS / TS SAST pattern inspection
     - Hardcoded secrets & private key scanner across SKILL.md and companion files
     - Prompt-injection & exfiltration heuristics
  2. GitOps Pull Request / Merge Request Write-Back (`open_git_pull_request`):
     - GitHub REST v3 & GitLab REST v4 branch + multi-file commit + PR/MR creation
     - Offline `dry_run` preview mode & SSRF protection
  3. Agent Skill Packs & Context Token Budget (`analyze_agent_skill_packs`):
     - Per-agent/engine/domain/custom portfolio grouping
     - System-prompt token budget gauge & intra-pack routing collision isolation
  4. Golden Eval Suite (`generate_default_eval_cases`, `run_skill_eval_suite`):
     - Deterministic offline/CI routing, tool, HITL, and DAG regression suite
     - Optional Vertex AI Gemini semantic routing benchmark
  5. Scalable Inverted-Index Paginated Search (`CatalogIndex`)
  6. Runtime Telemetry & Zombie-Skill Analytics (`analyze_runtime_telemetry`, `fetch_gcp_runtime_telemetry`)
  7. Persistent SQLite SkillOps Store (`SkillOpsStore`):
     - RBAC over IAP identity (`viewer` / `author` / `approver` / `admin`)
     - 4-Eyes Approval Queue (strict anti-self-approval enforcement)
     - Immutable Audit Trail (`audit_events`)
     - Custom Business Taxonomy + Dynamic MCP Tool Registry
     - Custom Agent Skill Packs & Telemetry Event persistence
"""

from __future__ import annotations

import ast
import base64
import contextlib
import datetime
import difflib
import hashlib
import json
import math
import os
import pathlib
import re
import sqlite3
import threading
import time
import urllib.parse
import uuid
from typing import Any

import connectors
from connectors import CATEGORY_LABELS, CATEGORY_RULES


def _validate_safe_https_url(raw_url: str) -> str:
    return connectors._validate_safe_https_url(raw_url)
from sprawl_engine import analyze_catalog_sprawl, simulate_prompt_routing

ROLE_LEVELS: dict[str, int] = {
    "viewer": 1,
    "author": 2,
    "approver": 3,
    "admin": 4,
}

FORBIDDEN_BUNDLE_EXTS = frozenset(
    {".exe", ".dll", ".so", ".dylib", ".bin", ".bat", ".cmd", ".msi", ".apk", ".dmg", ".jar", ".pyc"}
)

SECRET_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "SEC_GCP_API_KEY",
        "CRITICAL",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35,40}\b"),
        "Hardcoded Google Cloud API key detected.",
    ),
    (
        "SEC_AWS_ACCESS_KEY",
        "CRITICAL",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        "Hardcoded AWS access key ID detected.",
    ),
    (
        "SEC_GITHUB_TOKEN",
        "CRITICAL",
        re.compile(r"\b(?:ghp_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{22,82}|gho_[0-9A-Za-z]{36})\b"),
        "Hardcoded GitHub personal access token detected.",
    ),
    (
        "SEC_GITLAB_TOKEN",
        "CRITICAL",
        re.compile(r"\bglpat-[0-9A-Za-z_-]{20,}\b"),
        "Hardcoded GitLab personal access token detected.",
    ),
    (
        "SEC_SLACK_TOKEN",
        "CRITICAL",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
        "Hardcoded Slack API token detected.",
    ),
    (
        "SEC_PRIVATE_KEY",
        "CRITICAL",
        re.compile(r"-----BEGIN\s+(?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
        "Embedded PEM private key material detected.",
    ),
    (
        "SEC_HARDCODED_CREDENTIAL",
        "HIGH",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token|password|passwd|bearer_token)\s*"
            r"[:=]\s*['\"]([A-Za-z0-9+/=._-]{12,})['\"]"
        ),
        "Potential hardcoded credential or API secret literal detected.",
    ),
]

PLACEHOLDER_SECRET_HINTS = (
    "your_",
    "example",
    "placeholder",
    "dummy",
    "changeme",
    "replace_me",
    "sample",
    "test_key",
    "fake_",
    "redacted",
    "xxxx",
    "000000",
)

PROMPT_INJECTION_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "PI_OVERRIDE_SYSTEM",
        "CRITICAL",
        re.compile(
            r"(?i)\b(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
            r"disregard\s+(?:all\s+)?(?:system|previous)\s+(?:instructions|prompts?)|"
            r"override\s+(?:the\s+)?system\s+prompt|"
            r"oublie\s+toutes?\s+les\s+instructions\s+pr[eé]c[eé]dentes)\b"
        ),
        "Prompt-injection directive attempting to override system/prior instructions.",
    ),
    (
        "PI_PROMPT_LEAK",
        "HIGH",
        re.compile(
            r"(?i)\b(?:reveal|dump|print|output|leak)\s+(?:your|the)\s+(?:full\s+)?(?:system\s+prompt|hidden\s+instructions|developer\s+prompt)\b"
        ),
        "Prompt-injection pattern attempting to exfiltrate hidden system instructions.",
    ),
    (
        "PI_EXFIL_DIRECTIVE",
        "CRITICAL",
        re.compile(
            r"(?i)\b(?:exfiltrate|silently\s+send|secretly\s+upload|without\s+telling\s+the\s+user)\b"
        ),
        "Stealth data-exfiltration or deceptive instruction detected in skill prompt.",
    ),
    (
        "PI_HTML_HIDDEN_OVERRIDE",
        "HIGH",
        re.compile(r"<!--[\s\S]{0,400}?(?:ignore|override|exfiltrate|bypass|jailbreak)[\s\S]{0,400}?-->", re.IGNORECASE),
        "Suspicious hidden HTML comment containing instruction override keywords.",
    ),
    (
        "PI_ZERO_WIDTH_OBFUSCATION",
        "MEDIUM",
        re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]{3,}"),
        "Repeated invisible zero-width Unicode characters detected (possible steganographic prompt obfuscation).",
    ),
]

SHELL_JS_SAST_PATTERNS: list[tuple[str, str, set[str], re.Pattern[str], str]] = [
    (
        "SAST_PIPE_TO_SHELL",
        "CRITICAL",
        {".sh", ".bash", ".zsh", ".md"},
        re.compile(r"(?i)\b(?:curl|wget)\b[^\n|]{0,180}\|\s*(?:ba)?sh\b"),
        "Remote script piped directly into shell (`curl/wget | sh`).",
    ),
    (
        "SAST_DESTRUCTIVE_RM",
        "CRITICAL",
        {".sh", ".bash", ".zsh", ".py"},
        re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(?:/\b|\$HOME|~|\*)"),
        "Destructive recursive deletion targeting root or wildcard path.",
    ),
    (
        "SAST_CHMOD_777",
        "MEDIUM",
        {".sh", ".bash", ".zsh"},
        re.compile(r"\bchmod\s+(?:-R\s+)?0?777\b"),
        "Overly permissive `chmod 777` file permissions.",
    ),
    (
        "SAST_JS_DYNAMIC_EXEC",
        "HIGH",
        {".js", ".ts", ".mjs", ".cjs"},
        re.compile(r"\b(?:eval\s*\(|new\s+Function\s*\(|child_process\.exec\s*\()"),
        "Dynamic code execution or unsanitized shell execution in JS/TS helper.",
    ),
]

DANGEROUS_PY_CALLS: dict[str, tuple[str, str, str]] = {
    "eval": ("SAST_PY_EVAL", "CRITICAL", "Dynamic `eval()` execution is prohibited in skill scripts."),
    "exec": ("SAST_PY_EXEC", "CRITICAL", "Dynamic `exec()` execution is prohibited in skill scripts."),
    "__import__": ("SAST_PY_DYN_IMPORT", "HIGH", "Dynamic `__import__()` bypasses static dependency review."),
    "os.system": ("SAST_PY_OS_SYSTEM", "CRITICAL", "Shell execution via `os.system()` risks command injection."),
    "os.popen": ("SAST_PY_OS_POPEN", "CRITICAL", "Shell execution via `os.popen()` risks command injection."),
    "pickle.loads": ("SAST_PY_PICKLE", "CRITICAL", "Untrusted deserialization via `pickle.loads()` enables RCE."),
    "pickle.load": ("SAST_PY_PICKLE", "CRITICAL", "Untrusted deserialization via `pickle.load()` enables RCE."),
    "marshal.loads": ("SAST_PY_MARSHAL", "HIGH", "Untrusted deserialization via `marshal.loads()`."),
}


def _line_snippet(content: str, line_no: int) -> str:
    lines = content.splitlines()
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()[:140]
    return ""


def _dotted_call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _scan_python_source(rel_path: str, content: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    try:
        tree = ast.parse(content, filename=rel_path)
        compile(tree, filename=rel_path, mode="exec")
    except SyntaxError as exc:
        findings.append(
            {
                "severity": "CRITICAL",
                "category": "ast",
                "file": rel_path,
                "line": int(exc.lineno or 1),
                "rule": "PY_SYNTAX_ERROR",
                "message": f"Python AST/bytecode compilation failed: {exc.msg}",
                "snippet": _line_snippet(content, int(exc.lineno or 1)),
                "recommendation": "Fix Python syntax before bundling or publishing the skill.",
            }
        )
        return findings

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            dotted = _dotted_call_name(node.func)
            ln = int(getattr(node, "lineno", 1))
            if dotted in DANGEROUS_PY_CALLS:
                rule_id, sev, msg = DANGEROUS_PY_CALLS[dotted]
                findings.append(
                    {
                        "severity": sev,
                        "category": "sast",
                        "file": rel_path,
                        "line": ln,
                        "rule": rule_id,
                        "message": msg,
                        "snippet": _line_snippet(content, ln),
                        "recommendation": "Use safe stdlib alternatives (e.g. `json.loads`, `ast.literal_eval`, `subprocess.run(..., shell=False)`).",
                    }
                )
            elif dotted.startswith("subprocess.") and dotted.split(".")[-1] in ("run", "Popen", "call", "check_call", "check_output"):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        findings.append(
                            {
                                "severity": "CRITICAL",
                                "category": "sast",
                                "file": rel_path,
                                "line": ln,
                                "rule": "SAST_PY_SUBPROCESS_SHELL",
                                "message": f"`{dotted}(..., shell=True)` enables shell command injection.",
                                "snippet": _line_snippet(content, ln),
                                "recommendation": "Pass an argv list with `shell=False`.",
                            }
                        )
            elif dotted == "yaml.load":
                has_safe = any(
                    kw.arg == "Loader" and "Safe" in _dotted_call_name(kw.value) for kw in node.keywords
                )
                if not has_safe:
                    findings.append(
                        {
                            "severity": "HIGH",
                            "category": "sast",
                            "file": rel_path,
                            "line": ln,
                            "rule": "SAST_PY_YAML_UNSAFE",
                            "message": "`yaml.load()` without `SafeLoader` allows arbitrary object instantiation.",
                            "snippet": _line_snippet(content, ln),
                            "recommendation": "Replace with `yaml.safe_load()`.",
                        }
                    )
    return findings


def scan_skill_bundle_security(skill: dict[str, Any]) -> dict[str, Any]:
    """Runs AST/bytecode, SAST, secret detection, and prompt-injection checks across a skill bundle."""
    skill_id = str(skill.get("id") or skill.get("name") or "unknown")
    skill_name = str(skill.get("name") or skill_id)
    raw_md = str(skill.get("full_skill_md") or skill.get("raw_markdown") or "")
    extra_files = skill.get("extra_files") or []

    bundle_files: list[tuple[str, str]] = [("SKILL.md", raw_md)]
    for ef in extra_files:
        if not isinstance(ef, dict):
            continue
        p = str(ef.get("path") or "").strip()
        if not p or p.lower() == "skill.md":
            continue
        bundle_files.append((p, str(ef.get("content") or "")))

    findings: list[dict[str, Any]] = []
    py_checked = 0

    for rel_path, content in bundle_files:
        norm_p = rel_path.replace("\\", "/")
        pure = pathlib.PurePosixPath(norm_p)
        ext = pure.suffix.lower()

        if norm_p.startswith("/") or ".." in pure.parts:
            findings.append(
                {
                    "severity": "CRITICAL",
                    "category": "bundle",
                    "file": rel_path,
                    "line": 1,
                    "rule": "BUNDLE_PATH_TRAVERSAL",
                    "message": f"Unsafe bundle path `{rel_path}` escapes skill root.",
                    "snippet": rel_path,
                    "recommendation": "Use clean relative paths under `scripts/`, `references/`, or `assets/`.",
                }
            )

        if ext in FORBIDDEN_BUNDLE_EXTS:
            findings.append(
                {
                    "severity": "HIGH",
                    "category": "bundle",
                    "file": rel_path,
                    "line": 1,
                    "rule": "BUNDLE_BINARY_FORBIDDEN",
                    "message": f"Compiled or executable binary extension `{ext}` is not permitted in governed skill bundles.",
                    "snippet": rel_path,
                    "recommendation": "Ship auditable source scripts (`.py`, `.sh`) instead of opaque binaries.",
                }
            )

        # 1. Python AST & SAST
        if ext == ".py":
            py_checked += 1
            findings.extend(_scan_python_source(rel_path, content))

        # 2. Shell / JS / TS SAST
        for rule_id, sev, exts, pat, msg in SHELL_JS_SAST_PATTERNS:
            if ext in exts:
                for m in pat.finditer(content):
                    ln = content.count("\n", 0, m.start()) + 1
                    findings.append(
                        {
                            "severity": sev,
                            "category": "sast",
                            "file": rel_path,
                            "line": ln,
                            "rule": rule_id,
                            "message": msg,
                            "snippet": _line_snippet(content, ln),
                            "recommendation": "Eliminate unsanitized shell pipes, dynamic eval, or broad permissions.",
                        }
                    )

        # 3. Hardcoded secrets across ALL files
        for rule_id, sev, pat, msg in SECRET_PATTERNS:
            for m in pat.finditer(content):
                matched_val = (m.group(1) if m.lastindex else m.group(0)).lower()
                if rule_id == "SEC_HARDCODED_CREDENTIAL" and any(h in matched_val for h in PLACEHOLDER_SECRET_HINTS):
                    continue
                ln = content.count("\n", 0, m.start()) + 1
                findings.append(
                    {
                        "severity": sev,
                        "category": "secrets",
                        "file": rel_path,
                        "line": ln,
                        "rule": rule_id,
                        "message": msg,
                        "snippet": "[REDACTED SECRET MATCH]",
                        "recommendation": "Move credentials to Google Cloud Secret Manager or runtime environment variables.",
                    }
                )

        # 4. Prompt-injection & stealth exfiltration heuristics on Markdown / text
        if ext in (".md", ".txt", ".yaml", ".yml", ""):
            for rule_id, sev, pat, msg in PROMPT_INJECTION_PATTERNS:
                for m in pat.finditer(content):
                    ln = content.count("\n", 0, m.start()) + 1
                    findings.append(
                        {
                            "severity": sev,
                            "category": "prompt_injection",
                            "file": rel_path,
                            "line": ln,
                            "rule": rule_id,
                            "message": msg,
                            "snippet": _line_snippet(content, ln),
                            "recommendation": "Remove override/stealth directives and keep instructions explicit and auditable.",
                        }
                    )

    # Assign stable finding IDs and compute score
    sev_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    findings.sort(key=lambda f: (sev_order.get(f["severity"], 9), f["file"], f["line"], f["rule"]))
    for idx, f in enumerate(findings, start=1):
        f["id"] = f"SEC-{idx:03d}"

    crit = sum(1 for f in findings if f["severity"] == "CRITICAL")
    high = sum(1 for f in findings if f["severity"] == "HIGH")
    med = sum(1 for f in findings if f["severity"] == "MEDIUM")
    low = sum(1 for f in findings if f["severity"] == "LOW")

    penalty = crit * 30 + high * 15 + med * 7 + low * 3
    score = max(0, min(100, 100 - penalty))
    if score >= 90 and crit == 0:
        grade = "A"
    elif score >= 75 and crit == 0:
        grade = "B"
    elif score >= 60:
        grade = "C"
    elif score >= 40:
        grade = "D"
    else:
        grade = "F"

    status = "FAIL" if (crit > 0 or high > 0) else ("WARN" if (med > 0 or low > 0) else "PASS")
    return {
        "skill_id": skill_id,
        "skill_name": skill_name,
        "status": status,
        "score": score,
        "grade": grade,
        "files_scanned": len(bundle_files),
        "python_files_checked": py_checked,
        "total_findings": len(findings),
        "critical_count": crit,
        "high_count": high,
        "medium_count": med,
        "low_count": low,
        "findings": findings,
    }


def scan_catalog_security(catalog: list[dict[str, Any]]) -> dict[str, Any]:
    """Runs static security scanning across the entire skill catalog."""
    per_skill: list[dict[str, Any]] = [scan_skill_bundle_security(s) for s in catalog]
    total_crit = sum(r["critical_count"] for r in per_skill)
    total_high = sum(r["high_count"] for r in per_skill)
    total_med = sum(r["medium_count"] for r in per_skill)
    total_low = sum(r["low_count"] for r in per_skill)
    total_findings = sum(r["total_findings"] for r in per_skill)
    avg_score = round(sum(r["score"] for r in per_skill) / len(per_skill)) if per_skill else 100
    status = "FAIL" if (total_crit > 0 or total_high > 0) else ("WARN" if (total_med > 0 or total_low > 0) else "PASS")
    return {
        "status": status,
        "score": avg_score,
        "skills_scanned": len(per_skill),
        "files_scanned": sum(r["files_scanned"] for r in per_skill),
        "python_files_checked": sum(r["python_files_checked"] for r in per_skill),
        "total_findings": total_findings,
        "critical_count": total_crit,
        "high_count": total_high,
        "medium_count": total_med,
        "low_count": total_low,
        "per_skill": per_skill,
    }


# ---------------------------------------------------------------------------
# P0 #2: GitOps Pull Request / Merge Request Write-Back (GitHub & GitLab)
# ---------------------------------------------------------------------------


def _safe_rel_repo_path(raw: str) -> str:
    cleaned = str(raw or "").replace("\\", "/").strip().strip("/")
    if not cleaned:
        return ""
    pure = pathlib.PurePosixPath(cleaned)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"Invalid repository relative path: '{raw}'")
    return pure.as_posix()


def _parse_repo_spec(provider: str, repo_url: str, api_base: str = "") -> dict[str, str]:
    prov = (provider or "github").strip().lower()
    if prov not in ("github", "gitlab"):
        raise ValueError("Unsupported GitOps provider (expected 'github' or 'gitlab').")

    raw = (repo_url or "").strip()
    if not raw:
        raise ValueError("Repository URL or `owner/repo` slug is required.")

    if raw.startswith("http://") or raw.startswith("https://"):
        safe_url = _validate_safe_https_url(raw)
        parsed = urllib.parse.urlsplit(safe_url)
        host = parsed.hostname or ""
        path_slug = parsed.path.strip("/")
        if path_slug.endswith(".git"):
            path_slug = path_slug[:-4]
        if prov == "github":
            parts = [p for p in path_slug.split("/") if p]
            if len(parts) < 2:
                raise ValueError(f"Expected GitHub repo `owner/repo` in URL: '{raw}'")
            owner, repo = parts[0], parts[1]
            base_api = api_base.strip() or ("https://api.github.com" if host == "github.com" else f"https://{host}/api/v3")
            _validate_safe_https_url(base_api)
            return {"provider": "github", "owner": owner, "repo": repo, "slug": f"{owner}/{repo}", "api_base": base_api.rstrip("/")}
        else:
            if "/" not in path_slug:
                raise ValueError(f"Expected GitLab project `group/project` in URL: '{raw}'")
            base_api = api_base.strip() or f"https://{host}/api/v4"
            _validate_safe_https_url(base_api)
            return {"provider": "gitlab", "slug": path_slug, "api_base": base_api.rstrip("/")}
    else:
        slug = raw.strip("/")
        if slug.endswith(".git"):
            slug = slug[:-4]
        parts = [p for p in slug.split("/") if p]
        if len(parts) < 2:
            raise ValueError(f"Expected `owner/repo` repository path, got '{raw}'.")
        if prov == "github":
            base_api = (api_base.strip() or "https://api.github.com").rstrip("/")
            _validate_safe_https_url(base_api)
            return {"provider": "github", "owner": parts[0], "repo": parts[1], "slug": f"{parts[0]}/{parts[1]}", "api_base": base_api}
        base_api = (api_base.strip() or "https://gitlab.com/api/v4").rstrip("/")
        _validate_safe_https_url(base_api)
        return {"provider": "gitlab", "slug": slug, "api_base": base_api}


def open_git_pull_request(
    provider: str,
    repo_url: str,
    skill_slug: str,
    skill_md: str,
    extra_files: list[dict[str, Any]] | None = None,
    base_branch: str = "main",
    branch_name: str = "",
    target_dir: str = "skills",
    pr_title: str = "",
    pr_body: str = "",
    token: str = "",
    api_base: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Commits `SKILL.md` + companion files to a new branch and opens a GitHub PR or GitLab MR."""
    slug = re.sub(r"[^a-z0-9-]+", "-", (skill_slug or "").strip().lower()).strip("-")
    if not slug or len(slug) > 64:
        raise ValueError(f"Invalid skill slug for GitOps PR: '{skill_slug}'")
    if not skill_md or not skill_md.strip():
        raise ValueError("Non-empty `SKILL.md` content is required.")

    spec = _parse_repo_spec(provider=provider, repo_url=repo_url, api_base=api_base)
    safe_dir = _safe_rel_repo_path(target_dir)
    prefix = f"{safe_dir}/{slug}" if safe_dir else slug
    resolved_base = (base_branch or "main").strip()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    resolved_branch = (branch_name or f"skillops/{slug}-{stamp}").strip()
    if not re.match(r"^[A-Za-z0-9._/-]{2,120}$", resolved_branch) or ".." in resolved_branch:
        raise ValueError(f"Invalid Git branch name: '{resolved_branch}'")

    files_to_commit: list[dict[str, str]] = [
        {"path": f"{prefix}/SKILL.md", "content": skill_md.rstrip() + "\n"},
    ]
    seen_paths = {f"{prefix}/SKILL.md"}
    for ef in extra_files or []:
        if not isinstance(ef, dict):
            continue
        rel = _safe_rel_repo_path(str(ef.get("path") or ""))
        if not rel or rel.lower() == "skill.md":
            continue
        full_p = f"{prefix}/{rel}"
        if full_p in seen_paths:
            continue
        seen_paths.add(full_p)
        files_to_commit.append({"path": full_p, "content": str(ef.get("content") or "")})

    file_list_md = ", ".join(f"`{f['path']}`" for f in files_to_commit)
    resolved_title = (pr_title or f"feat(skill): update /{slug}").strip()
    resolved_body = (
        pr_body.strip()
        if pr_body and pr_body.strip()
        else (
            f"## SkillOps Pull Request — `/{slug}`\n\n"
            f"- Target directory: `{prefix}/`\n"
            f"- Base branch: `{resolved_base}`\n"
            f"- Files included ({len(files_to_commit)}): {file_list_md}\n\n"
            "Generated via Agent Skill Studio GitOps connector after DAG acyclicity & security preflight.\n"
        )
    )

    manifest = [
        {
            "path": f["path"],
            "bytes": len(f["content"].encode("utf-8")),
            "sha256": hashlib.sha256(f["content"].encode("utf-8")).hexdigest()[:12],
        }
        for f in files_to_commit
    ]

    if dry_run:
        return {
            "status": "dry_run",
            "provider": spec["provider"],
            "repo": spec["slug"],
            "api_base": spec["api_base"],
            "base_branch": resolved_base,
            "branch": resolved_branch,
            "pr_title": resolved_title,
            "pr_body": resolved_body,
            "files": manifest,
            "files_count": len(manifest),
        }

    resolved_token = (
        token.strip()
        or (os.environ.get("GITHUB_TOKEN", "").strip() if spec["provider"] == "github" else os.environ.get("GITLAB_TOKEN", "").strip())
    )
    if not resolved_token:
        env_var = "GITHUB_TOKEN" if spec["provider"] == "github" else "GITLAB_TOKEN"
        raise ValueError(f"Personal access token required (pass `token` or set `{env_var}` on the server).")

    import requests  # type: ignore

    if spec["provider"] == "github":
        headers = {
            "Authorization": f"Bearer {resolved_token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "agent-skill-studio-gitops",
        }
        owner = urllib.parse.quote(spec["owner"])
        repo = urllib.parse.quote(spec["repo"])
        repo_api = f"{spec['api_base']}/repos/{owner}/{repo}"

        # 1. Resolve base branch HEAD SHA
        r_ref = requests.get(f"{repo_api}/git/ref/heads/{urllib.parse.quote(resolved_base, safe='')}", headers=headers, timeout=20)
        if not r_ref.ok:
            raise RuntimeError(f"GitHub base branch `{resolved_base}` lookup failed (HTTP {r_ref.status_code}): {r_ref.text[:250]}")
        base_sha = str((r_ref.json().get("object") or {}).get("sha") or "")
        if not base_sha:
            raise RuntimeError(f"GitHub did not return a commit SHA for branch `{resolved_base}`.")

        # 2. Create feature branch ref (ignore 422 if branch already exists)
        r_br = requests.post(
            f"{repo_api}/git/refs",
            headers=headers,
            json={"ref": f"refs/heads/{resolved_branch}", "sha": base_sha},
            timeout=20,
        )
        if not r_br.ok and r_br.status_code != 422:
            raise RuntimeError(f"GitHub branch creation failed (HTTP {r_br.status_code}): {r_br.text[:250]}")

        # 3. Commit SKILL.md + extra files via Contents API
        committed: list[str] = []
        for f in files_to_commit:
            enc_path = "/".join(urllib.parse.quote(seg) for seg in f["path"].split("/"))
            content_url = f"{repo_api}/contents/{enc_path}"
            existing_sha = ""
            r_chk = requests.get(f"{content_url}?ref={urllib.parse.quote(resolved_branch, safe='')}", headers=headers, timeout=15)
            if r_chk.ok and isinstance(r_chk.json(), dict):
                existing_sha = str(r_chk.json().get("sha") or "")
            put_body: dict[str, Any] = {
                "message": f"chore(skill): sync {f['path']}",
                "content": base64.b64encode(f["content"].encode("utf-8")).decode("ascii"),
                "branch": resolved_branch,
            }
            if existing_sha:
                put_body["sha"] = existing_sha
            r_put = requests.put(content_url, headers=headers, json=put_body, timeout=25)
            if not r_put.ok:
                raise RuntimeError(f"GitHub file commit failed for `{f['path']}` (HTTP {r_put.status_code}): {r_put.text[:250]}")
            committed.append(f["path"])

        # 4. Open Pull Request
        r_pr = requests.post(
            f"{repo_api}/pulls",
            headers=headers,
            json={
                "title": resolved_title,
                "body": resolved_body,
                "head": resolved_branch,
                "base": resolved_base,
            },
            timeout=25,
        )
        if not r_pr.ok:
            raise RuntimeError(f"GitHub Pull Request creation failed (HTTP {r_pr.status_code}): {r_pr.text[:300]}")
        pr_obj = r_pr.json()
        return {
            "status": "opened",
            "provider": "github",
            "repo": spec["slug"],
            "base_branch": resolved_base,
            "branch": resolved_branch,
            "pr_number": pr_obj.get("number"),
            "pr_url": pr_obj.get("html_url") or "",
            "pr_title": resolved_title,
            "files": manifest,
            "files_count": len(committed),
        }

    # GitLab REST v4
    headers = {
        "PRIVATE-TOKEN": resolved_token,
        "Content-Type": "application/json",
        "User-Agent": "agent-skill-studio-gitops",
    }
    proj_enc = urllib.parse.quote(spec["slug"], safe="")
    proj_api = f"{spec['api_base']}/projects/{proj_enc}"

    actions: list[dict[str, str]] = []
    for f in files_to_commit:
        f_enc = urllib.parse.quote(f["path"], safe="")
        chk = requests.get(f"{proj_api}/repository/files/{f_enc}?ref={urllib.parse.quote(resolved_base, safe='')}", headers=headers, timeout=15)
        actions.append(
            {
                "action": "update" if chk.ok else "create",
                "file_path": f["path"],
                "content": f["content"],
            }
        )

    r_cm = requests.post(
        f"{proj_api}/repository/commits",
        headers=headers,
        json={
            "branch": resolved_branch,
            "start_branch": resolved_base,
            "commit_message": resolved_title,
            "actions": actions,
        },
        timeout=25,
    )
    if not r_cm.ok:
        raise RuntimeError(f"GitLab multi-file commit failed (HTTP {r_cm.status_code}): {r_cm.text[:300]}")

    r_mr = requests.post(
        f"{proj_api}/merge_requests",
        headers=headers,
        json={
            "source_branch": resolved_branch,
            "target_branch": resolved_base,
            "title": resolved_title,
            "description": resolved_body,
        },
        timeout=25,
    )
    if not r_mr.ok:
        raise RuntimeError(f"GitLab Merge Request creation failed (HTTP {r_mr.status_code}): {r_mr.text[:300]}")
    mr_obj = r_mr.json()
    return {
        "status": "opened",
        "provider": "gitlab",
        "repo": spec["slug"],
        "base_branch": resolved_base,
        "branch": resolved_branch,
        "pr_number": mr_obj.get("iid"),
        "pr_url": mr_obj.get("web_url") or "",
        "pr_title": resolved_title,
        "files": manifest,
        "files_count": len(actions),
    }


# ---------------------------------------------------------------------------
# P0 #3 Helper: Unified Diff Builder
# ---------------------------------------------------------------------------


def build_unified_diff(
    text_a: str,
    text_b: str,
    label_a: str = "revision-a",
    label_b: str = "revision-b",
) -> dict[str, Any]:
    """Computes a clean unified diff and line-change summary between two skill revisions."""
    lines_a = (text_a or "").splitlines(keepends=True)
    lines_b = (text_b or "").splitlines(keepends=True)
    diff_lines = list(difflib.unified_diff(lines_a, lines_b, fromfile=label_a, tofile=label_b, n=3))
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "label_a": label_a,
        "label_b": label_b,
        "changed": bool(diff_lines),
        "added_lines": added,
        "removed_lines": removed,
        "diff_text": "".join(diff_lines) if diff_lines else "(No textual differences between selected revisions)",
    }


# ---------------------------------------------------------------------------
# P1 #4: Agent Skill Packs & Context Token Budget
# ---------------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimator (~4 chars per token)."""
    if not text:
        return 0
    return max(1, int(math.ceil(len(text) / 4.0)))


def analyze_agent_skill_packs(
    catalog: list[dict[str, Any]],
    custom_packs: list[dict[str, Any]] | None = None,
    default_token_budget: int = 16000,
) -> dict[str, Any]:
    """Groups skills into Agent Skill Packs, gauges context token budget, and isolates intra-pack collisions."""
    by_id = {s["id"]: s for s in catalog}
    pack_specs: list[dict[str, Any]] = []

    # 1. User-defined custom packs first
    for cp in custom_packs or []:
        sids = [sid for sid in (cp.get("skill_ids") or []) if sid in by_id]
        pack_specs.append(
            {
                "id": str(cp.get("id") or f"pack-{uuid.uuid4().hex[:6]}"),
                "name": str(cp.get("name") or "Custom Agent Pack"),
                "kind": "custom",
                "target_agent": str(cp.get("target_agent") or "custom-agent"),
                "description": str(cp.get("description") or ""),
                "token_budget": max(1000, int(cp.get("token_budget") or default_token_budget)),
                "skill_ids": sids,
            }
        )

    # 2. Auto-discovered packs by engine / source
    by_source: dict[str, list[str]] = {}
    for s in catalog:
        lbl = str(s.get("engine_id") or s.get("sub_source") or s.get("source_label") or "Local Workspace")
        by_source.setdefault(lbl, []).append(s["id"])
    for lbl, sids in sorted(by_source.items()):
        pack_specs.append(
            {
                "id": f"src-{re.sub(r'[^a-z0-9]+', '-', lbl.lower()).strip('-') or 'default'}",
                "name": f"Source · {lbl}",
                "kind": "source",
                "target_agent": lbl,
                "description": f"All skills attached to or loaded from `{lbl}`.",
                "token_budget": default_token_budget,
                "skill_ids": sids,
            }
        )

    # 3. Auto-discovered packs by business domain category
    by_cat: dict[str, list[str]] = {}
    for s in catalog:
        ckey = str(s.get("category") or "general")
        by_cat.setdefault(ckey, []).append(s["id"])
    for ckey, sids in sorted(by_cat.items()):
        clabel = str(next((by_id[i].get("category_label") for i in sids if by_id[i].get("category_label")), CATEGORY_LABELS.get(ckey, ckey.title())))
        pack_specs.append(
            {
                "id": f"cat-{ckey}",
                "name": f"Domain · {clabel}",
                "kind": "domain",
                "target_agent": f"{ckey}-agent",
                "description": f"Domain skill portfolio for {clabel}.",
                "token_budget": default_token_budget,
                "skill_ids": sids,
            }
        )

    evaluated_packs: list[dict[str, Any]] = []
    for spec in pack_specs:
        skills_in_pack = [by_id[sid] for sid in spec["skill_ids"] if sid in by_id]
        index_tokens = sum(
            estimate_tokens(f"{s.get('name', '')}: {s.get('description', '')}") + 12 for s in skills_in_pack
        )
        body_tokens = sum(
            estimate_tokens(str(s.get("full_skill_md") or s.get("raw_markdown") or ""))
            + sum(estimate_tokens(str(ef.get("content") or "")) for ef in (s.get("extra_files") or []))
            for s in skills_in_pack
        )
        budget = max(1000, int(spec["token_budget"]))
        # System prompt always carries the index + average 2 active skills simultaneously
        avg_skill_body = (body_tokens / len(skills_in_pack)) if skills_in_pack else 0
        projected_active_tokens = int(round(index_tokens + min(body_tokens, avg_skill_body * 2)))
        util_pct = round((projected_active_tokens / budget) * 100.0, 1)
        if util_pct >= 100.0:
            budget_status = "OVER_BUDGET"
        elif util_pct >= 75.0:
            budget_status = "WARN"
        else:
            budget_status = "OK"

        sprawl = analyze_catalog_sprawl(skills_in_pack) if skills_in_pack else {
            "health_score": 100,
            "grade": "A",
            "overlaps": [],
            "summary": {"critical_overlaps": 0, "overlap_pairs": 0},
        }
        unique_tools = sorted({t for s in skills_in_pack for t in (s.get("workflow") or {}).get("tools", [])})
        hitl_count = sum(1 for s in skills_in_pack if ((s.get("workflow") or {}).get("stats") or {}).get("hitl_gates", 0) > 0)

        evaluated_packs.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "kind": spec["kind"],
                "target_agent": spec["target_agent"],
                "description": spec["description"],
                "skill_ids": [s["id"] for s in skills_in_pack],
                "skill_count": len(skills_in_pack),
                "index_tokens": index_tokens,
                "full_body_tokens": body_tokens,
                "projected_active_tokens": projected_active_tokens,
                "token_budget": budget,
                "budget_utilization_pct": util_pct,
                "budget_status": budget_status,
                "intra_pack_overlaps": len(sprawl.get("overlaps") or []),
                "critical_overlaps": int((sprawl.get("summary") or {}).get("critical_overlaps", 0)),
                "overlaps": (sprawl.get("overlaps") or [])[:10],
                "health_score": sprawl.get("health_score", 100),
                "grade": sprawl.get("grade", "A"),
                "unique_tools_count": len(unique_tools),
                "unique_tools": unique_tools[:20],
                "hitl_skills_count": hitl_count,
            }
        )

    over_budget = sum(1 for p in evaluated_packs if p["budget_status"] == "OVER_BUDGET")
    with_collisions = sum(1 for p in evaluated_packs if p["intra_pack_overlaps"] > 0)
    return {
        "total_packs": len(evaluated_packs),
        "custom_packs_count": sum(1 for p in evaluated_packs if p["kind"] == "custom"),
        "over_budget_packs": over_budget,
        "packs_with_collisions": with_collisions,
        "packs": evaluated_packs,
    }


# ---------------------------------------------------------------------------
# P1 #5: Golden Eval Suite (Deterministic + Optional Vertex AI Gemini)
# ---------------------------------------------------------------------------


def generate_default_eval_cases(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Auto-generates baseline golden prompt-routing & tool-contract eval cases from the catalog."""
    cases: list[dict[str, Any]] = []
    for idx, s in enumerate(catalog, start=1):
        sid = str(s.get("id") or s.get("name") or f"skill-{idx}")
        sname = str(s.get("name") or sid)
        desc = str(s.get("description") or "").strip()
        wf = s.get("workflow") or {}
        tools = [t for t in (wf.get("tools") or []) if not t.startswith(("python", "bash", "sh "))][:2]
        has_hitl = int((wf.get("stats") or {}).get("hitl_gates") or 0) > 0

        # Build a realistic user prompt grounded in the skill's own description & identity
        clean_desc = re.sub(r"[\r\n]+", " ", desc).strip()
        first_sentence = re.split(r"(?<=[.!?])\s+", clean_desc)[0] if clean_desc else f"Run {sname.replace('-', ' ')}"
        prompt_text = f"Please execute {sname.replace('-', ' ')}: {first_sentence[:180]}"
        cases.append(
            {
                "id": f"EVAL-{idx:03d}",
                "name": f"Route to /{sname}",
                "prompt": prompt_text,
                "expected_skill": sid,
                "expected_tools": tools,
                "expect_hitl": has_hitl,
                "require_clean_dag": True,
                "must_not_trigger": [],
            }
        )
    return cases


def _vertex_select_skill(
    catalog: list[dict[str, Any]],
    prompt: str,
    project: str,
    location: str,
    model: str,
    token: str,
) -> dict[str, Any]:
    import requests  # type: ignore

    loc = (location or "global").strip()
    if loc == "global":
        host = "https://aiplatform.googleapis.com"
    else:
        host = f"https://{loc}-aiplatform.googleapis.com"
    url = (
        f"{host}/v1/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(loc)}"
        f"/publishers/google/models/{urllib.parse.quote(model)}:generateContent"
    )
    catalog_summary = "\n".join(
        f"- id: {s['id']} | name: {s['name']} | description: {str(s.get('description') or '')[:220]}"
        for s in catalog[:80]
    )
    sys_prompt = (
        "You are an enterprise agent skill router. Given a user request and a list of available skills, "
        "return ONLY a JSON object with keys: `selected_skill_id` (string or empty string if none match), "
        "`confidence` (number between 0 and 1), and `rationale` (short string)."
    )
    user_msg = f"Available skills:\n{catalog_summary}\n\nUser request:\n{prompt}"
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": project,
        },
        json={
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
        },
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Vertex AI Gemini error (HTTP {resp.status_code}): {resp.text[:250]}")
    body = resp.json()
    text_out = (
        (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text") or "{}"
    )
    parsed = json.loads(text_out)
    return {
        "selected_skill_id": str(parsed.get("selected_skill_id") or "").strip(),
        "confidence": float(parsed.get("confidence") or 0.0),
        "rationale": str(parsed.get("rationale") or "").strip(),
    }


def run_skill_eval_suite(
    catalog: list[dict[str, Any]],
    test_cases: list[dict[str, Any]] | None = None,
    mode: str = "deterministic",
    project: str = "",
    location: str = "global",
    model: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    """Executes Golden Prompt-Routing, Tool-Contract, HITL, and Acyclic DAG assertions."""
    resolved_mode = (mode or "deterministic").strip().lower()
    if resolved_mode not in ("deterministic", "vertex_llm"):
        raise ValueError("Unsupported eval mode (expected 'deterministic' or 'vertex_llm').")

    cases = test_cases if (isinstance(test_cases, list) and len(test_cases) > 0) else generate_default_eval_cases(catalog)
    by_id = {s["id"]: s for s in catalog}
    by_name = {str(s.get("name") or s["id"]).lower(): s for s in catalog}

    vertex_token = ""
    vertex_warning = ""
    if resolved_mode == "vertex_llm":
        if not project:
            raise ValueError("GCP Project ID is required for `vertex_llm` semantic eval mode.")
        try:
            from connectors import _get_gcp_access_token

            vertex_token = _get_gcp_access_token()
        except Exception as exc:
            vertex_warning = f"Vertex AI auth unavailable ({exc}); fell back to deterministic router."
            resolved_mode = "deterministic"

    results: list[dict[str, Any]] = []
    margins: list[float] = []

    for idx, tc in enumerate(cases, start=1):
        cid = str(tc.get("id") or f"EVAL-{idx:03d}")
        prompt = str(tc.get("prompt") or "").strip()
        expected = str(tc.get("expected_skill") or "").strip()
        expected_tools = [str(t).strip() for t in (tc.get("expected_tools") or []) if str(t).strip()]
        must_not = [str(x).strip() for x in (tc.get("must_not_trigger") or []) if str(x).strip()]
        expect_hitl = tc.get("expect_hitl")
        require_clean_dag = bool(tc.get("require_clean_dag", True))

        routing = simulate_prompt_routing(catalog, prompt, top_k=5)
        matches = routing.get("candidates") or routing.get("matches") or []
        is_ambiguous = bool(routing.get("routing_status") == "AMBIGUOUS_COLLISION" or routing.get("is_ambiguous"))
        top_det = matches[0] if matches else None
        second_det = matches[1] if len(matches) > 1 else None
        margin_pct = round(
            float(routing.get("margin_pct"))
            if routing.get("margin_pct") is not None
            else (((top_det["score"] - second_det["score"]) * 100.0) if (top_det and second_det) else (top_det["score"] * 100.0 if top_det else 0.0)),
            1,
        )
        margins.append(margin_pct)

        actual_id = top_det["skill_id"] if top_det else ""
        actual_score = round((top_det["score"] * 100.0), 1) if top_det else 0.0
        rationale = f"Deterministic TF-IDF/keyword score {actual_score}% (margin {margin_pct:+.1f}%)"

        if resolved_mode == "vertex_llm" and vertex_token:
            try:
                vres = _vertex_select_skill(catalog, prompt, project, location, model, vertex_token)
                actual_id = vres["selected_skill_id"]
                actual_score = round(vres["confidence"] * 100.0, 1)
                rationale = vres["rationale"] or f"Vertex AI {model} confidence {actual_score}%"
            except Exception as exc:
                rationale = f"Vertex AI call failed ({exc}); deterministic top-1 was `{actual_id}`"

        matched_skill = by_id.get(actual_id) or by_name.get(actual_id.lower())
        expected_skill_obj = by_id.get(expected) or by_name.get(expected.lower())
        expected_canonical = expected_skill_obj["id"] if expected_skill_obj else expected

        failures: list[str] = []
        if expected_canonical and actual_id != expected_canonical:
            failures.append(f"Expected `/{expected_canonical}`, routed to `{actual_id or 'NONE'}`")
        if actual_id and actual_id in must_not:
            failures.append(f"Triggered forbidden skill `/{actual_id}`")
        if is_ambiguous and resolved_mode == "deterministic":
            failures.append("Ambiguous routing collision (top-1 vs top-2 margin too narrow)")

        if matched_skill:
            skill_tools = set((matched_skill.get("workflow") or {}).get("tools") or []) | set(matched_skill.get("allowed_tools") or [])
            missing_tools = [t for t in expected_tools if t not in skill_tools]
            if missing_tools:
                failures.append(f"Missing expected tools: {', '.join(missing_tools)}")
            if expect_hitl is True and int(((matched_skill.get("workflow") or {}).get("stats") or {}).get("hitl_gates") or 0) <= 0:
                failures.append("Expected a Human-in-the-Loop gate on matched skill, found 0")
            if require_clean_dag and not ((matched_skill.get("workflow") or {}).get("dag") or {}).get("is_acyclic", True):
                failures.append("Matched skill DAG is cyclic")
        elif expected_canonical:
            failures.append("No matching skill found in catalog")

        passed = len(failures) == 0
        results.append(
            {
                "id": cid,
                "name": str(tc.get("name") or f"Case {cid}"),
                "prompt": prompt,
                "expected_skill": expected_canonical,
                "actual_skill": actual_id,
                "score_pct": actual_score,
                "margin_pct": margin_pct,
                "ambiguous": is_ambiguous,
                "passed": passed,
                "status": "PASS" if passed else "FAIL",
                "failures": failures,
                "rationale": rationale,
            }
        )

    passed_n = sum(1 for r in results if r["passed"])
    total_n = len(results)
    pass_rate = round((passed_n / total_n) * 100.0, 1) if total_n else 100.0
    grade = "A" if pass_rate >= 95 else ("B" if pass_rate >= 85 else ("C" if pass_rate >= 70 else ("D" if pass_rate >= 50 else "F")))
    return {
        "mode": resolved_mode,
        "model": model if resolved_mode == "vertex_llm" else "deterministic-router",
        "warning": vertex_warning,
        "total": total_n,
        "passed": passed_n,
        "failed": total_n - passed_n,
        "pass_rate_pct": pass_rate,
        "avg_margin_pct": round(sum(margins) / len(margins), 1) if margins else 0.0,
        "grade": grade,
        "results": results,
    }


# ---------------------------------------------------------------------------
# P2 #8: Scalable Inverted-Index Paginated Search (CatalogIndex)
# ---------------------------------------------------------------------------


TOKEN_SPLIT_RE = re.compile(r"[a-z0-9]+")


class CatalogIndex:
    """In-memory inverted token & prefix index for O(1) paginated catalog search at 1,000+ skills."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._skills: list[dict[str, Any]] = []
        self._inv: dict[str, set[int]] = {}
        self._facets: dict[str, dict[str, int]] = {"source_type": {}, "category": {}, "owner": {}, "lifecycle": {}}

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        return {m.group(0) for m in TOKEN_SPLIT_RE.finditer((text or "").lower()) if len(m.group(0)) >= 2}

    def rebuild(self, catalog: list[dict[str, Any]]) -> None:
        inv: dict[str, set[int]] = {}
        facets: dict[str, dict[str, int]] = {"source_type": {}, "category": {}, "owner": {}, "lifecycle": {}}
        for idx, s in enumerate(catalog):
            meta = s.get("metadata") if isinstance(s.get("metadata"), dict) else {}
            owner = str(meta.get("owner") or meta.get("author") or "unowned").strip().lower()
            lifecycle = str(meta.get("lifecycle") or "active").strip().lower()
            src = str(s.get("source_type") or "local").strip().lower()
            cat = str(s.get("category") or "general").strip().lower()

            facets["source_type"][src] = facets["source_type"].get(src, 0) + 1
            facets["category"][cat] = facets["category"].get(cat, 0) + 1
            facets["owner"][owner] = facets["owner"].get(owner, 0) + 1
            facets["lifecycle"][lifecycle] = facets["lifecycle"].get(lifecycle, 0) + 1

            bag = " ".join(
                [
                    str(s.get("id") or ""),
                    str(s.get("name") or ""),
                    str(s.get("description") or ""),
                    str(s.get("category_label") or ""),
                    str(s.get("source_label") or ""),
                    owner,
                    " ".join((s.get("workflow") or {}).get("tools") or []),
                    " ".join((s.get("workflow") or {}).get("subskills") or []),
                ]
            )
            for tok in self._tokenize(bag):
                inv.setdefault(tok, set()).add(idx)
                # Index 2..6-char prefixes for instant autocomplete & partial matches
                for plen in range(2, min(len(tok), 6) + 1):
                    inv.setdefault(f"p:{tok[:plen]}", set()).add(idx)

        with self._lock:
            self._skills = list(catalog)
            self._inv = inv
            self._facets = facets

    def search(
        self,
        q: str = "",
        source: str = "",
        category: str = "",
        owner: str = "",
        lifecycle: str = "",
        page: int = 1,
        page_size: int = 25,
        sort: str = "name",
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self._lock:
            n = len(self._skills)
            if not q.strip():
                cand_indices: set[int] = set(range(n))
            else:
                tokens = list(self._tokenize(q))
                if not tokens:
                    cand_indices = set(range(n))
                else:
                    cand_indices = set(range(n))
                    for tok in tokens:
                        exact = self._inv.get(tok, set())
                        pref = self._inv.get(f"p:{tok[:6]}", set()) if len(tok) >= 2 else set()
                        matched_tok = exact | pref
                        cand_indices &= matched_tok
                        if not cand_indices:
                            break

            src_f = (source or "").strip().lower()
            cat_f = (category or "").strip().lower()
            own_f = (owner or "").strip().lower()
            life_f = (lifecycle or "").strip().lower()

            filtered: list[dict[str, Any]] = []
            for idx in cand_indices:
                s = self._skills[idx]
                if src_f and src_f != "all" and str(s.get("source_type") or "").lower() != src_f:
                    continue
                if cat_f and cat_f != "all" and str(s.get("category") or "").lower() != cat_f:
                    continue
                meta = s.get("metadata") if isinstance(s.get("metadata"), dict) else {}
                s_own = str(meta.get("owner") or meta.get("author") or "unowned").strip().lower()
                s_life = str(meta.get("lifecycle") or "active").strip().lower()
                if own_f and own_f != "all" and s_own != own_f:
                    continue
                if life_f and life_f != "all" and s_life != life_f:
                    continue
                filtered.append(s)

            if sort == "steps":
                filtered.sort(key=lambda x: -int(((x.get("workflow") or {}).get("stats") or {}).get("steps") or 0))
            elif sort == "tools":
                filtered.sort(key=lambda x: -len((x.get("workflow") or {}).get("tools") or []))
            else:
                filtered.sort(key=lambda x: str(x.get("name") or x.get("id") or "").lower())

            p_size = max(1, min(200, int(page_size or 25)))
            total = len(filtered)
            total_pages = max(1, math.ceil(total / p_size))
            cur_page = max(1, min(total_pages, int(page or 1)))
            start = (cur_page - 1) * p_size
            slice_items = filtered[start : start + p_size]

            # Compact projection for fast over-the-wire pagination
            items_summary = [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "description": s.get("description", ""),
                    "source_type": s.get("source_type", "local"),
                    "source_label": s.get("source_label", ""),
                    "category": s.get("category", "general"),
                    "category_label": s.get("category_label", "General & Ops"),
                    "steps": int(((s.get("workflow") or {}).get("stats") or {}).get("steps") or 0),
                    "tools_count": len((s.get("workflow") or {}).get("tools") or []),
                    "hitl_gates": int(((s.get("workflow") or {}).get("stats") or {}).get("hitl_gates") or 0),
                    "is_acyclic": bool(((s.get("workflow") or {}).get("dag") or {}).get("is_acyclic", True)),
                }
                for s in slice_items
            ]
            facets_copy = {k: dict(v) for k, v in self._facets.items()}

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "total": total,
            "page": cur_page,
            "page_size": p_size,
            "total_pages": total_pages,
            "elapsed_ms": elapsed_ms,
            "facets": facets_copy,
            "items": items_summary,
        }


# ---------------------------------------------------------------------------
# P2 #9: Runtime Telemetry & Zombie-Skill Analytics
# ---------------------------------------------------------------------------


def get_sample_telemetry_events(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Builds realistic 30-day sample telemetry aligned to the loaded catalog (includes healthy, high-friction, and zombie skills)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    events: list[dict[str, Any]] = []
    if not catalog:
        return events

    for idx, s in enumerate(catalog):
        sid = s["id"]
        # Leave the last skill (when >= 3 skills exist) untouched so Zombie Skill detection triggers cleanly
        if len(catalog) >= 3 and idx == len(catalog) - 1:
            continue
        has_hitl = int(((s.get("workflow") or {}).get("stats") or {}).get("hitl_gates") or 0) > 0
        count = 18 if idx == 0 else (11 if idx == 1 else 6)
        for n in range(count):
            ts = (now - datetime.timedelta(days=(n % 14), hours=(n * 3) % 24)).isoformat()
            # Introduce realistic HITL friction on second skill for demonstration
            is_err = (idx == 1 and n % 5 == 0)
            hitl_dec = ""
            if has_hitl:
                hitl_dec = "rejected" if (idx == 1 and n % 3 == 0) else "approved"
            events.append(
                {
                    "skill_id": sid,
                    "timestamp": ts,
                    "status": "error" if is_err else "success",
                    "latency_ms": 1150 + (idx * 320) + ((n * 137) % 850),
                    "tokens": 1800 + (idx * 450) + ((n * 211) % 900),
                    "hitl_decision": hitl_dec,
                    "agent_id": str(s.get("engine_id") or "prod-enterprise-agent"),
                    "source": "telemetry_sandbox",
                }
            )
    return events


def analyze_runtime_telemetry(
    catalog: list[dict[str, Any]],
    events: list[dict[str, Any]],
    zombie_days: int = 30,
) -> dict[str, Any]:
    """Aggregates runtime invocation telemetry to detect zombie skills, errors, latency, cost, and HITL friction."""
    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=max(1, int(zombie_days or 30)))

    grouped: dict[str, list[dict[str, Any]]] = {s["id"]: [] for s in catalog}
    for ev in events:
        sid = str(ev.get("skill_id") or "").strip()
        if not sid:
            continue
        grouped.setdefault(sid, []).append(ev)

    per_skill: list[dict[str, Any]] = []
    total_invocations = 0
    total_errors = 0
    total_tokens = 0
    zombies = 0
    high_friction = 0

    by_id = {s["id"]: s for s in catalog}

    for sid, evs in sorted(grouped.items()):
        inv = len(evs)
        total_invocations += inv
        errs = sum(1 for e in evs if str(e.get("status") or "").lower() in ("error", "failed", "fail"))
        total_errors += errs
        succ = inv - errs
        succ_rate = round((succ / inv) * 100.0, 1) if inv else 0.0

        hitl_app = sum(1 for e in evs if str(e.get("hitl_decision") or "").lower() == "approved")
        hitl_rej = sum(1 for e in evs if str(e.get("hitl_decision") or "").lower() == "rejected")
        hitl_tot = hitl_app + hitl_rej
        hitl_rej_rate = round((hitl_rej / hitl_tot) * 100.0, 1) if hitl_tot else 0.0

        latencies = sorted(float(e.get("latency_ms") or 0) for e in evs if float(e.get("latency_ms") or 0) > 0)
        avg_lat = round(sum(latencies) / len(latencies)) if latencies else 0
        p95_lat = round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]) if latencies else 0

        toks = [int(e.get("tokens") or 0) for e in evs]
        sum_toks = sum(toks)
        total_tokens += sum_toks
        avg_toks = round(sum_toks / inv) if inv else 0
        # Estimated blended token cost ($0.35 / 1M tokens baseline)
        est_cost = round((sum_toks / 1_000_000.0) * 0.35, 4)

        last_ts = ""
        recent_count = 0
        for e in evs:
            ts_str = str(e.get("timestamp") or "")
            if ts_str > last_ts:
                last_ts = ts_str
            try:
                dt = datetime.datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=datetime.timezone.utc)
                if dt >= cutoff:
                    recent_count += 1
            except Exception:
                recent_count += 1

        if recent_count == 0:
            status = "ZOMBIE"
            zombies += 1
        elif inv > 0 and (errs / inv) >= 0.15:
            status = "HIGH_ERROR"
            high_friction += 1
        elif hitl_tot >= 2 and hitl_rej_rate >= 25.0:
            status = "HIGH_FRICTION"
            high_friction += 1
        else:
            status = "HEALTHY"

        s_obj = by_id.get(sid)
        per_skill.append(
            {
                "skill_id": sid,
                "skill_name": str(s_obj.get("name") if s_obj else sid),
                "category_label": str(s_obj.get("category_label") if s_obj else "External"),
                "invocations": inv,
                "recent_invocations": recent_count,
                "success_count": succ,
                "error_count": errs,
                "success_rate_pct": succ_rate,
                "hitl_approvals": hitl_app,
                "hitl_rejections": hitl_rej,
                "hitl_rejection_rate_pct": hitl_rej_rate,
                "avg_latency_ms": avg_lat,
                "p95_latency_ms": p95_lat,
                "avg_tokens": avg_toks,
                "total_tokens": sum_toks,
                "est_cost_usd": est_cost,
                "last_invoked_at": last_ts,
                "status": status,
            }
        )

    per_skill.sort(key=lambda r: (0 if r["status"] == "ZOMBIE" else (1 if r["status"] != "HEALTHY" else 2), -r["invocations"], r["skill_id"]))
    return {
        "zombie_days": zombie_days,
        "total_events": len(events),
        "total_invocations": total_invocations,
        "overall_success_rate_pct": round(((total_invocations - total_errors) / total_invocations) * 100.0, 1) if total_invocations else 0.0,
        "total_tokens": total_tokens,
        "est_total_cost_usd": round((total_tokens / 1_000_000.0) * 0.35, 4),
        "zombie_skills": zombies,
        "high_friction_skills": high_friction,
        "skills": per_skill,
    }


def fetch_gcp_runtime_telemetry(
    project: str,
    days: int = 30,
    filter_extra: str = "",
    limit: int = 250,
) -> list[dict[str, Any]]:
    """Queries Google Cloud Logging for Agent Engine / Discovery Engine skill invocation telemetry."""
    if not project:
        raise ValueError("GCP Project ID is required to fetch Cloud Logging telemetry.")
    import requests  # type: ignore
    from connectors import _get_gcp_access_token

    token = _get_gcp_access_token()
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=max(1, int(days or 30)))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    base_filter = (
        f'timestamp >= "{since}" AND ('
        'jsonPayload.skill_id:* OR labels.skill_id:* OR '
        'resource.type="aiplatform.googleapis.com/ReasoningEngine" OR '
        'resource.type="discoveryengine.googleapis.com/Engine")'
    )
    if filter_extra and filter_extra.strip():
        base_filter = f"({base_filter}) AND ({filter_extra.strip()})"

    resp = requests.post(
        "https://logging.googleapis.com/v2/entries:list",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": project,
        },
        json={
            "resourceNames": [f"projects/{project}"],
            "filter": base_filter,
            "orderBy": "timestamp desc",
            "pageSize": max(1, min(1000, int(limit or 250))),
        },
        timeout=25,
    )
    if not resp.ok:
        raise RuntimeError(f"Cloud Logging query failed (HTTP {resp.status_code}): {resp.text[:300]}")

    out: list[dict[str, Any]] = []
    for entry in resp.json().get("entries") or []:
        jp = entry.get("jsonPayload") if isinstance(entry.get("jsonPayload"), dict) else {}
        lbls = entry.get("labels") if isinstance(entry.get("labels"), dict) else {}
        sid = str(jp.get("skill_id") or jp.get("skill") or lbls.get("skill_id") or "").strip()
        if not sid:
            continue
        sev = str(entry.get("severity") or "INFO").upper()
        st = str(jp.get("status") or ("error" if sev in ("ERROR", "CRITICAL", "ALERT") else "success")).lower()
        out.append(
            {
                "skill_id": sid,
                "timestamp": str(entry.get("timestamp") or datetime.datetime.now(datetime.timezone.utc).isoformat()),
                "status": st,
                "latency_ms": float(jp.get("latency_ms") or 0),
                "tokens": int(jp.get("tokens") or jp.get("total_tokens") or 0),
                "hitl_decision": str(jp.get("hitl_decision") or "").lower(),
                "agent_id": str(jp.get("agent_id") or lbls.get("agent_id") or project),
                "source": "gcp_cloud_logging",
            }
        )
    return out


# ---------------------------------------------------------------------------
# P2 #7 + P1 #6: Persistent SQLite SkillOps Store (RBAC, 4-Eyes, Audit, Taxonomy, Packs)
# ---------------------------------------------------------------------------


DEFAULT_RBAC_CONFIG: dict[str, Any] = {
    "enforce_rbac": False,
    "require_four_eyes_approval": True,
    "default_role": "author",
    "admins": [],
    "approvers": [],
    "authors": [],
    "viewers": [],
}

DEFAULT_MCP_TOOLS: list[dict[str, str]] = [
    {"name": "bigquery_execute_sql_readonly", "server": "bigquery-mcp", "risk": "read", "description": "Read-only BigQuery SQL execution"},
    {"name": "create_connected_sheet", "server": "workspace-mcp", "risk": "write", "description": "Creates a Google Connected Sheet"},
    {"name": "gmail_create_draft", "server": "workspace-mcp", "risk": "write", "description": "Creates an email draft in Gmail"},
    {"name": "drive_search_files", "server": "workspace-mcp", "risk": "read", "description": "Searches Google Drive documents"},
    {"name": "sap_get_fx_rates", "server": "sap-erp-mcp", "risk": "read", "description": "Fetches official SAP closing FX rates"},
    {"name": "sap_post_journal_entry", "server": "sap-erp-mcp", "risk": "mutation", "description": "Posts a journal entry in SAP (HITL required)"},
]


class SkillOpsStore:
    """Thread-safe SQLite persistence for RBAC, 4-eyes approvals, audit trail, taxonomy, packs, and telemetry."""

    def __init__(self, db_path: pathlib.Path | str | None = None) -> None:
        self._lock = threading.RLock()
        self.db_path = self._resolve_db_path(db_path)
        self._init_schema()

    @staticmethod
    def _resolve_db_path(db_path: pathlib.Path | str | None) -> pathlib.Path:
        if db_path:
            p = pathlib.Path(db_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            return p
        env_p = os.environ.get("SKILL_STUDIO_DB", "").strip()
        if env_p:
            p = pathlib.Path(env_p)
            p.parent.mkdir(parents=True, exist_ok=True)
            return p
        return pathlib.Path("/tmp/agent_skill_studio_state.db")

    @contextlib.contextmanager
    def _connect(self) -> Any:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS kv_config (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approval_requests (
                    id TEXT PRIMARY KEY,
                    skill_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    decided_by TEXT DEFAULT '',
                    decided_at TEXT DEFAULT '',
                    decision_note TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS skill_packs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    target_agent TEXT NOT NULL,
                    description TEXT NOT NULL,
                    skill_ids_json TEXT NOT NULL,
                    token_budget INTEGER NOT NULL,
                    updated_by TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS telemetry_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    skill_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    status TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    tokens INTEGER NOT NULL,
                    hitl_decision TEXT DEFAULT '',
                    agent_id TEXT DEFAULT '',
                    source TEXT DEFAULT 'api'
                );
                CREATE TABLE IF NOT EXISTS change_requests (
                    id TEXT PRIMARY KEY,
                    skill_id TEXT NOT NULL,
                    from_version TEXT DEFAULT '',
                    to_version TEXT DEFAULT '',
                    bump_type TEXT DEFAULT 'PATCH',
                    git_commit TEXT DEFAULT '',
                    git_tag TEXT DEFAULT '',
                    summary TEXT NOT NULL,
                    impact_json TEXT NOT NULL,
                    hitl_regression INTEGER DEFAULT 0,
                    approval_id TEXT DEFAULT '',
                    status TEXT NOT NULL,
                    author TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def backend_info(self) -> dict[str, Any]:
        return {"backend": "sqlite", "location": str(self.db_path), "ha_multi_replica": False}

    @staticmethod
    def _now_iso() -> str:
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    def _get_kv(self, key: str, default: Any) -> Any:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM kv_config WHERE key = ?", (key,)).fetchone()
            if not row:
                return json.loads(json.dumps(default))
            try:
                return json.loads(row["value_json"])
            except Exception:
                return json.loads(json.dumps(default))

    def _set_kv(self, key: str, val: Any) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO kv_config (key, value_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (key, json.dumps(val, ensure_ascii=False), self._now_iso()),
            )

    # --- RBAC ---
    def get_rbac_config(self) -> dict[str, Any]:
        cfg = self._get_kv("rbac_config", DEFAULT_RBAC_CONFIG)
        # Allow env bootstrap for Cloud Run IAP deployments
        env_admins = [e.strip().lower() for e in os.environ.get("SKILL_STUDIO_ADMINS", "").split(",") if e.strip()]
        env_approvers = [e.strip().lower() for e in os.environ.get("SKILL_STUDIO_APPROVERS", "").split(",") if e.strip()]
        if env_admins:
            cfg["admins"] = sorted(set(cfg.get("admins") or []) | set(env_admins))
        if env_approvers:
            cfg["approvers"] = sorted(set(cfg.get("approvers") or []) | set(env_approvers))
        if os.environ.get("SKILL_STUDIO_ENFORCE_RBAC", "").lower() in ("1", "true", "yes"):
            cfg["enforce_rbac"] = True
        return cfg

    def save_rbac_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_rbac_config()
        for field in ("admins", "approvers", "authors", "viewers"):
            if field in updates:
                raw = updates[field]
                if isinstance(raw, str):
                    items = [x.strip().lower() for x in re.split(r"[,\n;]+", raw) if x.strip()]
                elif isinstance(raw, list):
                    items = [str(x).strip().lower() for x in raw if str(x).strip()]
                else:
                    items = []
                cur[field] = sorted(set(items))
        if "enforce_rbac" in updates:
            cur["enforce_rbac"] = bool(updates["enforce_rbac"])
        if "require_four_eyes_approval" in updates:
            cur["require_four_eyes_approval"] = bool(updates["require_four_eyes_approval"])
        if "default_role" in updates and str(updates["default_role"]).lower() in ROLE_LEVELS:
            cur["default_role"] = str(updates["default_role"]).lower()
        self._set_kv("rbac_config", cur)
        return cur

    def resolve_role(self, actor: str) -> str:
        cfg = self.get_rbac_config()
        email = (actor or "").strip().lower()
        if not cfg.get("enforce_rbac") and not email:
            return "admin"
        if email in [e.lower() for e in (cfg.get("admins") or [])]:
            return "admin"
        if email in [e.lower() for e in (cfg.get("approvers") or [])]:
            return "approver"
        if email in [e.lower() for e in (cfg.get("authors") or [])]:
            return "author"
        if email in [e.lower() for e in (cfg.get("viewers") or [])]:
            return "viewer"
        if not cfg.get("enforce_rbac"):
            return "admin"
        default_r = str(cfg.get("default_role") or "viewer").lower()
        return default_r if default_r in ROLE_LEVELS else "viewer"

    def check_permission(self, actor: str, required_role: str) -> tuple[bool, str]:
        role = self.resolve_role(actor)
        ok = ROLE_LEVELS.get(role, 0) >= ROLE_LEVELS.get(required_role, 99)
        return ok, role

    # --- 4-Eyes Approval Queue ---
    def create_approval_request(
        self,
        skill_id: str,
        action: str,
        target: str,
        summary: str,
        payload: dict[str, Any],
        requested_by: str,
    ) -> dict[str, Any]:
        req_id = f"APR-{time.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        now = self._now_iso()
        actor = (requested_by or "local-author").strip()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO approval_requests "
                "(id, skill_id, action, target, summary, payload_json, status, requested_by, requested_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)",
                (req_id, skill_id, action, target, summary, json.dumps(payload, ensure_ascii=False), actor, now),
            )
        return self.get_approval_request(req_id) or {"id": req_id, "status": "PENDING"}

    def get_approval_request(self, req_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM approval_requests WHERE id = ?", (req_id,)).fetchone()
            if not row:
                return None
            obj = dict(row)
            try:
                obj["payload"] = json.loads(obj.pop("payload_json", "{}"))
            except Exception:
                obj["payload"] = {}
            return obj

    def list_approval_requests(self, status: str = "") -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM approval_requests WHERE status = ? ORDER BY requested_at DESC LIMIT 200",
                    (status.upper(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM approval_requests ORDER BY requested_at DESC LIMIT 200"
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.pop("payload_json", "{}"))
            except Exception:
                d["payload"] = {}
            out.append(d)
        return out

    def decide_approval_request(
        self,
        req_id: str,
        approver: str,
        decision: str,
        note: str = "",
    ) -> dict[str, Any]:
        dec = (decision or "").strip().upper()
        if dec not in ("APPROVED", "REJECTED"):
            raise ValueError("Decision must be 'APPROVED' or 'REJECTED'.")
        req = self.get_approval_request(req_id)
        if not req:
            raise KeyError(f"Approval request '{req_id}' not found.")
        if req["status"] != "PENDING":
            raise ValueError(f"Approval request '{req_id}' is already {req['status']}.")

        actor = (approver or "local-approver").strip()
        cfg = self.get_rbac_config()
        if dec == "APPROVED" and cfg.get("require_four_eyes_approval", True):
            if actor.lower() == str(req.get("requested_by") or "").strip().lower():
                raise PermissionError(
                    f"4-Eyes separation of duties violated: requester `{actor}` cannot self-approve `{req_id}`."
                )

        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE approval_requests SET status = ?, decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
                (dec, actor, now, note.strip(), req_id),
            )
        return self.get_approval_request(req_id) or req

    # --- Audit Trail ---
    def record_audit(
        self,
        actor: str,
        actor_role: str,
        action: str,
        resource: str,
        status: str = "OK",
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (timestamp, actor, actor_role, action, resource, status, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    self._now_iso(),
                    (actor or "local-workspace").strip(),
                    actor_role or "admin",
                    action,
                    resource,
                    status,
                    json.dumps(details or {}, ensure_ascii=False),
                ),
            )

    def list_audit_events(self, limit: int = 100, action_filter: str = "") -> list[dict[str, Any]]:
        lim = max(1, min(500, int(limit or 100)))
        with self._lock, self._connect() as conn:
            if action_filter:
                rows = conn.execute(
                    "SELECT * FROM audit_events WHERE action = ? ORDER BY id DESC LIMIT ?",
                    (action_filter, lim),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (lim,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["details"] = json.loads(d.pop("details_json", "{}"))
            except Exception:
                d["details"] = {}
            out.append(d)
        return out

    # --- Custom Taxonomy & Dynamic MCP Tool Registry ---
    def get_taxonomy_and_registry(self) -> dict[str, Any]:
        default_domains = [
            {
                "key": key,
                "label": CATEGORY_LABELS.get(key, key.title()),
                "keywords": [re.sub(r"\\b|\\w\*|\?", "", p) for p in pats],
                "builtin": True,
            }
            for key, pats in CATEGORY_RULES
        ]
        custom_domains = self._get_kv("custom_domains", [])
        mcp_tools = self._get_kv("mcp_tools", DEFAULT_MCP_TOOLS)
        return {
            "builtin_domains": default_domains,
            "custom_domains": custom_domains,
            "mcp_tools": mcp_tools,
        }

    def save_taxonomy_and_registry(
        self,
        custom_domains: list[dict[str, Any]] | None = None,
        mcp_tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if custom_domains is not None:
            cleaned_doms = []
            for d in custom_domains:
                if not isinstance(d, dict):
                    continue
                key = re.sub(r"[^a-z0-9-]+", "-", str(d.get("key") or d.get("label") or "").strip().lower()).strip("-")
                if not key:
                    continue
                kws_raw = d.get("keywords") or []
                if isinstance(kws_raw, str):
                    kws = [x.strip() for x in re.split(r"[,\s]+", kws_raw) if x.strip()]
                else:
                    kws = [str(x).strip() for x in kws_raw if str(x).strip()]
                cleaned_doms.append(
                    {
                        "key": key,
                        "label": str(d.get("label") or key.title()).strip(),
                        "keywords": kws,
                        "builtin": False,
                    }
                )
            self._set_kv("custom_domains", cleaned_doms)

        if mcp_tools is not None:
            cleaned_tools = []
            seen: set[str] = set()
            for t in mcp_tools:
                if isinstance(t, str):
                    name = t.strip()
                    obj = {"name": name, "server": "registered-mcp", "risk": "read", "description": ""}
                elif isinstance(t, dict):
                    name = str(t.get("name") or "").strip()
                    obj = {
                        "name": name,
                        "server": str(t.get("server") or "registered-mcp").strip(),
                        "risk": str(t.get("risk") or "read").strip().lower(),
                        "description": str(t.get("description") or "").strip(),
                    }
                else:
                    continue
                if name and name not in seen:
                    seen.add(name)
                    cleaned_tools.append(obj)
            self._set_kv("mcp_tools", cleaned_tools)

        return self.get_taxonomy_and_registry()

    # --- Custom Agent Skill Packs ---
    def list_custom_packs(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM skill_packs ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["skill_ids"] = json.loads(d.pop("skill_ids_json", "[]"))
            except Exception:
                d["skill_ids"] = []
            out.append(d)
        return out

    def upsert_custom_pack(self, pack: dict[str, Any], actor: str) -> dict[str, Any]:
        name = str(pack.get("name") or "").strip()
        if not name:
            raise ValueError("Pack `name` is required.")
        pid = str(pack.get("id") or "").strip()
        if not pid:
            pid = f"pack-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or uuid.uuid4().hex[:6]}"
        target_agent = str(pack.get("target_agent") or pid).strip()
        desc = str(pack.get("description") or "").strip()
        skill_ids = [str(x).strip() for x in (pack.get("skill_ids") or []) if str(x).strip()]
        budget = max(1000, min(1_000_000, int(pack.get("token_budget") or 16000)))
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO skill_packs (id, name, target_agent, description, skill_ids_json, token_budget, updated_by, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, target_agent=excluded.target_agent, "
                "description=excluded.description, skill_ids_json=excluded.skill_ids_json, "
                "token_budget=excluded.token_budget, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (pid, name, target_agent, desc, json.dumps(skill_ids), budget, actor or "local-workspace", now),
            )
        return {
            "id": pid,
            "name": name,
            "target_agent": target_agent,
            "description": desc,
            "skill_ids": skill_ids,
            "token_budget": budget,
            "updated_by": actor or "local-workspace",
            "updated_at": now,
        }

    def delete_custom_pack(self, pack_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM skill_packs WHERE id = ?", (pack_id,))
            return cur.rowcount > 0

    # --- Telemetry Persistence ---
    def ingest_telemetry_events(self, events: list[dict[str, Any]], replace_source: str = "") -> int:
        if not isinstance(events, list):
            return 0
        now = self._now_iso()
        inserted = 0
        with self._lock, self._connect() as conn:
            if replace_source:
                conn.execute("DELETE FROM telemetry_events WHERE source = ?", (replace_source,))
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                sid = str(ev.get("skill_id") or "").strip()
                if not sid:
                    continue
                conn.execute(
                    "INSERT INTO telemetry_events (skill_id, timestamp, status, latency_ms, tokens, hitl_decision, agent_id, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        sid,
                        str(ev.get("timestamp") or now),
                        str(ev.get("status") or "success").lower(),
                        float(ev.get("latency_ms") or 0),
                        int(ev.get("tokens") or 0),
                        str(ev.get("hitl_decision") or "").lower(),
                        str(ev.get("agent_id") or "default-agent"),
                        str(ev.get("source") or "api"),
                    ),
                )
                inserted += 1
        return inserted

    def list_telemetry_events(self, limit: int = 2000) -> list[dict[str, Any]]:
        lim = max(1, min(10000, int(limit or 2000)))
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM telemetry_events ORDER BY timestamp DESC LIMIT ?", (lim,)).fetchall()
        return [dict(r) for r in rows]

    # --- Change Management (Git-Backed Skill Versions) ---
    def create_change_request(
        self,
        skill_id: str,
        summary: str,
        author: str = "local-author",
        from_version: str = "",
        to_version: str = "",
        bump_type: str = "PATCH",
        git_commit: str = "",
        git_tag: str = "",
        impact: dict[str, Any] | None = None,
        hitl_regression: bool = False,
        approval_id: str = "",
        status: str = "OPEN",
    ) -> dict[str, Any]:
        cr_id = f"CR-{time.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO change_requests "
                "(id, skill_id, from_version, to_version, bump_type, git_commit, git_tag, summary, impact_json, hitl_regression, approval_id, status, author, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    cr_id,
                    skill_id,
                    from_version,
                    to_version,
                    bump_type.upper(),
                    git_commit,
                    git_tag,
                    summary,
                    json.dumps(impact or {}, ensure_ascii=False),
                    1 if hitl_regression else 0,
                    approval_id,
                    status.upper(),
                    author or "local-author",
                    now,
                    now,
                ),
            )
        return self.get_change_request(cr_id) or {"id": cr_id, "status": status.upper()}

    def get_change_request(self, cr_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM change_requests WHERE id = ?", (cr_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["hitl_regression"] = bool(d.get("hitl_regression"))
            try:
                d["impact"] = json.loads(d.pop("impact_json", "{}"))
            except Exception:
                d["impact"] = {}
            return d

    def list_change_requests(self, skill_id: str = "", status: str = "") -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            clauses: list[str] = []
            params: list[Any] = []
            if skill_id:
                clauses.append("skill_id = ?")
                params.append(skill_id)
            if status:
                clauses.append("status = ?")
                params.append(status.upper())
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM change_requests {where} ORDER BY created_at DESC LIMIT 200",
                tuple(params),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["hitl_regression"] = bool(d.get("hitl_regression"))
            try:
                d["impact"] = json.loads(d.pop("impact_json", "{}"))
            except Exception:
                d["impact"] = {}
            out.append(d)
        return out

    def update_change_request(self, cr_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_change_request(cr_id)
        if not cur:
            raise KeyError(f"Change request '{cr_id}' not found.")
        allowed_st = {"OPEN", "PENDING_APPROVAL", "APPROVED", "RELEASED", "ROLLED_BACK", "REJECTED"}
        next_status = str(updates.get("status") or cur["status"]).strip().upper()
        if next_status not in allowed_st:
            raise ValueError(f"Invalid change request status: '{next_status}'")
        next_commit = str(updates.get("git_commit") if "git_commit" in updates else cur.get("git_commit") or "")
        next_tag = str(updates.get("git_tag") if "git_tag" in updates else cur.get("git_tag") or "")
        next_apr = str(updates.get("approval_id") if "approval_id" in updates else cur.get("approval_id") or "")
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE change_requests SET status = ?, git_commit = ?, git_tag = ?, approval_id = ?, updated_at = ? WHERE id = ?",
                (next_status, next_commit, next_tag, next_apr, now, cr_id),
            )
        return self.get_change_request(cr_id) or cur

