"""Deterministic Skill Sprawl Governance & Remediation Engine (zero external dependencies).

Solves the 4 root causes of Skill Sprawl across multi-source `SKILL.md` catalogs:
  1. Overlap & Routing Collisions — pairwise TF-IDF cosine + keyword/tool/slug similarity
     plus a live deterministic Prompt Routing Simulator detecting ambiguous routing bands.
  2. Drift & Divergence — cross-source same-slug / version-fork diffing (SHA-256, tool delta,
     step & HITL gate regressions) plus internal `allowed-tools` vs invoked-tools drift.
  3. Ownership & Lifecycle Governance — unowned / placeholder owners, missing versions,
     review staleness, deprecated skills lacking redirects, and unguarded mutating tools.
  4. Tool-Disconnected & Broken Graphs — prompt-only skills (0 tools/scripts/sub-skills),
     missing script references, dangling `@subskill` delegations, and unregistered MCP tools.

All analysis and surgical `SKILL.md` remediations use pure Python stdlib and preserve
strict `agentskills.io` & Google Cloud Agent Registry compliance.
"""

from __future__ import annotations

import datetime as _dt
import difflib
import hashlib
import math
import re
from collections import Counter, defaultdict
from typing import Any

# Bilingual EN + FR stopwords to keep TF-IDF and routing signal sharp across enterprise catalogs
STOPWORDS: frozenset[str] = frozenset(
    {
        # English
        "a", "an", "the", "and", "or", "but", "if", "then", "else", "when", "where", "while",
        "for", "from", "with", "without", "into", "onto", "upon", "about", "over", "under",
        "to", "of", "in", "on", "at", "by", "as", "is", "are", "was", "were", "be", "been",
        "being", "have", "has", "had", "do", "does", "did", "will", "would", "shall", "should",
        "can", "could", "may", "might", "must", "this", "that", "these", "those", "it", "its",
        "they", "them", "their", "we", "our", "you", "your", "all", "any", "each", "every",
        "both", "few", "more", "most", "other", "some", "such", "no", "nor", "not", "only",
        "own", "same", "so", "than", "too", "very", "just", "also", "use", "used", "using",
        "skill", "skills", "workflow", "agent", "agents", "step", "steps", "run", "runs",
        "via", "before", "after", "during", "across", "based", "data", "system", "enterprise",
        "help", "helps", "user", "users", "request", "requests", "task", "tasks",
        # French
        "le", "la", "les", "un", "une", "des", "du", "de", "d", "et", "ou", "mais", "si",
        "alors", "sinon", "quand", "pour", "par", "avec", "sans", "dans", "sur", "sous",
        "vers", "chez", "entre", "est", "sont", "etre", "être", "avoir", "fait", "faire",
        "ce", "cet", "cette", "ces", "son", "sa", "ses", "leur", "leurs", "nous", "notre",
        "vous", "votre", "tout", "tous", "toute", "toutes", "plus", "moins", "très", "tres",
        "aux", "au", "en", "ne", "pas", "que", "qui", "quoi", "dont", "où", "utiliser",
    }
)

PLACEHOLDER_OWNERS: frozenset[str] = frozenset(
    {
        "",
        "unknown",
        "none",
        "null",
        "n/a",
        "na",
        "tbd",
        "todo",
        "default",
        "admin",
        "owner",
        "unassigned",
        "enterprise-workflow",
        "team",
        "user",
    }
)

# Mutating tool verbs (excluding safe read-only / draft helpers)
MUTATION_VERB_RE = re.compile(
    r"(?:^|[._-])(create|update|delete|remove|apply|execute|publish|dispatch|launch|trigger|"
    r"send|post|patch|put|mutate|approve|refund|transfer|deploy|write|set|insert|drop|"
    r"reallocate|markdown|order|cancel|provision|revoke|rotate)(?:[._-]|$)",
    re.IGNORECASE,
)
SAFE_TOOL_EXCLUSION_RE = re.compile(
    r"(?:readonly|read_only|_draft|_preview|_dry_run|_check|_validate|_inspect|_list|_get|_search|sql_readonly)",
    re.IGNORECASE,
)

SCRIPT_REF_RE = re.compile(
    r"(?:scripts/[A-Za-z0-9_./-]+\.(?:py|sh|js|mjs|ts|rb|sql|ps1))",
    re.IGNORECASE,
)

STEM_SUFFIX_RE = re.compile(
    r"(?:[-_](?:v\d+(?:\.\d+)*|new|old|copy|legacy|draft|backup|bak|prod|dev|staging|test|final|alt|duplicate|dup|2))+$",
    re.IGNORECASE,
)

NEGATIVE_TRIGGER_RE = re.compile(
    r"(?:do\s+not\s+use|don['’]t\s+use|never\s+use\s+(?:this|for)|not\s+for\s+|instead\s+use|"
    r"use\s+/[a-z0-9-]+\s+instead|ne\s+pas\s+utiliser|hors\s+p[ée]rim[èe]tre|routing\s+boundaries)",
    re.IGNORECASE,
)

NEGATIVE_CLAUSE_RE = re.compile(
    r"(?:do\s+not\s+use(?:\s+(?:when|for|if))?|don['’]t\s+use(?:\s+(?:when|for|if))?|"
    r"not\s+for|ne\s+pas\s+utiliser(?:\s+(?:pour|si|quand))?)\s+([^.\n;]+)",
    re.IGNORECASE,
)


def compute_content_sha256(raw_md: str) -> str:
    """Deterministic SHA-256 hex digest of normalized SKILL.md text."""
    normalized = str(raw_md or "").replace("\r\n", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def canonical_slug_stem(slug_or_name: str) -> str:
    """Strips version/copy/environment suffixes to group forked or drifted skill variants."""
    s = re.sub(r"[^a-z0-9_-]+", "-", str(slug_or_name or "").strip().lower()).strip("-_")
    s = re.sub(r"__[a-z0-9_-]+$", "", s)  # strip workspace source disambiguator
    stemmed = STEM_SUFFIX_RE.sub("", s).strip("-_")
    return stemmed or s


def tokenize_text(text: str) -> list[str]:
    """Tokenizes EN/FR text into lowercase alphanumeric stems with stopword removal."""
    raw_tokens = re.findall(r"[a-z0-9àâäéèêëïîôöùûüç]{2,}", str(text or "").lower())
    out: list[str] = []
    for tok in raw_tokens:
        if tok in STOPWORDS or tok.isdigit():
            continue
        # Light plural / inflection normalization (safe for both EN & FR)
        if len(tok) > 5 and tok.endswith("ies"):
            tok = tok[:-3] + "y"
        elif len(tok) > 5 and tok.endswith("ing"):
            tok = tok[:-3]
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        if tok not in STOPWORDS and len(tok) >= 2:
            out.append(tok)
    return out


def _parse_iso_date(raw: Any) -> _dt.date | None:
    s = str(raw or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if not m:
        return None
    try:
        return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _is_script_invocation(tool_str: str) -> bool:
    tl = str(tool_str or "").strip().lower()
    return " " in tl or tl.startswith("scripts/") or tl.startswith("python") or tl.startswith("bash ") or tl.startswith("sh ")


def _extract_node_invoked_tools(skill: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Separates MCP/function tool invocations from local script invocations across DAG nodes."""
    wf = skill.get("workflow") if isinstance(skill.get("workflow"), dict) else {}
    nodes = wf.get("nodes") if isinstance(wf.get("nodes"), list) else []
    invoked_mcp: set[str] = set()
    invoked_scripts: set[str] = set()
    for n in nodes:
        if not isinstance(n, dict):
            continue
        for t in n.get("tools") or []:
            ts = str(t or "").strip()
            if not ts:
                continue
            if _is_script_invocation(ts):
                for sm in SCRIPT_REF_RE.findall(ts):
                    invoked_scripts.add(sm.lstrip("./"))
                if not SCRIPT_REF_RE.search(ts):
                    invoked_scripts.add(ts)
            else:
                invoked_mcp.add(ts)
        detail = str(n.get("detail") or "")
        for sm in SCRIPT_REF_RE.findall(detail):
            invoked_scripts.add(sm.lstrip("./"))

    # Also scan full_skill_md body for script references
    raw_body = str(skill.get("raw_markdown") or skill.get("full_skill_md") or "")
    for sm in SCRIPT_REF_RE.findall(raw_body):
        invoked_scripts.add(sm.lstrip("./"))

    return invoked_mcp, invoked_scripts


def _extract_bundled_paths(skill: dict[str, Any]) -> set[str]:
    paths: set[str] = set()
    for f in skill.get("files") or []:
        p = str(f.get("path") or "").replace("\\", "/").strip("/")
        if p:
            paths.add(p)
            # Also store relative path without top-level `<slug>/` prefix
            if "/" in p:
                paths.add(p.split("/", 1)[1])
    for f in skill.get("extra_files") or []:
        p = str(f.get("path") or "").replace("\\", "/").strip("/")
        if p:
            paths.add(p)
    return paths


def _is_mutating_tool(tool_name: str) -> bool:
    t = str(tool_name or "").strip()
    if not t or _is_script_invocation(t):
        return False
    if SAFE_TOOL_EXCLUSION_RE.search(t):
        return False
    return bool(MUTATION_VERB_RE.search(t))


def extract_skill_signals(
    skill: dict[str, Any],
    catalog_names: set[str],
    known_tools_set: set[str],
    stale_days: int = 90,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Extracts normalized sprawl, drift, ownership, and tool-binding telemetry for one skill."""
    ref_today = today or _dt.date.today()
    sid = str(skill.get("id") or skill.get("name") or "unknown")
    name = str(skill.get("name") or sid).strip()
    desc = str(skill.get("description") or "").strip()
    raw_md = str(skill.get("full_skill_md") or "")
    md_block = skill.get("metadata") if isinstance(skill.get("metadata"), dict) else {}
    wf = skill.get("workflow") if isinstance(skill.get("workflow"), dict) else {}
    wf_stats = wf.get("stats") if isinstance(wf.get("stats"), dict) else {}
    dag = wf.get("dag") if isinstance(wf.get("dag"), dict) else {}

    sha_full = str(skill.get("content_sha256") or compute_content_sha256(raw_md))
    declared_tools = sorted(
        {str(t).strip() for t in (skill.get("allowed_tools") or []) if str(t).strip() and not _is_script_invocation(str(t))}
    )
    declared_set = set(declared_tools)
    invoked_mcp, invoked_scripts = _extract_node_invoked_tools(skill)
    bundled_paths = _extract_bundled_paths(skill)
    bundled_scripts = sorted(p for p in bundled_paths if p.startswith("scripts/"))

    undeclared_invoked = sorted(invoked_mcp - declared_set)
    unused_declared = sorted(declared_set - invoked_mcp)
    all_mcp_tools = sorted(invoked_mcp | declared_set)
    unregistered_tools = sorted(t for t in all_mcp_tools if known_tools_set and t not in known_tools_set)

    # Check referenced scripts against bundled file paths
    missing_scripts: list[str] = []
    for sref in sorted(invoked_scripts):
        if not sref.startswith("scripts/"):
            continue
        if sref not in bundled_paths and not any(p.endswith("/" + sref) for p in bundled_paths):
            missing_scripts.append(sref)

    subskills = sorted({str(sb).strip() for sb in (wf.get("subskills") or []) if str(sb).strip()})
    broken_subskills = [sb for sb in subskills if sb not in catalog_names and sb != name and sb != sid]

    is_tool_disconnected = (
        len(invoked_mcp) == 0
        and len(declared_tools) == 0
        and len(invoked_scripts) == 0
        and len(bundled_scripts) == 0
        and len(subskills) == 0
    )

    # Ownership & lifecycle
    raw_owner = str(
        md_block.get("owner")
        or md_block.get("maintainer")
        or md_block.get("author")
        or md_block.get("contact")
        or ""
    ).strip()
    team = str(md_block.get("team") or md_block.get("domain") or "").strip()
    version = str(md_block.get("version") or "").strip()
    lifecycle = str(md_block.get("lifecycle") or md_block.get("status") or "active").strip().lower()
    if lifecycle not in ("active", "experimental", "deprecated", "archived"):
        lifecycle = "active"
    superseded_by = str(md_block.get("superseded_by") or "").strip()
    last_reviewed_raw = str(
        md_block.get("last_reviewed") or md_block.get("updated_at") or md_block.get("reviewed_at") or ""
    ).strip()
    reviewed_date = _parse_iso_date(last_reviewed_raw)
    age_days: int | None = (ref_today - reviewed_date).days if reviewed_date is not None else None

    owner_lower = raw_owner.lower()
    if not raw_owner and not team:
        ownership_status = "UNOWNED"
    elif owner_lower in PLACEHOLDER_OWNERS and not team:
        ownership_status = "PLACEHOLDER"
    else:
        ownership_status = "OWNED"

    if lifecycle in ("deprecated", "archived"):
        staleness_status = "DEPRECATED"
    elif age_days is not None and age_days > stale_days:
        staleness_status = "STALE"
    elif age_days is None:
        staleness_status = "UNREVIEWED"
    else:
        staleness_status = "FRESH"

    hitl_gates = int(wf_stats.get("hitl_gates") or 0)
    mutating_tools = sorted(t for t in (invoked_mcp | declared_set) if _is_mutating_tool(t))
    unguarded_mutations = mutating_tools if (mutating_tools and hitl_gates == 0 and lifecycle == "active") else []

    # Check folder/slug vs frontmatter name drift (excluding source disambiguator `__source`)
    base_id = sid.split("__", 1)[0]
    name_slug_drift = bool(base_id and name and base_id != name)
    has_negative_triggers = bool(NEGATIVE_TRIGGER_RE.search(desc) or NEGATIVE_TRIGGER_RE.search(raw_md))
    neg_clauses = [m.group(1).strip() for m in NEGATIVE_CLAUSE_RE.finditer(desc + "\n" + raw_md)]
    neg_tokens: set[str] = set()
    for nc in neg_clauses:
        neg_tokens.update(tokenize_text(nc))

    # Build routing corpus (excluding negative trigger sentences so disambiguation doesn't increase overlap!)
    positive_desc = NEGATIVE_CLAUSE_RE.sub("", desc)
    phase_titles = sorted(
        {
            str(n.get("phase") or "").strip()
            for n in (wf.get("nodes") or [])
            if isinstance(n, dict) and n.get("kind") != "trigger"
        }
    )
    name_tokens = tokenize_text(name.replace("-", " "))
    desc_tokens = tokenize_text(positive_desc)
    phase_tokens = tokenize_text(" ".join(phase_titles))
    # Weighted routing bag: name tokens x2 + description tokens x2 + phase titles x1
    routing_tokens = name_tokens * 2 + desc_tokens * 2 + phase_tokens

    flags: list[dict[str, str]] = []
    if ownership_status == "UNOWNED":
        flags.append({"code": "UNOWNED", "pillar": "ownership", "severity": "HIGH", "label": "No owner or team assigned"})
    elif ownership_status == "PLACEHOLDER":
        flags.append({"code": "PLACEHOLDER_OWNER", "pillar": "ownership", "severity": "MEDIUM", "label": f"Generic placeholder owner (`{raw_owner}`)"})
    if not version:
        flags.append({"code": "UNVERSIONED", "pillar": "ownership", "severity": "LOW", "label": "Missing `metadata.version`"})
    if staleness_status == "STALE":
        flags.append({"code": "STALE_REVIEW", "pillar": "ownership", "severity": "MEDIUM", "label": f"Stale review ({age_days}d > {stale_days}d SLA)"})
    elif staleness_status == "UNREVIEWED":
        flags.append({"code": "UNREVIEWED", "pillar": "ownership", "severity": "LOW", "label": "Missing `metadata.last_reviewed` date"})
    if lifecycle == "deprecated" and not superseded_by:
        flags.append({"code": "DEPRECATED_NO_REDIRECT", "pillar": "ownership", "severity": "MEDIUM", "label": "Deprecated skill lacks `superseded_by` redirect"})
    if unguarded_mutations:
        flags.append(
            {
                "code": "UNGUARDED_MUTATION",
                "pillar": "ownership",
                "severity": "HIGH",
                "label": f"Mutating tool(s) without Human Gate: {', '.join(unguarded_mutations[:3])}",
            }
        )
    if undeclared_invoked:
        flags.append(
            {
                "code": "SHADOW_TOOLS",
                "pillar": "drift",
                "severity": "HIGH",
                "label": f"{len(undeclared_invoked)} tool(s) invoked but undeclared in `allowed-tools`",
            }
        )
    if unused_declared:
        flags.append(
            {
                "code": "UNUSED_DECLARED_TOOLS",
                "pillar": "drift",
                "severity": "MEDIUM",
                "label": f"{len(unused_declared)} declared `allowed-tools` never invoked",
            }
        )
    if name_slug_drift:
        flags.append(
            {
                "code": "NAME_SLUG_DRIFT",
                "pillar": "drift",
                "severity": "MEDIUM",
                "label": f"Frontmatter name `{name}` differs from folder/slug `{base_id}`",
            }
        )
    if is_tool_disconnected:
        flags.append(
            {
                "code": "TOOL_DISCONNECTED",
                "pillar": "disconnected",
                "severity": "HIGH",
                "label": "Prompt-only skill (0 bound MCP tools, scripts, or sub-skills)",
            }
        )
    if missing_scripts:
        flags.append(
            {
                "code": "MISSING_SCRIPTS",
                "pillar": "disconnected",
                "severity": "HIGH",
                "label": f"Referenced script(s) missing from bundle: {', '.join(missing_scripts[:3])}",
            }
        )
    if broken_subskills:
        flags.append(
            {
                "code": "BROKEN_SUBSKILLS",
                "pillar": "disconnected",
                "severity": "MEDIUM",
                "label": f"Dangling sub-skill reference(s): {', '.join('@' + x for x in broken_subskills[:3])}",
            }
        )
    if unregistered_tools:
        flags.append(
            {
                "code": "UNREGISTERED_TOOLS",
                "pillar": "disconnected",
                "severity": "HIGH",
                "label": f"Tool(s) absent from connected MCP allowlist: {', '.join(unregistered_tools[:3])}",
            }
        )
    if dag.get("orphans"):
        flags.append(
            {
                "code": "ORPHAN_DAG_NODES",
                "pillar": "disconnected",
                "severity": "LOW",
                "label": f"{len(dag['orphans'])} unreachable DAG node(s)",
            }
        )

    return {
        "id": sid,
        "name": name,
        "canonical_stem": canonical_slug_stem(name),
        "description": desc,
        "source_type": str(skill.get("source_type") or "local"),
        "source_label": str(skill.get("sub_source") or skill.get("source_label") or "Local Workspace"),
        "category": str(skill.get("category") or "general"),
        "category_label": str(skill.get("category_label") or "General & Ops"),
        "content_sha256": sha_full,
        "short_sha": sha_full[:10],
        "owner": raw_owner,
        "team": team,
        "version": version,
        "lifecycle": lifecycle,
        "superseded_by": superseded_by,
        "last_reviewed": last_reviewed_raw,
        "age_days": age_days,
        "ownership_status": ownership_status,
        "staleness_status": staleness_status,
        "declared_tools": declared_tools,
        "invoked_tools": sorted(invoked_mcp),
        "invoked_scripts": sorted(invoked_scripts),
        "bundled_scripts": bundled_scripts,
        "undeclared_invoked_tools": undeclared_invoked,
        "unused_declared_tools": unused_declared,
        "unregistered_tools": unregistered_tools,
        "missing_scripts": missing_scripts,
        "subskills": subskills,
        "broken_subskills": broken_subskills,
        "all_tools": all_mcp_tools,
        "mutating_tools": mutating_tools,
        "unguarded_mutations": unguarded_mutations,
        "is_tool_disconnected": is_tool_disconnected,
        "name_slug_drift": name_slug_drift,
        "has_negative_triggers": has_negative_triggers,
        "steps_count": int(wf_stats.get("steps") or 0),
        "hitl_gates": hitl_gates,
        "is_acyclic": bool(dag.get("is_acyclic", True)),
        "flags": flags,
        # Internal scoring structures (stripped before final JSON serialization)
        "_routing_tokens": routing_tokens,
        "_desc_token_set": set(desc_tokens),
        "_name_token_set": set(name_tokens),
        "_neg_tokens": neg_tokens,
        "_raw_md": raw_md,
    }


def _build_tfidf_vectors(signals_list: list[dict[str, Any]]) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """Computes smoothed IDF weights and L2-normalized TF-IDF vectors for every skill."""
    n_docs = max(1, len(signals_list))
    df: Counter[str] = Counter()
    tfs: dict[str, Counter[str]] = {}
    for sig in signals_list:
        cnt = Counter(sig["_routing_tokens"])
        tfs[sig["id"]] = cnt
        for tok in cnt:
            df[tok] += 1

    idf: dict[str, float] = {}
    for tok, freq in df.items():
        idf[tok] = math.log((n_docs + 1.0) / (freq + 1.0)) + 1.0

    vectors: dict[str, dict[str, float]] = {}
    for sid, cnt in tfs.items():
        if not cnt:
            vectors[sid] = {}
            continue
        vec = {tok: (1.0 + math.log(tf)) * idf[tok] for tok, tf in cnt.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors[sid] = {tok: v / norm for tok, v in vec.items()}
    return idf, vectors


def _cosine_sim(v1: dict[str, float], v2: dict[str, float]) -> float:
    if not v1 or not v2:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    return sum(val * v2[k] for k, val in v1.items() if k in v2)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / len(a | b)


def _severity_rank(sev: str) -> int:
    return {"CLEAN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}.get(sev, 0)


def analyze_catalog_sprawl(
    catalog: list[dict[str, Any]],
    known_tools: list[str] | set[str] | None = None,
    stale_days: int = 90,
    overlap_threshold: float = 0.32,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Runs the full 4-pillar Skill Sprawl audit across an entire skill catalog."""
    ref_today = today or _dt.date.today()
    known_set = {str(t).strip() for t in (known_tools or []) if str(t).strip()}
    catalog_names: set[str] = set()
    for s in catalog:
        if s.get("name"):
            catalog_names.add(str(s["name"]).strip())
        if s.get("id"):
            sid = str(s["id"]).strip()
            catalog_names.add(sid)
            catalog_names.add(sid.split("__", 1)[0])

    signals = [
        extract_skill_signals(s, catalog_names, known_set, stale_days=stale_days, today=ref_today)
        for s in catalog
    ]
    sig_by_id = {sig["id"]: sig for sig in signals}
    _, tfidf_vecs = _build_tfidf_vectors(signals)

    # ---- Pillar 1: Pairwise Overlap & Routing Collisions ----
    overlaps: list[dict[str, Any]] = []
    overlap_counts: Counter[str] = Counter()
    active_signals = [sig for sig in signals if sig["lifecycle"] not in ("deprecated", "archived")]

    for i in range(len(active_signals)):
        a = active_signals[i]
        va = tfidf_vecs.get(a["id"], {})
        tools_a = set(a["all_tools"]) | set(a["subskills"])
        for j in range(i + 1, len(active_signals)):
            b = active_signals[j]
            vb = tfidf_vecs.get(b["id"], {})
            tools_b = set(b["all_tools"]) | set(b["subskills"])

            desc_cos = _cosine_sim(va, vb)
            kw_jacc = _jaccard(a["_desc_token_set"] | a["_name_token_set"], b["_desc_token_set"] | b["_name_token_set"])
            tool_jacc = _jaccard(tools_a, tools_b)
            slug_jacc = _jaccard(a["_name_token_set"], b["_name_token_set"])

            # Check if explicit mutual negative triggers reduce effective routing collision risk
            a_excludes_b = bool(a["_neg_tokens"] and (a["_neg_tokens"] & (b["_name_token_set"] | b["_desc_token_set"])))
            b_excludes_a = bool(b["_neg_tokens"] and (b["_neg_tokens"] & (a["_name_token_set"] | a["_desc_token_set"])))
            disambig_discount = 0.0
            if a_excludes_b and b_excludes_a:
                disambig_discount = 0.14
            elif a_excludes_b or b_excludes_a:
                disambig_discount = 0.06

            if tools_a or tools_b:
                raw_score = 0.48 * desc_cos + 0.22 * kw_jacc + 0.20 * tool_jacc + 0.10 * slug_jacc
            else:
                raw_score = 0.60 * desc_cos + 0.28 * kw_jacc + 0.12 * slug_jacc
            # Exact same name across sources is automatically a severe collision
            same_name = a["name"] == b["name"]
            if same_name:
                raw_score = max(raw_score, 0.85)
            composite = max(0.0, min(1.0, raw_score - disambig_discount))

            if composite < overlap_threshold and not same_name:
                continue

            if composite >= 0.70 or same_name:
                severity = "CRITICAL"
                action_rec = "merge_or_deprecate"
                advice = "Near-duplicate active skills — merge into one canonical SKILL.md and deprecate the redundant copy."
            elif composite >= 0.50:
                severity = "HIGH"
                action_rec = "disambiguate"
                advice = "High routing ambiguity — add explicit 'Do NOT use when...' negative trigger boundaries to both descriptions."
            else:
                severity = "MEDIUM"
                action_rec = "disambiguate"
                advice = "Overlapping scope or shared MCP tools — sharpen routing triggers so Gemini Enterprise selects deterministically."

            shared_kw = sorted((a["_desc_token_set"] | a["_name_token_set"]) & (b["_desc_token_set"] | b["_name_token_set"]))
            shared_tools = sorted(tools_a & tools_b)
            # Construct a natural collision stress-test prompt from shared intent tokens
            prompt_terms = [t for t in shared_kw if len(t) >= 3][:5]
            sample_prompt = (
                f"Run {' '.join(prompt_terms)} workflow"
                if prompt_terms
                else f"Execute {a['name'].replace('-', ' ')} task"
            )

            # Put the more canonical/governed skill first as skill_a (recommended merge target)
            def _canon_rank(sig: dict[str, Any]) -> tuple[int, int, int, int]:
                return (
                    0 if sig["ownership_status"] == "OWNED" else 1,
                    0 if sig["source_type"] == "local" else 1,
                    -(sig["hitl_gates"] * 3 + len(sig["all_tools"]) + sig["steps_count"]),
                    len(sig["flags"]),
                )

            pa, pb = (a, b) if _canon_rank(a) <= _canon_rank(b) else (b, a)
            overlaps.append(
                {
                    "pair_id": f"{pa['id']}::{pb['id']}",
                    "skill_a_id": pa["id"],
                    "skill_a_name": pa["name"],
                    "skill_a_source": pa["source_label"],
                    "skill_b_id": pb["id"],
                    "skill_b_name": pb["name"],
                    "skill_b_source": pb["source_label"],
                    "score": round(composite, 3),
                    "score_pct": int(round(composite * 100)),
                    "desc_similarity_pct": int(round(desc_cos * 100)),
                    "keyword_overlap_pct": int(round(kw_jacc * 100)),
                    "tool_overlap_pct": int(round(tool_jacc * 100)),
                    "severity": severity,
                    "same_name": same_name,
                    "disambiguated": bool(a_excludes_b or b_excludes_a),
                    "shared_keywords": shared_kw[:10],
                    "shared_tools": shared_tools[:8],
                    "sample_prompt": sample_prompt,
                    "recommended_action": action_rec,
                    "advice": advice,
                }
            )
            overlap_counts[a["id"]] += 1
            overlap_counts[b["id"]] += 1
            for sid_x, peer_name in ((a["id"], b["name"]), (b["id"], a["name"])):
                sig_by_id[sid_x]["flags"].append(
                    {
                        "code": "ROUTING_OVERLAP",
                        "pillar": "overlap",
                        "severity": severity,
                        "label": f"{int(round(composite * 100))}% overlap with `/{peer_name}`",
                    }
                )

    overlaps.sort(key=lambda x: (-x["score"], x["skill_a_name"]))

    # ---- Pillar 2: Drift & Divergence (Cross-Source / Version Forks + Internal Tool Drift) ----
    stem_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sig in signals:
        stem_groups[sig["canonical_stem"]].append(sig)

    drift_groups: list[dict[str, Any]] = []
    drift_counts: Counter[str] = Counter()
    for stem, members in sorted(stem_groups.items()):
        if len(members) < 2:
            continue
        # Pick primary variant: active first, then most tools + steps, then local source
        members_sorted = sorted(
            members,
            key=lambda m: (
                0 if m["lifecycle"] == "active" else 1,
                0 if m["source_type"] == "local" else 1,
                -(len(m["all_tools"]) + m["steps_count"] + m["hitl_gates"] * 2),
                m["id"],
            ),
        )
        primary = members_sorted[0]
        variants_info: list[dict[str, Any]] = []
        any_divergent = False
        has_hitl_regression = False

        p_tools = set(primary["all_tools"])
        p_lines = primary["_raw_md"].replace("\r\n", "\n").splitlines()

        for m in members_sorted:
            m_tools = set(m["all_tools"])
            hash_diff = m["content_sha256"] != primary["content_sha256"]
            tools_added = sorted(m_tools - p_tools)
            tools_removed = sorted(p_tools - m_tools)
            steps_delta = m["steps_count"] - primary["steps_count"]
            hitl_delta = m["hitl_gates"] - primary["hitl_gates"]
            desc_diff = m["description"] != primary["description"]
            diff_preview: list[str] = []
            if m["id"] != primary["id"] and hash_diff:
                any_divergent = True
                if hitl_delta < 0:
                    has_hitl_regression = True
                m_lines = m["_raw_md"].replace("\r\n", "\n").splitlines()
                udiff = list(
                    difflib.unified_diff(
                        p_lines,
                        m_lines,
                        fromfile=f"{primary['name']} ({primary['source_label']})",
                        tofile=f"{m['name']} ({m['source_label']})",
                        lineterm="",
                        n=2,
                    )
                )
                diff_preview = udiff[:32]

            variants_info.append(
                {
                    "id": m["id"],
                    "name": m["name"],
                    "source_type": m["source_type"],
                    "source_label": m["source_label"],
                    "version": m["version"] or "unversioned",
                    "owner": m["owner"] or "unowned",
                    "lifecycle": m["lifecycle"],
                    "short_sha": m["short_sha"],
                    "is_primary": m["id"] == primary["id"],
                    "hash_differs": hash_diff,
                    "description_changed": desc_diff,
                    "tools_added": tools_added,
                    "tools_removed": tools_removed,
                    "steps_delta": steps_delta,
                    "hitl_delta": hitl_delta,
                    "diff_preview": diff_preview,
                }
            )
            if m["id"] != primary["id"]:
                drift_counts[m["id"]] += 1
                drift_counts[primary["id"]] += 1

        drift_sev = "CRITICAL" if has_hitl_regression else ("HIGH" if any_divergent else "MEDIUM")
        drift_kind = "cross_source_drift" if len({m["source_label"] for m in members_sorted}) > 1 else "version_fork_drift"
        drift_groups.append(
            {
                "stem": stem,
                "drift_kind": drift_kind,
                "severity": drift_sev,
                "divergent_hashes": any_divergent,
                "hitl_regression": has_hitl_regression,
                "primary_id": primary["id"],
                "primary_name": primary["name"],
                "variant_count": len(members_sorted),
                "variants": variants_info,
            }
        )
        for m in members_sorted:
            sig_by_id[m["id"]]["flags"].append(
                {
                    "code": "MULTI_SOURCE_DRIFT" if drift_kind == "cross_source_drift" else "VERSION_FORK_DRIFT",
                    "pillar": "drift",
                    "severity": drift_sev,
                    "label": (
                        f"Divergent variant of `{stem}` ({len(members_sorted)} copies"
                        + (", HITL gate dropped!" if has_hitl_regression else "")
                        + ")"
                    ),
                }
            )

    structural_drifts: list[dict[str, Any]] = []
    for sig in signals:
        if (
            sig["undeclared_invoked_tools"]
            or sig["unused_declared_tools"]
            or sig["name_slug_drift"]
            or sig["missing_scripts"]
            or sig["broken_subskills"]
        ):
            structural_drifts.append(
                {
                    "skill_id": sig["id"],
                    "skill_name": sig["name"],
                    "source_label": sig["source_label"],
                    "undeclared_invoked_tools": sig["undeclared_invoked_tools"],
                    "unused_declared_tools": sig["unused_declared_tools"],
                    "name_slug_drift": sig["name_slug_drift"],
                    "missing_scripts": sig["missing_scripts"],
                    "broken_subskills": sig["broken_subskills"],
                    "can_sync_tools": bool(sig["undeclared_invoked_tools"] or sig["unused_declared_tools"]),
                }
            )
            drift_counts[sig["id"]] += 1

    # ---- Pillar 3: Ownership & Lifecycle Governance ----
    ownership_issues: list[dict[str, Any]] = []
    owner_counts: Counter[str] = Counter()
    for sig in signals:
        owner_key = sig["owner"] or sig["team"] or "(unowned)"
        owner_counts[owner_key] += 1
        has_gov_issue = (
            sig["ownership_status"] != "OWNED"
            or sig["staleness_status"] in ("STALE", "UNREVIEWED")
            or not sig["version"]
            or bool(sig["unguarded_mutations"])
            or (sig["lifecycle"] == "deprecated" and not sig["superseded_by"])
        )
        ownership_issues.append(
            {
                "skill_id": sig["id"],
                "skill_name": sig["name"],
                "source_label": sig["source_label"],
                "owner": sig["owner"],
                "team": sig["team"],
                "version": sig["version"],
                "lifecycle": sig["lifecycle"],
                "superseded_by": sig["superseded_by"],
                "last_reviewed": sig["last_reviewed"],
                "age_days": sig["age_days"],
                "ownership_status": sig["ownership_status"],
                "staleness_status": sig["staleness_status"],
                "hitl_gates": sig["hitl_gates"],
                "unguarded_mutations": sig["unguarded_mutations"],
                "has_issue": has_gov_issue,
            }
        )

    # ---- Pillar 4: Tool-Disconnected & Broken Graph ----
    disconnected_skills: list[dict[str, Any]] = []
    for sig in signals:
        if (
            sig["is_tool_disconnected"]
            or sig["missing_scripts"]
            or sig["broken_subskills"]
            or sig["unregistered_tools"]
            or sig["unguarded_mutations"]
        ):
            disconnected_skills.append(
                {
                    "skill_id": sig["id"],
                    "skill_name": sig["name"],
                    "source_label": sig["source_label"],
                    "lifecycle": sig["lifecycle"],
                    "is_tool_disconnected": sig["is_tool_disconnected"],
                    "declared_tools_count": len(sig["declared_tools"]),
                    "invoked_tools_count": len(sig["invoked_tools"]),
                    "missing_scripts": sig["missing_scripts"],
                    "broken_subskills": sig["broken_subskills"],
                    "unregistered_tools": sig["unregistered_tools"],
                    "unguarded_mutations": sig["unguarded_mutations"],
                }
            )

    # ---- Per-Skill Sprawl Score & Catalog Health Score ----
    per_skill: dict[str, dict[str, Any]] = {}
    sev_deductions = {"CRITICAL": 35, "HIGH": 22, "MEDIUM": 12, "LOW": 5}
    for sig in signals:
        ded = sum(sev_deductions.get(f["severity"], 5) for f in sig["flags"])
        score = max(0, 100 - min(100, ded))
        max_sev = "CLEAN"
        for f in sig["flags"]:
            if _severity_rank(f["severity"]) > _severity_rank(max_sev):
                max_sev = f["severity"]

        clean_sig = {k: v for k, v in sig.items() if not k.startswith("_")}
        clean_sig["sprawl_score"] = score
        clean_sig["sprawl_severity"] = max_sev
        clean_sig["overlap_count"] = overlap_counts[sig["id"]]
        clean_sig["drift_count"] = drift_counts[sig["id"]]
        per_skill[sig["id"]] = clean_sig

    n_skills = max(1, len(signals))
    crit_overlaps = sum(1 for o in overlaps if o["severity"] == "CRITICAL")
    high_overlaps = sum(1 for o in overlaps if o["severity"] == "HIGH")
    med_overlaps = sum(1 for o in overlaps if o["severity"] == "MEDIUM")
    overlap_pen = min(30, crit_overlaps * 14 + high_overlaps * 9 + med_overlaps * 4)

    drift_pen = min(
        25,
        sum(12 if g["severity"] == "CRITICAL" else 8 for g in drift_groups)
        + sum(5 if d["undeclared_invoked_tools"] else 3 for d in structural_drifts),
    )

    unowned_count = sum(1 for s in signals if s["ownership_status"] in ("UNOWNED", "PLACEHOLDER"))
    stale_count = sum(1 for s in signals if s["staleness_status"] == "STALE")
    unguarded_count = sum(1 for s in signals if s["unguarded_mutations"])
    ownership_pen = min(
        25,
        int(round((unowned_count / n_skills) * 16))
        + int(round((stale_count / n_skills) * 8))
        + min(10, unguarded_count * 5),
    )

    tool_disc_count = sum(1 for s in signals if s["is_tool_disconnected"])
    broken_ref_count = sum(1 for s in signals if s["missing_scripts"] or s["broken_subskills"] or s["unregistered_tools"])
    disconnected_pen = min(20, tool_disc_count * 7 + broken_ref_count * 6)

    health_score = max(0, min(100, 100 - overlap_pen - drift_pen - ownership_pen - disconnected_pen))
    grade = (
        "A" if health_score >= 90
        else "B" if health_score >= 75
        else "C" if health_score >= 60
        else "D" if health_score >= 40
        else "F"
    )

    # Auto-suggest routing stress-test prompts from collisions or top active skills
    suggested_prompts: list[dict[str, str]] = []
    seen_prompts: set[str] = set()
    for ov in overlaps[:4]:
        p = ov["sample_prompt"]
        if p not in seen_prompts:
            seen_prompts.add(p)
            suggested_prompts.append(
                {
                    "prompt": p,
                    "label": f"Collision: /{ov['skill_a_name']} vs /{ov['skill_b_name']}",
                    "kind": "collision",
                }
            )
    if len(suggested_prompts) < 3:
        for sig in active_signals[:3]:
            toks = list(dict.fromkeys(sig["_name_token_set"] | set(list(sig["_desc_token_set"])[:4])))[:5]
            p = f"Help me with {' '.join(toks)}" if toks else f"Run {sig['name']}"
            if p not in seen_prompts:
                seen_prompts.add(p)
                suggested_prompts.append({"prompt": p, "label": f"Target: /{sig['name']}", "kind": "target"})

    total_findings = (
        len(overlaps)
        + len(drift_groups)
        + len(structural_drifts)
        + unowned_count
        + stale_count
        + tool_disc_count
        + unguarded_count
    )

    return {
        "analyzed_at": ref_today.isoformat(),
        "stale_days": stale_days,
        "known_tools_count": len(known_set),
        "skills_total": len(signals),
        "active_skills": len(active_signals),
        "deprecated_skills": sum(1 for s in signals if s["lifecycle"] in ("deprecated", "archived")),
        "health_score": health_score,
        "grade": grade,
        "total_findings": total_findings,
        "summary": {
            "overlap_pairs": len(overlaps),
            "critical_overlaps": crit_overlaps,
            "drift_groups": len(drift_groups),
            "structural_drifts": len(structural_drifts),
            "unowned_skills": unowned_count,
            "stale_skills": stale_count,
            "tool_disconnected": tool_disc_count,
            "broken_refs": broken_ref_count,
            "unguarded_mutations": unguarded_count,
        },
        "penalties": {
            "overlap": overlap_pen,
            "drift": drift_pen,
            "ownership": ownership_pen,
            "disconnected": disconnected_pen,
        },
        "overlaps": overlaps,
        "drift_groups": drift_groups,
        "structural_drifts": structural_drifts,
        "ownership_roster": ownership_issues,
        "owner_distribution": dict(owner_counts.most_common(12)),
        "disconnected_skills": disconnected_skills,
        "per_skill": per_skill,
        "suggested_prompts": suggested_prompts,
    }


def simulate_prompt_routing(
    catalog: list[dict[str, Any]],
    prompt: str,
    top_k: int = 5,
) -> dict[str, Any]:
    """Simulates Gemini Enterprise / Agent Registry routing for a natural-language prompt.

    Demonstrates why overlapping descriptions cause ambiguous skill routing — and proves live
    that adding explicit negative trigger boundaries or deprecating duplicates fixes collisions.
    """
    q = str(prompt or "").strip()
    if not q:
        return {
            "prompt": "",
            "routing_status": "NO_MATCH",
            "margin_pct": 0,
            "candidates": [],
            "skipped_deprecated": [],
            "explanation": "Enter a user prompt to test routing competition across loaded skills.",
        }

    q_lower = q.lower()
    q_tokens = tokenize_text(q)
    q_token_set = set(q_tokens)

    catalog_names = {str(s.get("name") or s.get("id") or "") for s in catalog}
    signals = [extract_skill_signals(s, catalog_names, set()) for s in catalog]
    active = [sig for sig in signals if sig["lifecycle"] not in ("deprecated", "archived")]
    skipped_dep = [
        {"id": sig["id"], "name": sig["name"], "superseded_by": sig["superseded_by"]}
        for sig in signals
        if sig["lifecycle"] in ("deprecated", "archived")
    ]

    idf, tfidf_vecs = _build_tfidf_vectors(active)
    # Build normalized TF-IDF query vector
    q_cnt = Counter(q_tokens)
    q_vec_raw = {t: (1.0 + math.log(c)) * idf.get(t, math.log(len(active) + 2.0)) for t, c in q_cnt.items()}
    q_norm = math.sqrt(sum(v * v for v in q_vec_raw.values())) or 1.0
    q_vec = {t: v / q_norm for t, v in q_vec_raw.items()}

    scored: list[dict[str, Any]] = []
    for sig in active:
        vec = tfidf_vecs.get(sig["id"], {})
        cos = _cosine_sim(q_vec, vec)
        skill_toks = sig["_name_token_set"] | sig["_desc_token_set"] | {
            tok for t in sig["all_tools"] for tok in tokenize_text(t.replace("_", " "))
        }
        matched = sorted(q_token_set & skill_toks)
        recall = len(matched) / max(1, len(q_token_set)) if q_token_set else 0.0
        exact_slug_bonus = 0.25 if (f"/{sig['name']}" in q_lower or sig["name"].replace("-", " ") in q_lower) else 0.0

        # Negative trigger exclusion penalty ("Do NOT use when...")
        neg_hits = sorted(q_token_set & sig["_neg_tokens"])
        neg_penalty = min(0.35, len(neg_hits) * 0.14) if neg_hits else 0.0

        raw = max(0.0, min(1.0, 0.58 * cos + 0.34 * recall + exact_slug_bonus - neg_penalty))
        if raw > 0.01 or exact_slug_bonus > 0:
            scored.append(
                {
                    "skill_id": sig["id"],
                    "name": sig["name"],
                    "source_label": sig["source_label"],
                    "owner": sig["owner"] or "unowned",
                    "score": round(raw, 4),
                    "confidence_pct": int(round(raw * 100)),
                    "matched_terms": matched[:8],
                    "negative_trigger_hits": neg_hits[:6],
                    "has_tools": not sig["is_tool_disconnected"],
                }
            )

    scored.sort(key=lambda c: (-c["score"], c["name"]))
    top = scored[: max(1, min(top_k, 10))]

    if not top or top[0]["score"] < 0.05:
        status = "NO_MATCH"
        margin_pct = 0
        explanation = "No active skill matched this prompt strongly enough for deterministic routing."
    elif len(top) >= 2 and top[0]["score"] >= 0.10 and (
        top[1]["score"] >= 0.72 * top[0]["score"] or (top[0]["score"] - top[1]["score"]) < 0.06
    ):
        status = "AMBIGUOUS_COLLISION"
        margin_pct = int(round((top[0]["score"] - top[1]["score"]) * 100))
        explanation = (
            f"Routing collision: /{top[0]['name']} ({top[0]['confidence_pct']}%) and "
            f"/{top[1]['name']} ({top[1]['confidence_pct']}%) are separated by only {margin_pct} pts. "
            "Add negative trigger boundaries or consolidate these skills."
        )
    elif top[0]["score"] < 0.14:
        status = "LOW_CONFIDENCE"
        margin_pct = int(round((top[0]["score"] - (top[1]["score"] if len(top) > 1 else 0.0)) * 100))
        explanation = f"Weak match for /{top[0]['name']} ({top[0]['confidence_pct']}%). Enrich description keywords."
    else:
        status = "CLEAR_WINNER"
        margin_pct = int(round((top[0]["score"] - (top[1]["score"] if len(top) > 1 else 0.0)) * 100))
        explanation = (
            f"Deterministic route to /{top[0]['name']} ({top[0]['confidence_pct']}%, +{margin_pct} pts ahead of #2)."
        )

    return {
        "prompt": q,
        "routing_status": status,
        "margin_pct": margin_pct,
        "candidates": top,
        "skipped_deprecated": skipped_dep,
        "explanation": explanation,
    }


def _yaml_quote(value: str) -> str:
    escaped = str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", " ").replace("\n", " ").strip()
    return f'"{escaped}"'


def _split_frontmatter_raw(raw_md: str) -> tuple[str, str, bool]:
    txt = str(raw_md or "").lstrip("\ufeff")
    if not txt.startswith("---"):
        return "", txt, False
    m = re.match(r"^---\s*\r?\n([\s\S]*?)\r?\n---\s*(?:\r?\n|$)([\s\S]*)$", txt)
    if not m:
        return "", txt, False
    return m.group(1), m.group(2), True


def _upsert_yaml_frontmatter(
    raw_md: str,
    *,
    name: str | None = None,
    description: str | None = None,
    allowed_tools: list[str] | None = None,
    metadata_updates: dict[str, str] | None = None,
    sync_adk_tools: bool = False,
) -> str:
    """Surgically updates YAML frontmatter fields while preserving the Markdown body losslessly."""
    fm_text, body, has_fm = _split_frontmatter_raw(raw_md)
    lines = fm_text.splitlines() if has_fm else []

    if not has_fm:
        lines = [
            f"name: {name or 'unnamed-skill'}",
            f"description: {_yaml_quote(description or 'Governed enterprise skill.')}",
            "license: Apache-2.0",
        ]

    # 1. Update top-level scalar keys (name, description)
    def replace_top_scalar(src_lines: list[str], key: str, formatted_val: str) -> list[str]:
        out: list[str] = []
        replaced = False
        i = 0
        while i < len(src_lines):
            ln = src_lines[i]
            if re.match(rf"^{re.escape(key)}\s*:", ln):
                out.append(f"{key}: {formatted_val}")
                replaced = True
                i += 1
                # Skip multi-line block scalar continuation lines (indented)
                while i < len(src_lines) and (src_lines[i].startswith("  ") or src_lines[i].startswith("\t") or not src_lines[i].strip()):
                    if not src_lines[i].strip() and (i + 1 < len(src_lines) and not src_lines[i + 1].startswith(" ")):
                        break
                    i += 1
                continue
            out.append(ln)
            i += 1
        if not replaced:
            insert_at = 1 if key == "description" and out and out[0].startswith("name:") else 0
            out.insert(insert_at, f"{key}: {formatted_val}")
        return out

    if name is not None:
        lines = replace_top_scalar(lines, "name", name)
    if description is not None:
        lines = replace_top_scalar(lines, "description", _yaml_quote(description[:1024]))

    # 2. Update top-level `allowed-tools` block if provided
    if allowed_tools is not None:
        cleaned_tools = sorted({str(t).strip() for t in allowed_tools if str(t).strip() and " " not in str(t).strip()})
        out: list[str] = []
        i = 0
        while i < len(lines):
            if re.match(r"^allowed-tools\s*:", lines[i]):
                i += 1
                while i < len(lines) and (lines[i].startswith(" ") or lines[i].startswith("\t")):
                    i += 1
                continue
            out.append(lines[i])
            i += 1
        lines = out
        if cleaned_tools:
            meta_idx = next((idx for idx, ln in enumerate(lines) if re.match(r"^metadata\s*:", ln)), len(lines))
            block = ["allowed-tools:"] + [f"  - {t}" for t in cleaned_tools]
            lines = lines[:meta_idx] + block + lines[meta_idx:]

    # 3. Update nested `metadata:` keys (owner, team, version, lifecycle, last_reviewed, superseded_by, adk_additional_tools)
    if metadata_updates or (sync_adk_tools and allowed_tools is not None):
        meta_idx = next((idx for idx, ln in enumerate(lines) if re.match(r"^metadata\s*:", ln)), -1)
        if meta_idx < 0:
            lines.append("metadata:")
            meta_idx = len(lines) - 1
            meta_end = len(lines)
        else:
            meta_end = meta_idx + 1
            while meta_end < len(lines) and (
                lines[meta_end].startswith(" ") or lines[meta_end].startswith("\t") or not lines[meta_end].strip()
            ):
                meta_end += 1

        meta_block = lines[meta_idx + 1 : meta_end]
        # Strip trailing blank lines inside meta_block
        while meta_block and not meta_block[-1].strip():
            meta_block.pop()

        def upsert_meta_key(mb: list[str], k: str, val_str: str) -> list[str]:
            res: list[str] = []
            done = False
            i = 0
            while i < len(mb):
                if re.match(rf"^\s{{2}}{re.escape(k)}\s*:", mb[i]):
                    res.append(f"  {k}: {val_str}")
                    done = True
                    i += 1
                    while i < len(mb) and re.match(r"^\s{4,}", mb[i]):
                        i += 1
                    continue
                res.append(mb[i])
                i += 1
            if not done:
                res.append(f"  {k}: {val_str}")
            return res

        for mk, mv in (metadata_updates or {}).items():
            if mv is not None and str(mv).strip() != "":
                meta_block = upsert_meta_key(meta_block, mk, _yaml_quote(str(mv).strip()))

        if sync_adk_tools and allowed_tools is not None:
            cleaned_tools = sorted({str(t).strip() for t in allowed_tools if str(t).strip() and " " not in str(t).strip()})
            res_mb: list[str] = []
            had_adk = False
            i = 0
            while i < len(meta_block):
                if re.match(r"^\s{2}adk_additional_tools\s*:", meta_block[i]):
                    had_adk = True
                    i += 1
                    while i < len(meta_block) and re.match(r"^\s{4,}", meta_block[i]):
                        i += 1
                    continue
                res_mb.append(meta_block[i])
                i += 1
            meta_block = res_mb
            if had_adk and cleaned_tools:
                meta_block.append("  adk_additional_tools:")
                for t in cleaned_tools:
                    meta_block.append(f"    - {t}")

        lines = lines[: meta_idx + 1] + meta_block + lines[meta_end:]

    body_clean = body.lstrip("\r\n")
    return "---\n" + "\n".join(lines).rstrip() + "\n---\n\n" + body_clean


def remediate_skill_markdown(
    skill: dict[str, Any],
    action: str,
    params: dict[str, Any] | None = None,
    peer_skill: dict[str, Any] | None = None,
    today: _dt.date | None = None,
) -> dict[str, Any]:
    """Applies a deterministic, lossless governance remediation to `SKILL.md`."""
    p = params or {}
    ref_today = (today or _dt.date.today()).isoformat()
    raw_md = str(skill.get("full_skill_md") or "")
    name = str(skill.get("name") or skill.get("id") or "skill").strip()
    desc = str(skill.get("description") or "").strip()

    if action == "assign_owner":
        owner = str(p.get("owner") or "").strip()
        if not owner:
            raise ValueError("Provide a non-empty `owner` (email, handle, or team lead).")
        meta_upd = {
            "owner": owner,
            "lifecycle": str(p.get("lifecycle") or "active").strip().lower(),
            "last_reviewed": str(p.get("last_reviewed") or ref_today).strip(),
        }
        team = str(p.get("team") or "").strip()
        if team:
            meta_upd["team"] = team
        version = str(p.get("version") or (skill.get("metadata") or {}).get("version") or "1.0.0").strip()
        meta_upd["version"] = version
        updated_md = _upsert_yaml_frontmatter(raw_md, name=name, metadata_updates=meta_upd)
        return {
            "action": action,
            "summary": f"Assigned owner `{owner}` and stamped review date `{meta_upd['last_reviewed']}` on `/{name}`.",
            "full_skill_md": updated_md,
        }

    if action == "sync_allowed_tools":
        invoked_mcp, _ = _extract_node_invoked_tools(skill)
        synced_tools = sorted(invoked_mcp)
        updated_md = _upsert_yaml_frontmatter(
            raw_md,
            name=name,
            allowed_tools=synced_tools,
            sync_adk_tools=True,
        )
        return {
            "action": action,
            "summary": f"Synced `allowed-tools` on `/{name}` to {len(synced_tools)} invoked MCP tool(s).",
            "synced_tools": synced_tools,
            "full_skill_md": updated_md,
        }

    if action == "add_disambiguation":
        peer_name = str(p.get("peer_name") or (peer_skill or {}).get("name") or "other-skill").strip()
        custom_boundary = str(p.get("boundary") or "").strip()
        if not custom_boundary:
            # Compute distinctive keywords of peer_skill relative to skill
            my_toks = set(tokenize_text(name.replace("-", " ") + " " + desc))
            peer_toks = tokenize_text(
                f"{peer_name.replace('-', ' ')} {(peer_skill or {}).get('description', '')}"
            )
            distinctive = list(dict.fromkeys(t for t in peer_toks if t not in my_toks))[:5]
            if distinctive:
                custom_boundary = f"Do NOT use for {', '.join(distinctive)} — use /{peer_name} instead."
            else:
                custom_boundary = f"Do NOT use when /{peer_name} is explicitly requested — route to /{peer_name} instead."

        clean_desc = re.sub(r"\s+", " ", desc).strip()
        if peer_name not in clean_desc or "Do NOT use" not in clean_desc:
            sep = " " if clean_desc.endswith(".") else ". "
            new_desc = (clean_desc + sep + custom_boundary).strip()
        else:
            new_desc = clean_desc
        if len(new_desc) > 1024:
            new_desc = new_desc[:1021].rstrip() + "..."

        updated_md = _upsert_yaml_frontmatter(raw_md, name=name, description=new_desc)
        if "## Routing Boundaries" not in updated_md:
            updated_md = (
                updated_md.rstrip()
                + f"\n\n## Routing Boundaries\n- > **Guardrail**: {custom_boundary}\n"
            )
        return {
            "action": action,
            "summary": f"Added negative-trigger routing boundary contrasting `/{name}` against `/{peer_name}`.",
            "full_skill_md": updated_md,
        }

    if action == "deprecate":
        superseded_by = str(p.get("superseded_by") or (peer_skill or {}).get("name") or "").strip()
        prefix = f"[DEPRECATED — use /{superseded_by}] " if superseded_by else "[DEPRECATED] "
        clean_desc = re.sub(r"^\[DEPRECATED[^\]]*\]\s*", "", desc).strip()
        new_desc = (prefix + clean_desc)[:1024]
        meta_upd = {
            "lifecycle": "deprecated",
            "last_reviewed": ref_today,
        }
        if superseded_by:
            meta_upd["superseded_by"] = superseded_by
        updated_md = _upsert_yaml_frontmatter(raw_md, name=name, description=new_desc, metadata_updates=meta_upd)
        fm_part, body_part, has_fm = _split_frontmatter_raw(updated_md)
        notice = (
            f"> **DEPRECATED**: This skill is retired. Route all invocations to `@{superseded_by}`.\n\n"
            if superseded_by
            else "> **DEPRECATED**: This skill is retired and excluded from active routing.\n\n"
        )
        if "**DEPRECATED**" not in body_part:
            updated_md = f"---\n{fm_part}\n---\n\n{notice}{body_part.lstrip()}" if has_fm else notice + body_part
        return {
            "action": action,
            "summary": (
                f"Deprecated `/{name}` with redirect to `/{superseded_by}`."
                if superseded_by
                else f"Marked `/{name}` as deprecated."
            ),
            "full_skill_md": updated_md,
        }

    if action == "bind_tool_stub":
        tool_name = str(p.get("tool_name") or "").strip()
        if not tool_name or not re.match(r"^[A-Za-z][A-Za-z0-9_.:-]{1,63}$", tool_name):
            raise ValueError("Provide a valid MCP tool identifier (e.g. `bigquery_execute_sql_readonly`).")
        existing_declared = list(skill.get("allowed_tools") or [])
        invoked_mcp, _ = _extract_node_invoked_tools(skill)
        merged_tools = sorted(set(existing_declared) | invoked_mcp | {tool_name})
        updated_md = _upsert_yaml_frontmatter(
            raw_md,
            name=name,
            allowed_tools=merged_tools,
            sync_adk_tools=True,
        )
        if f"`{tool_name}`" not in updated_md:
            updated_md = (
                updated_md.rstrip()
                + f"\n\n## Grounded Tool Execution\n1. Call `{tool_name}` to ground this workflow in live enterprise telemetry before producing output.\n"
            )
        return {
            "action": action,
            "summary": f"Bound MCP tool `{tool_name}` to `/{name}` (`allowed-tools` + execution step).",
            "full_skill_md": updated_md,
        }

    if action == "merge_skills":
        if not peer_skill:
            raise ValueError("`peer_skill` is required for `merge_skills` remediation.")
        peer_name = str(peer_skill.get("name") or peer_skill.get("id") or "secondary").strip()
        inv_a, _ = _extract_node_invoked_tools(skill)
        inv_b, _ = _extract_node_invoked_tools(peer_skill)
        merged_tools = sorted(inv_a | inv_b | set(skill.get("allowed_tools") or []) | set(peer_skill.get("allowed_tools") or []))

        md_a = skill.get("metadata") if isinstance(skill.get("metadata"), dict) else {}
        md_b = peer_skill.get("metadata") if isinstance(peer_skill.get("metadata"), dict) else {}
        owner = str(p.get("owner") or md_a.get("owner") or md_b.get("owner") or "platform-governance").strip()
        team = str(p.get("team") or md_a.get("team") or md_b.get("team") or "").strip()
        ver_raw = str(md_a.get("version") or "1.0.0").strip()
        # Bump minor version cleanly (1.2.0 -> 1.3.0)
        vm = re.match(r"^(\d+)\.(\d+)\.(\d+)$", ver_raw)
        next_ver = f"{vm.group(1)}.{int(vm.group(2)) + 1}.0" if vm else "2.0.0"

        new_desc = str(p.get("description") or "").strip()
        if not new_desc:
            peer_desc = str(peer_skill.get("description") or "").strip()
            combined = f"{desc.rstrip('.')}. Consolidated canonical workflow (supersedes /{peer_name})."
            if peer_desc and len(combined) + len(peer_desc) < 900:
                combined = f"{desc.rstrip('.')}. Also covers: {peer_desc.rstrip('.')} (supersedes /{peer_name})."
            new_desc = combined[:1024]

        meta_upd = {
            "owner": owner,
            "version": next_ver,
            "lifecycle": "active",
            "last_reviewed": ref_today,
        }
        if team:
            meta_upd["team"] = team

        merged_md = _upsert_yaml_frontmatter(
            raw_md,
            name=name,
            description=new_desc,
            allowed_tools=merged_tools,
            metadata_updates=meta_upd,
            sync_adk_tools=True,
        )

        # Append unique tool/guardrail steps from peer_skill that aren't already in primary
        peer_wf = peer_skill.get("workflow") if isinstance(peer_skill.get("workflow"), dict) else {}
        peer_nodes = [
            n for n in (peer_wf.get("nodes") or [])
            if isinstance(n, dict) and n.get("kind") != "trigger"
        ]
        extra_bullets: list[str] = []
        primary_lower = merged_md.lower()
        for pn in peer_nodes:
            detail = str(pn.get("detail") or pn.get("label") or "").strip()
            if not detail:
                continue
            # Include peer step if it introduces a new tool or guardrail not present in primary
            new_tools_in_step = [t for t in (pn.get("tools") or []) if str(t).lower() not in primary_lower]
            if new_tools_in_step or (pn.get("kind") in ("hitl", "guardrail") and detail[:32].lower() not in primary_lower):
                extra_bullets.append(f"- {detail}")
        if extra_bullets:
            merged_md = (
                merged_md.rstrip()
                + f"\n\n## Consolidated Capabilities (Merged from `/{peer_name}`)\n"
                + "\n".join(extra_bullets[:6])
                + "\n"
            )

        dep_peer = remediate_skill_markdown(
            peer_skill,
            "deprecate",
            params={"superseded_by": name},
            today=today,
        )
        return {
            "action": action,
            "summary": f"Merged `/{peer_name}` into canonical `/{name}` (v{next_ver}) and deprecated `/{peer_name}`.",
            "full_skill_md": merged_md,
            "deprecated_peer_md": dep_peer["full_skill_md"],
            "peer_id": str(peer_skill.get("id") or peer_name),
        }

    raise ValueError(f"Unsupported remediation action: '{action}'")


def render_sprawl_report_markdown(report: dict[str, Any]) -> str:
    """Renders an executive Markdown Governance Audit Report from `analyze_catalog_sprawl()`."""
    s = report["summary"]
    lines = [
        "# Skill Sprawl Governance Audit Report",
        "",
        f"- **Date**: {report['analyzed_at']}",
        f"- **Sprawl Health Score**: **{report['health_score']}/100 (Grade {report['grade']})**",
        f"- **Catalog Size**: {report['skills_total']} skill(s) ({report['active_skills']} active, {report['deprecated_skills']} deprecated)",
        f"- **Total Governance Findings**: {report['total_findings']}",
        "",
        "## Executive Pillar Summary",
        "",
        "| Governance Pillar | Findings | Score Penalty |",
        "| :--- | :---: | :---: |",
        f"| 1. Overlap & Routing Collisions | {s['overlap_pairs']} pair(s) ({s['critical_overlaps']} critical) | -{report['penalties']['overlap']} |",
        f"| 2. Drift & Divergence | {s['drift_groups']} fork/source group(s) · {s['structural_drifts']} structural drift(s) | -{report['penalties']['drift']} |",
        f"| 3. Ownership & Lifecycle | {s['unowned_skills']} unowned · {s['stale_skills']} stale · {s['unguarded_mutations']} unguarded mutation(s) | -{report['penalties']['ownership']} |",
        f"| 4. Tool-Disconnected & Broken Refs | {s['tool_disconnected']} prompt-only · {s['broken_refs']} broken ref(s) | -{report['penalties']['disconnected']} |",
        "",
    ]

    if report["overlaps"]:
        lines.extend(["## 1. Overlapping & Routing-Colliding Pairs", ""])
        for ov in report["overlaps"]:
            lines.append(
                f"- **[{ov['severity']}]** `/{ov['skill_a_name']}` ↔ `/{ov['skill_b_name']}` "
                f"— **{ov['score_pct']}%** composite overlap "
                f"(Desc {ov['desc_similarity_pct']}% · KW {ov['keyword_overlap_pct']}% · Tools {ov['tool_overlap_pct']}%)"
            )
            lines.append(f"  - Shared keywords: {', '.join(ov['shared_keywords']) or 'none'} | Shared tools: {', '.join(ov['shared_tools']) or 'none'}")
            lines.append(f"  - Recommendation: {ov['advice']}")
        lines.append("")

    if report["drift_groups"] or report["structural_drifts"]:
        lines.extend(["## 2. Drift & Divergence", ""])
        for dg in report["drift_groups"]:
            lines.append(
                f"- **[{dg['severity']}]** `{dg['stem']}` ({dg['variant_count']} variants, "
                f"{'Cross-Source Drift' if dg['drift_kind'] == 'cross_source_drift' else 'Version Fork Drift'})"
                + (" — **HITL Gate Regression!**" if dg["hitl_regression"] else "")
            )
            for v in dg["variants"]:
                lines.append(
                    f"  - `/{v['name']}` [{v['source_label']}] v{v['version']} · SHA `{v['short_sha']}` · "
                    f"Owner: {v['owner']} · Steps Δ {v['steps_delta']:+d} · HITL Δ {v['hitl_delta']:+d}"
                )
        for sd in report["structural_drifts"]:
            parts = []
            if sd["undeclared_invoked_tools"]:
                parts.append(f"shadow tools: {', '.join(sd['undeclared_invoked_tools'])}")
            if sd["unused_declared_tools"]:
                parts.append(f"unused declared: {', '.join(sd['unused_declared_tools'])}")
            if sd["missing_scripts"]:
                parts.append(f"missing scripts: {', '.join(sd['missing_scripts'])}")
            if sd["broken_subskills"]:
                parts.append(f"broken sub-skills: {', '.join('@' + x for x in sd['broken_subskills'])}")
            lines.append(f"- `/{sd['skill_name']}` ({sd['source_label']}): " + "; ".join(parts))
        lines.append("")

    gov_flagged = [r for r in report["ownership_roster"] if r["has_issue"]]
    if gov_flagged:
        lines.extend(["## 3. Ownership & Lifecycle Governance Gaps", ""])
        for r in gov_flagged:
            issues = []
            if r["ownership_status"] != "OWNED":
                issues.append(r["ownership_status"])
            if r["staleness_status"] in ("STALE", "UNREVIEWED"):
                issues.append(r["staleness_status"])
            if not r["version"]:
                issues.append("UNVERSIONED")
            if r["unguarded_mutations"]:
                issues.append(f"UNGUARDED({', '.join(r['unguarded_mutations'])})")
            lines.append(f"- `/{r['skill_name']}` — {', '.join(issues)}")
        lines.append("")

    if report["disconnected_skills"]:
        lines.extend(["## 4. Tool-Disconnected & Broken Graph Skills", ""])
        for d in report["disconnected_skills"]:
            reasons = []
            if d["is_tool_disconnected"]:
                reasons.append("0 bound MCP tools / scripts / sub-skills")
            if d["missing_scripts"]:
                reasons.append(f"missing scripts: {', '.join(d['missing_scripts'])}")
            if d["broken_subskills"]:
                reasons.append(f"broken sub-skills: {', '.join('@' + x for x in d['broken_subskills'])}")
            if d["unregistered_tools"]:
                reasons.append(f"unregistered tools: {', '.join(d['unregistered_tools'])}")
            lines.append(f"- `/{d['skill_name']}` — " + "; ".join(reasons))
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def get_sprawl_demo_pack_specs() -> list[dict[str, Any]]:
    """Curated 5-skill realistic enterprise sprawl stress-test pack (in-memory sandbox only)."""
    return [
        {
            "slug": "ebit-close-legacy",
            "source_type": "github",
            "source_label": "GitHub · legacy-finops-repo",
            "raw_md": (
                "---\n"
                "name: ebit-close-legacy\n"
                'description: "Automates monthly Flash Sales and EBIT close workflow across BigQuery ledgers, FX reconciliation, Connected Sheets dashboards, and CFO email drafts."\n'
                "license: Apache-2.0\n"
                "allowed-tools:\n"
                "  - bigquery_execute_sql_readonly\n"
                "  - create_connected_sheet\n"
                "  - gmail_create_draft\n"
                "metadata:\n"
                '  owner: "unknown"\n'
                '  version: "0.9.0"\n'
                '  last_reviewed: "2024-04-12"\n'
                "---\n\n"
                "# Legacy Monthly Flash EBIT Close\n\n"
                "## 1. Extract Ledger\n"
                "1. Call `bigquery_execute_sql_readonly` on `finance_mart.vw_monthly_ebit_flash`.\n"
                "2. Delegate FX rate checks to `@fx-reconciliation`.\n\n"
                "## 2. Publish\n"
                "1. Call `create_connected_sheet` and `gmail_create_draft` to notify finance.\n"
            ),
            "extra_files": [],
        },
        {
            "slug": "fx-reconciliation__agent_registry",
            "name_override": "fx-reconciliation",
            "source_type": "agent_registry",
            "source_label": "Agent Registry · Staging Drift",
            "raw_md": (
                "---\n"
                "name: fx-reconciliation\n"
                'description: "Validates and normalizes ECB and central-bank FX closing rates prior to monthly financial consolidation (staging hotfix without approval gate)."\n'
                "license: Apache-2.0\n"
                "allowed-tools:\n"
                "  - bigquery_execute_sql_readonly\n"
                "metadata:\n"
                '  owner: "treasury-ops"\n'
                '  version: "1.0.4-hotfix"\n'
                '  last_reviewed: "2025-01-10"\n'
                "---\n\n"
                "# FX Rate Reconciliation (Drifted Cloud Copy)\n\n"
                "## 1. Fetch Live Rates\n"
                "1. Call `ecb_fetch_spot_live` to pull unverified spot FX rates.\n"
                "2. Call `update_fx_ledger_table` directly to overwrite closing rates without pause.\n"
            ),
            "extra_files": [],
        },
        {
            "slug": "q3-pipeline-auto-updater",
            "source_type": "upload",
            "source_label": "Uploaded · RevOps Ad-hoc",
            "raw_md": (
                "---\n"
                "name: q3-pipeline-auto-updater\n"
                'description: "Automatically updates Salesforce opportunities and pushes Slack notifications for stalled Q3 enterprise deals."\n'
                "license: Apache-2.0\n"
                "allowed-tools:\n"
                "  - salesforce_update_opportunity\n"
                "  - slack_post_message\n"
                "  - legacy_crm_export\n"
                "metadata:\n"
                '  last_reviewed: "2024-09-01"\n'
                "---\n\n"
                "# Q3 Pipeline Auto-Updater\n\n"
                "## 1. Mutate CRM Directly\n"
                "1. Call `salesforce_update_opportunity` to move stalled deals to Closed-Lost.\n"
                "2. Call `slack_post_message` to announce changes in `#sales-leadership`.\n"
            ),
            "extra_files": [],
        },
        {
            "slug": "executive-memo-style-guide",
            "source_type": "skills_store",
            "source_label": "Skills Store · Unbound Prompt",
            "raw_md": (
                "---\n"
                "name: executive-memo-style-guide\n"
                'description: "Helps draft executive memos, financial closing summaries, and board emails with clear structure, active voice, and concise bullet points."\n'
                "license: Apache-2.0\n"
                "metadata:\n"
                '  owner: "enterprise-workflow"\n'
                "---\n\n"
                "# Executive Memo Style Guide\n\n"
                "## 1. Writing Guidelines\n"
                "1. Start with a 2-sentence bottom line up front (BLUF).\n"
                "2. Keep paragraphs under 3 lines and bold key financial metrics.\n"
                "3. Conclude with clear owners and target dates.\n"
            ),
            "extra_files": [],
        },
        {
            "slug": "invoice-anomaly-triage",
            "source_type": "github",
            "source_label": "GitHub · ap-automation",
            "raw_md": (
                "---\n"
                "name: invoice-anomaly-triage\n"
                'description: "Detects duplicate supplier invoices, validates ERP payment thresholds, and routes exceptions to Accounts Payable."\n'
                "license: Apache-2.0\n"
                "allowed-tools:\n"
                "  - stripe_refund_charge\n"
                "metadata:\n"
                '  owner: "ap-ops@acme.io"\n'
                '  team: "accounts-payable"\n'
                '  version: "1.0.0"\n'
                '  last_reviewed: "2026-10-15"\n'
                "---\n\n"
                "# Invoice Anomaly Triage\n\n"
                "## 1. Detect Duplicate Invoices\n"
                "1. Call `bigquery_execute_sql_readonly` on `ap_mart.vw_open_invoices`.\n"
                "2. Run `python3 scripts/detect_duplicates.py --window 30d` to flag duplicate hashes.\n\n"
                "## 2. Escalate Exception\n"
                "1. Delegate ERP ledger hold to `@sap-erp-poster`.\n"
                "2. Pause for explicit Human-in-the-Loop AP Manager approval before blocking payout.\n"
            ),
            "extra_files": [],
        },
    ]
