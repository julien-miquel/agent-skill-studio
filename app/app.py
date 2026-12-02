#!/usr/bin/env python3
"""Agent Skill Studio — Visual Acyclic DAG Editor, Simulator & Governance Workbench.

An open `agentskills.io` (`SKILL.md` + `.zip`) & Google Cloud Agent Registry studio supporting:
  1. Multi-Source Runtime Connectors:
       - Google Cloud Agent Registry (`agentregistry.googleapis.com/v1alpha`)
       - Gemini Enterprise & Google Cloud Skills Store (`discoveryengine` & `cloud.google.com`)
       - Local Workspace folders & `dist/*.zip` bundles (Read & Write)
       - Direct Upload / Drag-and-Drop (`.zip`, `SKILL.md`, multi-file folder) & GitHub / HTTPS URLs
  2. Zero-CDN inline SVG interactive Acyclic DAG flowchart rendering (CSP `about:srcdoc` safe),
     Kahn topological wave validation, interactive Dry-Run simulator, and live Mermaid compiler.
  3. Full Visual DAG Studio (Fan-Out / Fan-In, Conditions, HITL Gates, Guardrails, Sub-Skills)
     with lossless round-trip `SKILL.md` compilation and compliant `.zip` bundle export.
  4. 4-Pillar Skill Sprawl & Governance Center, Prompt Routing Stress-Test Simulator,
     Cloud Run IAP awareness (`X-Goog-Authenticated-User-Email`), and a light/dark web UI.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import re
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

try:
    import jwt as _pyjwt
except ImportError:
    _pyjwt = None

try:
    from google.auth.transport import requests as _google_requests
    from google.oauth2 import id_token as _google_id_token
except ImportError:
    _google_requests = None
    _google_id_token = None

_APP_DIR = str(pathlib.Path(__file__).resolve().parent)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from connectors import (  # noqa: E402
    CATEGORY_LABELS,
    classify_skill_category,
    diff_agent_registry_revisions,
    discover_gcp_mcp_tools,
    discover_gcp_sources,
    fetch_agent_registry_catalog,
    fetch_gemini_engine_attached_skills,
    import_skills_from_url,
    ingest_uploaded_payload,
    list_agent_registry_revisions,
    promote_skill_between_projects,
    publish_skill_to_gcp,
    rollback_agent_registry_revision,
    set_agent_registry_skill_state,
)
from dag_engine import (  # noqa: E402
    KEBAB_RE,
    RESERVED_SLUGS,
    VALID_NODE_KINDS,
    build_skill_zip_bytes,
    delete_skill_from_directory,
    parse_dag_step_annotation,
    save_skill_to_directory,
    serialize_workflow_to_skill_md,
    validate_dag_acyclic,
)
from enterprise_integrations import (  # noqa: E402
    STRICT_CSP_HEADER,
    FirestoreSkillOpsStore,
    audit_zero_cdn_and_csp,
    build_airgap_deployment_bundle,
    convert_otlp_traces_to_eval_cases,
    create_skillops_store,
    diff_git_skill_versions,
    export_eval_to_promptfoo_yaml,
    export_telemetry_to_otlp,
    generate_git_skill_changelog,
    get_git_skill_history,
    import_promptfoo_dataset,
    parse_otlp_traces_to_telemetry,
    release_git_skill_version,
    render_security_sarif,
    rollback_git_skill_version,
    sign_skill_zip_bundle,
    verify_skill_zip_signature,
)
from portal_ui import render_portal_html as _render_portal_ui_html  # noqa: E402
from skillops_engine import (  # noqa: E402
    CatalogIndex,
    SkillOpsStore,
    analyze_agent_skill_packs,
    analyze_runtime_telemetry,
    build_unified_diff,
    fetch_gcp_runtime_telemetry,
    generate_default_eval_cases,
    get_sample_telemetry_events,
    open_git_pull_request,
    run_skill_eval_suite,
    scan_catalog_security,
    scan_skill_bundle_security,
)
from sprawl_engine import (  # noqa: E402
    analyze_catalog_sprawl,
    compute_content_sha256,
    get_sprawl_demo_pack_specs,
    remediate_skill_markdown,
    render_sprawl_report_markdown,
    simulate_prompt_routing,
)

try:
    import yaml as _yaml  # type: ignore
except ImportError:  # pragma: no cover - stdlib fallback when PyYAML is absent
    _yaml = None

GUARDRAIL_RE = re.compile(
    r"\b("
    r"n['’]utilise\s+jamais|n['’]appelle\s+jamais|n['’]expose\s+jamais|"
    r"n['’]écris\s+jamais|strictement\s+interdit|ne\s+jamais|"
    r"do\s+not\b|don['’]t\b|never\b|strictly\s+prohibited|forbidden"
    r")\b",
    re.IGNORECASE,
)

STOP_RE = re.compile(
    r"(?:\*\*STOP\*\*|\bSTOP\s+and\b|\babort\b|\bhalt\b|\binterrompre\s+immédiatement\b|\barrêter\s+le\s+flux\b)",
    re.IGNORECASE,
)

HITL_RE = re.compile(
    r"\b("
    r"human-in-the-loop|hitl|human\s+validation(?:\s+gate)?|validation\s+humaine|confirmation\s+humaine|"
    r"confirmation\s+explicite|manual\s+\w*\s*confirmation|pause\s+for\s+.*approval|"
    r"require[sd]?\s+.*approval|souhaitez-vous\s+que\s+j['’]applique"
    r")\b",
    re.IGNORECASE,
)

SCRIPT_CMD_RE = re.compile(r"\b(?:python3?|bash|sh)\s+scripts/[\w./-]+")

BACKTICK_CALL_RE = re.compile(r"`([a-zA-Z_][a-zA-Z0-9_]{2,80})(?:\([^`\n]*\))?`")

EXCLUDED_IDENTIFIERS = frozenset(
    {
        "true",
        "false",
        "null",
        "none",
        "closing_period",
        "entity_scope",
        "critical_variance",
        "within_tolerance",
        "read_only",
        "skill_source",
        "gcp_project",
        "gcp_location",
        "app_builder_agent",
        "audit_flags",
    }
)

TOOL_PREFIXES = (
    "bigquery_",
    "create_connected_sheet",
    "update_connected_sheet",
    "gmail_",
    "drive_",
    "sap_",
    "custom_mcp_",
    "build_custom_dashboard",
    "transfer_to_agent",
    "run_skill_script",
    "load_skill_resource",
    "execute_sql",
    "simulate_",
    "get_",
    "list_",
    "search_",
    "create_",
    "update_",
    "dispatch_",
    "render_",
    "match_",
    "screen_",
    "audit_",
    "prepare_",
    "apply_",
    "validate_",
    "generate_",
    "compute_",
    "fetch_",
    "query_",
    "check_",
    "onboard_",
    "trigger_",
    "run_",
    "allocate_",
    "launch_",
    "publish_",
    "sync_",
    "analyze_",
    "recommend_",
    "export_",
)

SUBSKILL_RE = re.compile(
    r"(?:(?<![a-zA-Z0-9_.-])@([a-z0-9][a-z0-9-]{1,63})(?![a-zA-Z0-9_/-])|"
    r"\b([a-z0-9][a-z0-9-]{1,63})/SKILL\.md\b|"
    r"`(1p-skill-[a-z0-9<>_-]+)`|"
    r"(?:[Ss]kill|→|->)\s*`([a-z0-9]+(?:-[a-z0-9]+){2,})`)"
)

NON_SUBSKILL_AT_TOKENS = frozenset(
    {
        # CSS at-rules & Tailwind directives
        "media",
        "keyframes",
        "layer",
        "supports",
        "property",
        "starting-style",
        "import",
        "font-face",
        "container",
        "scope",
        "page",
        "charset",
        "namespace",
        "counter-style",
        "font-palette-values",
        "position-try",
        "view-transition",
        "custom-media",
        "tailwind",
        "apply",
        "theme",
        "utility",
        "variant",
        "plugin",
        "source",
        "config",
        "reference",
        # JSDoc / TypeScript / Python / Java / Swift lowercase compiler attributes & placeholders
        "param",
        "params",
        "returns",
        "return",
        "deprecated",
        "override",
        "example",
        "examples",
        "todo",
        "fixme",
        "type",
        "typedef",
        "template",
        "throws",
        "see",
        "link",
        "since",
        "author",
        "version",
        "default",
        "readonly",
        "internal",
        "public",
        "private",
        "protected",
        "staticmethod",
        "classmethod",
        "dataclass",
        "abstractmethod",
        "available",
        "unchecked",
        "inline",
        "concurrent",
        "specialized",
        "escaping",
        "autoclosure",
        "discardableresult",
        "objc",
        "nonobjc",
        "frozen",
        "inlinable",
        "usablefrominline",
        "preconcurrency",
        "unknown",
        "main",
        "implementation",
        "diagnose",
        "argument",
        "foo",
        "bar",
        "baz",
        "click",
        "skill",
        "user",
        "team",
        "here",
        "channel",
        "everyone",
        "all",
    }
)

PURE_PROHIBITION_START_RE = re.compile(
    r"^(?:⚠️\s*)?(?:"
    r"n['’][a-zàâçéèêëîïôûùüÿñæœ]+\s+jamais|"
    r"ne\s+jamais|"
    r"il\s+est\s+(?:strictement\s+)?interdit|"
    r"do\s+not\b|don['’]t\b|never\b"
    r")",
    re.IGNORECASE,
)


def _fallback_yaml_parse(block: str) -> dict[str, Any]:
    """Minimal stdlib YAML frontmatter parser used when PyYAML is absent or encounters unquoted colons."""
    result: dict[str, Any] = {}
    lines = block.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = re.match(r"^([a-zA-Z0-9_-]+):\s*(.*)$", line)
        if not m:
            i += 1
            continue
        key, val = m.group(1), m.group(2).strip()
        if val in ("", ">", "|"):
            collected_list: list[str] = []
            collected_dict: dict[str, Any] = {}
            is_dict = False
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or not lines[i].strip()):
                raw_sub = lines[i]
                s = raw_sub.strip()
                if not s:
                    i += 1
                    continue
                if s.startswith("- "):
                    collected_list.append(s[2:].strip().strip("\"'"))
                    i += 1
                elif val == "" and re.match(r"^  ([a-zA-Z0-9_-]+):\s*(.*)$", raw_sub):
                    is_dict = True
                    sm = re.match(r"^  ([a-zA-Z0-9_-]+):\s*(.*)$", raw_sub)
                    assert sm is not None
                    sk, sv = sm.group(1), sm.group(2).strip()
                    if sv == "":
                        sub_items: list[str] = []
                        i += 1
                        while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
                            ss = lines[i].strip()
                            if ss.startswith("- "):
                                sub_items.append(ss[2:].strip().strip("\"'"))
                            elif ss:
                                sub_items.append(ss.strip("\"'"))
                            i += 1
                        collected_dict[sk] = sub_items
                    else:
                        collected_dict[sk] = sv.strip("\"'")
                        i += 1
                else:
                    collected_list.append(s)
                    i += 1
            if val in (">", "|"):
                result[key] = " ".join(collected_list).strip()
            elif is_dict:
                result[key] = collected_dict
            else:
                result[key] = collected_list
            continue
        result[key] = val.strip("\"'")
        i += 1
    return result


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str, bool]:
    """Returns (frontmatter_dict, markdown_body, has_valid_frontmatter)."""
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?", raw)
    if not match:
        return {}, raw, False
    fm_text = match.group(1)
    body = raw[match.end() :].strip()
    if _yaml is not None:
        try:
            parsed = _yaml.safe_load(fm_text)
            if isinstance(parsed, dict):
                return parsed, body, True
            return {}, body, False
        except Exception:
            fallback = _fallback_yaml_parse(fm_text)
            if fallback.get("name"):
                fallback["_yaml_unquoted_warning"] = True
                return fallback, body, True
            return {}, body, False
    return _fallback_yaml_parse(fm_text), body, True


def sanitize_label(text: str, max_len: int = 132) -> str:
    # `<` and `>` are kept so comparison thresholds stay readable; the SVG renderer escapes them
    # and the Mermaid exporter encodes `<` (see `_render_mermaid_source`).
    cleaned = re.sub(r"[`*#\[\]{}\"|]", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cut = cleaned[: max_len - 1].rstrip()
        if " " in cut[max_len // 2 :]:
            cut = cut.rsplit(" ", 1)[0].rstrip(" ,;:")
        return cut + "…"
    return cleaned or "Step"


def extract_tools_and_subskills(text: str, declared_tools: set[str]) -> tuple[list[str], list[str]]:
    tools: list[str] = []
    for sm in SCRIPT_CMD_RE.finditer(text):
        val = sm.group(0)
        if val not in tools:
            tools.append(val)

    for bm in BACKTICK_CALL_RE.finditer(text):
        cand = bm.group(1)
        low = cand.lower()
        if low in EXCLUDED_IDENTIFIERS or low == "load_skill":
            continue
        if cand in declared_tools or low.startswith(TOOL_PREFIXES) or "__" in low:
            if cand not in tools:
                tools.append(cand)

    for dt in sorted(declared_tools):
        if re.search(rf"\b{re.escape(dt)}\b", text) and dt not in tools:
            tools.append(dt)

    subskills: list[str] = []
    for m in SUBSKILL_RE.finditer(text):
        at_token = m.group(1)
        if at_token and at_token.lower() in NON_SUBSKILL_AT_TOKENS:
            continue
        target = (at_token or m.group(2) or m.group(3) or m.group(4) or "").lower()
        if target and target not in subskills:
            subskills.append(target)

    return tools, subskills


def classify_step(text: str, declared_tools: set[str]) -> tuple[str, list[str], list[str]]:
    """Classifies a step into guardrail | stop | hitl | subskill | tool | step."""
    plain = re.sub(r"[*_`]+", "", text).strip()
    tools, subskills = extract_tools_and_subskills(text, declared_tools)
    if PURE_PROHIBITION_START_RE.search(plain):
        return "guardrail", [], subskills
    if STOP_RE.search(text) or STOP_RE.search(plain):
        return "stop", tools, subskills
    if GUARDRAIL_RE.search(plain) and not tools and not subskills:
        return "guardrail", [], subskills
    if HITL_RE.search(plain) and not GUARDRAIL_RE.search(plain):
        return "hitl", tools, subskills
    if subskills and not tools:
        return "subskill", tools, subskills
    if tools:
        return "tool", tools, subskills
    if subskills:
        return "subskill", tools, subskills
    if GUARDRAIL_RE.search(plain):
        return "guardrail", tools, subskills
    return "step", tools, subskills


def compile_skill_workflow(meta: dict[str, Any], body: str) -> dict[str, Any]:
    """Compiles SKILL.md Markdown body into a structured Acyclic DAG + Mermaid source.

    Supports both:
      - Standard sequential / IF-ELSE Markdown workflows (100% backward compatible, EN & FR).
      - Explicit DAG annotations `**[ID]** (type: ... | after: P1, P2 [YES] | output: var | join: all)`
        supporting arbitrary fan-out, fan-in convergence, skip-edges, and cycle auditing.
    """
    declared_tools: set[str] = set()
    if isinstance(meta.get("allowed-tools"), list):
        declared_tools.update(str(x) for x in meta["allowed-tools"])
    elif isinstance(meta.get("allowed-tools"), str):
        declared_tools.update(meta["allowed-tools"].split())
    md_block = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    if isinstance(md_block.get("adk_additional_tools"), list):
        declared_tools.update(str(x) for x in md_block["adk_additional_tools"])

    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in body.splitlines():
        h2 = re.match(r"^##\s+(.+)", line)
        if h2:
            if cur:
                sections.append(cur)
            cur = {"title": h2.group(1).strip(), "lines": []}
        elif cur is not None:
            cur["lines"].append(line)
        else:
            if line.strip() and not line.startswith("# ") and not line.strip().startswith("<!--"):
                cur = {"title": "Overview", "lines": [line]}
    if cur:
        sections.append(cur)

    skill_name = str(meta.get("name", "skill"))
    trig_type = str(md_block.get("trigger_type") or "manual")
    nodes: list[dict[str, Any]] = [
        {
            "id": "TRIG",
            "kind": "trigger",
            "phase": "Trigger",
            "label": f"/{skill_name}",
            "detail": str(meta.get("description", "")),
            "tools": [],
            "subskills": [],
            "trigger_type": trig_type,
        }
    ]
    edges: list[dict[str, str]] = []
    deferred_edges: list[dict[str, str]] = []
    used_ids: set[str] = {"TRIG"}
    prev_ids = ["TRIG"]
    seq = 0
    all_tools: set[str] = set(declared_tools)
    all_subskills: set[str] = set()
    stats: dict[str, Any] = {
        "phases": len(sections),
        "steps": 0,
        "tools": 0,
        "branches": 0,
        "hitl_gates": 0,
        "guardrails": 0,
        "parallel_nodes": 0,
        "merge_nodes": 0,
    }

    def next_id(prefix: str = "S") -> str:
        nonlocal seq
        while True:
            seq += 1
            cand = f"{prefix}{seq}"
            if cand not in used_ids:
                used_ids.add(cand)
                return cand

    def bump_kind_stat(kind: str) -> None:
        if kind == "tool":
            stats["tools"] += 1
        elif kind == "branch":
            stats["branches"] += 1
        elif kind == "hitl":
            stats["hitl_gates"] += 1
        elif kind == "guardrail":
            stats["guardrails"] += 1
        elif kind == "parallel":
            stats["parallel_nodes"] += 1
        elif kind == "merge":
            stats["merge_nodes"] += 1

    if_pattern = re.compile(r"^[-*]\s+(?:\*\*(?:IF|SI)\*\*|(?:If|Si))\s+(.+?)\s*:?\s*$", re.IGNORECASE)
    else_pattern = re.compile(
        r"^[-*]\s+\*\*(?:ELSE|SINON)\*\*\s*:?\s*$|^[-*]\s+(?:Else|Sinon)\s*:?\s*$",
        re.IGNORECASE,
    )

    for sec in sections:
        phase_title = sec["title"]
        lines = sec["lines"]
        i = 0
        in_code = False
        section_added = False

        while i < len(lines):
            raw_line = lines[i]
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                in_code = not in_code
                i += 1
                continue
            if in_code or not stripped or stripped.startswith("<!--"):
                i += 1
                continue

            # Blockquote guardrail / note
            if stripped.startswith(">"):
                quote_txt = stripped.lstrip("> ").strip()
                nid = next_id("G")
                kind, tf, sf = classify_step(quote_txt, declared_tools)
                all_tools.update(tf)
                all_subskills.update(sf)
                stats["steps"] += 1
                bump_kind_stat(kind)
                nodes.append(
                    {
                        "id": nid,
                        "kind": kind,
                        "phase": phase_title,
                        "label": sanitize_label(quote_txt),
                        "detail": quote_txt,
                        "tools": tf,
                        "subskills": sf,
                    }
                )
                for pid in prev_ids:
                    edges.append({"from": pid, "to": nid, "label": ""})
                prev_ids = [nid]
                section_added = True
                i += 1
                continue

            # Explicit IF / ELSE or Si / Sinon block
            m_if = if_pattern.match(stripped)
            if m_if:
                cond_id = next_id("COND")
                stats["branches"] += 1
                cond_raw = m_if.group(1).strip()
                nodes.append(
                    {
                        "id": cond_id,
                        "kind": "branch",
                        "phase": phase_title,
                        "label": f"IF {sanitize_label(cond_raw, 108)} ?",
                        "detail": cond_raw,
                        "tools": [],
                        "subskills": [],
                    }
                )
                for pid in prev_ids:
                    edges.append({"from": pid, "to": cond_id, "label": ""})

                i += 1
                yes_items: list[str] = []
                while i < len(lines):
                    nxt = lines[i]
                    if else_pattern.match(nxt.strip()):
                        break
                    if nxt.strip() and not nxt.startswith("  "):
                        break
                    m_sub = re.match(r"^\s+(?:\d+\.|[-*])\s+(.+)", nxt)
                    if m_sub:
                        yes_items.append(m_sub.group(1).strip())
                    i += 1

                no_items: list[str] = []
                if i < len(lines) and else_pattern.match(lines[i].strip()):
                    i += 1
                    while i < len(lines):
                        nxt = lines[i]
                        if nxt.strip() and not nxt.startswith("  "):
                            break
                        m_sub = re.match(r"^\s+(?:\d+\.|[-*])\s+(.+)", nxt)
                        if m_sub:
                            no_items.append(m_sub.group(1).strip())
                        i += 1

                tails: list[str] = []
                for branch_lbl, items in (("YES", yes_items), ("ELSE", no_items)):
                    parent = cond_id
                    first = True
                    for item in items:
                        bid = next_id("B")
                        kind, tf, sf = classify_step(item, declared_tools)
                        all_tools.update(tf)
                        all_subskills.update(sf)
                        stats["steps"] += 1
                        bump_kind_stat(kind)
                        nodes.append(
                            {
                                "id": bid,
                                "kind": kind,
                                "phase": phase_title,
                                "label": sanitize_label(item),
                                "detail": item,
                                "tools": tf,
                                "subskills": sf,
                                "branch": branch_lbl,
                            }
                        )
                        edges.append({"from": parent, "to": bid, "label": branch_lbl if first else ""})
                        first = False
                        parent = bid
                    if items:
                        tails.append(parent)
                if not no_items:
                    tails.append(cond_id)
                prev_ids = tails or [cond_id]
                section_added = True
                continue

            # Standard numbered / bulleted step (supports BOTH plain steps AND explicit DAG annotations!)
            m_step = re.match(r"^(?:\d+\.|[-*])\s+(.+)", stripped)
            if m_step:
                step_txt = m_step.group(1).strip()
                dag_ann = parse_dag_step_annotation(step_txt)
                j = i + 1
                sub_lines: list[str] = []
                while j < len(lines) and (
                    lines[j].startswith("   ")
                    or lines[j].startswith("\t")
                    or (dag_ann is not None and lines[j].startswith("  ") and not re.match(r"^\s*[-*]\s+\*\*\[", lines[j]))
                    or lines[j].strip().startswith("```")
                    or (sub_lines and sub_lines[-1].startswith("```") and not lines[j].strip().startswith("```"))
                ):
                    sub_lines.append(lines[j].strip())
                    j += 1

                if dag_ann is not None:
                    nid = dag_ann["id"]
                    if nid in used_ids:
                        nid = next_id(nid)
                    else:
                        used_ids.add(nid)
                    body_head = dag_ann["text"]
                    full_step = (body_head + "\n" + "\n".join(sub_lines)).strip()
                    inferred_kind, tf, sf = classify_step(full_step, declared_tools)
                    kind = dag_ann["kind"] or inferred_kind
                    if kind not in VALID_NODE_KINDS or kind == "trigger":
                        kind = inferred_kind
                    all_tools.update(tf)
                    all_subskills.update(sf)
                    stats["steps"] += 1
                    bump_kind_stat(kind)

                    node_obj: dict[str, Any] = {
                        "id": nid,
                        "kind": kind,
                        "phase": phase_title,
                        "label": sanitize_label(body_head),
                        "detail": full_step,
                        "tools": tf,
                        "subskills": sf,
                    }
                    if dag_ann["output_var"]:
                        node_obj["output_var"] = dag_ann["output_var"]
                    if dag_ann["join_policy"]:
                        node_obj["join_policy"] = dag_ann["join_policy"]
                    elif kind == "merge":
                        node_obj["join_policy"] = "all"

                    if dag_ann["has_deps_clause"]:
                        if len(dag_ann["deps"]) == 1 and dag_ann["deps"][0][1].upper() in ("YES", "ELSE", "OUI", "SINON"):
                            node_obj["branch"] = dag_ann["deps"][0][1].upper()
                        for parent_id, edge_lbl in dag_ann["deps"]:
                            deferred_edges.append({"from": parent_id, "to": nid, "label": edge_lbl})
                    else:
                        for pid in prev_ids:
                            edges.append({"from": pid, "to": nid, "label": ""})

                    nodes.append(node_obj)
                    prev_ids = [nid]
                else:
                    full_step = (step_txt + "\n" + "\n".join(sub_lines)).strip()
                    nid = next_id("S")
                    kind, tf, sf = classify_step(full_step, declared_tools)
                    all_tools.update(tf)
                    all_subskills.update(sf)
                    stats["steps"] += 1
                    bump_kind_stat(kind)
                    nodes.append(
                        {
                            "id": nid,
                            "kind": kind,
                            "phase": phase_title,
                            "label": sanitize_label(step_txt),
                            "detail": full_step,
                            "tools": tf,
                            "subskills": sf,
                        }
                    )
                    for pid in prev_ids:
                        edges.append({"from": pid, "to": nid, "label": ""})
                    prev_ids = [nid]

                section_added = True
                i = j
                continue

            i += 1

        if not section_added:
            prose = " ".join(
                x.strip() for x in lines if x.strip() and not x.strip().startswith("#") and not x.strip().startswith("<!--")
            )
            if len(prose) > 12:
                nid = next_id("S")
                kind, tf, sf = classify_step(prose, declared_tools)
                all_tools.update(tf)
                all_subskills.update(sf)
                stats["steps"] += 1
                bump_kind_stat(kind)
                nodes.append(
                    {
                        "id": nid,
                        "kind": kind,
                        "phase": phase_title,
                        "label": sanitize_label(f"{phase_title}: {prose}"),
                        "detail": prose,
                        "tools": tf,
                        "subskills": sf,
                    }
                )
                for pid in prev_ids:
                    edges.append({"from": pid, "to": nid, "label": ""})
                prev_ids = [nid]

    # Exclude declared DAG output variables from heuristic backtick tool detection
    output_var_names = {str(n.get("output_var", "")).lower() for n in nodes if n.get("output_var")}
    if output_var_names:
        for n in nodes:
            if n.get("tools"):
                n["tools"] = [t for t in n["tools"] if t.lower() not in output_var_names or t in declared_tools]
        all_tools = {t for t in all_tools if t.lower() not in output_var_names or t in declared_tools}

    # Merge explicit deferred DAG edges (allows forward references & captures hand-authored cycles)
    seen_e = {(e["from"], e["to"], e["label"]) for e in edges}
    for de in deferred_edges:
        k = (de["from"], de["to"], de["label"])
        if k not in seen_e:
            seen_e.add(k)
            edges.append(de)

    dag_info = validate_dag_acyclic(nodes, edges)
    stats["waves"] = dag_info["max_depth"]
    stats["max_parallelism"] = dag_info["max_parallelism"]
    stats["edges"] = dag_info["edge_count"]
    stats["is_acyclic"] = dag_info["is_acyclic"]

    mermaid = _render_mermaid_source(nodes, edges)
    return {
        "nodes": nodes,
        "edges": edges,
        "dag": dag_info,
        "mermaid": mermaid,
        "tools": sorted(all_tools),
        "subskills": sorted(all_subskills),
        "stats": stats,
    }


def _render_mermaid_source(nodes: list[dict[str, Any]], edges: list[dict[str, str]]) -> str:
    lines = ["flowchart TD"]
    icons = {
        "trigger": "⚡",
        "tool": "🔧",
        "subskill": "🧩",
        "branch": "🔀",
        "parallel": "⚡",
        "merge": "🔗",
        "hitl": "👤",
        "guardrail": "🛡️",
        "stop": "🛑",
        "step": "•",
    }
    for n in nodes:
        nid = str(n.get("id", "N"))
        kind = str(n.get("kind", "step"))
        # Mermaid renders labels as HTML: encode `<` with its entity code so it can never open a tag.
        lbl = sanitize_label(str(n.get("label") or nid), 64).replace("<", "#lt;")
        icon = icons.get(kind, "•")
        if kind == "trigger":
            lines.append(f'    {nid}(["{icon} {lbl}"]):::trigger')
        elif kind == "branch":
            lines.append(f'    {nid}{{"{icon} {lbl}"}}:::branch')
        elif kind == "parallel":
            lines.append(f'    {nid}{{{{"{icon} {lbl}"}}}}:::parallel')
        elif kind == "merge":
            lines.append(f'    {nid}(("{icon} {lbl}")):::merge')
        elif kind == "subskill":
            lines.append(f'    {nid}[["{icon} {lbl}"]]:::subskill')
        elif kind in ("hitl", "stop", "tool", "guardrail"):
            lines.append(f'    {nid}["{icon} {lbl}"]:::{kind}')
        else:
            lines.append(f'    {nid}["{lbl}"]')

    for e in edges:
        src = str(e.get("from", ""))
        dst = str(e.get("to", ""))
        elbl = str(e.get("label") or "")
        if not src or not dst:
            continue
        if elbl:
            lines.append(f'    {src} -->|"{elbl}"| {dst}')
        else:
            lines.append(f'    {src} --> {dst}')

    lines.extend(
        [
            "    classDef trigger fill:#1a73e8,stroke:#1557b0,color:#ffffff,stroke-width:2px;",
            "    classDef tool fill:#e6f4ea,stroke:#1e8e3e,color:#0d652d,stroke-width:2px;",
            "    classDef subskill fill:#f3e8fd,stroke:#9334e6,color:#681da8,stroke-width:2px;",
            "    classDef branch fill:#fef7e0,stroke:#f9ab00,color:#b06000,stroke-width:2px;",
            "    classDef parallel fill:#e0f2fe,stroke:#0284c7,color:#075985,stroke-width:2px;",
            "    classDef merge fill:#eef2ff,stroke:#4f46e5,color:#3730a3,stroke-width:2px;",
            "    classDef hitl fill:#fef7e0,stroke:#e37400,color:#b06000,stroke-width:2px;",
            "    classDef guardrail fill:#f1f5f9,stroke:#475569,color:#1e293b,stroke-dasharray: 4 2;",
            "    classDef stop fill:#fce8e6,stroke:#d93025,color:#a50e0e,stroke-width:2px;",
        ]
    )
    return "\n".join(lines)


def validate_agent_registry_compliance(
    folder_name: str,
    skill_filename: str,
    raw_md: str,
    meta: dict[str, Any],
    has_fm: bool,
    total_bytes: int,
    max_file_bytes: int,
    max_depth: int,
    zip_bytes: int | None = None,
    workflow: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Validates against `agentskills.io`, Google Cloud Agent Registry (`skill.proto`), and DAG acyclicity."""
    checks: list[dict[str, str]] = []

    if skill_filename == "SKILL.md":
        checks.append({"status": "PASS", "rule": "Root file named `SKILL.md` (exact case)"})
    else:
        checks.append(
            {
                "status": "WARN",
                "rule": f"File named `{skill_filename}` instead of `SKILL.md` (Agent Registry requires `SKILL.md`)",
            }
        )

    if not has_fm:
        checks.append({"status": "FAIL", "rule": "Missing or invalid YAML `---` frontmatter"})
        return checks

    if meta.get("_yaml_unquoted_warning"):
        checks.append(
            {
                "status": "WARN",
                "rule": 'Frontmatter contains unquoted `:` in `description` — wrap value in `"..."` for strict YAML',
            }
        )

    name = str(meta.get("name", ""))
    desc = str(meta.get("description", ""))

    if name and 1 <= len(name) <= 64 and KEBAB_RE.match(name) and name == folder_name:
        checks.append({"status": "PASS", "rule": f"Valid `name` identifier (`{name}`, kebab-case <= 64)"})
    else:
        checks.append(
            {
                "status": "FAIL",
                "rule": f"Invalid `name` identifier (`{name}` vs folder `{folder_name}`, kebab-case <= 64 required)",
            }
        )

    if 1 <= len(desc) <= 1024:
        checks.append({"status": "PASS", "rule": f"Compliant `description` field ({len(desc)} / 1024 chars)"})
    else:
        checks.append({"status": "FAIL", "rule": f"`description` out of bounds ({len(desc)} / 1024 chars)"})

    if workflow is not None:
        dag = workflow.get("dag") or validate_dag_acyclic(workflow.get("nodes", []), workflow.get("edges", []))
        if not dag["is_acyclic"]:
            cyc_txt = " → ".join(dag["cycles"][0]) if dag["cycles"] else "cycle detected"
            checks.append({"status": "FAIL", "rule": f"Cyclic DAG graph prohibited: {cyc_txt}"})
        elif dag.get("dangling_edges"):
            checks.append(
                {
                    "status": "WARN",
                    "rule": f"Acyclic DAG graph but {len(dag['dangling_edges'])} edge(s) reference a missing node",
                }
            )
        elif dag.get("orphans"):
            checks.append(
                {
                    "status": "WARN",
                    "rule": f"Acyclic DAG ({dag['max_depth']} waves) with {len(dag['orphans'])} unreachable node(s): {', '.join(dag['orphans'])}",
                }
            )
        else:
            checks.append(
                {
                    "status": "PASS",
                    "rule": (
                        f"Valid Acyclic DAG ({dag['max_depth']} wave(s), "
                        f"max parallelism ×{dag['max_parallelism']}, {len(dag['fan_in_nodes'])} fan-in merge(s))"
                    ),
                }
            )

    if len(raw_md) <= 500_000 and max_file_bytes <= 1_048_576 and total_bytes <= 10_485_760 and max_depth <= 8:
        zip_note = f", .zip archive = {zip_bytes} bytes <= 500 KB" if zip_bytes is not None else ""
        if zip_bytes is not None and zip_bytes > 512_000:
            checks.append({"status": "FAIL", "rule": f"`.zip` archive exceeds limit ({zip_bytes} > 512,000 bytes)"})
        else:
            checks.append(
                {
                    "status": "PASS",
                    "rule": f"Agent Registry quotas met ({total_bytes} bytes uncompressed <= 10 MB{zip_note})",
                }
            )
    else:
        checks.append({"status": "FAIL", "rule": "Exceeded Agent Registry bundle size or folder depth limits"})

    return checks


def _build_skill_record(
    slug: str,
    urn: str,
    scan_state: str,
    skill_filename: str,
    raw: str,
    files_inv: list[dict[str, Any]],
    total_b: int,
    max_b: int,
    max_depth: int,
    zip_bytes: int | None = None,
    extra_files: list[dict[str, str]] | None = None,
    state: str = "STATE_ACTIVE",
    display_name: str | None = None,
    override_description: str | None = None,
    source_type: str = "local",
    source_label: str = "Local Workspace",
) -> dict[str, Any]:
    meta, body, has_fm = parse_frontmatter(raw)
    wf = compile_skill_workflow(meta, body)
    checks = validate_agent_registry_compliance(
        slug,
        skill_filename,
        raw,
        meta,
        has_fm,
        total_b,
        max_b,
        max_depth,
        zip_bytes=zip_bytes,
        workflow=wf,
    )
    md_block = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    raw_allowed = meta.get("allowed-tools")
    allowed_tools: list[str] = []
    if isinstance(raw_allowed, list):
        allowed_tools = [str(x) for x in raw_allowed if str(x).strip()]
    elif isinstance(raw_allowed, str):
        allowed_tools = [x for x in raw_allowed.split() if x.strip()]
    if not allowed_tools and isinstance(md_block.get("adk_additional_tools"), list):
        allowed_tools = [str(x) for x in md_block["adk_additional_tools"] if str(x).strip()]

    resolved_name = display_name or str(meta.get("name") or slug)
    resolved_desc = override_description if override_description is not None else str(meta.get("description") or "")
    cat_key = classify_skill_category(slug, resolved_name, resolved_desc, wf.get("tools"))

    return {
        "id": slug,
        "urn": urn,
        "name": resolved_name,
        "description": resolved_desc,
        "license": str(meta.get("license") or "Apache-2.0"),
        "state": state,
        "scan_state": scan_state,
        "source_type": source_type,
        "source_label": source_label,
        "sub_source": source_label,
        "category": cat_key,
        "category_label": CATEGORY_LABELS.get(cat_key, "General & Ops"),
        "metadata": md_block,
        "allowed_tools": allowed_tools,
        "trigger_type": str(md_block.get("trigger_type") or "manual"),
        "trigger_schedule": str(md_block.get("trigger_schedule") or ""),
        "trigger_event": str(md_block.get("trigger_event") or ""),
        "input_variables": md_block.get("input_variables") if isinstance(md_block.get("input_variables"), list) else [],
        "files": files_inv,
        "extra_files": extra_files or [],
        "workflow": wf,
        "compliance": checks,
        "raw_markdown": body,
        "full_skill_md": raw,
        "content_sha256": compute_content_sha256(raw),
    }


def build_sprawl_demo_pack_skills() -> list[dict[str, Any]]:
    """Compiles the 5-skill in-memory Sprawl Governance Stress-Test Sandbox."""
    records: list[dict[str, Any]] = []
    for spec in get_sprawl_demo_pack_specs():
        raw_md = spec["raw_md"]
        raw_bytes = raw_md.encode("utf-8")
        slug = spec["slug"]
        rec = _build_skill_record(
            slug=slug,
            urn=f"urn:skill:sandbox:{spec['source_type']}:{slug}",
            scan_state="SPRAWL_SANDBOX",
            skill_filename="SKILL.md",
            raw=raw_md,
            files_inv=[{"path": f"{slug}/SKILL.md", "size_bytes": len(raw_bytes)}],
            total_b=len(raw_bytes),
            max_b=len(raw_bytes),
            max_depth=2,
            extra_files=spec.get("extra_files") or [],
            display_name=spec.get("name_override"),
            source_type=spec["source_type"],
            source_label=spec["source_label"],
        )
        rec["is_sprawl_sandbox"] = True
        records.append(rec)
    return records


def _load_single_zip(zip_path: pathlib.Path, source_label: str = "Local Workspace") -> dict[str, Any] | None:
    extra_files: list[dict[str, str]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = [zi for zi in zf.infolist() if not zi.is_dir() and "__MACOSX" not in zi.filename]
        md_candidates = [zi for zi in infos if pathlib.PurePosixPath(zi.filename).name.lower() == "skill.md"]
        if not md_candidates:
            return None
        md_info = sorted(md_candidates, key=lambda x: len(x.filename))[0]
        raw = zf.read(md_info.filename).decode("utf-8")
        files_inv = [{"path": zi.filename, "size_bytes": zi.file_size} for zi in infos]
        total_b = sum(f["size_bytes"] for f in files_inv)
        max_b = max((f["size_bytes"] for f in files_inv), default=0)
        max_depth = max((len(pathlib.PurePosixPath(f["path"]).parts) for f in files_inv), default=1)
        skill_filename = pathlib.PurePosixPath(md_info.filename).name
        prefix = pathlib.PurePosixPath(md_info.filename).parent
        for zi in infos:
            if zi.filename == md_info.filename or zi.file_size > 100_000:
                continue
            try:
                rel = pathlib.PurePosixPath(zi.filename).relative_to(prefix).as_posix() if str(prefix) != "." else zi.filename
                extra_files.append({"path": rel, "content": zf.read(zi.filename).decode("utf-8")})
            except Exception:
                continue

    slug = zip_path.stem
    return _build_skill_record(
        slug=slug,
        urn=f"urn:skill:local:zip:private-{slug}",
        scan_state="LOCAL_ZIP",
        skill_filename=skill_filename,
        raw=raw,
        files_inv=files_inv,
        total_b=total_b,
        max_b=max_b,
        max_depth=max_depth,
        zip_bytes=zip_path.stat().st_size,
        extra_files=extra_files,
        source_type="local",
        source_label=source_label,
    )


def load_skills_from_directory(
    skills_dir: pathlib.Path,
    source_label: str = "Local Workspace",
) -> list[dict[str, Any]]:
    """Loads `<skills_dir>/<skill>/SKILL.md` folders and standalone `.zip` bundles."""
    catalog: list[dict[str, Any]] = []
    if not skills_dir.exists():
        return catalog

    dist_dir = skills_dir / "dist"
    seen_slugs: set[str] = set()

    for entry in sorted(skills_dir.iterdir()):
        if entry.name.startswith(".") or entry.name in RESERVED_SLUGS:
            continue
        if entry.is_dir():
            skill_md = entry / "SKILL.md"
            if not skill_md.exists():
                alt = entry / "skill.md"
                if alt.exists():
                    skill_md = alt
                else:
                    continue
            raw = skill_md.read_text(encoding="utf-8")
            files_inv: list[dict[str, Any]] = []
            extra_files: list[dict[str, str]] = []
            total_b = 0
            max_b = 0
            max_depth = 1
            for fp in sorted(entry.rglob("*")):
                if fp.is_file() and "__pycache__" not in fp.parts:
                    rel = fp.relative_to(entry)
                    sz = fp.stat().st_size
                    total_b += sz
                    max_b = max(max_b, sz)
                    max_depth = max(max_depth, len(rel.parts))
                    rel_posix = rel.as_posix()
                    files_inv.append({"path": rel_posix, "size_bytes": sz})
                    if rel_posix.lower() != "skill.md" and sz <= 100_000:
                        try:
                            extra_files.append({"path": rel_posix, "content": fp.read_text(encoding="utf-8")})
                        except UnicodeDecodeError:
                            pass

            paired_zip = dist_dir / f"{entry.name}.zip"
            zip_sz = paired_zip.stat().st_size if paired_zip.is_file() else None
            catalog.append(
                _build_skill_record(
                    slug=entry.name,
                    urn=f"urn:skill:local:dir:private-{entry.name}",
                    scan_state="PAIRED_ZIP" if zip_sz is not None else "LOCAL_DIR",
                    skill_filename=skill_md.name,
                    raw=raw,
                    files_inv=files_inv,
                    total_b=total_b,
                    max_b=max_b,
                    max_depth=max_depth,
                    zip_bytes=zip_sz,
                    extra_files=extra_files,
                    source_type="local",
                    source_label=source_label,
                )
            )
            seen_slugs.add(entry.name)
        elif entry.is_file() and entry.suffix.lower() == ".zip":
            loaded = _load_single_zip(entry, source_label=source_label)
            if loaded and loaded["id"] not in seen_slugs:
                catalog.append(loaded)
                seen_slugs.add(loaded["id"])

    if dist_dir.is_dir():
        for zp in sorted(dist_dir.glob("*.zip")):
            if zp.stem not in seen_slugs:
                loaded = _load_single_zip(zp, source_label=source_label)
                if loaded:
                    catalog.append(loaded)
                    seen_slugs.add(loaded["id"])

    return catalog


def fetch_skills_from_agent_registry(
    project: str,
    location: str,
    scope: str = "private",
    query: str = "",
    limit: int = 24,
) -> list[dict[str, Any]]:
    """Fetches governed skills & active revision ZIPs from `agentregistry.googleapis.com`."""
    res = fetch_agent_registry_catalog(
        project=project,
        location=location,
        build_record=_build_skill_record,
        parse_frontmatter=parse_frontmatter,
        scope=scope,
        query=query,
        limit=limit,
    )
    return res["skills"]


def build_dependency_graph(catalog: list[dict[str, Any]]) -> dict[str, Any]:
    known_ids = {s["id"].lower(): s["id"] for s in catalog}
    for s in catalog:
        known_ids[s["name"].lower()] = s["id"]

    nodes = [
        {
            "id": s["id"],
            "name": s["name"],
            "urn": s["urn"],
            "source_type": s.get("source_type", "local"),
            "steps": s["workflow"]["stats"]["steps"],
            "tools": len(s["workflow"]["tools"]),
        }
        for s in catalog
    ]
    edges: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for s in catalog:
        for target_raw in s["workflow"]["subskills"]:
            resolved = known_ids.get(target_raw.lower(), target_raw)
            pair = (s["id"], resolved)
            if pair[0] != pair[1] and pair not in seen:
                seen.add(pair)
                edges.append({"source": pair[0], "target": pair[1], "external": resolved not in {c["id"] for c in catalog}})
    return {"nodes": nodes, "edges": edges}


def _summarize_sources(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[tuple[str, str], int] = {}
    for s in catalog:
        key = (str(s.get("source_type") or "local"), str(s.get("source_label") or "Local Workspace"))
        counts[key] = counts.get(key, 0) + 1
    return [{"source_type": k[0], "source_label": k[1], "count": v} for k, v in sorted(counts.items())]


def render_portal_html(
    catalog: list[dict[str, Any]],
    title: str = "Skill Studio",
    writable: bool = False,
    source_mode: str = "local",
    defaults: dict[str, str] | None = None,
    iap_user: str = "",
    strict_csp: bool = False,
    storage_backend: dict[str, Any] | None = None,
) -> str:
    """Renders a 100% self-contained, zero-CDN HTML portal (strict CSP safe)."""
    dep_graph = build_dependency_graph(catalog)
    return _render_portal_ui_html(
        catalog=catalog,
        dep_graph=dep_graph,
        title=title,
        writable=writable,
        source_mode=source_mode,
        defaults=defaults or {},
        iap_user=iap_user,
        strict_csp=strict_csp,
        storage_backend=storage_backend,
    )


_IAP_ISSUER = "https://cloud.google.com/iap"
_IAP_CERTS_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"


def verify_iap_jwt(
    token: str,
    expected_audience: str | None = None,
    certs_url: str | None = None,
    public_key: Any = None,
) -> dict[str, Any] | None:
    """Verifies a Google Cloud IAP cryptographically signed JWT assertion.

    Validates signature using Google public keys (or an explicit public_key/certs_url),
    issuer ('https://cloud.google.com/iap'), expiration, and optional audience.
    Returns the decoded token payload on success, or None on verification failure.
    """
    if not token or not isinstance(token, str):
        return None
    token = token.strip()
    if not token:
        return None

    target_certs = certs_url or os.environ.get("IAP_CERTS_URL", _IAP_CERTS_URL)
    aud = expected_audience or os.environ.get("IAP_AUDIENCE") or None

    # 1. If an explicit public key / certificate is provided (e.g. for testing or configured key), verify directly
    if public_key is not None and _pyjwt is not None:
        try:
            options: dict[str, Any] = {"verify_signature": True, "verify_exp": True, "verify_iat": True}
            if aud:
                options["verify_aud"] = True
            else:
                options["verify_aud"] = False
            payload = _pyjwt.decode(
                token,
                public_key,
                algorithms=["ES256", "RS256", "HS256"],
                issuer=_IAP_ISSUER,
                audience=aud if aud else None,
                options=options,
            )
            return dict(payload)
        except Exception:
            return None

    # 2. Verify using google-auth id_token if available
    if _google_id_token is not None and _google_requests is not None:
        try:
            req = _google_requests.Request()
            decoded = _google_id_token.verify_token(
                token,
                req,
                audience=aud,
                certs_url=target_certs,
            )
            iss = str(decoded.get("iss") or "")
            if iss not in (_IAP_ISSUER, "cloud.google.com/iap"):
                return None
            return dict(decoded)
        except Exception:
            pass

    # 3. Fallback to PyJWKClient using target_certs JWK URL
    if _pyjwt is not None:
        try:
            jwks_client = _pyjwt.PyJWKClient(target_certs, cache_jwk_set=True, lifespan=3600)
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            options = {"verify_signature": True, "verify_exp": True, "verify_iat": True}
            if aud:
                options["verify_aud"] = True
            else:
                options["verify_aud"] = False
            payload = _pyjwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                issuer=_IAP_ISSUER,
                audience=aud if aud else None,
                options=options,
            )
            return dict(payload)
        except Exception:
            pass

    return None


def create_test_iap_jwt(
    email: str,
    private_key: Any,
    sub: str = "",
    audience: str = "",
    expires_in: int = 3600,
    algorithm: str = "ES256",
) -> str:
    """Helper to create a signed test IAP JWT for unit/integration testing."""
    if _pyjwt is None:
        raise RuntimeError("PyJWT is required to generate test IAP JWTs")
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": _IAP_ISSUER,
        "sub": sub or f"accounts.google.com:{email}",
        "email": email,
        "iat": now,
        "exp": now + expires_in,
    }
    if audience:
        payload["aud"] = audience
    return _pyjwt.encode(payload, private_key, algorithm=algorithm)


class PortalHandler(BaseHTTPRequestHandler):
    catalog: list[dict[str, Any]] = []
    portal_title: str = "Skill Studio"
    skills_dir: pathlib.Path | None = None
    writable: bool = False
    source_mode: str = "local"
    default_project: str = os.environ.get("GCP_PROJECT", "")
    default_location: str = os.environ.get("GCP_LOCATION", "global")
    default_engine_id: str = os.environ.get("GE_ENGINE_ID", "global-gemini-enterprise")
    storage_backend: str = os.environ.get("SKILL_STUDIO_STORAGE", "sqlite")
    firestore_project: str = os.environ.get("FIRESTORE_PROJECT", "")
    firestore_database: str = os.environ.get("FIRESTORE_DATABASE", "(default)")
    skillops_store: SkillOpsStore | FirestoreSkillOpsStore | None = None
    catalog_index: CatalogIndex = CatalogIndex()
    iap_public_key: Any = None
    iap_audience: str | None = None
    _index_sig: tuple[int, tuple[str, ...]] = (-1, ())
    _lock = threading.Lock()

    @classmethod
    def _get_store(cls) -> SkillOpsStore | FirestoreSkillOpsStore:
        if cls.skillops_store is None:
            db_path: pathlib.Path | None = None
            if cls.writable and cls.skills_dir is not None:
                try:
                    cand = cls.skills_dir / ".skill_studio_state.db"
                    cand.parent.mkdir(parents=True, exist_ok=True)
                    db_path = cand
                except Exception:
                    db_path = None
            cls.skillops_store = create_skillops_store(
                backend=cls.storage_backend,
                db_path=db_path,
                firestore_project=cls.firestore_project or cls.default_project,
                firestore_database=cls.firestore_database,
            )
        return cls.skillops_store

    @classmethod
    def _ensure_index(cls) -> CatalogIndex:
        sig = (len(cls.catalog), tuple(f"{s.get('id')}:{s.get('content_sha256', '')}" for s in cls.catalog))
        if cls._index_sig != sig:
            cls.catalog_index.rebuild(cls.catalog)
            cls._index_sig = sig
        return cls.catalog_index

    @classmethod
    def _apply_custom_taxonomy_to_catalog(cls) -> None:
        tax = cls._get_store().get_taxonomy_and_registry()
        custom_domains = tax.get("custom_domains") or []
        label_map = dict(CATEGORY_LABELS)
        for d in custom_domains:
            if d.get("key"):
                label_map[str(d["key"]).lower()] = str(d.get("label") or d["key"])
        for s in cls.catalog:
            cat = classify_skill_category(
                str(s.get("id") or ""),
                str(s.get("name") or ""),
                str(s.get("description") or ""),
                (s.get("workflow") or {}).get("tools") or [],
                custom_domains=custom_domains,
            )
            s["category"] = cat
            s["category_label"] = label_map.get(cat, cat.title())
        cls._index_sig = (-1, ())

    def _get_iap_user(self) -> str:
        jwt_token = str(self.headers.get("X-Goog-IAP-JWT-Assertion") or "").strip()
        raw_email = str(self.headers.get("X-Goog-Authenticated-User-Email") or "").strip()
        if ":" in raw_email:
            raw_email = raw_email.split(":", 1)[1].strip()

        # Reject unverified identity if no cryptographic JWT assertion is present
        if not jwt_token:
            return ""

        pub_key = getattr(type(self), "iap_public_key", None)
        aud = getattr(type(self), "iap_audience", None) or os.environ.get("IAP_AUDIENCE") or self.default_project or None
        payload = verify_iap_jwt(jwt_token, expected_audience=aud, public_key=pub_key)
        if not payload:
            return ""

        verified_email = str(payload.get("email") or "").strip()
        if not verified_email:
            return ""

        # Header email must match the cryptographically verified JWT payload email
        if raw_email and raw_email.lower() != verified_email.lower():
            return ""

        return verified_email

    def _require_role(self, required_role: str, action: str, resource: str) -> tuple[bool, str, str]:
        actor = self._get_iap_user()
        store = self._get_store()
        ok, role = store.check_permission(actor, required_role)
        if not ok:
            store.record_audit(
                actor=actor or "anonymous",
                actor_role=role,
                action=action,
                resource=resource,
                status="DENIED",
                details={"required_role": required_role},
            )
            self._send_json(
                {
                    "error": f"RBAC denied: role `{role}` cannot perform `{action}` (requires `{required_role}`).",
                    "actor": actor or "anonymous",
                    "role": role,
                    "required_role": required_role,
                },
                status=403,
            )
            return False, actor, role
        return True, actor, role

    def _audit(
        self,
        actor: str,
        role: str,
        action: str,
        resource: str,
        status: str = "OK",
        details: dict[str, Any] | None = None,
    ) -> None:
        try:
            self._get_store().record_audit(
                actor=actor or "local-workspace",
                actor_role=role,
                action=action,
                resource=resource,
                status=status,
                details=details,
            )
        except Exception:
            pass

    def _get_defaults(self) -> dict[str, str]:
        return {
            "project": self.default_project or "",
            "location": self.default_location or "global",
            "engine_id": self.default_engine_id or "global-gemini-enterprise",
            "skills_dir": str(self.skills_dir) if self.skills_dir else "",
        }

    def _reload_catalog_locked(self) -> None:
        if self.skills_dir is not None:
            type(self).catalog = load_skills_from_directory(self.skills_dir)
            type(self)._apply_custom_taxonomy_to_catalog()
            type(self)._ensure_index()

    def _resolve_allowed_skills_dir(self, dir_raw: str) -> pathlib.Path:
        allowed_roots: list[pathlib.Path] = []
        if self.skills_dir is not None:
            allowed_roots.append(pathlib.Path(self.skills_dir).resolve())
        default_dir = _default_skills_dir()
        if default_dir:
            d_path = pathlib.Path(default_dir).resolve()
            if d_path.is_dir() and d_path not in allowed_roots:
                allowed_roots.append(d_path)
        repo_examples = (pathlib.Path(__file__).resolve().parent.parent / "examples").resolve()
        if repo_examples.is_dir() and repo_examples not in allowed_roots:
            allowed_roots.append(repo_examples)

        if not allowed_roots:
            raise ValueError("Local skills directory is not configured on this server.")

        raw_path = pathlib.Path(dir_raw)
        if not raw_path.is_absolute() and self.skills_dir:
            cand = (pathlib.Path(self.skills_dir) / raw_path).expanduser().resolve()
            if cand.is_dir() or not raw_path.expanduser().resolve().is_dir():
                target_path = cand
            else:
                target_path = raw_path.expanduser().resolve()
        else:
            target_path = raw_path.expanduser().resolve()

        if not any(target_path == root or target_path.is_relative_to(root) for root in allowed_roots):
            raise ValueError("Target path is outside the allowed skills directory")
        if not target_path.is_dir():
            raise ValueError(f"Directory not found on server: '{dir_raw}'")
        return target_path

    def _read_json_body(self, max_bytes: int = 12_000_000) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > max_bytes:
            raise ValueError("Empty or oversized JSON request body")
        raw = self.rfile.read(length).decode("utf-8")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError("Expected a JSON object payload")
        return obj

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        iap_user = self._get_iap_user()
        store = self._get_store()
        actor_role = store.resolve_role(iap_user)
        backend_meta = store.backend_info()

        if path == "/health":
            self._send_json(
                {
                    "status": "ok",
                    "skills_count": len(self.catalog),
                    "writable": bool(self.writable),
                    "dag_editor": True,
                    "sprawl_governance": True,
                    "skillops_enabled": True,
                    "storage_backend": backend_meta,
                    "strict_csp": True,
                    "connectors": ["agent_registry", "skills_store", "local", "upload", "github_url", "git_pr", "otlp", "promptfoo"],
                }
            )
        elif path == "/api/capabilities":
            rbac_cfg = store.get_rbac_config()
            self._send_json(
                {
                    "writable": bool(self.writable),
                    "source": self.source_mode,
                    "skills_dir": str(self.skills_dir) if self.skills_dir else None,
                    "defaults": self._get_defaults(),
                    "iap_user": iap_user,
                    "actor_role": actor_role,
                    "rbac_enforced": bool(rbac_cfg.get("enforce_rbac")),
                    "require_four_eyes_approval": bool(rbac_cfg.get("require_four_eyes_approval", True)),
                    "storage_backend": backend_meta,
                    "strict_csp": True,
                    "sprawl_governance": True,
                    "skillops_enabled": True,
                    "connected_sources": _summarize_sources(self.catalog),
                    "connectors": ["agent_registry", "skills_store", "local", "upload", "github_url", "git_pr", "otlp", "promptfoo"],
                }
            )
        elif path == "/api/sources/status":
            self._send_json(
                {
                    "skills_count": len(self.catalog),
                    "connected_sources": _summarize_sources(self.catalog),
                    "defaults": self._get_defaults(),
                    "iap_user": iap_user,
                    "actor_role": actor_role,
                    "storage_backend": backend_meta,
                }
            )
        elif path == "/api/sources/discover":
            project = (qs.get("project", [""])[0] or self.default_project or "").strip()
            try:
                info = discover_gcp_sources(project)
                self._send_json(info, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Discovery failed: {exc}"}, status=502)
        elif path == "/api/skills/search":
            idx = self._ensure_index()
            try:
                page = int(qs.get("page", ["1"])[0] or "1")
                page_size = int(qs.get("page_size", ["25"])[0] or "25")
            except ValueError:
                page, page_size = 1, 25
            res = idx.search(
                q=qs.get("q", [""])[0],
                source=qs.get("source", [""])[0],
                category=qs.get("category", [""])[0],
                owner=qs.get("owner", [""])[0],
                lifecycle=qs.get("lifecycle", [""])[0],
                page=page,
                page_size=page_size,
                sort=qs.get("sort", ["name"])[0],
            )
            self._send_json(res)
        elif path == "/api/skills":
            self._send_json(self.catalog)
        elif path == "/api/graph":
            self._send_json(build_dependency_graph(self.catalog))
        elif path == "/api/security":
            sec_report = scan_catalog_security(self.catalog)
            fmt = (qs.get("format", ["json"])[0] or "json").strip().lower()
            if fmt == "sarif":
                sarif_bytes = (json.dumps(render_security_sarif(sec_report), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/sarif+json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="skill-security.sarif"')
                self.send_header("Content-Length", str(len(sarif_bytes)))
                self.end_headers()
                self.wfile.write(sarif_bytes)
            else:
                self._send_json(sec_report)
        elif path == "/api/packs":
            try:
                budget = max(1000, int(qs.get("token_budget", ["16000"])[0] or "16000"))
            except ValueError:
                budget = 16000
            self._send_json(
                analyze_agent_skill_packs(
                    self.catalog,
                    custom_packs=store.list_custom_packs(),
                    default_token_budget=budget,
                )
            )
        elif path == "/api/eval/defaults":
            self._send_json({"cases": generate_default_eval_cases(self.catalog)})
        elif path == "/api/eval/promptfoo":
            yaml_bytes = export_eval_to_promptfoo_yaml(self.catalog).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/yaml; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="promptfooconfig.yaml"')
            self.send_header("Content-Length", str(len(yaml_bytes)))
            self.end_headers()
            self.wfile.write(yaml_bytes)
        elif path == "/api/taxonomy":
            self._send_json(store.get_taxonomy_and_registry())
        elif path == "/api/rbac":
            self._send_json(
                {
                    "actor": iap_user or "local-workspace",
                    "role": actor_role,
                    "storage_backend": backend_meta,
                    "config": store.get_rbac_config(),
                }
            )
        elif path == "/api/approvals":
            status_f = qs.get("status", [""])[0]
            self._send_json({"approvals": store.list_approval_requests(status=status_f)})
        elif path == "/api/audit":
            try:
                lim = int(qs.get("limit", ["100"])[0] or "100")
            except ValueError:
                lim = 100
            act_f = qs.get("action", [""])[0]
            self._send_json({"events": store.list_audit_events(limit=lim, action_filter=act_f)})
        elif path == "/api/telemetry":
            try:
                zdays = max(1, int(qs.get("zombie_days", ["30"])[0] or "30"))
            except ValueError:
                zdays = 30
            events = store.list_telemetry_events()
            self._send_json(analyze_runtime_telemetry(self.catalog, events, zombie_days=zdays))
        elif path == "/api/telemetry/otlp":
            events = store.list_telemetry_events()
            otlp_obj = export_telemetry_to_otlp(events)
            self._send_json(otlp_obj)
        elif path == "/api/telemetry/demo-pack":
            self._send_json({"events": get_sample_telemetry_events(self.catalog)})
        elif path == "/api/git/history":
            slug = (qs.get("skill", [""])[0] or qs.get("slug", [""])[0] or "").strip()
            try:
                lim = int(qs.get("limit", ["25"])[0] or "25")
            except ValueError:
                lim = 25
            match = next((s for s in self.catalog if s["id"] == slug), None)
            gh_url = str(match.get("github_url") or "") if match else ""
            try:
                hist = get_git_skill_history(self.skills_dir, slug=slug, limit=lim, github_url=gh_url)
                self._send_json(hist, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Git history failed: {exc}"}, status=500)
        elif path == "/api/git/changelog":
            slug = (qs.get("skill", [""])[0] or qs.get("slug", [""])[0] or "").strip()
            match = next((s for s in self.catalog if s["id"] == slug), None)
            gh_url = str(match.get("github_url") or "") if match else ""
            try:
                md_text = generate_git_skill_changelog(self.skills_dir, slug=slug, github_url=gh_url)
                self._send_json({"skill_id": slug, "changelog_markdown": md_text}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Changelog generation failed: {exc}"}, status=500)
        elif path == "/api/changes":
            sid_f = qs.get("skill", [""])[0]
            st_f = qs.get("status", [""])[0]
            self._send_json({"change_requests": store.list_change_requests(skill_id=sid_f, status=st_f)})
        elif path == "/api/airgap/audit":
            html_out = render_portal_html(
                self.catalog,
                title=self.portal_title,
                writable=False,
                source_mode=self.source_mode,
                defaults=self._get_defaults(),
                iap_user=iap_user,
                strict_csp=True,
                storage_backend=backend_meta,
            )
            audit_res = audit_zero_cdn_and_csp(html_out, require_meta_csp=True, check_js_syntax=False)
            audit_res["http_csp_header"] = STRICT_CSP_HEADER
            self._send_json(audit_res)
        elif path == "/api/revisions":
            project = (qs.get("project", [""])[0] or self.default_project or "").strip()
            location = (qs.get("location", [""])[0] or self.default_location or "global").strip()
            resource = (qs.get("resource", [""])[0] or qs.get("slug", [""])[0] or "").strip()
            try:
                info = list_agent_registry_revisions(project=project, location=location, skill_resource=resource)
                self._send_json(info, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Revisions query failed: {exc}"}, status=502)
        elif path == "/api/sprawl":
            try:
                stale_days = max(1, min(3650, int(qs.get("stale_days", ["90"])[0] or "90")))
            except ValueError:
                stale_days = 90
            raw_kt = qs.get("known_tools", [""])[0]
            known_tools = [t.strip() for t in re.split(r"[,\s]+", raw_kt) if t.strip()]
            if not known_tools and qs.get("use_registry", [""])[0].lower() in ("1", "true", "yes"):
                known_tools = [t["name"] for t in (store.get_taxonomy_and_registry().get("mcp_tools") or []) if t.get("name")]
            report = analyze_catalog_sprawl(self.catalog, known_tools=known_tools, stale_days=stale_days)
            fmt = (qs.get("format", ["json"])[0] or "json").strip().lower()
            if fmt in ("md", "markdown"):
                md_bytes = render_sprawl_report_markdown(report).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="skill-sprawl-audit.md"')
                self.send_header("Content-Length", str(len(md_bytes)))
                self.end_headers()
                self.wfile.write(md_bytes)
            else:
                self._send_json(report)
        elif path == "/api/sprawl/demo-pack":
            demo_skills = build_sprawl_demo_pack_skills()
            self._send_json({"status": "ok", "count": len(demo_skills), "skills": demo_skills})
        elif path.startswith("/api/skill/") and path.endswith("/security"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").removesuffix("/security").strip("/"))
            match = next((s for s in self.catalog if s["id"] == slug), None)
            if match is None:
                self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
            else:
                rep = scan_skill_bundle_security(match)
                if (qs.get("format", ["json"])[0] or "json").strip().lower() == "sarif":
                    sarif_bytes = (json.dumps(render_security_sarif(rep), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/sarif+json; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="{slug}-security.sarif"')
                    self.send_header("Content-Length", str(len(sarif_bytes)))
                    self.end_headers()
                    self.wfile.write(sarif_bytes)
                else:
                    self._send_json(rep)
        elif path.startswith("/api/skill/") and path.endswith("/attestation.json"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").removesuffix("/attestation.json").strip("/"))
            match = next((s for s in self.catalog if s["id"] == slug), None)
            if match is None:
                self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
                return
            try:
                raw_md = match.get("full_skill_md") or serialize_workflow_to_skill_md(match)
                zbytes = build_skill_zip_bytes(
                    slug=match["name"] or slug,
                    skill_md_text=raw_md,
                    extra_files=match.get("extra_files") or [],
                )
                signed = sign_skill_zip_bundle(
                    slug=match["name"] or slug,
                    zip_bytes=zbytes,
                    signer_identity=iap_user or "agent-skill-studio",
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json(signed)
        elif path.startswith("/api/skill/") and path.endswith("/export.zip"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").removesuffix("/export.zip").strip("/"))
            match = next((s for s in self.catalog if s["id"] == slug), None)
            if match is None:
                self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
                return
            try:
                raw_md = match.get("full_skill_md") or serialize_workflow_to_skill_md(match)
                zbytes = build_skill_zip_bytes(
                    slug=match["name"] or slug,
                    skill_md_text=raw_md,
                    extra_files=match.get("extra_files") or [],
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{match["name"] or slug}.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.end_headers()
            self.wfile.write(zbytes)
        elif path.startswith("/api/skill/"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").strip("/"))
            match = next((s for s in self.catalog if s["id"] == slug), None)
            if match is not None:
                self._send_json(match)
            else:
                self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
        else:
            body = render_portal_html(
                self.catalog,
                title=self.portal_title,
                writable=self.writable,
                source_mode=self.source_mode,
                defaults=self._get_defaults(),
                iap_user=iap_user,
                strict_csp=False,
                storage_backend=backend_meta,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", STRICT_CSP_HEADER)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path

        if path == "/api/sprawl/analyze":
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                skills = payload.get("skills") if isinstance(payload.get("skills"), list) else self.catalog
                stale_days = max(1, min(3650, int(payload.get("stale_days") or 90)))
                raw_kt = payload.get("known_tools") or []
                if isinstance(raw_kt, str):
                    known_tools = [t.strip() for t in re.split(r"[,\s]+", raw_kt) if t.strip()]
                else:
                    known_tools = [str(t).strip() for t in raw_kt if str(t).strip()]
                report = analyze_catalog_sprawl(skills, known_tools=known_tools, stale_days=stale_days)
                if str(payload.get("format") or "").lower() in ("md", "markdown"):
                    report["markdown"] = render_sprawl_report_markdown(report)
                self._send_json(report, status=200)
            except Exception as exc:
                self._send_json({"error": f"Sprawl analysis failed: {exc}"}, status=400)
            return

        if path == "/api/sprawl/route-test":
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                skills = payload.get("skills") if isinstance(payload.get("skills"), list) else self.catalog
                prompt = str(payload.get("prompt") or "")
                top_k = max(1, min(10, int(payload.get("top_k") or 5)))
                res = simulate_prompt_routing(skills, prompt, top_k=top_k)
                self._send_json(res, status=200)
            except Exception as exc:
                self._send_json({"error": f"Routing simulation failed: {exc}"}, status=400)
            return

        if path == "/api/sprawl/remediate":
            ok_r, actor, role = self._require_role("author", "sprawl_remediate", "sprawl")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                skill = payload.get("skill")
                if not isinstance(skill, dict):
                    raise ValueError("Missing `skill` payload object.")
                action = str(payload.get("action") or "").strip()
                params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
                peer = payload.get("peer_skill") if isinstance(payload.get("peer_skill"), dict) else None

                rem = remediate_skill_markdown(skill, action, params=params, peer_skill=peer)
                updated_md = rem["full_skill_md"]
                raw_b = updated_md.encode("utf-8")
                orig_files = list(skill.get("files") or [])
                if not orig_files:
                    orig_files = [{"path": "SKILL.md", "size_bytes": len(raw_b)}]
                else:
                    for f in orig_files:
                        if str(f.get("path", "")).lower().endswith("skill.md"):
                            f["size_bytes"] = len(raw_b)
                recompiled = _build_skill_record(
                    slug=str(skill.get("id") or skill.get("name") or "skill"),
                    urn=str(skill.get("urn") or f"urn:skill:local:remediated:{skill.get('name', 'skill')}"),
                    scan_state=str(skill.get("scan_state") or "REMEDIATED"),
                    skill_filename="SKILL.md",
                    raw=updated_md,
                    files_inv=orig_files,
                    total_b=sum(int(f.get("size_bytes") or 0) for f in orig_files),
                    max_b=max((int(f.get("size_bytes") or 0) for f in orig_files), default=len(raw_b)),
                    max_depth=2,
                    extra_files=skill.get("extra_files") or [],
                    source_type=str(skill.get("source_type") or "local"),
                    source_label=str(skill.get("sub_source") or skill.get("source_label") or "Local Workspace"),
                )
                if skill.get("registry_resource"):
                    recompiled["registry_resource"] = skill["registry_resource"]
                if skill.get("is_sprawl_sandbox"):
                    recompiled["is_sprawl_sandbox"] = True

                out_resp: dict[str, Any] = {
                    "status": "remediated",
                    "action": action,
                    "summary": rem["summary"],
                    "skill": recompiled,
                }
                if rem.get("deprecated_peer_md") and peer:
                    p_md = rem["deprecated_peer_md"]
                    p_b = p_md.encode("utf-8")
                    p_files = list(peer.get("files") or [{"path": "SKILL.md", "size_bytes": len(p_b)}])
                    recompiled_peer = _build_skill_record(
                        slug=str(peer.get("id") or peer.get("name") or "peer"),
                        urn=str(peer.get("urn") or f"urn:skill:local:deprecated:{peer.get('name', 'peer')}"),
                        scan_state="DEPRECATED",
                        skill_filename="SKILL.md",
                        raw=p_md,
                        files_inv=p_files,
                        total_b=sum(int(f.get("size_bytes") or 0) for f in p_files),
                        max_b=max((int(f.get("size_bytes") or 0) for f in p_files), default=len(p_b)),
                        max_depth=2,
                        extra_files=peer.get("extra_files") or [],
                        source_type=str(peer.get("source_type") or "local"),
                        source_label=str(peer.get("sub_source") or peer.get("source_label") or "Local Workspace"),
                    )
                    if peer.get("registry_resource"):
                        recompiled_peer["registry_resource"] = peer["registry_resource"]
                    if peer.get("is_sprawl_sandbox"):
                        recompiled_peer["is_sprawl_sandbox"] = True
                    out_resp["deprecated_peer"] = recompiled_peer

                self._audit(actor, role, "sprawl_remediate", recompiled["id"], details={"action": action})
                self._send_json(out_resp, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Remediation failed: {exc}"}, status=500)
            return

        if path == "/api/validate-dag":
            try:
                payload = self._read_json_body()
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            nodes = payload.get("nodes") or []
            edges = payload.get("edges") or []
            dag = validate_dag_acyclic(nodes, edges)
            result: dict[str, Any] = {
                "dag": dag,
                "mermaid": _render_mermaid_source(nodes, edges),
            }
            if dag["is_acyclic"]:
                try:
                    skill_md = serialize_workflow_to_skill_md(payload)
                    result["full_skill_md"] = skill_md
                    slug = str(payload.get("name") or payload.get("id") or "draft-skill").strip().lower()
                    meta, body, has_fm = parse_frontmatter(skill_md)
                    wf = compile_skill_workflow(meta, body)
                    result["compliance"] = validate_agent_registry_compliance(
                        slug, "SKILL.md", skill_md, meta, has_fm, len(skill_md.encode("utf-8")), len(skill_md.encode("utf-8")), 1, workflow=wf
                    )
                except ValueError as exc:
                    result["serialize_error"] = str(exc)
            self._send_json(result, status=200 if dag["is_acyclic"] else 422)
            return

        if path == "/api/compile-markdown":
            try:
                payload = self._read_json_body()
                raw_md = str(payload.get("raw_markdown") or "")
                if not raw_md.strip():
                    raise ValueError("Empty SKILL.md content")
                meta, _, _ = parse_frontmatter(raw_md)
                slug = str(meta.get("name") or payload.get("slug") or "imported-skill").strip().lower()
                raw_bytes = raw_md.encode("utf-8")
                skill_rec = _build_skill_record(
                    slug=slug,
                    urn=f"urn:skill:local:studio:private-{slug}",
                    scan_state="STUDIO_COMPILED",
                    skill_filename="SKILL.md",
                    raw=raw_md,
                    files_inv=[{"path": "SKILL.md", "size_bytes": len(raw_bytes)}],
                    total_b=len(raw_bytes),
                    max_b=len(raw_bytes),
                    max_depth=1,
                    source_type=str(payload.get("source_type") or "upload"),
                    source_label=str(payload.get("source_label") or "Studio Compiled"),
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self._send_json({"skill": skill_rec})
            return

        if path == "/api/sources/connect":
            try:
                payload = self._read_json_body()
                src = str(payload.get("source") or "").strip().lower()
                query = str(payload.get("query") or "").strip()
                category = str(payload.get("category") or "").strip().lower()
                publisher_filter = str(payload.get("publisher_filter") or "all").strip().lower()
                limit = int(payload.get("limit") or 24)
                project = str(payload.get("project") or self.default_project or "").strip()
                location = str(payload.get("location") or self.default_location or "global").strip()
                engine_id = str(payload.get("engine_id") or self.default_engine_id or "global-gemini-enterprise").strip()

                if src == "agent_registry":
                    if not project:
                        raise ValueError("GCP Project ID is required for Agent Registry.")
                    scope = str(payload.get("scope") or "private").strip().lower()
                    if scope not in ("private", "gemini_enterprise", "google_cloud", "partner", "all"):
                        scope = "private"
                    res = fetch_agent_registry_catalog(
                        project=project,
                        location=location,
                        build_record=_build_skill_record,
                        parse_frontmatter=parse_frontmatter,
                        scope=scope,
                        query=query,
                        category=category,
                        limit=limit,
                    )
                    self._send_json(res, status=200)
                    return

                if src == "skills_store":
                    if not project:
                        raise ValueError("GCP Project ID is required for Skills Store.")
                    catalog_kind = str(payload.get("catalog") or "gemini_enterprise").strip().lower()
                    if catalog_kind == "gemini_engine":
                        res = fetch_gemini_engine_attached_skills(
                            project=project,
                            location=location,
                            engine_id=engine_id,
                            build_record=_build_skill_record,
                            parse_frontmatter=parse_frontmatter,
                            query=query,
                            category=category,
                            publisher_filter=publisher_filter,
                            limit=limit,
                        )
                    else:
                        if catalog_kind not in ("gemini_enterprise", "google_cloud", "partner", "private", "all"):
                            catalog_kind = "gemini_enterprise"
                        res = fetch_agent_registry_catalog(
                            project=project,
                            location=location,
                            build_record=_build_skill_record,
                            parse_frontmatter=parse_frontmatter,
                            scope=catalog_kind,
                            query=query,
                            category=category,
                            limit=limit,
                        )
                    self._send_json(res, status=200)
                    return

                if src == "local":
                    dir_raw = str(payload.get("skills_dir") or (str(self.skills_dir) if self.skills_dir else "")).strip()
                    if not dir_raw:
                        raise ValueError("Local skills directory path is required.")
                    target_path = self._resolve_allowed_skills_dir(dir_raw)
                    skills = load_skills_from_directory(target_path, source_label=f"Local · {target_path.name}")
                    if category and category != "all":
                        skills = [s for s in skills if s.get("category") == category]
                    if query:
                        ql = query.lower()
                        skills = [
                            s for s in skills
                            if ql in s["id"].lower() or ql in s["name"].lower() or ql in s["description"].lower()
                        ]
                    self._send_json(
                        {
                            "skills": skills[: max(1, min(limit, 200))],
                            "source_type": "local",
                            "source_label": f"Local · {target_path.name}",
                            "matched_total": len(skills),
                            "errors": [],
                        },
                        status=200,
                    )
                    return

                raise ValueError(f"Unsupported connector source: '{src}' (expected agent_registry, skills_store, or local)")
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, status=403)
                return
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            except Exception as exc:
                self._send_json({"error": f"Connector error: {exc}"}, status=502)
                return

        if path == "/api/sources/publish":
            ok_r, actor, role = self._require_role("author", "publish_cloud", "gcp")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                target = str(payload.get("target") or "agent_registry").strip().lower()
                project = str(payload.get("project") or self.default_project or "").strip()
                location = str(payload.get("location") or self.default_location or "global").strip()
                engine_id = str(payload.get("engine_id") or self.default_engine_id or "global-gemini-enterprise").strip()
                sharing_scope = str(payload.get("sharing_scope") or "ALL_USERS").strip().upper()
                slug = str(payload.get("name") or payload.get("id") or "").strip().lower()
                if not slug or len(slug) > 64 or not KEBAB_RE.match(slug):
                    raise ValueError(f"Invalid skill identifier (kebab-case <= 64 required): '{slug}'")

                # Strictly validate Acyclic DAG before pushing to Cloud
                nodes = payload.get("nodes") or (payload.get("workflow") or {}).get("nodes") or []
                edges = payload.get("edges") or (payload.get("workflow") or {}).get("edges") or []
                if nodes:
                    dag_chk = validate_dag_acyclic(nodes, edges)
                    if not dag_chk["is_acyclic"]:
                        cyc = " → ".join(dag_chk["cycles"][0]) if dag_chk["cycles"] else "cycle"
                        self._send_json(
                            {"error": f"Blocked publish: skill DAG contains a cycle ({cyc}). Resolve before publishing."},
                            status=422,
                        )
                        return

                raw_md = str(payload.get("full_skill_md") or "").strip()
                if not raw_md:
                    raw_md = serialize_workflow_to_skill_md(payload)
                sec_res = scan_skill_bundle_security(
                    {"id": slug, "name": slug, "full_skill_md": raw_md, "extra_files": payload.get("extra_files") or []}
                )
                if sec_res["critical_count"] > 0 and not payload.get("allow_security_override"):
                    self._audit(actor, role, "publish_cloud", slug, status="BLOCKED", details={"security": sec_res["critical_count"]})
                    self._send_json(
                        {
                            "error": f"Blocked publish: {sec_res['critical_count']} CRITICAL static security finding(s) detected.",
                            "security": sec_res,
                        },
                        status=422,
                    )
                    return

                meta, _, _ = parse_frontmatter(raw_md)
                desc = str(payload.get("description") or meta.get("description") or f"Skill {slug}").strip()[:1024]
                zbytes = build_skill_zip_bytes(
                    slug=slug,
                    skill_md_text=raw_md,
                    extra_files=payload.get("extra_files") or [],
                )
                pub_res = publish_skill_to_gcp(
                    target=target,
                    project=project,
                    location=location,
                    slug=slug,
                    description=desc,
                    skill_md_text=raw_md,
                    zip_bytes=zbytes,
                    engine_id=engine_id,
                    sharing_scope=sharing_scope,
                    existing_registry_resource=str(payload.get("registry_resource") or ""),
                )
                self._audit(actor, role, "publish_cloud", slug, status="OK", details={"target": target, "project": project})
                self._send_json({"status": "published", "result": pub_res, "security": sec_res}, status=200)
                return
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, status=403)
                return
            except Exception as exc:
                self._send_json({"error": f"Publish failed: {exc}"}, status=502)
                return

        if path == "/api/security/scan":
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                target_skill = payload.get("skill") if isinstance(payload.get("skill"), dict) else payload
                report = scan_skill_bundle_security(target_skill)
                self._send_json(report, status=200)
            except Exception as exc:
                self._send_json({"error": f"Security scan failed: {exc}"}, status=400)
            return

        if path == "/api/git/pr":
            ok_r, actor, role = self._require_role("author", "git_open_pr", "git")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                slug = str(payload.get("skill_slug") or payload.get("name") or payload.get("id") or "").strip().lower()
                raw_md = str(payload.get("full_skill_md") or payload.get("skill_md") or "").strip()
                if not raw_md and payload.get("nodes"):
                    raw_md = serialize_workflow_to_skill_md(payload)
                extra_files = payload.get("extra_files") or []
                sec_res = scan_skill_bundle_security({"id": slug, "name": slug, "full_skill_md": raw_md, "extra_files": extra_files})
                if sec_res["critical_count"] > 0 and not payload.get("dry_run") and not payload.get("allow_security_override"):
                    self._audit(actor, role, "git_open_pr", slug, status="BLOCKED", details={"critical": sec_res["critical_count"]})
                    self._send_json(
                        {
                            "error": f"Blocked PR: {sec_res['critical_count']} CRITICAL security finding(s) in bundle.",
                            "security": sec_res,
                        },
                        status=422,
                    )
                    return

                pr_res = open_git_pull_request(
                    provider=str(payload.get("provider") or "github"),
                    repo_url=str(payload.get("repo_url") or ""),
                    skill_slug=slug,
                    skill_md=raw_md,
                    extra_files=extra_files,
                    base_branch=str(payload.get("base_branch") or "main"),
                    branch_name=str(payload.get("branch_name") or ""),
                    target_dir=str(payload.get("target_dir") or "skills"),
                    pr_title=str(payload.get("pr_title") or ""),
                    pr_body=str(payload.get("pr_body") or ""),
                    token=str(payload.get("token") or ""),
                    api_base=str(payload.get("api_base") or ""),
                    dry_run=bool(payload.get("dry_run", False)),
                )
                pr_res["security"] = sec_res
                self._audit(
                    actor,
                    role,
                    "git_open_pr",
                    slug,
                    status="DRY_RUN" if pr_res.get("status") == "dry_run" else "OK",
                    details={"provider": pr_res.get("provider"), "repo": pr_res.get("repo"), "branch": pr_res.get("branch")},
                )
                self._send_json(pr_res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"GitOps PR failed: {exc}"}, status=502)
            return

        if path == "/api/revisions/diff":
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                if "text_a" in payload or "text_b" in payload:
                    diff_res = build_unified_diff(
                        text_a=str(payload.get("text_a") or ""),
                        text_b=str(payload.get("text_b") or ""),
                        label_a=str(payload.get("label_a") or "rev-a"),
                        label_b=str(payload.get("label_b") or "rev-b"),
                    )
                else:
                    diff_res = diff_agent_registry_revisions(
                        project=str(payload.get("project") or self.default_project or "").strip(),
                        location=str(payload.get("location") or self.default_location or "global").strip(),
                        skill_resource=str(payload.get("resource") or payload.get("slug") or "").strip(),
                        rev_a=str(payload.get("rev_a") or "").strip(),
                        rev_b=str(payload.get("rev_b") or "").strip(),
                    )
                self._send_json(diff_res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Revision diff failed: {exc}"}, status=502)
            return

        if path == "/api/revisions/rollback":
            ok_r, actor, role = self._require_role("approver", "revision_rollback", "agent_registry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                res = rollback_agent_registry_revision(
                    project=str(payload.get("project") or self.default_project or "").strip(),
                    location=str(payload.get("location") or self.default_location or "global").strip(),
                    skill_resource=str(payload.get("resource") or payload.get("slug") or "").strip(),
                    target_revision=str(payload.get("target_revision") or "").strip(),
                )
                self._audit(actor, role, "revision_rollback", res["resource"], details={"target_revision": res["revision_id"]})
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Revision rollback failed: {exc}"}, status=502)
            return

        if path == "/api/revisions/state":
            ok_r, actor, role = self._require_role("approver", "revision_set_state", "agent_registry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                res = set_agent_registry_skill_state(
                    project=str(payload.get("project") or self.default_project or "").strip(),
                    location=str(payload.get("location") or self.default_location or "global").strip(),
                    skill_resource=str(payload.get("resource") or payload.get("slug") or "").strip(),
                    target_state=str(payload.get("target_state") or "").strip(),
                )
                self._audit(actor, role, "revision_set_state", res["resource"], details={"target_state": res["target_state"]})
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Lifecycle state update failed: {exc}"}, status=502)
            return

        if path == "/api/revisions/promote":
            ok_r, actor, role = self._require_role("approver", "environment_promote", "agent_registry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                slug = str(payload.get("slug") or payload.get("name") or payload.get("id") or "").strip().lower()
                raw_md = str(payload.get("full_skill_md") or "").strip()
                extra_files = payload.get("extra_files") or []
                if not raw_md:
                    match = next((s for s in self.catalog if s["id"] == slug), None)
                    if match:
                        raw_md = str(match.get("full_skill_md") or "")
                        extra_files = match.get("extra_files") or []
                if not raw_md:
                    raise ValueError("Provide `full_skill_md` or a valid catalog skill `slug` to promote.")
                sec_res = scan_skill_bundle_security({"id": slug, "name": slug, "full_skill_md": raw_md, "extra_files": extra_files})
                if sec_res["critical_count"] > 0:
                    self._send_json(
                        {"error": f"Promotion blocked: {sec_res['critical_count']} CRITICAL security finding(s).", "security": sec_res},
                        status=422,
                    )
                    return
                meta, _, _ = parse_frontmatter(raw_md)
                desc = str(payload.get("description") or meta.get("description") or f"Promoted skill {slug}")[:1024]
                zbytes = build_skill_zip_bytes(slug=slug, skill_md_text=raw_md, extra_files=extra_files)
                res = promote_skill_between_projects(
                    source_project=str(payload.get("source_project") or self.default_project or "").strip(),
                    source_location=str(payload.get("source_location") or self.default_location or "global").strip(),
                    target_project=str(payload.get("target_project") or "").strip(),
                    target_location=str(payload.get("target_location") or "global").strip(),
                    slug=slug,
                    description=desc,
                    skill_md_text=raw_md,
                    zip_bytes=zbytes,
                    target_mode=str(payload.get("target_mode") or "agent_registry").strip().lower(),
                    target_engine_id=str(payload.get("target_engine_id") or self.default_engine_id or "global-gemini-enterprise").strip(),
                    sharing_scope=str(payload.get("sharing_scope") or "ALL_USERS").strip().upper(),
                )
                self._audit(
                    actor,
                    role,
                    "environment_promote",
                    slug,
                    details={"source_project": res["source_project"], "target_project": res["target_project"]},
                )
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Environment promotion failed: {exc}"}, status=502)
            return

        if path == "/api/packs":
            ok_r, actor, role = self._require_role("author", "pack_upsert", "packs")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                store = self._get_store()
                saved = store.upsert_custom_pack(payload, actor=actor or "local-workspace")
                self._audit(actor, role, "pack_upsert", saved["id"], details={"skills": len(saved["skill_ids"])})
                report = analyze_agent_skill_packs(self.catalog, custom_packs=store.list_custom_packs())
                self._send_json({"status": "saved", "pack": saved, "packs_report": report}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Pack save failed: {exc}"}, status=500)
            return

        if path == "/api/eval/run":
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                skills = payload.get("skills") if isinstance(payload.get("skills"), list) else self.catalog
                cases = payload.get("cases") if isinstance(payload.get("cases"), list) else None
                mode = str(payload.get("mode") or "deterministic").strip().lower()
                project = str(payload.get("project") or self.default_project or "").strip()
                location = str(payload.get("location") or self.default_location or "global").strip()
                model = str(payload.get("model") or "gemini-2.5-flash").strip()
                res = run_skill_eval_suite(
                    catalog=skills,
                    test_cases=cases,
                    mode=mode,
                    project=project,
                    location=location,
                    model=model,
                )
                actor = self._get_iap_user()
                role = self._get_store().resolve_role(actor)
                self._audit(actor, role, "eval_run", mode, details={"pass_rate_pct": res["pass_rate_pct"], "total": res["total"]})
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Eval suite failed: {exc}"}, status=502)
            return

        if path == "/api/taxonomy":
            ok_r, actor, role = self._require_role("admin", "taxonomy_update", "taxonomy")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                store = self._get_store()
                updated = store.save_taxonomy_and_registry(
                    custom_domains=payload.get("custom_domains") if "custom_domains" in payload else None,
                    mcp_tools=payload.get("mcp_tools") if "mcp_tools" in payload else None,
                )
                with self._lock:
                    type(self)._apply_custom_taxonomy_to_catalog()
                self._audit(
                    actor,
                    role,
                    "taxonomy_update",
                    "taxonomy",
                    details={"custom_domains": len(updated["custom_domains"]), "mcp_tools": len(updated["mcp_tools"])},
                )
                self._send_json(updated, status=200)
            except Exception as exc:
                self._send_json({"error": f"Taxonomy update failed: {exc}"}, status=400)
            return

        if path == "/api/taxonomy/discover-mcp":
            ok_r, actor, role = self._require_role("author", "mcp_discover", "taxonomy")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                project = str(payload.get("project") or self.default_project or "").strip()
                location = str(payload.get("location") or self.default_location or "global").strip()
                res = discover_gcp_mcp_tools(project=project, location=location)
                if payload.get("save") and res["tools"]:
                    store = self._get_store()
                    cur = store.get_taxonomy_and_registry().get("mcp_tools") or []
                    store.save_taxonomy_and_registry(mcp_tools=cur + res["tools"])
                self._audit(actor, role, "mcp_discover", project, details={"discovered": res["discovered_count"]})
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"MCP discovery failed: {exc}"}, status=502)
            return

        if path == "/api/rbac":
            ok_r, actor, role = self._require_role("admin", "rbac_update", "rbac")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                store = self._get_store()
                cfg = store.save_rbac_config(payload)
                self._audit(actor, role, "rbac_update", "rbac", details={"enforce_rbac": cfg["enforce_rbac"]})
                self._send_json({"status": "saved", "config": cfg}, status=200)
            except Exception as exc:
                self._send_json({"error": f"RBAC update failed: {exc}"}, status=400)
            return

        if path == "/api/approvals":
            ok_r, actor, role = self._require_role("author", "approval_request", "approvals")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                skill_id = str(payload.get("skill_id") or "").strip()
                action = str(payload.get("action") or "publish").strip()
                target = str(payload.get("target") or "production").strip()
                summary = str(payload.get("summary") or f"Request {action} for /{skill_id} to {target}").strip()
                if not skill_id:
                    raise ValueError("`skill_id` is required.")
                req = self._get_store().create_approval_request(
                    skill_id=skill_id,
                    action=action,
                    target=target,
                    summary=summary,
                    payload=payload.get("payload") if isinstance(payload.get("payload"), dict) else {},
                    requested_by=actor or str(payload.get("requested_by") or "local-author"),
                )
                self._audit(actor, role, "approval_request", req["id"], details={"skill_id": skill_id, "action": action})
                self._send_json({"status": "pending", "approval": req}, status=201)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Approval request failed: {exc}"}, status=500)
            return

        if path.startswith("/api/approvals/") and path.endswith("/decide"):
            req_id = urllib.parse.unquote(path.removeprefix("/api/approvals/").removesuffix("/decide").strip("/"))
            ok_r, actor, role = self._require_role("approver", "approval_decide", req_id)
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                decision = str(payload.get("decision") or "").strip().upper()
                note = str(payload.get("note") or "").strip()
                approver_id = actor or str(payload.get("approver") or "local-approver")
                updated = self._get_store().decide_approval_request(
                    req_id=req_id,
                    approver=approver_id,
                    decision=decision,
                    note=note,
                )
                self._audit(approver_id, role, "approval_decide", req_id, details={"decision": decision})
                self._send_json({"status": decision.lower(), "approval": updated}, status=200)
            except KeyError as exc:
                self._send_json({"error": str(exc)}, status=404)
            except PermissionError as exc:
                self._audit(actor, role, "approval_decide", req_id, status="DENIED", details={"reason": str(exc)})
                self._send_json({"error": str(exc)}, status=403)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Approval decision failed: {exc}"}, status=500)
            return

        if path == "/api/telemetry/ingest":
            ok_r, actor, role = self._require_role("author", "telemetry_ingest", "telemetry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                store = self._get_store()
                if payload.get("load_sample"):
                    events = get_sample_telemetry_events(self.catalog)
                    n_ins = store.ingest_telemetry_events(events, replace_source="telemetry_sandbox")
                else:
                    events = payload.get("events") if isinstance(payload.get("events"), list) else []
                    n_ins = store.ingest_telemetry_events(events)
                self._audit(actor, role, "telemetry_ingest", "telemetry", details={"ingested": n_ins})
                report = analyze_runtime_telemetry(self.catalog, store.list_telemetry_events())
                self._send_json({"status": "ingested", "ingested_count": n_ins, "report": report}, status=200)
            except Exception as exc:
                self._send_json({"error": f"Telemetry ingest failed: {exc}"}, status=400)
            return

        if path == "/api/telemetry/fetch-gcp":
            ok_r, actor, role = self._require_role("author", "telemetry_fetch_gcp", "telemetry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                project = str(payload.get("project") or self.default_project or "").strip()
                days = max(1, min(365, int(payload.get("days") or 30)))
                events = fetch_gcp_runtime_telemetry(
                    project=project,
                    days=days,
                    filter_extra=str(payload.get("filter") or ""),
                    limit=int(payload.get("limit") or 250),
                )
                store = self._get_store()
                n_ins = store.ingest_telemetry_events(events, replace_source="gcp_cloud_logging")
                self._audit(actor, role, "telemetry_fetch_gcp", project, details={"ingested": n_ins, "days": days})
                report = analyze_runtime_telemetry(self.catalog, store.list_telemetry_events(), zombie_days=days)
                self._send_json({"status": "fetched", "ingested_count": n_ins, "report": report}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"GCP telemetry fetch failed: {exc}"}, status=502)
            return

        if path == "/api/telemetry/otlp":
            ok_r, actor, role = self._require_role("author", "telemetry_otlp", "telemetry")
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                if isinstance(payload.get("content"), str):
                    otlp_obj = json.loads(payload["content"])
                elif isinstance(payload.get("otlp"), dict):
                    otlp_obj = payload["otlp"]
                else:
                    otlp_obj = payload
                events = parse_otlp_traces_to_telemetry(otlp_obj)
                store = self._get_store()
                n_ins = store.ingest_telemetry_events(events)
                self._audit(actor, role, "telemetry_otlp", "telemetry", details={"ingested": n_ins})
                report = analyze_runtime_telemetry(self.catalog, store.list_telemetry_events())
                self._send_json(
                    {"status": "ingested", "ingested_count": n_ins, "parsed_count": len(events), "report": report},
                    status=200,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"OTLP telemetry ingest failed: {exc}"}, status=400)
            return

        if path == "/api/eval/import-promptfoo":
            try:
                payload = self._read_json_body(max_bytes=8_000_000)
                raw_content = str(payload.get("content") or "")
                cases = import_promptfoo_dataset(raw_content, catalog=self.catalog)
                self._send_json({"status": "imported", "count": len(cases), "cases": cases}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Promptfoo import failed: {exc}"}, status=400)
            return

        if path == "/api/eval/import-otlp":
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                if isinstance(payload.get("content"), str):
                    otlp_obj = json.loads(payload["content"])
                elif isinstance(payload.get("otlp"), dict):
                    otlp_obj = payload["otlp"]
                else:
                    otlp_obj = payload
                cases = convert_otlp_traces_to_eval_cases(otlp_obj, catalog=self.catalog)
                self._send_json({"status": "imported", "count": len(cases), "cases": cases}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"OTLP eval import failed: {exc}"}, status=400)
            return

        if path.startswith("/api/skill/") and path.endswith("/sign"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").removesuffix("/sign").strip("/"))
            ok_r, actor, role = self._require_role("author", "skill_sign", slug)
            if not ok_r:
                return
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                match = next((s for s in self.catalog if s["id"] == slug), None)
                raw_md = str(payload.get("full_skill_md") or "").strip()
                extra_files = payload.get("extra_files")
                if not raw_md:
                    if match is None:
                        self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
                        return
                    raw_md = match.get("full_skill_md") or serialize_workflow_to_skill_md(match)
                    if extra_files is None:
                        extra_files = match.get("extra_files") or []
                zbytes = build_skill_zip_bytes(
                    slug=(match["name"] if match else slug) or slug,
                    skill_md_text=raw_md,
                    extra_files=extra_files or [],
                )
                signed = sign_skill_zip_bundle(
                    slug=(match["name"] if match else slug) or slug,
                    zip_bytes=zbytes,
                    hmac_secret=str(payload.get("hmac_secret") or ""),
                    signer_identity=actor or "agent-skill-studio",
                )
                self._audit(
                    actor,
                    role,
                    "skill_sign",
                    slug,
                    details={"sha256": signed["sha256"][:16], "hmac_signed": signed["hmac_signed"]},
                )
                self._send_json(signed, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Bundle signing failed: {exc}"}, status=500)
            return

        if path.startswith("/api/skill/") and path.endswith("/verify"):
            slug = urllib.parse.unquote(path.removeprefix("/api/skill/").removesuffix("/verify").strip("/"))
            try:
                payload = self._read_json_body(max_bytes=12_000_000)
                attestation = payload.get("attestation")
                if not isinstance(attestation, dict):
                    raise ValueError("Missing `attestation` JSON object to verify against.")
                match = next((s for s in self.catalog if s["id"] == slug), None)
                raw_md = str(payload.get("full_skill_md") or "").strip()
                extra_files = payload.get("extra_files")
                if not raw_md:
                    if match is None:
                        self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
                        return
                    raw_md = match.get("full_skill_md") or serialize_workflow_to_skill_md(match)
                    if extra_files is None:
                        extra_files = match.get("extra_files") or []
                zbytes = build_skill_zip_bytes(
                    slug=(match["name"] if match else slug) or slug,
                    skill_md_text=raw_md,
                    extra_files=extra_files or [],
                )
                res = verify_skill_zip_signature(
                    zip_bytes=zbytes,
                    attestation=attestation,
                    hmac_secret=str(payload.get("hmac_secret") or ""),
                )
                self._send_json(res, status=200 if res["verified"] else 422)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Signature verification failed: {exc}"}, status=500)
            return

        if path == "/api/git/diff":
            try:
                payload = self._read_json_body()
                slug = str(payload.get("skill") or payload.get("slug") or "").strip()
                ref_a = str(payload.get("ref_a") or "HEAD").strip()
                ref_b = str(payload.get("ref_b") or "WORKTREE").strip()
                res = diff_git_skill_versions(
                    self.skills_dir,
                    slug=slug,
                    ref_a=ref_a,
                    ref_b=ref_b,
                    parse_fn=parse_frontmatter,
                    compile_fn=compile_skill_workflow,
                )
                self._send_json(res, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Git diff failed: {exc}"}, status=500)
            return

        if path == "/api/git/release":
            ok_r, actor, role = self._require_role("author", "git_release", "git")
            if not ok_r:
                return
            if not self.writable or self.skills_dir is None:
                self._send_json({"error": "Server is in read-only mode — Git release commit/tag is disabled"}, status=403)
                return
            try:
                payload = self._read_json_body()
                slug = str(payload.get("skill") or payload.get("slug") or "").strip()
                bump = str(payload.get("bump") or "auto").strip()
                explicit_version = str(payload.get("explicit_version") or payload.get("version") or "").strip()
                commit_message = str(payload.get("commit_message") or "").strip()
                create_tag = bool(payload.get("create_tag", True))
                explicit_author = (actor or str(payload.get("author") or "")).strip()
                author_email = explicit_author if "@" in explicit_author else ""
                author_label = explicit_author or "local-author"

                with self._lock:
                    rel = release_git_skill_version(
                        self.skills_dir,
                        slug=slug,
                        bump=bump,
                        explicit_version=explicit_version,
                        commit_message=commit_message,
                        author_name=explicit_author,
                        author_email=author_email,
                        create_tag=create_tag,
                        parse_fn=parse_frontmatter,
                        compile_fn=compile_skill_workflow,
                    )
                    self._reload_catalog_locked()

                store = self._get_store()
                impact = rel.get("impact") or {}
                apr = None
                cr_status = "RELEASED"
                if impact.get("requires_four_eyes"):
                    apr = store.create_approval_request(
                        skill_id=slug,
                        action="git_release_breaking",
                        target=rel.get("tag") or f"v{rel['version']}",
                        summary=(
                            f"Breaking Git release /{slug} v{rel['version']} "
                            f"({'HITL REGRESSION' if impact.get('hitl_regression') else impact.get('risk_level', 'HIGH')})"
                        ),
                        payload={"commit_sha": rel["commit_sha"], "tag": rel["tag"], "impact": impact},
                        requested_by=author_label,
                    )
                    cr_status = "PENDING_APPROVAL"

                cr = store.create_change_request(
                    skill_id=slug,
                    summary=rel["commit_message"],
                    author=author_label,
                    from_version=rel["from_version"],
                    to_version=rel["version"],
                    bump_type=rel["bump_type"],
                    git_commit=rel["commit_sha"],
                    git_tag=rel["tag"],
                    impact=impact,
                    hitl_regression=bool(impact.get("hitl_regression")),
                    approval_id=apr["id"] if apr else "",
                    status=cr_status,
                )
                self._audit(
                    actor,
                    role,
                    "git_release",
                    slug,
                    details={
                        "version": rel["version"],
                        "tag": rel["tag"],
                        "change_request": cr["id"],
                        "hitl_regression": bool(impact.get("hitl_regression")),
                    },
                )
                self._send_json({"status": "released", "release": rel, "change_request": cr, "approval": apr}, status=201)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Git release failed: {exc}"}, status=500)
            return

        if path == "/api/git/rollback":
            ok_r, actor, role = self._require_role("approver", "git_rollback", "git")
            if not ok_r:
                return
            if not self.writable or self.skills_dir is None:
                self._send_json({"error": "Server is in read-only mode — Git rollback is disabled"}, status=403)
                return
            try:
                payload = self._read_json_body()
                slug = str(payload.get("skill") or payload.get("slug") or "").strip()
                target_ref = str(payload.get("target_ref") or "").strip()
                reason = str(payload.get("reason") or f"Rollback /{slug} to {target_ref}").strip()
                with self._lock:
                    rb = rollback_git_skill_version(self.skills_dir, slug=slug, target_ref=target_ref)
                    self._reload_catalog_locked()
                cr = self._get_store().create_change_request(
                    skill_id=slug,
                    summary=reason,
                    author=actor or "local-approver",
                    from_version="HEAD",
                    to_version=rb["restored_version"],
                    bump_type="ROLLBACK",
                    git_commit=rb["resolved_sha"],
                    git_tag=target_ref,
                    impact={"rollback_to": target_ref},
                    hitl_regression=False,
                    status="ROLLED_BACK",
                )
                self._audit(
                    actor,
                    role,
                    "git_rollback",
                    slug,
                    details={"target_ref": target_ref, "sha": rb["short_sha"], "change_request": cr["id"]},
                )
                self._send_json({"status": "rolled_back", "rollback": rb, "change_request": cr}, status=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Git rollback failed: {exc}"}, status=500)
            return

        if path == "/api/changes":
            ok_r, actor, role = self._require_role("author", "change_create", "changes")
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                skill_id = str(payload.get("skill_id") or payload.get("slug") or "").strip()
                summary = str(payload.get("summary") or "").strip()
                if not skill_id or not summary:
                    raise ValueError("`skill_id` and `summary` are required.")
                store = self._get_store()
                impact = payload.get("impact") if isinstance(payload.get("impact"), dict) else {}
                hitl_reg = bool(payload.get("hitl_regression") or impact.get("hitl_regression"))
                apr = None
                st = str(payload.get("status") or "OPEN").strip().upper()
                if payload.get("request_approval") or hitl_reg:
                    apr = store.create_approval_request(
                        skill_id=skill_id,
                        action="change_request",
                        target=str(payload.get("to_version") or "next"),
                        summary=summary,
                        payload={"impact": impact},
                        requested_by=actor or str(payload.get("author") or "local-author"),
                    )
                    st = "PENDING_APPROVAL"
                cr = store.create_change_request(
                    skill_id=skill_id,
                    summary=summary,
                    author=actor or str(payload.get("author") or "local-author"),
                    from_version=str(payload.get("from_version") or ""),
                    to_version=str(payload.get("to_version") or ""),
                    bump_type=str(payload.get("bump_type") or "PATCH"),
                    git_commit=str(payload.get("git_commit") or ""),
                    git_tag=str(payload.get("git_tag") or ""),
                    impact=impact,
                    hitl_regression=hitl_reg,
                    approval_id=apr["id"] if apr else str(payload.get("approval_id") or ""),
                    status=st,
                )
                self._audit(actor, role, "change_create", cr["id"], details={"skill_id": skill_id, "status": cr["status"]})
                self._send_json({"status": "created", "change_request": cr, "approval": apr}, status=201)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Change request creation failed: {exc}"}, status=500)
            return

        if path.startswith("/api/changes/") and path.endswith("/status"):
            cr_id = urllib.parse.unquote(path.removeprefix("/api/changes/").removesuffix("/status").strip("/"))
            ok_r, actor, role = self._require_role("approver", "change_update", cr_id)
            if not ok_r:
                return
            try:
                payload = self._read_json_body()
                updated = self._get_store().update_change_request(cr_id, payload)
                self._audit(actor, role, "change_update", cr_id, details={"status": updated["status"]})
                self._send_json({"status": "updated", "change_request": updated}, status=200)
            except KeyError as exc:
                self._send_json({"error": str(exc)}, status=404)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": f"Change request update failed: {exc}"}, status=500)
            return

        if path == "/api/import/upload":
            try:
                payload = self._read_json_body(max_bytes=16_000_000)
                skills = ingest_uploaded_payload(
                    payload=payload,
                    build_record=_build_skill_record,
                    parse_frontmatter=parse_frontmatter,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            except Exception as exc:
                self._send_json({"error": f"Upload parsing failed: {exc}"}, status=400)
                return
            self._send_json({"status": "imported", "count": len(skills), "skills": skills}, status=200)
            return

        if path == "/api/import/url":
            try:
                payload = self._read_json_body()
                url = str(payload.get("url") or "").strip()
                if not url:
                    raise ValueError("Provide a valid `https://` GitHub, raw `SKILL.md`, or `.zip` URL.")
                limit = int(payload.get("limit") or 100)
                skills = import_skills_from_url(
                    raw_url=url,
                    build_record=_build_skill_record,
                    parse_frontmatter=parse_frontmatter,
                    limit=limit,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            except Exception as exc:
                self._send_json({"error": f"URL import failed: {exc}"}, status=502)
                return
            self._send_json({"status": "imported", "count": len(skills), "skills": skills}, status=200)
            return

        if path == "/api/export-zip":
            try:
                payload = self._read_json_body()
                slug = str(payload.get("name") or payload.get("id") or "exported-skill").strip().lower()
                raw_md = str(payload.get("full_skill_md") or "").strip()
                if not raw_md:
                    raw_md = serialize_workflow_to_skill_md(payload)
                zbytes = build_skill_zip_bytes(
                    slug=slug,
                    skill_md_text=raw_md,
                    extra_files=payload.get("extra_files") or [],
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{slug}.zip"')
            self.send_header("Content-Length", str(len(zbytes)))
            self.end_headers()
            self.wfile.write(zbytes)
            return

        if path == "/api/skills":
            ok_r, actor, role = self._require_role("author", "skill_create", "local")
            if not ok_r:
                return
            if not self.writable or self.skills_dir is None:
                self._send_json({"error": "Server is in read-only mode — local disk save is disabled"}, status=403)
                return
            try:
                payload = self._read_json_body()
                with self._lock:
                    slug, _, _ = save_skill_to_directory(self.skills_dir, payload, create_only=True)
                    self._reload_catalog_locked()
                    created = next((s for s in self.catalog if s["id"] == slug), None)
            except FileExistsError as exc:
                self._send_json({"error": str(exc)}, status=409)
                return
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
                return
            except Exception as exc:
                self._send_json({"error": f"Creation error: {exc}"}, status=500)
                return
            self._audit(actor, role, "skill_create", slug)
            self._send_json({"status": "created", "skill": created}, status=201)
            return

        self._send_json({"error": f"Unknown POST endpoint: {path}"}, status=404)

    def do_PUT(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if not path.startswith("/api/skill/"):
            self._send_json({"error": f"Unknown PUT endpoint: {path}"}, status=404)
            return
        ok_r, actor, role = self._require_role("author", "skill_update", path)
        if not ok_r:
            return
        if not self.writable or self.skills_dir is None:
            self._send_json({"error": "Server is in read-only mode — disk write is disabled"}, status=403)
            return

        orig_slug = urllib.parse.unquote(path.removeprefix("/api/skill/").strip("/"))
        if not KEBAB_RE.match(orig_slug) or orig_slug.lower() in RESERVED_SLUGS:
            self._send_json({"error": f"Invalid skill identifier: '{orig_slug}'"}, status=400)
            return

        try:
            payload = self._read_json_body()
            new_slug = str(payload.get("name") or orig_slug).strip().lower()
            payload["name"] = new_slug
            with self._lock:
                saved_slug, _, _ = save_skill_to_directory(self.skills_dir, payload, create_only=False)
                if saved_slug != orig_slug:
                    delete_skill_from_directory(self.skills_dir, orig_slug)
                self._reload_catalog_locked()
                updated = next((s for s in self.catalog if s["id"] == saved_slug), None)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=400)
            return
        except Exception as exc:
            self._send_json({"error": f"Save error: {exc}"}, status=500)
            return
        self._audit(actor, role, "skill_update", saved_slug, details={"renamed_from": orig_slug} if saved_slug != orig_slug else {})
        self._send_json({"status": "saved", "skill": updated}, status=200)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith("/api/packs/"):
            pack_id = urllib.parse.unquote(path.removeprefix("/api/packs/").strip("/"))
            ok_r, actor, role = self._require_role("author", "pack_delete", pack_id)
            if not ok_r:
                return
            removed = self._get_store().delete_custom_pack(pack_id)
            if not removed:
                self._send_json({"error": f"Pack '{pack_id}' not found"}, status=404)
                return
            self._audit(actor, role, "pack_delete", pack_id)
            self._send_json({"status": "deleted", "id": pack_id}, status=200)
            return

        if not path.startswith("/api/skill/"):
            self._send_json({"error": f"Unknown DELETE endpoint: {path}"}, status=404)
            return
        ok_r, actor, role = self._require_role("author", "skill_delete", path)
        if not ok_r:
            return
        if not self.writable or self.skills_dir is None:
            self._send_json({"error": "Server is in read-only mode — disk delete is disabled"}, status=403)
            return

        slug = urllib.parse.unquote(path.removeprefix("/api/skill/").strip("/"))
        if not KEBAB_RE.match(slug) or slug.lower() in RESERVED_SLUGS:
            self._send_json({"error": f"Invalid skill identifier: '{slug}'"}, status=400)
            return
        try:
            with self._lock:
                removed = delete_skill_from_directory(self.skills_dir, slug)
                if not removed:
                    self._send_json({"error": f"Skill '{slug}' not found"}, status=404)
                    return
                self._reload_catalog_locked()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=400)
            return
        self._audit(actor, role, "skill_delete", slug)
        self._send_json({"status": "deleted", "id": slug}, status=200)

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def load_catalog_from_args_or_env(
    source: str,
    skills_dir: str,
    project: str | None,
    location: str,
    scope: str = "private",
    limit: int = 24,
) -> list[dict[str, Any]]:
    if source == "agent_registry":
        if not project:
            raise ValueError("GCP_PROJECT / --project is required when --source=agent_registry")
        return fetch_skills_from_agent_registry(project=project, location=location, scope=scope, limit=limit)
    if source == "skills_store":
        if not project:
            raise ValueError("GCP_PROJECT / --project is required when --source=skills_store")
        return fetch_skills_from_agent_registry(project=project, location=location, scope="gemini_enterprise", limit=limit)
    return load_skills_from_directory(pathlib.Path(skills_dir), source_label="Bundled Workspace")


def _default_skills_dir() -> str:
    env_dir = os.environ.get("SKILLS_DIR")
    if env_dir:
        return env_dir
    for candidate in ("./skills", "./examples", str(pathlib.Path(__file__).resolve().parent.parent / "examples")):
        if pathlib.Path(candidate).is_dir():
            return candidate
    return "./examples"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agent Skill Studio — Visual Acyclic DAG Editor & SkillOps Workbench")
    sub = parser.add_subparsers(dest="cmd")

    def add_common_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--source",
            choices=["local", "agent_registry", "skills_store"],
            default=os.environ.get("SKILL_SOURCE", "local"),
        )
        p.add_argument(
            "--skills-dir",
            default=_default_skills_dir(),
            help="Path to local folder containing skill subdirectories or .zip bundles",
        )
        p.add_argument("--project", default=os.environ.get("GCP_PROJECT", ""))
        p.add_argument("--location", default=os.environ.get("GCP_LOCATION", "global"))
        p.add_argument("--engine-id", default=os.environ.get("GE_ENGINE_ID", "global-gemini-enterprise"))
        p.add_argument("--title", default=os.environ.get("PORTAL_TITLE", "Skill Studio"))

    p_serve = sub.add_parser("serve", help="Start interactive HTTP server (Viewer + Multi-Source Hub + DAG Studio + SkillOps)")
    add_common_flags(p_serve)
    p_serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    p_serve.add_argument(
        "--read-only",
        action="store_true",
        default=os.environ.get("READ_ONLY", "").lower() in ("1", "true", "yes"),
        help="Disable local disk writes (Studio remains active with .zip / SKILL.md export)",
    )
    p_serve.add_argument(
        "--storage",
        choices=["sqlite", "firestore"],
        default=os.environ.get("SKILL_STUDIO_STORAGE", "sqlite"),
        help="Governance persistence backend: local SQLite WAL or Cloud Firestore HA",
    )
    p_serve.add_argument(
        "--firestore-project",
        default=os.environ.get("FIRESTORE_PROJECT", ""),
        help="GCP Project ID for Cloud Firestore backend (falls back to --project / GCP_PROJECT)",
    )
    p_serve.add_argument(
        "--firestore-database",
        default=os.environ.get("FIRESTORE_DATABASE", "(default)"),
        help="Cloud Firestore database ID (Standard or Enterprise named DB)",
    )

    p_export = sub.add_parser("export", help="Generate a standalone zero-CDN HTML portal (Viewer + DAG Studio)")
    add_common_flags(p_export)
    p_export.add_argument("--out", required=True, help="Output HTML file path")
    p_export.add_argument(
        "--strict-csp",
        action="store_true",
        help="Embed strict offline air-gapped Content-Security-Policy meta header (connect-src 'none')",
    )

    p_check = sub.add_parser("check", help="Audit Agent Registry / agentskills.io compliance & DAG acyclicity")
    add_common_flags(p_check)
    p_check.add_argument("--security", action="store_true", help="Also fail if static security scanner finds CRITICAL/HIGH issues")

    p_sprawl = sub.add_parser(
        "sprawl",
        help="Audit Skill Sprawl (overlap collisions, drift, ownership, tool-disconnected skills) & CI/CD gate",
    )
    add_common_flags(p_sprawl)
    p_sprawl.add_argument("--stale-days", type=int, default=90, help="Review staleness threshold in days (default: 90)")
    p_sprawl.add_argument("--known-tools", default="", help="Comma-separated list of registered MCP/ADK tools")
    p_sprawl.add_argument("--format", choices=["text", "json", "md"], default="text", help="Output format")
    p_sprawl.add_argument("--fail-below", type=int, default=0, help="Exit with code 1 if Health Score < threshold")
    p_sprawl.add_argument("--strict", action="store_true", help="Exit with code 1 if any CRITICAL overlap or drift exists")

    p_sec = sub.add_parser(
        "security",
        help="Run multi-file static security scan (AST, SAST, secrets, prompt-injection), SARIF export & .zip signing",
    )
    add_common_flags(p_sec)
    p_sec.add_argument("--format", choices=["text", "json", "sarif"], default="text", help="Output format")
    p_sec.add_argument("--sarif-out", default="", help="Write SARIF v2.1.0 report to file (GitHub Security / GitLab SAST)")
    p_sec.add_argument("--sign-out", default="", help="Directory to write signed skill .zip bundles, .sha256, and in-toto attestations")
    p_sec.add_argument("--cosign-key", default="", help="Optional Cosign key URI/path (`cosign sign-blob`)")
    p_sec.add_argument("--use-cosign", action="store_true", help="Attempt keyless/keyed Cosign blob signing when `cosign` is on PATH")
    p_sec.add_argument(
        "--hmac-secret",
        default=os.environ.get("SKILL_STUDIO_SIGNING_SECRET", ""),
        help="Optional HMAC-SHA256 signing secret (or set SKILL_STUDIO_SIGNING_SECRET)",
    )
    p_sec.add_argument("--strict", action="store_true", help="Also fail on MEDIUM/LOW warnings")

    p_eval = sub.add_parser(
        "eval",
        help="Run Golden Eval Suite (offline / Vertex AI Gemini) with Promptfoo & OpenTelemetry (OTLP) interop",
    )
    add_common_flags(p_eval)
    p_eval.add_argument("--eval-file", default="", help="Optional JSON file containing golden test cases")
    p_eval.add_argument("--import-promptfoo", default="", help="Import test cases from a Promptfoo YAML/JSON config file")
    p_eval.add_argument("--import-otlp", default="", help="Promote runtime OTLP JSON trace spans into golden eval cases")
    p_eval.add_argument("--export-promptfoo", default="", help="Export golden eval cases to a Promptfoo YAML config file")
    p_eval.add_argument("--mode", choices=["deterministic", "vertex_llm"], default="deterministic")
    p_eval.add_argument("--model", default="gemini-2.5-flash")
    p_eval.add_argument("--min-pass-rate", type=float, default=90.0, help="Exit with code 1 if pass rate < threshold")
    p_eval.add_argument("--format", choices=["text", "json"], default="text", help="Output format")

    p_airgap = sub.add_parser(
        "airgap",
        help="Build a verified Zero-CDN + Strict-CSP offline deployment bundle (HTML + signed .zip + SARIF/Sprawl/Eval)",
    )
    add_common_flags(p_airgap)
    p_airgap.add_argument("--out-dir", required=True, help="Output directory for the air-gapped release bundle")
    p_airgap.add_argument(
        "--sign-secret",
        default=os.environ.get("SKILL_STUDIO_SIGNING_SECRET", ""),
        help="Optional HMAC-SHA256 secret to sign every skill .zip bundle",
    )
    p_airgap.add_argument("--cosign-key", default="", help="Optional Cosign key URI/path for bundle signing")
    p_airgap.add_argument("--no-verify", action="store_true", help="Skip strict Zero-CDN/CSP/JS verification gate")
    p_airgap.add_argument("--format", choices=["text", "json"], default="text", help="Output format")

    p_git = sub.add_parser(
        "git",
        help="Git-backed skill version governance (history, semantic diff, SemVer release/tag, rollback, changelog)",
    )
    add_common_flags(p_git)
    p_git.add_argument("--skill", required=True, help="Skill slug (kebab-case directory name under --skills-dir)")
    p_git.add_argument(
        "--action",
        choices=["history", "diff", "changelog", "release", "rollback"],
        default="history",
        help="Git governance action to execute",
    )
    p_git.add_argument("--ref-a", default="HEAD", help="Base Git ref for diff (default: HEAD)")
    p_git.add_argument("--ref-b", default="WORKTREE", help="Target Git ref for diff (default: WORKTREE)")
    p_git.add_argument("--target-ref", default="", help="Target Git commit or SemVer tag for rollback")
    p_git.add_argument("--bump", choices=["auto", "MAJOR", "MINOR", "PATCH"], default="auto", help="SemVer bump strategy for release")
    p_git.add_argument("--version", default="", help="Explicit SemVer version for release (overrides --bump)")
    p_git.add_argument("--message", default="", help="Commit message for release")
    p_git.add_argument("--no-tag", action="store_true", help="Skip creating annotated skill/<slug>/vX.Y.Z tag on release")
    p_git.add_argument("--format", choices=["text", "json"], default="text", help="Output format")

    args = parser.parse_args(argv)
    if args.cmd is None:
        # Cloud Run default entrypoint when invoked with `python3 app.py`
        args = parser.parse_args(["serve"])

    catalog = load_catalog_from_args_or_env(args.source, args.skills_dir, args.project, args.location)

    if args.cmd == "export":
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        html_out = render_portal_html(
            catalog,
            title=args.title,
            writable=False,
            source_mode=args.source,
            defaults={
                "project": args.project or "",
                "location": args.location or "global",
                "engine_id": args.engine_id or "global-gemini-enterprise",
            },
            strict_csp=bool(getattr(args, "strict_csp", False)),
        )
        out_path.write_text(html_out, encoding="utf-8")
        csp_tag = " [strict-csp]" if getattr(args, "strict_csp", False) else ""
        print(f"Exported: {out_path} ({len(catalog)} skill(s), {out_path.stat().st_size} bytes){csp_tag}")
        return 0

    if args.cmd == "check":
        has_fail = False
        for s in catalog:
            statuses = [c["status"] for c in s["compliance"]]
            overall = "FAIL" if "FAIL" in statuses else ("WARN" if "WARN" in statuses else "PASS")
            if overall == "FAIL":
                has_fail = True
            st = s["workflow"]["stats"]
            dag_tag = f"DAG OK ({st.get('waves', 0)}w/×{st.get('max_parallelism', 1)})" if st.get("is_acyclic", True) else "CYCLE!"
            print(
                f"[{overall}] /{s['name']} — {st['steps']} steps, {dag_tag}, "
                f"{len(s['workflow']['tools'])} tool(s), {st['branches']} branch(es), {st['hitl_gates']} HITL"
            )
            for c in s["compliance"]:
                if c["status"] != "PASS":
                    print(f"       ↳ [{c['status']}] {c['rule']}")
            if getattr(args, "security", False):
                sec = scan_skill_bundle_security(s)
                if sec["status"] == "FAIL":
                    has_fail = True
                    print(f"       ↳ [SECURITY:FAIL] {sec['critical_count']} critical, {sec['high_count']} high finding(s)")
        return 1 if has_fail else 0

    if args.cmd == "security":
        report = scan_catalog_security(catalog)
        sarif_obj = render_security_sarif(report)
        if args.sarif_out:
            sarif_p = pathlib.Path(args.sarif_out)
            sarif_p.parent.mkdir(parents=True, exist_ok=True)
            sarif_p.write_text(json.dumps(sarif_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        signed_items: list[dict[str, Any]] = []
        if args.sign_out:
            sign_dir = pathlib.Path(args.sign_out)
            sign_dir.mkdir(parents=True, exist_ok=True)
            for s in catalog:
                slug = str(s.get("name") or s.get("id") or "skill")
                raw_md = str(s.get("full_skill_md") or serialize_workflow_to_skill_md(s))
                zbytes = build_skill_zip_bytes(slug=slug, skill_md_text=raw_md, extra_files=s.get("extra_files") or [])
                sig_res = sign_skill_zip_bundle(
                    slug=slug,
                    zip_bytes=zbytes,
                    output_dir=sign_dir,
                    cosign_key=args.cosign_key,
                    use_cosign=bool(args.use_cosign or args.cosign_key),
                    hmac_secret=args.hmac_secret,
                    signer_identity="skill-studio-cli",
                )
                signed_items.append(sig_res)

        if args.format == "sarif":
            print(json.dumps(sarif_obj, ensure_ascii=False, indent=2))
        elif args.format == "json":
            out_payload = dict(report)
            if signed_items:
                out_payload["signed_bundles"] = [
                    {
                        "slug": x["slug"],
                        "sha256": x["sha256"],
                        "bytes": x["bytes"],
                        "hmac_signed": x["hmac_signed"],
                        "cosign_status": x["cosign_status"],
                        "written_files": x["written_files"],
                    }
                    for x in signed_items
                ]
            print(json.dumps(out_payload, ensure_ascii=False, indent=2))
        else:
            print(
                f"Skill Security Audit: [{report['status']}] Score {report['score']}/100 — "
                f"{report['skills_scanned']} skill(s), {report['files_scanned']} file(s), "
                f"{report['python_files_checked']} Python AST check(s), {report['total_findings']} finding(s)"
            )
            for item in report["per_skill"]:
                print(f"  [{item['status']}] /{item['skill_name']} (score {item['score']}/100, {item['files_scanned']} file(s))")
                for f in item["findings"]:
                    print(f"       ↳ [{f['severity']}] {f['file']}:{f['line']} {f['rule']} — {f['message']}")
            if args.sarif_out:
                print(f"SARIF v2.1.0 written to: {args.sarif_out}")
            if signed_items:
                print(f"Signed {len(signed_items)} skill bundle(s) into {args.sign_out}:")
                for x in signed_items:
                    print(
                        f"  [SIGNED] {x['slug']}.zip sha256={x['sha256'][:16]}… "
                        f"hmac={x['hmac_signed']} cosign={x['cosign_status']}"
                    )
        if report["status"] == "FAIL":
            return 1
        if args.strict and report["total_findings"] > 0:
            return 1
        return 0

    if args.cmd == "eval":
        custom_cases: list[dict[str, Any]] | None = None
        if args.import_promptfoo:
            pf_raw = pathlib.Path(args.import_promptfoo).read_text(encoding="utf-8")
            custom_cases = import_promptfoo_dataset(pf_raw, catalog=catalog)
        elif args.import_otlp:
            otlp_raw = json.loads(pathlib.Path(args.import_otlp).read_text(encoding="utf-8"))
            custom_cases = convert_otlp_traces_to_eval_cases(otlp_raw, catalog=catalog)
        elif args.eval_file:
            raw_eval = json.loads(pathlib.Path(args.eval_file).read_text(encoding="utf-8"))
            custom_cases = raw_eval.get("cases") if isinstance(raw_eval, dict) else raw_eval

        if args.export_promptfoo:
            pf_out = pathlib.Path(args.export_promptfoo)
            pf_out.parent.mkdir(parents=True, exist_ok=True)
            pf_out.write_text(export_eval_to_promptfoo_yaml(catalog, cases=custom_cases), encoding="utf-8")

        report = run_skill_eval_suite(
            catalog=catalog,
            test_cases=custom_cases,
            mode=args.mode,
            project=args.project,
            location=args.location,
            model=args.model,
        )
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"Golden Eval Suite ({report['mode']}): {report['passed']}/{report['total']} passed "
                f"({report['pass_rate_pct']}%, Grade {report['grade']}, avg margin {report['avg_margin_pct']}%)"
            )
            for r in report["results"]:
                print(f"  [{r['status']}] {r['id']} -> expected /{r['expected_skill']}, got /{r['actual_skill'] or 'NONE'} ({r['score_pct']}%)")
                for fl in r["failures"]:
                    print(f"       ↳ {fl}")
            if args.export_promptfoo:
                print(f"Promptfoo YAML exported to: {args.export_promptfoo}")
        return 1 if report["pass_rate_pct"] < float(args.min_pass_rate) else 0

    if args.cmd == "airgap":
        res = build_airgap_deployment_bundle(
            catalog=catalog,
            out_dir=args.out_dir,
            render_html_fn=render_portal_html,
            title=args.title,
            sign_secret=args.sign_secret,
            cosign_key=args.cosign_key,
            verify=not args.no_verify,
        )
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            mf = res["manifest"]
            print(
                f"Air-Gap Bundle Built: {res['out_dir']} — {mf['skills_count']} skill(s), "
                f"{res['artifacts_count']} artifact(s), CSP/Zero-CDN={mf['csp_audit']['status']}, "
                f"Security={mf['security_status']}, Sprawl={mf['sprawl_health_score']}/100, "
                f"Eval={mf['eval_pass_rate_pct']}%"
            )
            print(f"  Manifest: {res['manifest_path']}")
        return 0

    if args.cmd == "git":
        skills_path = pathlib.Path(args.skills_dir).resolve()
        slug = args.skill.strip()
        if args.action == "history":
            data = get_git_skill_history(skills_path, slug=slug)
            if args.format == "json":
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(
                    f"Git History /{slug} ({data['mode']} · branch={data['branch']} · "
                    f"latest=v{data['latest_version']} · dirty={data['is_dirty']})"
                )
                for c in data["commits"]:
                    t_lbl = f" [{', '.join(c['tags'])}]" if c["tags"] else ""
                    print(f"  {c['short_sha']} ({c['date'][:10]}){t_lbl} — {c['subject']} ({c['author']})")
            return 0
        if args.action == "diff":
            data = diff_git_skill_versions(
                skills_path,
                slug=slug,
                ref_a=args.ref_a,
                ref_b=args.ref_b,
                parse_fn=parse_frontmatter,
                compile_fn=compile_skill_workflow,
            )
            if args.format == "json":
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                imp = data["impact"]
                print(
                    f"Git Semantic Diff /{slug} ({args.ref_a} -> {args.ref_b}): "
                    f"Risk={imp.get('risk_level')} Bump={imp.get('recommended_bump')} "
                    f"Next=v{imp.get('recommended_next_version')} HITL_Regression={imp.get('hitl_regression')}"
                )
                for b in imp.get("breaking_changes") or []:
                    print(f"  [BREAKING] {b}")
                for ft in imp.get("feature_changes") or []:
                    print(f"  [FEATURE]  {ft}")
                print(data["diff"]["diff_text"])
            return 0
        if args.action == "changelog":
            md = generate_git_skill_changelog(skills_path, slug=slug)
            if args.format == "json":
                print(json.dumps({"skill_id": slug, "changelog_markdown": md}, ensure_ascii=False, indent=2))
            else:
                print(md, end="")
            return 0
        if args.action == "release":
            rel = release_git_skill_version(
                skills_path,
                slug=slug,
                bump=args.bump,
                explicit_version=args.version,
                commit_message=args.message,
                create_tag=not args.no_tag,
                parse_fn=parse_frontmatter,
                compile_fn=compile_skill_workflow,
            )
            if args.format == "json":
                print(json.dumps(rel, ensure_ascii=False, indent=2))
            else:
                print(
                    f"Released /{slug} v{rel['from_version']} -> v{rel['version']} ({rel['bump_type']}) "
                    f"commit={rel['short_sha']} tag={rel['tag'] or 'none'}"
                )
            return 0
        if args.action == "rollback":
            if not args.target_ref:
                raise ValueError("--target-ref is required for `--action rollback`.")
            rb = rollback_git_skill_version(skills_path, slug=slug, target_ref=args.target_ref)
            if args.format == "json":
                print(json.dumps(rb, ensure_ascii=False, indent=2))
            else:
                print(
                    f"Rolled back /{slug} to {rb['target_ref']} ({rb['short_sha']}, restored v{rb['restored_version']})"
                )
            return 0

    if args.cmd == "sprawl":
        known_tools = [t.strip() for t in re.split(r"[,\s]+", args.known_tools or "") if t.strip()]
        report = analyze_catalog_sprawl(catalog, known_tools=known_tools, stale_days=max(1, args.stale_days))
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        elif args.format == "md":
            print(render_sprawl_report_markdown(report))
        else:
            sm = report["summary"]
            print(
                f"Skill Sprawl Health: {report['health_score']}/100 (Grade {report['grade']}) — "
                f"{report['skills_total']} skill(s), {report['total_findings']} finding(s)"
            )
            print(
                f"  • Overlaps: {sm['overlap_pairs']} ({sm['critical_overlaps']} critical) | "
                f"Drift: {sm['drift_groups']} fork/source + {sm['structural_drifts']} structural | "
                f"Unowned: {sm['unowned_skills']} | Stale: {sm['stale_skills']} | "
                f"Tool-Disconnected: {sm['tool_disconnected']} | Unguarded Mutations: {sm['unguarded_mutations']}"
            )
            for ov in report["overlaps"]:
                print(f"  [OVERLAP:{ov['severity']}] /{ov['skill_a_name']} ↔ /{ov['skill_b_name']} ({ov['score_pct']}%)")
            for dg in report["drift_groups"]:
                print(f"  [DRIFT:{dg['severity']}] {dg['stem']} ({dg['variant_count']} variants)")
            for d in report["disconnected_skills"]:
                if d["is_tool_disconnected"]:
                    print(f"  [NO-TOOLS] /{d['skill_name']} — 0 bound MCP tools, scripts, or sub-skills")
        failed_score = args.fail_below > 0 and report["health_score"] < args.fail_below
        failed_strict = args.strict and (
            report["summary"]["critical_overlaps"] > 0
            or any(g["severity"] == "CRITICAL" for g in report["drift_groups"])
        )
        return 1 if (failed_score or failed_strict) else 0

    PortalHandler.catalog = catalog
    PortalHandler.portal_title = args.title
    PortalHandler.source_mode = args.source
    PortalHandler.default_project = args.project or ""
    PortalHandler.default_location = args.location or "global"
    PortalHandler.default_engine_id = args.engine_id or "global-gemini-enterprise"
    PortalHandler.skills_dir = pathlib.Path(args.skills_dir).resolve() if args.source == "local" else None
    PortalHandler.writable = bool(args.source == "local" and not args.read_only)
    PortalHandler.storage_backend = getattr(args, "storage", os.environ.get("SKILL_STUDIO_STORAGE", "sqlite"))
    PortalHandler.firestore_project = getattr(args, "firestore_project", os.environ.get("FIRESTORE_PROJECT", ""))
    PortalHandler.firestore_database = getattr(args, "firestore_database", os.environ.get("FIRESTORE_DATABASE", "(default)"))
    PortalHandler.skillops_store = None
    PortalHandler._apply_custom_taxonomy_to_catalog()
    PortalHandler._ensure_index()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), PortalHandler)
    mode_lbl = "local write enabled" if PortalHandler.writable else "cloud / read-only + live connectors"
    storage_lbl = PortalHandler._get_store().backend_info().get("backend", "sqlite")
    print(f"Skill Studio listening on http://0.0.0.0:{args.port} ({len(catalog)} skill(s), {mode_lbl}, storage={storage_lbl})")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
