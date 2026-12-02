"""Acyclic DAG engine, round-trip SKILL.md serializer, and local skill persistence.

Provides:
  1. Kahn's topological sort + DFS cycle path extraction (`validate_dag_acyclic`).
  2. Human-readable DAG Markdown annotation parser (`parse_dag_step_annotation`).
  3. Lossless round-trip `SKILL.md` generator (`serialize_workflow_to_skill_md`).
  4. Compliant `agentskills.io` `.zip` package builder (`build_skill_zip_bytes`).
  5. Safe local directory CRUD (`save_skill_to_directory`, `delete_skill_from_directory`).
"""

from __future__ import annotations

import io
import pathlib
import re
import shutil
import zipfile
from collections import defaultdict, deque
from typing import Any

KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_SLUGS = frozenset({"dist"})
NODE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")

VALID_NODE_KINDS = frozenset(
    {
        "trigger",
        "step",
        "tool",
        "branch",
        "parallel",
        "merge",
        "subskill",
        "hitl",
        "guardrail",
        "stop",
    }
)

VALID_TRIGGER_TYPES = frozenset({"manual", "schedule", "event"})

# Matches explicit DAG step headers such as:
#   **[S2]** `(type: tool | après: SPLIT1 | sortie: ledger_df)` Extract ledger...
#   **[HITL1]** (type: hitl | après: COND1 [OUI]) Demander validation...
#   [JOIN1] (depends_on: S2, S3 | type: merge | join: all) Consolidate...
DAG_STEP_HEADER_RE = re.compile(
    r"^(?:\*\*\[([A-Za-z][A-Za-z0-9_-]{0,31})\]\*\*|\[([A-Za-z][A-Za-z0-9_-]{0,31})\])\s*"
    r"(?:`?\(([^)\n]+)\)`?\s*)?(.*)$"
)

DEP_ITEM_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]{0,31})(?:\s*\[([^\]]+)\])?$")


def parse_dag_step_annotation(step_text: str) -> dict[str, Any] | None:
    """Parses an explicit DAG step line into structured fields, or returns None for plain steps."""
    m = DAG_STEP_HEADER_RE.match(step_text.strip())
    if not m:
        return None

    node_id = (m.group(1) or m.group(2) or "").strip()
    meta_chunk = (m.group(3) or "").strip()
    remainder = (m.group(4) or "").strip()

    # Guard against markdown links like `[text](https://...)` being mistaken for a DAG ID.
    if meta_chunk.startswith(("http://", "https://", "/", "./", "../", "#")):
        return None
    if not meta_chunk and not m.group(1):
        return None

    explicit_kind: str | None = None
    deps: list[tuple[str, str]] = []
    has_deps_clause = False
    output_var = ""
    join_policy = ""

    if meta_chunk:
        parts = [p.strip() for p in meta_chunk.split("|") if p.strip()]
        recognized_any = False
        for part in parts:
            kv = re.match(r"^([a-zA-Zà-ÿ_\s-]+?)\s*:\s*(.*)$", part)
            if not kv:
                continue
            key = kv.group(1).strip().lower()
            val = kv.group(2).strip()
            if key in ("type", "kind", "bloc"):
                recognized_any = True
                cand = val.lower()
                if cand in VALID_NODE_KINDS:
                    explicit_kind = cand
            elif key in ("après", "apres", "after", "depends_on", "dépend de", "depend de", "parents"):
                recognized_any = True
                has_deps_clause = True
                for raw_dep in val.split(","):
                    token = raw_dep.strip()
                    if not token or token.lower() in ("aucun", "none", "-"):
                        continue
                    dm = DEP_ITEM_RE.match(token)
                    if dm:
                        deps.append((dm.group(1).strip(), (dm.group(2) or "").strip()))
            elif key in ("sortie", "output", "output_var", "var"):
                recognized_any = True
                output_var = val
            elif key in ("fusion", "join", "join_policy"):
                recognized_any = True
                join_policy = val.lower()
        if not recognized_any and not m.group(1):
            return None

    return {
        "id": node_id,
        "kind": explicit_kind,
        "deps": deps,
        "has_deps_clause": has_deps_clause,
        "output_var": output_var,
        "join_policy": join_policy,
        "text": remainder or node_id,
    }


def validate_dag_acyclic(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validates strict DAG acyclicity using Kahn's algorithm and computes parallel execution waves.

    Returns:
        {
          "is_acyclic": bool,
          "cycles": list[list[str]],
          "topo_order": list[str],
          "waves": list[list[str]],
          "node_wave": dict[str, int],
          "orphans": list[str],
          "dangling_edges": list[dict[str, str]],
          "fan_out_nodes": list[str],
          "fan_in_nodes": list[str],
          "roots": list[str],
          "sinks": list[str],
          "max_depth": int,
          "max_parallelism": int,
          "edge_count": int,
        }
    """
    node_ids: list[str] = []
    node_set: set[str] = set()
    for n in nodes:
        nid = str(n.get("id", "")).strip()
        if nid and nid not in node_set:
            node_ids.append(nid)
            node_set.add(nid)

    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    parents: dict[str, list[str]] = {nid: [] for nid in node_ids}
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    out_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    dangling_edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    cycles: list[list[str]] = []

    for e in edges:
        src = str(e.get("from", "")).strip()
        dst = str(e.get("to", "")).strip()
        lbl = str(e.get("label", "")).strip()
        if src not in node_set or dst not in node_set:
            dangling_edges.append({"from": src, "to": dst, "label": lbl})
            continue
        key = (src, dst, lbl)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        if src == dst:
            cycles.append([src, dst])
        if dst not in adj[src]:
            adj[src].append(dst)
            parents[dst].append(src)
            in_degree[dst] += 1
            out_degree[src] += 1

    # Kahn's topological sort + wave assignment (longest path from roots)
    work_in = dict(in_degree)
    queue: deque[str] = deque(nid for nid in node_ids if work_in[nid] == 0)
    topo_order: list[str] = []
    level_of: dict[str, int] = {nid: 0 for nid in node_ids}

    while queue:
        u = queue.popleft()
        topo_order.append(u)
        for v in adj[u]:
            if level_of[u] + 1 > level_of[v]:
                level_of[v] = level_of[u] + 1
            work_in[v] -= 1
            if work_in[v] == 0:
                queue.append(v)

    is_acyclic = len(topo_order) == len(node_ids) and not cycles

    # If cyclic, extract concrete cycle paths via 3-color DFS on remaining subgraph
    if not is_acyclic and not cycles:
        color: dict[str, int] = {nid: 0 for nid in node_ids}  # 0=white, 1=gray, 2=black
        stack: list[str] = []
        stack_pos: dict[str, int] = {}
        seen_cycle_sigs: set[tuple[str, ...]] = set()

        def dfs(u: str) -> None:
            color[u] = 1
            stack_pos[u] = len(stack)
            stack.append(u)
            for v in adj[u]:
                if color[v] == 1:
                    cycle_path = stack[stack_pos[v] :] + [v]
                    # Normalize signature to deduplicate rotations
                    core = cycle_path[:-1]
                    min_idx = core.index(min(core))
                    sig = tuple(core[min_idx:] + core[:min_idx])
                    if sig not in seen_cycle_sigs and len(cycles) < 8:
                        seen_cycle_sigs.add(sig)
                        cycles.append(cycle_path)
                elif color[v] == 0:
                    dfs(v)
            stack.pop()
            stack_pos.pop(u, None)
            color[u] = 2

        for nid in node_ids:
            if color[nid] == 0 and work_in[nid] > 0:
                dfs(nid)
        # Fallback if a root fed into a cycle
        if not cycles:
            for nid in node_ids:
                if color[nid] == 0:
                    dfs(nid)

    waves_map: dict[int, list[str]] = defaultdict(list)
    if is_acyclic:
        for nid in topo_order:
            waves_map[level_of[nid]].append(nid)
    else:
        for nid in node_ids:
            waves_map[level_of.get(nid, 0)].append(nid)

    waves = [waves_map[k] for k in sorted(waves_map.keys())] if waves_map else []
    roots = [nid for nid in node_ids if in_degree[nid] == 0]
    sinks = [nid for nid in node_ids if out_degree[nid] == 0]

    # Reachability from trigger / root(s)
    trigger_ids = [
        str(n.get("id", ""))
        for n in nodes
        if n.get("kind") == "trigger" and str(n.get("id", "")) in node_set
    ]
    start_nodes = trigger_ids or roots[:1]
    reachable: set[str] = set()
    bfs = deque(start_nodes)
    while bfs:
        cur = bfs.popleft()
        if cur in reachable:
            continue
        reachable.add(cur)
        for nxt in adj.get(cur, []):
            if nxt not in reachable:
                bfs.append(nxt)

    orphans = [nid for nid in node_ids if nid not in reachable and nid not in start_nodes]
    fan_out_nodes = [nid for nid in node_ids if out_degree[nid] >= 2]
    fan_in_nodes = [nid for nid in node_ids if in_degree[nid] >= 2]

    return {
        "is_acyclic": is_acyclic,
        "cycles": cycles,
        "topo_order": topo_order,
        "waves": waves,
        "node_wave": {nid: level_of.get(nid, 0) for nid in node_ids},
        "orphans": orphans,
        "dangling_edges": dangling_edges,
        "fan_out_nodes": fan_out_nodes,
        "fan_in_nodes": fan_in_nodes,
        "roots": roots,
        "sinks": sinks,
        "max_depth": len(waves),
        "max_parallelism": max((len(w) for w in waves), default=0),
        "edge_count": len(seen_edges),
    }


def _yaml_quote(value: str) -> str:
    """Safely double-quotes a YAML scalar so colons, quotes, or newlines never break YAML."""
    escaped = (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", " ")
        .replace("\n", " ")
        .strip()
    )
    return f'"{escaped}"'


def _clean_single_line(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def serialize_workflow_to_skill_md(payload: dict[str, Any]) -> str:
    """Serializes a Studio skill + Acyclic DAG definition into clean, compliant `SKILL.md`.

    The generated Markdown is:
      - 100% valid `agentskills.io` & Google Cloud Agent Registry (`SKILL.md`).
      - Naturally readable by Gemini Agent (explicit phases, tools, sub-skills, HITL & guardrails).
      - Losslessly round-trippable back into the exact DAG via `compile_skill_workflow()`.
    """
    name = str(payload.get("name") or payload.get("id") or "new-dag-skill").strip().lower()
    description = _clean_single_line(payload.get("description") or "")
    license_str = _clean_single_line(payload.get("license") or "Apache-2.0")

    metadata_in = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    workflow_in = payload.get("workflow") if isinstance(payload.get("workflow"), dict) else {}
    nodes: list[dict[str, Any]] = list(payload.get("nodes") or workflow_in.get("nodes") or [])
    edges: list[dict[str, Any]] = list(payload.get("edges") or workflow_in.get("edges") or [])

    dag_info = validate_dag_acyclic(nodes, edges)
    if not dag_info["is_acyclic"]:
        cycle_preview = " → ".join(dag_info["cycles"][0]) if dag_info["cycles"] else "unknown cycle"
        raise ValueError(f"Workflow graph contains a cycle ({cycle_preview}). A strict Acyclic DAG is required.")

    # Collect allowed tools from explicit payload + node tool lists
    allowed_tools: list[str] = []
    raw_allowed = payload.get("allowed_tools") or payload.get("allowed-tools") or []
    if isinstance(raw_allowed, str):
        raw_allowed = [x.strip() for x in re.split(r"[,\s]+", raw_allowed) if x.strip()]
    for t in raw_allowed:
        ts = str(t).strip()
        if ts and ts not in allowed_tools:
            allowed_tools.append(ts)
    for n in nodes:
        for t in n.get("tools") or []:
            ts = str(t).strip()
            if ts and " " not in ts and ts not in allowed_tools:
                allowed_tools.append(ts)

    # Trigger configuration
    trigger_node = next((n for n in nodes if n.get("kind") == "trigger"), None)
    trigger_type = str(
        payload.get("trigger_type")
        or (trigger_node or {}).get("trigger_type")
        or metadata_in.get("trigger_type")
        or "manual"
    ).strip().lower()
    if trigger_type not in VALID_TRIGGER_TYPES:
        trigger_type = "manual"
    trigger_schedule = _clean_single_line(
        payload.get("trigger_schedule")
        or (trigger_node or {}).get("trigger_schedule")
        or metadata_in.get("trigger_schedule")
        or ""
    )
    trigger_event = _clean_single_line(
        payload.get("trigger_event")
        or (trigger_node or {}).get("trigger_event")
        or metadata_in.get("trigger_event")
        or ""
    )

    input_vars_raw = (
        payload.get("input_variables")
        or (trigger_node or {}).get("input_variables")
        or metadata_in.get("input_variables")
        or []
    )
    input_vars: list[str] = []
    if isinstance(input_vars_raw, list):
        for item in input_vars_raw:
            if isinstance(item, dict):
                vname = _clean_single_line(item.get("name", ""))
                vtype = _clean_single_line(item.get("type", "string")) or "string"
                vreq = "required" if item.get("required") else "optional"
                vdef = _clean_single_line(item.get("default", ""))
                if vname:
                    suffix = f", default={vdef}" if vdef else ""
                    input_vars.append(f"{vname} ({vtype}, {vreq}{suffix})")
            else:
                vs = _clean_single_line(str(item))
                if vs:
                    input_vars.append(vs)

    owner = _clean_single_line(metadata_in.get("owner") or payload.get("owner") or "enterprise-workflow")
    version = _clean_single_line(metadata_in.get("version") or payload.get("version") or "1.0.0")
    gov_extra_keys = ("team", "maintainer", "contact", "domain", "lifecycle", "last_reviewed", "superseded_by")

    fm_lines: list[str] = [
        "---",
        f"name: {name}",
        f"description: {_yaml_quote(description or f'Acyclic DAG workflow for {name}.')}",
    ]
    if license_str:
        fm_lines.append(f"license: {license_str}")
    if allowed_tools:
        fm_lines.append("allowed-tools:")
        for tool_name in allowed_tools:
            fm_lines.append(f"  - {tool_name}")

    fm_lines.append("metadata:")
    fm_lines.append(f"  owner: {_yaml_quote(owner)}")
    fm_lines.append(f"  version: {_yaml_quote(version)}")
    for gk in gov_extra_keys:
        gv = _clean_single_line(metadata_in.get(gk) or payload.get(gk) or "")
        if gv:
            fm_lines.append(f"  {gk}: {_yaml_quote(gv)}")
    fm_lines.append('  workflow_mode: "dag"')
    fm_lines.append(f"  trigger_type: {_yaml_quote(trigger_type)}")
    if trigger_schedule:
        fm_lines.append(f"  trigger_schedule: {_yaml_quote(trigger_schedule)}")
    if trigger_event:
        fm_lines.append(f"  trigger_event: {_yaml_quote(trigger_event)}")
    if input_vars:
        fm_lines.append("  input_variables:")
        for iv in input_vars:
            fm_lines.append(f"    - {_yaml_quote(iv)}")
    if allowed_tools:
        fm_lines.append("  adk_additional_tools:")
        for tool_name in allowed_tools:
            fm_lines.append(f"    - {tool_name}")
    fm_lines.append("---")

    # Index incoming edges per node
    incoming: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for e in edges:
        src = str(e.get("from", "")).strip()
        dst = str(e.get("to", "")).strip()
        lbl = _clean_single_line(e.get("label", ""))
        if src and dst:
            incoming[dst].append((src, lbl))

    # Order non-trigger nodes in topological order while preserving phase grouping
    node_by_id = {str(n["id"]): n for n in nodes if n.get("id")}
    ordered_ids = [nid for nid in dag_info["topo_order"] if nid in node_by_id and node_by_id[nid].get("kind") != "trigger"]
    for n in nodes:
        nid = str(n.get("id", ""))
        if nid and nid not in ordered_ids and n.get("kind") != "trigger":
            ordered_ids.append(nid)

    title_human = _clean_single_line(payload.get("title") or name.replace("-", " ").title())
    body_lines: list[str] = [f"# {title_human}", ""]

    if trigger_type != "manual" or input_vars:
        trig_summary = (
            f"Trigger: **{trigger_type}**"
            + (f" (`{trigger_schedule}`)" if trigger_schedule else "")
            + (f" (`{trigger_event}`)" if trigger_event else "")
        )
        body_lines.append(f"<!-- Acyclic DAG Workflow · {trig_summary} -->")
        body_lines.append("")

    # Group nodes into phases in first-seen topological order
    phase_order: list[str] = []
    phase_nodes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for nid in ordered_ids:
        n = node_by_id[nid]
        phase = _clean_single_line(n.get("phase") or "Workflow") or "Workflow"
        if phase not in phase_nodes:
            phase_order.append(phase)
        phase_nodes[phase].append(n)

    if not phase_order:
        body_lines.append("## 1. Steps")
        body_lines.append("- **[S1]** `(type: step | after: TRIG)` Describe the first workflow step.")
        body_lines.append("")

    for phase in phase_order:
        body_lines.append(f"## {phase}")
        for n in phase_nodes[phase]:
            nid = str(n["id"]).strip()
            kind = str(n.get("kind") or "step").strip().lower()
            if kind not in VALID_NODE_KINDS or kind == "trigger":
                kind = "step"

            deps_list = incoming.get(nid, [])
            if deps_list:
                dep_tokens = [f"{src} [{lbl}]" if lbl else src for src, lbl in deps_list]
                dep_str = ", ".join(dep_tokens)
            else:
                dep_str = "none"

            meta_parts = [f"type: {kind}", f"after: {dep_str}"]
            out_var = _clean_single_line(n.get("output_var") or "")
            if out_var:
                meta_parts.append(f"output: {out_var}")
            join_policy = _clean_single_line(n.get("join_policy") or "")
            if kind == "merge" and join_policy in ("all", "any"):
                meta_parts.append(f"join: {join_policy}")

            meta_str = " | ".join(meta_parts)

            clean_label = _clean_single_line(n.get("label") or "")
            raw_detail = str(n.get("detail") or "").strip()
            if not raw_detail:
                first_line = clean_label or "Step"
                extra_lines: list[str] = []
            else:
                detail_lines = [ln.rstrip() for ln in raw_detail.splitlines()]
                d0 = detail_lines[0].strip()
                if clean_label and clean_label.rstrip("…") not in d0 and d0 not in clean_label:
                    first_line = clean_label
                    extra_lines = detail_lines
                else:
                    first_line = d0 or clean_label or "Step"
                    extra_lines = detail_lines[1:]

            # Ensure explicitly configured tools and subskills appear naturally in Markdown for Gemini Agent
            node_tools = [str(t).strip() for t in (n.get("tools") or []) if str(t).strip()]
            node_subs = [str(s).strip().lstrip("@") for s in (n.get("subskills") or []) if str(s).strip()]

            combined_text = first_line + "\n" + "\n".join(extra_lines)
            missing_tools = [t for t in node_tools if t not in combined_text]
            missing_subs = [s for s in node_subs if f"@{s}" not in combined_text and f"{s}/SKILL.md" not in combined_text]
            suffix_bits: list[str] = []
            if missing_tools:
                suffix_bits.append("Tools: " + ", ".join(f"`{t}`" for t in missing_tools))
            if missing_subs:
                suffix_bits.append("Delegate: " + ", ".join(f"`@{s}`" for s in missing_subs))

            headline = first_line
            if suffix_bits and not extra_lines:
                headline = f"{first_line} ({'; '.join(suffix_bits)})"

            body_lines.append(f"- **[{nid}]** `({meta_str})` {headline}")
            for eln in extra_lines:
                if eln.strip():
                    body_lines.append(f"    {eln}")
            if suffix_bits and extra_lines:
                body_lines.append(f"    {'; '.join(suffix_bits)}")
        body_lines.append("")

    return "\n".join(fm_lines) + "\n\n" + "\n".join(body_lines).rstrip() + "\n"


def _validate_relative_bundle_path(rel_path: str) -> pathlib.PurePosixPath:
    """Ensures an auxiliary bundle path stays strictly inside the skill directory."""
    cleaned = rel_path.replace("\\", "/").strip().lstrip("/")
    p = pathlib.PurePosixPath(cleaned)
    if not cleaned or p.is_absolute() or ".." in p.parts or p.name.lower() == "skill.md":
        raise ValueError(f"Invalid or disallowed auxiliary file path: '{rel_path}'")
    if len(p.parts) > 7:
        raise ValueError(f"Folder nesting exceeds Agent Registry limit (<= 8): '{rel_path}'")
    return p


def build_skill_zip_bytes(
    slug: str,
    skill_md_text: str,
    extra_files: list[dict[str, Any]] | None = None,
) -> bytes:
    """Builds a compliant `agentskills.io` `.zip` package in memory (`<slug>/SKILL.md` + extras)."""
    if not slug or len(slug) > 64 or not KEBAB_RE.match(slug) or slug.lower() in RESERVED_SLUGS:
        raise ValueError(f"Invalid skill identifier (kebab-case <= 64 required): '{slug}'")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{slug}/SKILL.md", skill_md_text.encode("utf-8"))
        for item in extra_files or []:
            rel_raw = str(item.get("path") or "").strip()
            if not rel_raw or rel_raw.lower() == "skill.md":
                continue
            rel_p = _validate_relative_bundle_path(rel_raw)
            content = item.get("content")
            if content is None:
                continue
            data = content.encode("utf-8") if isinstance(content, str) else bytes(content)
            zf.writestr(f"{slug}/{rel_p.as_posix()}", data)
    return buf.getvalue()


def save_skill_to_directory(
    skills_dir: pathlib.Path,
    payload: dict[str, Any],
    create_only: bool = False,
) -> tuple[str, pathlib.Path, pathlib.Path]:
    """Validates and persists a skill (`SKILL.md` + extra files + `dist/<slug>.zip`) to disk."""
    slug = str(payload.get("name") or payload.get("id") or "").strip().lower()
    if not slug or len(slug) > 64 or not KEBAB_RE.match(slug) or slug.lower() in RESERVED_SLUGS:
        raise ValueError(f"Invalid `name` identifier: '{slug}' (kebab-case <= 64 required)")

    base = skills_dir.resolve()
    target_dir = (base / slug).resolve()
    if target_dir.parent != base or target_dir == (base / "dist").resolve():
        raise ValueError("Target path is outside the allowed skills directory")

    if create_only and target_dir.exists():
        raise FileExistsError(f"A skill named '{slug}' already exists")

    # Either use explicit raw_full_markdown (when user edits raw) or compile from structured DAG
    if payload.get("raw_full_markdown"):
        skill_md_text = str(payload["raw_full_markdown"]).strip() + "\n"
    else:
        skill_md_text = serialize_workflow_to_skill_md(payload)

    target_dir.mkdir(parents=True, exist_ok=True)
    skill_md_path = target_dir / "SKILL.md"
    skill_md_path.write_text(skill_md_text, encoding="utf-8")

    # Write or sync extra text files if provided in payload
    extra_files_out: list[dict[str, Any]] = []
    if isinstance(payload.get("extra_files"), list):
        provided_paths: set[str] = set()
        for ef in payload["extra_files"]:
            rel_raw = str(ef.get("path") or "").strip()
            if not rel_raw or rel_raw.lower() == "skill.md":
                continue
            rel_p = _validate_relative_bundle_path(rel_raw)
            provided_paths.add(rel_p.as_posix())
            if ef.get("content") is not None:
                out_fp = (target_dir / rel_p.as_posix()).resolve()
                if not str(out_fp).startswith(str(target_dir) + "/"):
                    raise ValueError(f"Write outside skill folder denied: '{rel_raw}'")
                out_fp.parent.mkdir(parents=True, exist_ok=True)
                out_fp.write_text(str(ef["content"]), encoding="utf-8")

        # Optionally remove deleted extra files explicitly marked
        for del_rel in payload.get("deleted_files") or []:
            rel_p = _validate_relative_bundle_path(str(del_rel))
            del_fp = (target_dir / rel_p.as_posix()).resolve()
            if str(del_fp).startswith(str(target_dir) + "/") and del_fp.is_file():
                del_fp.unlink()

    # Collect all files currently on disk in target_dir to package an exact dist/<slug>.zip
    for fp in sorted(target_dir.rglob("*")):
        if fp.is_file() and "__pycache__" not in fp.parts:
            rel = fp.relative_to(target_dir).as_posix()
            if rel.lower() == "skill.md":
                continue
            extra_files_out.append({"path": rel, "content": fp.read_bytes()})

    dist_dir = base / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dist_dir / f"{slug}.zip"
    zip_path.write_bytes(build_skill_zip_bytes(slug, skill_md_text, extra_files=extra_files_out))

    return slug, skill_md_path, zip_path


def delete_skill_from_directory(skills_dir: pathlib.Path, slug: str) -> bool:
    """Safely deletes `<skills_dir>/<slug>/` and `<skills_dir>/dist/<slug>.zip`."""
    if not slug or len(slug) > 64 or not KEBAB_RE.match(slug) or slug.lower() in RESERVED_SLUGS:
        raise ValueError(f"Invalid skill identifier: '{slug}'")

    base = skills_dir.resolve()
    target_dir = (base / slug).resolve()
    if target_dir.parent != base or target_dir == (base / "dist").resolve():
        raise ValueError("Target path is outside the allowed skills directory")

    removed = False
    if target_dir.is_dir():
        shutil.rmtree(target_dir)
        removed = True

    paired_zip = (base / "dist" / f"{slug}.zip").resolve()
    if paired_zip.parent == (base / "dist").resolve() and paired_zip.is_file():
        paired_zip.unlink()
        removed = True

    standalone_zip = (base / f"{slug}.zip").resolve()
    if standalone_zip.parent == base and standalone_zip.is_file():
        standalone_zip.unlink()
        removed = True

    return removed
