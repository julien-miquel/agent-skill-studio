#!/usr/bin/env python3
"""Zero-dependency Git-first Knowledge & Task Memory CLI with SQLite FTS5.

Source of truth lives purely in Git Markdown files:
  - knowledge/architecture.md
  - knowledge/adr/ADR-NNNN-*.md
  - knowledge/runbooks/*.md
  - references/*.md
  - tasks/active/TASK-NNN-*.md
  - tasks/archive/YYYY-QN/TASK-NNN-*.md

The SQLite FTS5 index (`.cache/kb.sqlite`) is strictly ephemeral and derived:
run `sync` at any time to rebuild it deterministically and refresh `tasks/INDEX.md`.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
from typing import Any, Iterator

VALID_STATUSES = frozenset(
    {
        "active",
        "blocked",
        "done",
        "archived",
        "accepted",
        "proposed",
        "superseded",
        "deprecated",
        "reference",
    }
)
REQUIRED_FIELDS = ("id", "title", "status", "summary", "updated")
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")


def find_repo_root(start: pathlib.Path | None = None) -> pathlib.Path:
    """Finds repository root by walking upwards for `.git` or `pyproject.toml`."""
    cur = (start or pathlib.Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists() or (candidate / "pyproject.toml").is_file():
            return candidate
    return cur


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1]
    return s


def _parse_inline_list(raw: str) -> list[str]:
    inner = raw.strip()[1:-1].strip()
    if not inner:
        return []
    return [_strip_quotes(part) for part in inner.split(",") if _strip_quotes(part)]


def parse_frontmatter(raw_text: str) -> tuple[dict[str, Any], str, bool]:
    """Minimal stdlib YAML frontmatter parser supporting scalars, inline lists, and block lists."""
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?", raw_text)
    if not match:
        return {}, raw_text, False

    fm_lines = match.group(1).splitlines()
    body = raw_text[match.end() :]
    meta: dict[str, Any] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not kv:
            i += 1
            continue
        key, val = kv.group(1), kv.group(2).strip()
        if val.startswith("[") and val.endswith("]"):
            meta[key] = _parse_inline_list(val)
            i += 1
        elif val == "":
            items: list[str] = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith("  ") or not fm_lines[i].strip()):
                sub = fm_lines[i].strip()
                if sub.startswith("- "):
                    items.append(_strip_quotes(sub[2:]))
                elif sub:
                    items.append(_strip_quotes(sub))
                i += 1
            meta[key] = items
        else:
            meta[key] = _strip_quotes(val)
            i += 1
    return meta, body, True


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [x.strip() for x in value.split(",") if x.strip()]
    return []


def _infer_scope(rel_posix: str) -> str:
    if rel_posix.startswith("tasks/active/"):
        return "active"
    if rel_posix.startswith("tasks/archive/"):
        return "archive"
    if rel_posix.startswith("knowledge/adr/"):
        return "adr"
    if rel_posix.startswith("knowledge/runbooks/"):
        return "runbook"
    if rel_posix.startswith("knowledge/"):
        return "knowledge"
    if rel_posix.startswith("references/"):
        return "reference"
    return "knowledge"


def _extract_first_heading(body: str, fallback: str) -> str:
    for line in body.splitlines():
        m = re.match(r"^#\s+(.+)$", line.strip())
        if m:
            return m.group(1).strip()
    return fallback


def _extract_first_paragraph(body: str) -> str:
    lines: list[str] = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s:
            if lines:
                break
            continue
        if s.startswith("#") or s.startswith("```") or s.startswith("---"):
            continue
        lines.append(s)
        if sum(len(x) for x in lines) >= 180:
            break
    return " ".join(lines)[:220]


def discover_documents(repo_root: pathlib.Path) -> list[dict[str, Any]]:
    """Collects all Markdown knowledge, reference, active task, and archived task records."""
    roots = [
        repo_root / "knowledge",
        repo_root / "references",
        repo_root / "tasks" / "active",
        repo_root / "tasks" / "archive",
    ]
    docs: list[dict[str, Any]] = []
    for base in roots:
        if not base.is_dir():
            continue
        for fp in sorted(base.rglob("*.md")):
            if fp.name.upper() == "INDEX.MD":
                continue
            rel = fp.relative_to(repo_root).as_posix()
            raw = fp.read_text(encoding="utf-8", errors="replace")
            meta, body, has_fm = parse_frontmatter(raw)
            scope = _infer_scope(rel)

            doc_id = str(meta.get("id") or fp.stem).strip()
            title = str(meta.get("title") or _extract_first_heading(body, fp.stem)).strip()
            default_status = "reference" if scope == "reference" else ("archived" if scope == "archive" else "active")
            status = str(meta.get("status") or (default_status if not has_fm else "")).strip().lower()
            priority = str(meta.get("priority") or "").strip().upper()
            summary = str(meta.get("summary") or ("" if has_fm else _extract_first_paragraph(body))).strip()
            updated = str(meta.get("updated") or "").strip()
            owner = str(meta.get("owner") or meta.get("author") or "").strip()
            areas = _as_list(meta.get("area") or meta.get("tags"))
            related_files = _as_list(meta.get("related_files"))
            related_adrs = _as_list(meta.get("related_adrs"))

            docs.append(
                {
                    "id": doc_id,
                    "title": title,
                    "scope": scope,
                    "status": status,
                    "priority": priority,
                    "summary": summary,
                    "updated": updated,
                    "owner": owner,
                    "areas": areas,
                    "related_files": related_files,
                    "related_adrs": related_adrs,
                    "path": rel,
                    "has_frontmatter": has_fm,
                    "body": body.strip(),
                    "raw": raw,
                }
            )
    return docs


@contextlib.contextmanager
def open_db(db_path: pathlib.Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _supports_fts5(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS _fts5_probe USING fts5(x)")
        conn.execute("DROP TABLE _fts5_probe")
        return True
    except sqlite3.OperationalError:
        return False


def render_tasks_index_markdown(docs: list[dict[str, Any]]) -> str:
    """Generates deterministic `tasks/INDEX.md` (small token footprint for session bootstrap)."""
    active_tasks = [d for d in docs if d["scope"] == "active"]
    archived_tasks = [d for d in docs if d["scope"] == "archive"]
    adrs = [d for d in docs if d["scope"] == "adr"]
    runbooks = [d for d in docs if d["scope"] == "runbook"]

    active_tasks.sort(key=lambda d: (PRIORITY_ORDER.get(d["priority"], 9), d["id"]))
    archived_tasks.sort(key=lambda d: (d["updated"], d["id"]), reverse=True)
    adrs.sort(key=lambda d: d["id"])

    lines: list[str] = [
        "# Repository Task & Knowledge Index",
        "",
        "<!-- AUTO-GENERATED by `.agents/skills/repo-memory/scripts/kb.py sync`. Do not edit manually. -->",
        "",
        f"- **Active tasks**: {len(active_tasks)} | **Archived tasks**: {len(archived_tasks)} | "
        f"**ADRs**: {len(adrs)} | **Runbooks**: {len(runbooks)}",
        "- **Bootstrap command**: `python3 .agents/skills/repo-memory/scripts/kb.py active`",
        '- **Search command**: `python3 .agents/skills/repo-memory/scripts/kb.py search "<query>" --scope all`',
        "",
        "## Active Tasks (`tasks/active/`)",
        "",
    ]
    if active_tasks:
        lines.extend(
            [
                "| ID | Priority | Status | Area | Summary | File |",
                "| :--- | :---: | :---: | :--- | :--- | :--- |",
            ]
        )
        for t in active_tasks:
            areas = ", ".join(t["areas"]) or "—"
            prio = t["priority"] or "P2"
            summary_clean = t["summary"].replace("|", "\\|")
            lines.append(
                f"| `{t['id']}` | `{prio}` | `{t['status']}` | {areas} | {summary_clean} | `{t['path']}` |"
            )
    else:
        lines.append("_No active tasks. Use `kb.py new-task --title \"...\"` to open one._")

    lines.extend(["", "## Architecture Decision Records (`knowledge/adr/`)", ""])
    if adrs:
        lines.extend(
            [
                "| ID | Status | Title | Summary |",
                "| :--- | :---: | :--- | :--- |",
            ]
        )
        for a in adrs:
            lines.append(
                f"| `{a['id']}` | `{a['status']}` | {a['title'].replace('|', '\\|')} | {a['summary'].replace('|', '\\|')} |"
            )
    else:
        lines.append("_No ADRs recorded yet._")

    lines.extend(["", "## Recent Archived Tasks (`tasks/archive/`)", ""])
    if archived_tasks:
        lines.extend(
            [
                "| ID | Updated | Title | File |",
                "| :--- | :---: | :--- | :--- |",
            ]
        )
        for ar in archived_tasks[:15]:
            lines.append(
                f"| `{ar['id']}` | {ar['updated'] or '—'} | {ar['title'].replace('|', '\\|')} | `{ar['path']}` |"
            )
        if len(archived_tasks) > 15:
            lines.append("")
            lines.append(
                f"_Showing 15 most recent archived tasks out of {len(archived_tasks)}. "
                "Query older archives via `kb.py search \"<query>\" --scope archive`._"
            )
    else:
        lines.append("_No archived tasks yet._")

    return "\n".join(lines) + "\n"


def sync_index(repo_root: pathlib.Path, write_index_md: bool = True) -> dict[str, Any]:
    """Rebuilds ephemeral `.cache/kb.sqlite` (FTS5) and regenerates `tasks/INDEX.md`."""
    docs = discover_documents(repo_root)
    db_path = repo_root / ".cache" / "kb.sqlite"

    with open_db(db_path) as conn:
        fts_enabled = _supports_fts5(conn)
        conn.execute("DROP TABLE IF EXISTS docs")
        conn.execute("DROP TABLE IF EXISTS docs_fts")
        conn.execute(
            """
            CREATE TABLE docs (
                id TEXT NOT NULL,
                path TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL,
                priority TEXT NOT NULL,
                summary TEXT NOT NULL,
                updated TEXT NOT NULL,
                owner TEXT NOT NULL,
                areas_json TEXT NOT NULL,
                related_files_json TEXT NOT NULL,
                related_adrs_json TEXT NOT NULL,
                body TEXT NOT NULL
            )
            """
        )
        if fts_enabled:
            conn.execute(
                """
                CREATE VIRTUAL TABLE docs_fts USING fts5(
                    id,
                    title,
                    summary,
                    areas,
                    related_files,
                    body,
                    path UNINDEXED,
                    scope UNINDEXED,
                    tokenize = 'porter unicode61'
                )
                """
            )
        for d in docs:
            conn.execute(
                """
                INSERT INTO docs (
                    id, path, scope, title, status, priority, summary,
                    updated, owner, areas_json, related_files_json, related_adrs_json, body
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d["id"],
                    d["path"],
                    d["scope"],
                    d["title"],
                    d["status"],
                    d["priority"],
                    d["summary"],
                    d["updated"],
                    d["owner"],
                    json.dumps(d["areas"], ensure_ascii=False),
                    json.dumps(d["related_files"], ensure_ascii=False),
                    json.dumps(d["related_adrs"], ensure_ascii=False),
                    d["body"],
                ),
            )
            if fts_enabled:
                conn.execute(
                    """
                    INSERT INTO docs_fts (id, title, summary, areas, related_files, body, path, scope)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        d["id"],
                        d["title"],
                        d["summary"],
                        " ".join(d["areas"]),
                        " ".join(d["related_files"]),
                        d["body"],
                        d["path"],
                        d["scope"],
                    ),
                )

    index_md = render_tasks_index_markdown(docs)
    index_path = repo_root / "tasks" / "INDEX.md"
    if write_index_md:
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(index_md, encoding="utf-8")

    counts: dict[str, int] = {}
    for d in docs:
        counts[d["scope"]] = counts.get(d["scope"], 0) + 1
    return {
        "indexed_total": len(docs),
        "counts": counts,
        "fts5": fts_enabled,
        "db_path": str(db_path),
        "index_path": str(index_path),
    }


def _ensure_synced(repo_root: pathlib.Path) -> pathlib.Path:
    db_path = repo_root / ".cache" / "kb.sqlite"
    if not db_path.is_file():
        sync_index(repo_root, write_index_md=False)
    return db_path


def _build_fts_query(raw_query: str) -> str:
    tokens = [t for t in re.findall(r"[A-Za-z0-9_.-]+", raw_query) if len(t) >= 2]
    if not tokens:
        return ""
    escaped = ['"' + t.replace('"', "") + '"*' for t in tokens[:12]]
    return " OR ".join(escaped)


def search_kb(
    repo_root: pathlib.Path,
    query: str,
    scope: str = "all",
    area: str = "",
    limit: int = 10,
) -> list[dict[str, Any]]:
    """BM25 full-text search returning compact progressive-disclosure cards."""
    db_path = _ensure_synced(repo_root)
    scope_norm = (scope or "all").strip().lower()
    area_norm = (area or "").strip().lower()
    lim = max(1, min(50, int(limit or 10)))

    scope_map = {
        "all": None,
        "knowledge": ("knowledge", "adr", "runbook", "reference"),
        "adr": ("adr",),
        "runbook": ("runbook",),
        "reference": ("reference",),
        "active": ("active",),
        "archive": ("archive",),
        "tasks": ("active", "archive"),
    }
    allowed_scopes = scope_map.get(scope_norm)

    with open_db(db_path) as conn:
        has_fts = (
            conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='docs_fts'").fetchone() is not None
        )
        fts_expr = _build_fts_query(query)
        results: list[dict[str, Any]] = []

        if has_fts and fts_expr:
            sql = """
                SELECT
                    d.id, d.path, d.scope, d.title, d.status, d.priority,
                    d.summary, d.updated, d.areas_json, d.related_files_json,
                    bm25(docs_fts, 8.0, 5.0, 4.0, 3.0, 2.0, 1.0) AS rank_score,
                    snippet(docs_fts, 5, '[', ']', '…', 18) AS snippet
                FROM docs_fts
                JOIN docs d ON d.path = docs_fts.path
                WHERE docs_fts MATCH ?
            """
            params: list[Any] = [fts_expr]
            if allowed_scopes:
                placeholders = ",".join("?" for _ in allowed_scopes)
                sql += f" AND d.scope IN ({placeholders})"
                params.extend(allowed_scopes)
            sql += " ORDER BY rank_score ASC LIMIT ?"
            params.append(lim * 3)

            for row in conn.execute(sql, params).fetchall():
                areas = json.loads(row["areas_json"])
                if area_norm and area_norm not in [a.lower() for a in areas]:
                    continue
                results.append(
                    {
                        "id": row["id"],
                        "scope": row["scope"],
                        "status": row["status"],
                        "priority": row["priority"],
                        "title": row["title"],
                        "summary": row["summary"],
                        "areas": areas,
                        "related_files": json.loads(row["related_files_json"]),
                        "updated": row["updated"],
                        "path": row["path"],
                        "score": round(abs(float(row["rank_score"])), 3),
                        "snippet": str(row["snippet"] or "").replace("\n", " ").strip(),
                    }
                )
                if len(results) >= lim:
                    break
            return results

        # Fallback lexical search when FTS5 is unavailable or query has 1-char tokens
        q_tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_.-]+", query) if t]
        for row in conn.execute("SELECT * FROM docs").fetchall():
            if allowed_scopes and row["scope"] not in allowed_scopes:
                continue
            areas = json.loads(row["areas_json"])
            if area_norm and area_norm not in [a.lower() for a in areas]:
                continue
            hay = f"{row['id']} {row['title']} {row['summary']} {' '.join(areas)} {row['body']}".lower()
            hits = sum(hay.count(tok) for tok in q_tokens)
            if hits > 0:
                results.append(
                    {
                        "id": row["id"],
                        "scope": row["scope"],
                        "status": row["status"],
                        "priority": row["priority"],
                        "title": row["title"],
                        "summary": row["summary"],
                        "areas": areas,
                        "related_files": json.loads(row["related_files_json"]),
                        "updated": row["updated"],
                        "path": row["path"],
                        "score": float(hits),
                        "snippet": row["summary"][:160],
                    }
                )
        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:lim]


def list_active_tasks(repo_root: pathlib.Path, priority: str = "", area: str = "") -> list[dict[str, Any]]:
    """Deterministic active-task listing straight from Git Markdown files."""
    docs = [d for d in discover_documents(repo_root) if d["scope"] == "active"]
    p_norm = (priority or "").strip().upper()
    a_norm = (area or "").strip().lower()
    out: list[dict[str, Any]] = []
    for d in docs:
        if p_norm and d["priority"] != p_norm:
            continue
        if a_norm and a_norm not in [a.lower() for a in d["areas"]]:
            continue
        out.append(
            {
                "id": d["id"],
                "priority": d["priority"] or "P2",
                "status": d["status"],
                "title": d["title"],
                "summary": d["summary"],
                "areas": d["areas"],
                "related_files": d["related_files"],
                "updated": d["updated"],
                "path": d["path"],
            }
        )
    out.sort(key=lambda x: (PRIORITY_ORDER.get(x["priority"], 9), x["id"]))
    return out


def extract_markdown_section(body: str, heading_query: str) -> str:
    """Extracts a specific `##` or `###` section from Markdown body for progressive disclosure."""
    target = heading_query.strip().lower()
    lines = body.splitlines()
    captured: list[str] = []
    capturing = False
    level = 0
    for ln in lines:
        m = re.match(r"^(#{1,6})\s+(.+?)\s*$", ln)
        if m:
            h_lvl = len(m.group(1))
            h_txt = m.group(2).strip().lower()
            if capturing and h_lvl <= level:
                break
            if not capturing and target in h_txt:
                capturing = True
                level = h_lvl
                captured.append(ln)
                continue
        if capturing:
            captured.append(ln)
    return "\n".join(captured).strip()


def show_document(
    repo_root: pathlib.Path,
    doc_id: str,
    summary_only: bool = False,
    section: str = "",
) -> dict[str, Any]:
    """Loads a document by ID or relative path with optional summary-only or section slicing."""
    docs = discover_documents(repo_root)
    q = doc_id.strip().lower()
    match = next(
        (d for d in docs if d["id"].lower() == q or d["path"].lower() == q or pathlib.Path(d["path"]).stem.lower() == q),
        None,
    )
    if match is None:
        raise KeyError(f"Knowledge/task document '{doc_id}' not found.")

    headings = [m.group(2).strip() for m in re.finditer(r"^(#{2,3})\s+(.+?)\s*$", match["body"], re.MULTILINE)]
    payload: dict[str, Any] = {
        "id": match["id"],
        "title": match["title"],
        "scope": match["scope"],
        "status": match["status"],
        "priority": match["priority"],
        "summary": match["summary"],
        "updated": match["updated"],
        "owner": match["owner"],
        "areas": match["areas"],
        "related_files": match["related_files"],
        "related_adrs": match["related_adrs"],
        "path": match["path"],
        "headings": headings,
    }
    if summary_only:
        return payload
    if section:
        sec_text = extract_markdown_section(match["body"], section)
        if not sec_text:
            raise KeyError(f"Section '{section}' not found in {match['id']}. Available: {', '.join(headings)}")
        payload["section"] = section
        payload["content"] = sec_text
        return payload
    payload["content"] = match["body"]
    return payload


def _slugify(text: str) -> str:
    slug = SLUG_RE.sub("-", text.strip().lower()).strip("-")
    return slug[:52] or "item"


def _next_numeric_id(docs: list[dict[str, Any]], prefix: str, width: int) -> str:
    pat = re.compile(rf"^{re.escape(prefix)}-(\d+)$", re.IGNORECASE)
    max_num = 0
    for d in docs:
        m = pat.match(d["id"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefix}-{max_num + 1:0{width}d}"


def _today_iso() -> str:
    return datetime.date.today().isoformat()


def _current_quarter() -> str:
    today = datetime.date.today()
    q = (today.month - 1) // 3 + 1
    return f"{today.year}-Q{q}"


def _git_short_head(repo_root: pathlib.Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


def create_new_task(
    repo_root: pathlib.Path,
    title: str,
    priority: str = "P1",
    areas: list[str] | None = None,
    summary: str = "",
    related_files: list[str] | None = None,
    related_adrs: list[str] | None = None,
    owner: str = "julienmiquel@google.com",
) -> dict[str, Any]:
    docs = discover_documents(repo_root)
    task_id = _next_numeric_id(docs, "TASK", 3)
    slug = _slugify(title)
    rel_path = pathlib.Path("tasks") / "active" / f"{task_id}-{slug}.md"
    abs_path = repo_root / rel_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)

    today = _today_iso()
    prio = (priority or "P1").strip().upper()
    if prio not in PRIORITY_ORDER:
        prio = "P1"
    area_list = [a.strip() for a in (areas or ["general"]) if a.strip()]
    files_list = [f.strip() for f in (related_files or []) if f.strip()]
    adrs_list = [a.strip() for a in (related_adrs or []) if a.strip()]
    clean_summary = (summary or title).strip().replace('"', "'")

    content = (
        "---\n"
        f"id: {task_id}\n"
        f'title: "{title.strip().replace(chr(34), chr(39))}"\n'
        "status: active\n"
        f"priority: {prio}\n"
        f"owner: {owner}\n"
        f"area: [{', '.join(area_list)}]\n"
        f"related_files: [{', '.join(files_list)}]\n"
        f"related_adrs: [{', '.join(adrs_list)}]\n"
        f"updated: {today}\n"
        f'summary: "{clean_summary}"\n'
        "---\n\n"
        f"# {task_id} — {title.strip()}\n\n"
        "## Objective\n"
        f"{clean_summary}\n\n"
        "## Acceptance Criteria\n"
        "- [ ] Implementation verified with hermetic unit tests.\n"
        "- [ ] Documentation / ADR updated if architecture changed.\n"
        "- [ ] Task archived via `kb.py archive`.\n\n"
        "## Progress Log\n"
        f"- **{today}**: Task created.\n"
    )
    abs_path.write_text(content, encoding="utf-8")
    sync_index(repo_root, write_index_md=True)
    return {"id": task_id, "path": rel_path.as_posix(), "title": title.strip()}


def create_new_adr(
    repo_root: pathlib.Path,
    title: str,
    areas: list[str] | None = None,
    summary: str = "",
    related_files: list[str] | None = None,
    owner: str = "julienmiquel@google.com",
) -> dict[str, Any]:
    docs = discover_documents(repo_root)
    adr_id = _next_numeric_id(docs, "ADR", 4)
    slug = _slugify(title)
    rel_path = pathlib.Path("knowledge") / "adr" / f"{adr_id}-{slug}.md"
    abs_path = repo_root / rel_path
    abs_path.parent.mkdir(parents=True, exist_ok=True)

    today = _today_iso()
    area_list = [a.strip() for a in (areas or ["architecture"]) if a.strip()]
    files_list = [f.strip() for f in (related_files or []) if f.strip()]
    clean_summary = (summary or title).strip().replace('"', "'")

    content = (
        "---\n"
        f"id: {adr_id}\n"
        f'title: "{title.strip().replace(chr(34), chr(39))}"\n'
        "status: accepted\n"
        f"owner: {owner}\n"
        f"area: [{', '.join(area_list)}]\n"
        f"related_files: [{', '.join(files_list)}]\n"
        f"updated: {today}\n"
        f'summary: "{clean_summary}"\n'
        "---\n\n"
        f"# {adr_id}: {title.strip()}\n\n"
        "## Context\n"
        "Describe the technical or operational constraint motivating this decision.\n\n"
        "## Decision\n"
        f"{clean_summary}\n\n"
        "## Consequences\n"
        "- **Pros**: ...\n"
        "- **Trade-offs**: ...\n"
    )
    abs_path.write_text(content, encoding="utf-8")
    sync_index(repo_root, write_index_md=True)
    return {"id": adr_id, "path": rel_path.as_posix(), "title": title.strip()}


def archive_task(
    repo_root: pathlib.Path,
    task_id: str,
    outcome: str = "",
    quarter: str = "",
) -> dict[str, Any]:
    """Transitions an active task to `archived`, stamps commit/outcome, and moves it to `tasks/archive/YYYY-QN/`."""
    docs = discover_documents(repo_root)
    q = task_id.strip().lower()
    target = next((d for d in docs if d["scope"] == "active" and d["id"].lower() == q), None)
    if target is None:
        raise KeyError(f"Active task '{task_id}' not found under `tasks/active/`.")

    src_path = repo_root / target["path"]
    q_dir = (quarter or _current_quarter()).strip()
    if not re.match(r"^\d{4}-Q[1-4]$", q_dir):
        raise ValueError(f"Invalid quarter folder '{q_dir}' (expected YYYY-QN, e.g. 2026-Q4).")

    dst_rel = pathlib.Path("tasks") / "archive" / q_dir / src_path.name
    dst_path = repo_root / dst_rel
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    today = _today_iso()
    git_sha = _git_short_head(repo_root)
    raw = target["raw"]
    raw = re.sub(r"(?m)^status:\s*.*$", "status: archived", raw, count=1)
    raw = re.sub(r"(?m)^updated:\s*.*$", f"updated: {today}", raw, count=1)

    outcome_block = f"\n## Archival Outcome\n- **Archived on**: {today}"
    if git_sha:
        outcome_block += f" (Git `HEAD` `{git_sha}`)"
    if outcome.strip():
        outcome_block += f"\n- **Summary**: {outcome.strip()}"
    outcome_block += "\n"

    dst_path.write_text(raw.rstrip() + "\n" + outcome_block, encoding="utf-8")
    src_path.unlink()
    sync_index(repo_root, write_index_md=True)
    return {
        "id": target["id"],
        "from_path": target["path"],
        "to_path": dst_rel.as_posix(),
        "git_sha": git_sha,
        "archived_on": today,
    }


def lint_kb(repo_root: pathlib.Path, stale_days: int = 30, check_index: bool = False) -> dict[str, Any]:
    """Validates knowledge & task integrity for CI/CD (frontmatter, unique IDs, paths, staleness, INDEX sync)."""
    docs = discover_documents(repo_root)
    errors: list[str] = []
    warnings: list[str] = []
    seen_ids: dict[str, str] = {}
    today = datetime.date.today()

    for d in docs:
        path_str = d["path"]
        # Reference docs in `references/` are allowed without frontmatter; knowledge & tasks require it
        is_governed = d["scope"] in ("active", "archive", "adr", "runbook", "knowledge")
        if is_governed and not d["has_frontmatter"]:
            errors.append(f"{path_str}: missing YAML frontmatter block.")
            continue

        if is_governed:
            for field in REQUIRED_FIELDS:
                if not d.get(field):
                    errors.append(f"{path_str}: missing required frontmatter field `{field}`.")

            if d["status"] and d["status"] not in VALID_STATUSES:
                errors.append(f"{path_str}: invalid status `{d['status']}`.")

            if d["scope"] == "active" and d["status"] in ("archived",):
                errors.append(f"{path_str}: archived task must be moved to `tasks/archive/YYYY-QN/`.")
            if d["scope"] == "archive" and d["status"] in ("active", "blocked"):
                errors.append(f"{path_str}: active task must live in `tasks/active/`, not `tasks/archive/`.")

            if d["updated"] and not DATE_RE.match(d["updated"]):
                errors.append(f"{path_str}: invalid `updated` date `{d['updated']}` (expected YYYY-MM-DD).")
            elif d["scope"] == "active" and d["updated"]:
                try:
                    dt = datetime.date.fromisoformat(d["updated"])
                    age = (today - dt).days
                    if age > stale_days:
                        warnings.append(f"{path_str}: active task `{d['id']}` not updated for {age} days (> {stale_days}d).")
                except ValueError:
                    errors.append(f"{path_str}: unparseable date `{d['updated']}`.")

            for rel_f in d["related_files"]:
                if not (repo_root / rel_f).exists():
                    errors.append(f"{path_str}: broken `related_files` entry `{rel_f}` does not exist.")

        id_key = d["id"].lower()
        if id_key in seen_ids:
            errors.append(f"{path_str}: duplicate document id `{d['id']}` (already defined in `{seen_ids[id_key]}`).")
        else:
            seen_ids[id_key] = path_str

    if check_index:
        expected_index = render_tasks_index_markdown(docs)
        index_fp = repo_root / "tasks" / "INDEX.md"
        if not index_fp.is_file():
            errors.append("tasks/INDEX.md is missing. Run `kb.py sync`.")
        elif index_fp.read_text(encoding="utf-8") != expected_index:
            errors.append("tasks/INDEX.md is out of sync with repository files. Run `kb.py sync`.")

    return {
        "status": "PASS" if not errors else "FAIL",
        "documents_checked": len(docs),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Repo Knowledge & Task Memory CLI (Git Markdown + SQLite FTS5)")
    parser.add_argument("--repo-root", default="", help="Optional explicit repository root path")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sync = sub.add_parser("sync", help="Rebuild ephemeral .cache/kb.sqlite (FTS5) and regenerate tasks/INDEX.md")
    p_sync.add_argument("--no-index-md", action="store_true", help="Only refresh SQLite index without rewriting tasks/INDEX.md")
    p_sync.add_argument("--format", choices=["text", "json"], default="text")

    p_act = sub.add_parser("active", help="List active tasks deterministically (minimal token footprint)")
    p_act.add_argument("--priority", default="", help="Filter by priority (P0, P1, P2, P3)")
    p_act.add_argument("--area", default="", help="Filter by area/tag")
    p_act.add_argument("--format", choices=["text", "json"], default="text")

    p_search = sub.add_parser("search", help="BM25 full-text search across knowledge, ADRs, runbooks, and tasks")
    p_search.add_argument("query", help="Search keywords")
    p_search.add_argument(
        "--scope",
        choices=["all", "knowledge", "adr", "runbook", "reference", "active", "archive", "tasks"],
        default="all",
    )
    p_search.add_argument("--area", default="", help="Optional area/tag filter")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--format", choices=["text", "json"], default="text")

    p_show = sub.add_parser("show", help="Progressive disclosure view of a document by ID or path")
    p_show.add_argument("id", help="Document ID (e.g. TASK-001, ADR-0001) or relative path")
    p_show.add_argument("--summary-only", action="store_true", help="Return metadata, summary, and headings only")
    p_show.add_argument("--section", default="", help="Return only the matching Markdown section heading")
    p_show.add_argument("--format", choices=["text", "json"], default="text")

    p_nt = sub.add_parser("new-task", help="Create a new governed active task under tasks/active/")
    p_nt.add_argument("--title", required=True)
    p_nt.add_argument("--priority", default="P1")
    p_nt.add_argument("--area", default="general", help="Comma-separated areas")
    p_nt.add_argument("--summary", default="")
    p_nt.add_argument("--related-files", default="", help="Comma-separated repo-relative file paths")
    p_nt.add_argument("--related-adrs", default="", help="Comma-separated ADR IDs")
    p_nt.add_argument("--format", choices=["text", "json"], default="text")

    p_na = sub.add_parser("new-adr", help="Create a new Architecture Decision Record under knowledge/adr/")
    p_na.add_argument("--title", required=True)
    p_na.add_argument("--area", default="architecture", help="Comma-separated areas")
    p_na.add_argument("--summary", default="")
    p_na.add_argument("--related-files", default="", help="Comma-separated repo-relative file paths")
    p_na.add_argument("--format", choices=["text", "json"], default="text")

    p_arch = sub.add_parser("archive", help="Archive a completed active task to tasks/archive/YYYY-QN/")
    p_arch.add_argument("task_id", help="Active Task ID (e.g. TASK-003)")
    p_arch.add_argument("--outcome", default="", help="Short resolution summary")
    p_arch.add_argument("--quarter", default="", help="Target quarter folder (default: current YYYY-QN)")
    p_arch.add_argument("--format", choices=["text", "json"], default="text")

    p_lint = sub.add_parser("lint", help="CI gate validating frontmatter, IDs, file links, staleness & INDEX sync")
    p_lint.add_argument("--stale-days", type=int, default=30)
    p_lint.add_argument("--check-index", action="store_true", help="Fail if tasks/INDEX.md is out of date")
    p_lint.add_argument("--format", choices=["text", "json"], default="text")

    args = parser.parse_args(argv)
    repo_root = pathlib.Path(args.repo_root).resolve() if args.repo_root else find_repo_root()

    if args.cmd == "sync":
        res = sync_index(repo_root, write_index_md=not args.no_index_md)
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            parts = ", ".join(f"{k}={v}" for k, v in sorted(res["counts"].items()))
            print(f"KB synced: {res['indexed_total']} doc(s) ({parts}) | FTS5={res['fts5']} | index={res['index_path']}")
        return 0

    if args.cmd == "active":
        items = list_active_tasks(repo_root, priority=args.priority, area=args.area)
        if args.format == "json":
            print(json.dumps({"active_tasks": items, "count": len(items)}, ensure_ascii=False, indent=2))
        else:
            if not items:
                print("No active tasks.")
            for it in items:
                print(f"[{it['priority']}][{it['status']}] {it['id']} — {it['title']} ({it['path']})")
                print(f"    {it['summary']}")
        return 0

    if args.cmd == "search":
        hits = search_kb(repo_root, query=args.query, scope=args.scope, area=args.area, limit=args.limit)
        if args.format == "json":
            print(json.dumps({"query": args.query, "scope": args.scope, "results": hits}, ensure_ascii=False, indent=2))
        else:
            if not hits:
                print(f"No matches for '{args.query}' (scope={args.scope}).")
            for h in hits:
                print(f"[{h['scope'].upper()}:{h['status']}] {h['id']} — {h['title']} ({h['path']})")
                print(f"    Summary: {h['summary']}")
                if h["snippet"]:
                    print(f"    Snippet: {h['snippet']}")
        return 0

    if args.cmd == "show":
        try:
            doc = show_document(repo_root, args.id, summary_only=args.summary_only, section=args.section)
        except KeyError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.format == "json":
            print(json.dumps(doc, ensure_ascii=False, indent=2))
        else:
            print(f"{doc['id']} ({doc['scope']} · {doc['status']}) — {doc['title']}")
            print(f"Path: {doc['path']} | Updated: {doc['updated']} | Areas: {', '.join(doc['areas'])}")
            print(f"Summary: {doc['summary']}")
            if doc.get("related_files"):
                print(f"Related files: {', '.join(doc['related_files'])}")
            if args.summary_only:
                print(f"Headings: {', '.join(doc['headings']) or '(none)'}")
            else:
                print("\n" + doc.get("content", ""))
        return 0

    if args.cmd == "new-task":
        res = create_new_task(
            repo_root,
            title=args.title,
            priority=args.priority,
            areas=_as_list(args.area),
            summary=args.summary,
            related_files=_as_list(args.related_files),
            related_adrs=_as_list(args.related_adrs),
        )
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Created {res['id']}: {res['path']}")
        return 0

    if args.cmd == "new-adr":
        res = create_new_adr(
            repo_root,
            title=args.title,
            areas=_as_list(args.area),
            summary=args.summary,
            related_files=_as_list(args.related_files),
        )
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Created {res['id']}: {res['path']}")
        return 0

    if args.cmd == "archive":
        try:
            res = archive_task(repo_root, args.task_id, outcome=args.outcome, quarter=args.quarter)
        except (KeyError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Archived {res['id']}: {res['from_path']} -> {res['to_path']}")
        return 0

    if args.cmd == "lint":
        res = lint_kb(repo_root, stale_days=args.stale_days, check_index=args.check_index)
        if args.format == "json":
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"KB Lint [{res['status']}]: {res['documents_checked']} doc(s), "
                f"{len(res['errors'])} error(s), {len(res['warnings'])} warning(s)"
            )
            for err in res["errors"]:
                print(f"  [ERROR] {err}")
            for warn in res["warnings"]:
                print(f"  [WARN]  {warn}")
        return 0 if res["status"] == "PASS" else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
