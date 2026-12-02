"""Multi-source skill connectors & Cloud publishers for Agent Skill Studio.

Supports live runtime connections and cloud publishing to:
  1. Google Cloud Agent Registry (`agentregistry.googleapis.com/v1alpha`):
       - Read private organizational skills, Gemini Enterprise Skills Store (`discoveryengine.googleapis.com`),
         and Google Cloud Official Skills Store (`cloud.google.com`) with parallel ZIP hydration.
       - Discover available project locations (`locations`) and live catalog counts + categories.
       - Publish new skills or push immutable new revisions (`.zip` `archiveUploadSource`).
  2. Gemini Enterprise / Discovery Engine Skills Store:
       - Regional host routing (`discoveryengine.googleapis.com`, `eu-discoveryengine.googleapis.com`,
         `us-discoveryengine.googleapis.com`).
       - Discover live Discovery Engine apps across `global`, `eu`, and `us`.
       - Inspect skills attached to engine assistants AND upsert `skillAgentDefinition` skills.
  3. Direct Upload (`.zip` Agent Registry bundle, single `SKILL.md`, or multi-file folder tree).
  4. GitHub / HTTPS URL Import:
       - Full recursive GitHub repository & subdirectory import via Git Trees API (`/git/trees/{branch}?recursive=1`)
         with concurrent `raw.githubusercontent.com` hydration (supports companion files like `RECIPES.md`, `scripts/`).
       - GitHub `blob` URLs, raw `SKILL.md` URLs, and remote `.zip` bundles.
       - Strict SSRF protection (HTTPS-only, private/loopback/link-local/metadata IP blocking, size & timeout caps).
"""

from __future__ import annotations

import base64
import concurrent.futures
import difflib
import io
import ipaddress
import os
import pathlib
import re
import socket
import time
import urllib.parse
import uuid
import zipfile
from typing import Any, Callable

import requests
import requests.adapters
import urllib3
import urllib3.connection
import urllib3.connectionpool

AR_BASE = "https://agentregistry.googleapis.com/v1alpha"
MAX_DOWNLOAD_BYTES = 10_485_760  # 10 MB safety ceiling

CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("bigquery", (r"\bbigquery\b", r"\bbq[-_]", r"\bsql\b", r"\bdataform\b", r"\bdbt\b", r"\banalytics\b", r"\blakehouse\b", r"\bspanner\b")),
    ("cloud-run", (r"\bcloud[- ]?run\b", r"\bmcp\b", r"\bkubernetes\b", r"\bgke\b", r"\bdocker\b", r"\bterraform\b", r"\bcloud build\b")),
    ("vertex-ai", (r"\bvertex\b", r"\badk\b", r"\bgemini\b", r"\bagent[- ]?registry\b", r"\bmodel[- ]?armor\b", r"\brag\b", r"\bllm\b")),
    ("marketing", (r"\bmktg\b", r"\bmarketing\b", r"\bcampaign\b", r"\bcreative\b", r"\bveo\b", r"\bseo\b", r"\bsa360\b", r"\bpmax\b", r"\bcrm\b", r"\bselligent\b", r"\becg[-_]")),
    ("finance", (r"\bebit\b", r"\bfpa\b", r"\bfinance\b", r"\bfx[-_]", r"\binvoice\b", r"\bsap\b", r"\btreasury\b", r"\bledger\b", r"\baccounting\b", r"\bclosing\b")),
    ("security", (r"\bsecurity\b", r"\biam\b", r"\biap\b", r"\boauth\b", r"\bcompliance\b", r"\bgdpr\b", r"\brgpd\b", r"\bdlp\b", r"\bzero[- ]?trust\b")),
    ("workspace", (r"\bgmail\b", r"\bgoogle drive\b", r"\bconnected sheet", r"\bgoogle slides\b", r"\bgoogle docs\b", r"\bworkspace\b", r"\bcalendar\b")),
    ("design-ui", (r"\banimat\w*\b", r"\bdesign\b", r"\bui\b", r"\bux\b", r"\bswift\b", r"\bexpo\b", r"\bmobile\b", r"\bgestures?\b", r"\bchoreograph\w*\b", r"\bprototype\b", r"\btaste\b", r"\bsonner\b", r"\bcss\b", r"\bmotion\b", r"\bspring\b")),
    ("science", (r"\bchem\w*\b", r"\bprotein\b", r"\bgenom\w*\b", r"\bpdb\b", r"\bpubmed\b", r"\balphafold\b", r"\bclinical\b", r"\brdkit\b")),
]

CATEGORY_LABELS: dict[str, str] = {
    "bigquery": "BigQuery & Data",
    "cloud-run": "Cloud Run & Infra",
    "vertex-ai": "Vertex AI & Agents",
    "marketing": "Marketing & Growth",
    "finance": "Finance & ERP",
    "security": "Security & Governance",
    "workspace": "Google Workspace",
    "design-ui": "Design & Motion UI",
    "science": "Life Sciences",
    "general": "General & Ops",
}


def classify_skill_category(
    slug: str,
    name: str = "",
    description: str = "",
    tools: list[str] | None = None,
    custom_domains: list[dict[str, Any]] | None = None,
) -> str:
    """Classifies a skill into a clean domain category using custom taxonomy rules first, then built-in rules."""
    haystack = " ".join([slug or "", name or "", description or "", " ".join(tools or [])]).lower()
    for dom in custom_domains or []:
        if not isinstance(dom, dict):
            continue
        ckey = str(dom.get("key") or "").strip().lower()
        kws = dom.get("keywords") or []
        if not ckey or not kws:
            continue
        for kw in kws:
            kw_s = str(kw).strip().lower()
            if kw_s and re.search(rf"\b{re.escape(kw_s)}\b", haystack):
                return ckey
    for cat_key, patterns in CATEGORY_RULES:
        if any(re.search(pat, haystack) for pat in patterns):
            return cat_key
    return "general"


def _discovery_engine_base(location: str) -> str:
    """Routes Discovery Engine API calls to the required regional endpoint (`global`, `eu`, `us`)."""
    loc = (location or "global").strip().lower()
    if loc == "eu" or loc.startswith("europe-"):
        return "https://eu-discoveryengine.googleapis.com/v1alpha"
    if loc == "us" or loc.startswith("us-"):
        return "https://us-discoveryengine.googleapis.com/v1alpha"
    return "https://discoveryengine.googleapis.com/v1alpha"


def _de_location_for_endpoint(location: str) -> str:
    """Normalizes a location string into a Discovery Engine multi-region (`global`, `eu`, or `us`)."""
    loc = (location or "global").strip().lower()
    if loc in ("global", "eu", "us"):
        return loc
    if loc.startswith("europe-"):
        return "eu"
    if loc.startswith("us-"):
        return "us"
    return "global"


def _get_gcp_access_token() -> str:
    import google.auth  # type: ignore
    import google.auth.transport.requests  # type: ignore

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    if not creds.token:
        raise RuntimeError("Failed to mint Google Cloud OAuth access token via ADC.")
    return str(creds.token)


def _extract_zip_payload(zbytes: bytes, fallback_slug: str) -> dict[str, Any] | None:
    """Extracts SKILL.md + inventory + auxiliary UTF-8 files from an in-memory `.zip` archive."""
    extra_files: list[dict[str, str]] = []
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        infos = [zi for zi in zf.infolist() if not zi.is_dir() and "__MACOSX" not in zi.filename]
        md_candidates = [zi for zi in infos if pathlib.PurePosixPath(zi.filename).name.lower() == "skill.md"]
        if not md_candidates:
            return None
        md_info = sorted(md_candidates, key=lambda x: len(x.filename))[0]
        raw = zf.read(md_info.filename).decode("utf-8", errors="replace")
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
                rel = (
                    pathlib.PurePosixPath(zi.filename).relative_to(prefix).as_posix()
                    if str(prefix) != "."
                    else zi.filename
                )
                extra_files.append({"path": rel, "content": zf.read(zi.filename).decode("utf-8")})
            except Exception:
                continue
    return {
        "slug_hint": fallback_slug,
        "skill_filename": skill_filename,
        "raw": raw,
        "files_inv": files_inv,
        "total_b": total_b,
        "max_b": max_b,
        "max_depth": max_depth,
        "zip_bytes": len(zbytes),
        "extra_files": extra_files,
    }


def _list_agent_registry_items(
    project: str,
    location: str,
    token: str,
    max_pages: int = 10,
) -> list[dict[str, Any]]:
    import requests  # type: ignore

    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }
    all_items: list[dict[str, Any]] = []
    page_token: str | None = None
    sess = requests.Session()
    sess.headers.update(headers)

    for _ in range(max_pages):
        url = f"{AR_BASE}/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(location)}/skills?pageSize=100"
        if page_token:
            url += f"&pageToken={urllib.parse.quote(page_token)}"
        resp = sess.get(url, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        all_items.extend(payload.get("skills") or [])
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return all_items


def _publisher_kind(item: dict[str, Any]) -> str:
    pub = str(item.get("publisher") or "").lower()
    if "discoveryengine.googleapis.com" in pub:
        return "gemini_enterprise"
    if "cloud.google.com" in pub:
        return "google_cloud"
    if not pub or "private" in str(item.get("name") or "").lower():
        return "private"
    return "partner"


def _sub_source_label(pub_kind: str, project: str = "", engine_id: str = "") -> str:
    if pub_kind == "gemini_enterprise":
        return "Gemini Enterprise Store"
    if pub_kind == "google_cloud":
        return "Google Cloud Official"
    if pub_kind == "gemini_engine":
        return f"GE Engine · {engine_id or 'default'}"
    if pub_kind == "private":
        return f"Private Org · {project}" if project else "Private Org"
    return "Partner Publisher"


def discover_gcp_sources(project: str) -> dict[str, Any]:
    """Discovers available Agent Registry locations, Discovery Engine apps (`global`/`eu`/`us`), and catalog stats."""
    import requests  # type: ignore

    if not project:
        raise ValueError("GCP Project ID is required to discover locations and engines.")

    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }

    priority_locs = ["global", "eu", "us", "europe-west9", "europe-west1", "europe-west4", "us-central1", "us-east1"]

    def _fetch_ar_locations() -> tuple[list[dict[str, str]], str | None]:
        try:
            r = requests.get(
                f"{AR_BASE}/projects/{urllib.parse.quote(project)}/locations?pageSize=100",
                headers=headers,
                timeout=12,
            )
            r.raise_for_status()
            locs = []
            for loc in r.json().get("locations") or []:
                lid = str(loc.get("locationId") or loc.get("name", "").split("/")[-1]).strip()
                if lid:
                    locs.append({"id": lid, "display_name": str(loc.get("displayName") or lid)})
            locs.sort(key=lambda x: (priority_locs.index(x["id"]) if x["id"] in priority_locs else 999, x["id"]))
            return locs, None
        except Exception as exc:
            return [{"id": l, "display_name": l} for l in ("global", "eu", "us", "europe-west9")], str(exc)

    def _fetch_de_engines(de_loc: str) -> tuple[str, list[dict[str, str]], str | None]:
        base = _discovery_engine_base(de_loc)
        url = (
            f"{base}/projects/{urllib.parse.quote(project)}/locations/{de_loc}"
            "/collections/default_collection/engines?pageSize=100"
        )
        try:
            r = requests.get(url, headers=headers, timeout=12)
            if r.status_code in (403, 404):
                return de_loc, [], f"HTTP {r.status_code}"
            r.raise_for_status()
            out = []
            for eng in r.json().get("engines") or []:
                eid = str(eng.get("name", "")).split("/")[-1]
                if eid:
                    out.append(
                        {
                            "engine_id": eid,
                            "display_name": str(eng.get("displayName") or eid),
                            "location": de_loc,
                            "solution_type": str(eng.get("solutionType") or ""),
                        }
                    )
            return de_loc, out, None
        except Exception as exc:
            return de_loc, [], str(exc)

    def _fetch_ar_summary() -> tuple[dict[str, int], dict[str, int], str | None]:
        try:
            items = _list_agent_registry_items(project=project, location="global", token=token, max_pages=6)
            counts = {
                "total": len(items),
                "private": sum(1 for x in items if _publisher_kind(x) == "private"),
                "gemini_enterprise": sum(1 for x in items if _publisher_kind(x) == "gemini_enterprise"),
                "google_cloud": sum(1 for x in items if _publisher_kind(x) == "google_cloud"),
                "partner": sum(1 for x in items if _publisher_kind(x) == "partner"),
            }
            cat_counts: dict[str, int] = {}
            for x in items:
                c = classify_skill_category(
                    slug=str(x.get("name", "")).split("/")[-1],
                    name=str(x.get("displayName") or ""),
                    description=str(x.get("description") or ""),
                )
                cat_counts[c] = cat_counts.get(c, 0) + 1
            return counts, cat_counts, None
        except Exception as exc:
            return {"total": 0, "private": 0, "gemini_enterprise": 0, "google_cloud": 0, "partner": 0}, {}, str(exc)

    warnings: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        f_locs = pool.submit(_fetch_ar_locations)
        f_engs = [pool.submit(_fetch_de_engines, loc) for loc in ("global", "eu", "us")]
        f_sum = pool.submit(_fetch_ar_summary)

        ar_locations, loc_err = f_locs.result()
        if loc_err:
            warnings.append(f"Agent Registry locations: {loc_err}")

        engines: list[dict[str, str]] = []
        de_locations_ok: list[str] = []
        for fe in f_engs:
            de_loc, elist, err = fe.result()
            if err is None:
                de_locations_ok.append(de_loc)
            elif "403" in err:
                warnings.append(f"Discovery Engine ({de_loc}): {err}")
            engines.extend(elist)

        catalog_counts, category_counts, sum_err = f_sum.result()
        if sum_err:
            warnings.append(f"Agent Registry catalog summary: {sum_err}")

    categories = [
        {"key": k, "label": CATEGORY_LABELS.get(k, k.title()), "count": v}
        for k, v in sorted(category_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "project": project,
        "agent_registry_locations": ar_locations,
        "discovery_engine_locations": de_locations_ok or ["global", "eu", "us"],
        "engines": engines,
        "catalog_counts": catalog_counts,
        "categories": categories,
        "warnings": warnings,
    }


def _hydrate_ar_skill_item(
    item: dict[str, Any],
    token: str,
    project: str,
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
    source_type: str,
    source_label: str,
    sub_source: str = "",
) -> dict[str, Any] | None:
    import requests  # type: ignore

    default_rev = item.get("defaultRevision")
    if not default_rev:
        return None
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }
    rev_url = f"{AR_BASE}/{default_rev}"
    rmeta = requests.get(rev_url, headers=headers, timeout=15)
    rmeta.raise_for_status()
    rev_obj = rmeta.json()
    scan_state = rev_obj.get("scanResult", {}).get("scanState", "SCAN_STATE_UNSPECIFIED")

    dl_url = f"{rev_url}?alt=media"
    zresp = requests.get(dl_url, headers=headers, timeout=25)
    zresp.raise_for_status()
    zbytes = zresp.content

    resource_tail = str(item.get("name", "")).split("/")[-1].removeprefix("private-")
    extracted = _extract_zip_payload(zbytes, fallback_slug=resource_tail)
    if not extracted:
        return None

    meta, _, _ = parse_frontmatter(extracted["raw"])
    slug = str(meta.get("name") or item.get("displayName") or resource_tail).strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or resource_tail

    pub_kind = _publisher_kind(item)
    rec = build_record(
        slug=slug,
        urn=item.get("skillId") or item.get("name", f"urn:skill:gcp:{slug}"),
        scan_state=scan_state,
        skill_filename=extracted["skill_filename"],
        raw=extracted["raw"],
        files_inv=extracted["files_inv"],
        total_b=extracted["total_b"],
        max_b=extracted["max_b"],
        max_depth=extracted["max_depth"],
        zip_bytes=extracted["zip_bytes"],
        extra_files=extracted["extra_files"],
        state=item.get("state", "STATE_ACTIVE"),
        display_name=item.get("displayName") or meta.get("name", slug),
        override_description=item.get("description") or meta.get("description", ""),
        source_type=source_type,
        source_label=source_label,
    )
    rec["publisher"] = str(item.get("publisher") or "private-enterprise")
    rec["publisher_kind"] = pub_kind
    rec["sub_source"] = sub_source or _sub_source_label(pub_kind, project=project)
    rec["registry_resource"] = str(item.get("name") or "")
    rec["default_revision"] = str(default_rev)
    rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
    rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
    return rec


def fetch_agent_registry_catalog(
    project: str,
    location: str,
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
    scope: str = "private",
    query: str = "",
    category: str = "",
    limit: int = 24,
) -> dict[str, Any]:
    """Fetches governed skills from Google Cloud Agent Registry with fast parallel hydration & sub-filters."""
    token = _get_gcp_access_token()
    all_items = _list_agent_registry_items(project=project, location=location, token=token)

    counts = {
        "total": len(all_items),
        "private": sum(1 for x in all_items if _publisher_kind(x) == "private"),
        "gemini_enterprise": sum(1 for x in all_items if _publisher_kind(x) == "gemini_enterprise"),
        "google_cloud": sum(1 for x in all_items if _publisher_kind(x) == "google_cloud"),
        "partner": sum(1 for x in all_items if _publisher_kind(x) == "partner"),
    }

    if scope == "private":
        filtered = [x for x in all_items if _publisher_kind(x) == "private"]
        src_type = "agent_registry"
        src_label = f"Agent Registry · {project}"
    elif scope == "gemini_enterprise":
        filtered = [x for x in all_items if _publisher_kind(x) == "gemini_enterprise"]
        src_type = "skills_store"
        src_label = "Skills Store · Gemini Enterprise"
    elif scope == "google_cloud":
        filtered = [x for x in all_items if _publisher_kind(x) == "google_cloud"]
        src_type = "skills_store"
        src_label = "Skills Store · Google Cloud"
    elif scope == "partner":
        filtered = [x for x in all_items if _publisher_kind(x) == "partner"]
        src_type = "skills_store"
        src_label = "Skills Store · Partner"
    else:
        filtered = list(all_items)
        src_type = "agent_registry"
        src_label = f"Agent Registry (All) · {project}"

    cat_filter = category.strip().lower()
    if cat_filter and cat_filter != "all":
        filtered = [
            x
            for x in filtered
            if classify_skill_category(
                str(x.get("name", "")).split("/")[-1],
                str(x.get("displayName") or ""),
                str(x.get("description") or ""),
            )
            == cat_filter
        ]

    q = query.strip().lower()
    if q:
        filtered = [
            x
            for x in filtered
            if q in str(x.get("displayName", "")).lower()
            or q in str(x.get("name", "")).lower()
            or q in str(x.get("description", "")).lower()
            or q in str(x.get("publisher", "")).lower()
        ]

    filtered.sort(key=lambda x: str(x.get("displayName") or x.get("name") or "").lower())
    matched_total = len(filtered)
    batch = filtered[: max(1, min(int(limit or 24), 100))]

    skills: list[dict[str, Any]] = []
    errors: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        fut_map = {
            pool.submit(
                _hydrate_ar_skill_item,
                item,
                token,
                project,
                build_record,
                parse_frontmatter,
                src_type,
                src_label,
                _sub_source_label(_publisher_kind(item), project=project),
            ): item.get("displayName") or item.get("name", "unknown")
            for item in batch
        }
        for fut in concurrent.futures.as_completed(fut_map):
            lbl = fut_map[fut]
            try:
                rec = fut.result()
                if rec:
                    skills.append(rec)
            except Exception as exc:
                errors.append(f"{lbl}: {exc}")

    skills.sort(key=lambda s: s["id"])
    return {
        "skills": skills,
        "source_type": src_type,
        "source_label": src_label,
        "matched_total": matched_total,
        "catalog_counts": counts,
        "errors": errors[:5],
    }


def fetch_gemini_engine_attached_skills(
    project: str,
    location: str,
    engine_id: str,
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
    query: str = "",
    category: str = "",
    publisher_filter: str = "all",
    limit: int = 30,
) -> dict[str, Any]:
    """Queries a Gemini Enterprise Discovery Engine app (region-aware) to load attached & skill-agent skills."""
    import requests  # type: ignore

    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }
    de_loc = _de_location_for_endpoint(location)
    de_base = _discovery_engine_base(de_loc)
    agents_url = (
        f"{de_base}/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(de_loc)}"
        f"/collections/default_collection/engines/{urllib.parse.quote(engine_id)}"
        "/assistants/default_assistant/agents?pageSize=100"
    )

    agents: list[dict[str, Any]] = []
    engine_warning = ""
    resp = requests.get(agents_url, headers=headers, timeout=20)
    if resp.status_code == 403:
        raise PermissionError(
            f"403 Forbidden accessing Discovery Engine `{engine_id}` in `{de_loc}` (project `{project}`). "
            "Ensure the service account has `roles/discoveryengine.admin` or try another available location via Discover Locations."
        )
    if resp.status_code == 404:
        raise ValueError(
            f"Gemini Enterprise Engine `{engine_id}` was not found in location `{de_loc}` on project `{project}`. "
            "Click 'Discover Locations & Engines' to select an available engine."
        )
    resp.raise_for_status()
    agents = resp.json().get("agents") or []

    # Collect referenced Agent Registry skill resource IDs across all agents & skill-agent adapters
    skill_tails: set[str] = set()
    inline_skill_agents: list[dict[str, Any]] = []
    for ag in agents:
        ag_name = str(ag.get("name") or "")
        tail = ag_name.split("/")[-1]
        if tail.startswith("agent-registry-skill-"):
            skill_tails.add(tail.removeprefix("agent-registry-skill-"))
        raw_blob = str(ag)
        for m in re.finditer(r"projects/[^/\"'\s]+/locations/[^/\"'\s]+/skills/([A-Za-z0-9._-]+)", raw_blob):
            skill_tails.add(m.group(1))
        if isinstance(ag.get("skillAgentDefinition"), dict) and not tail.startswith("agent-registry-skill-"):
            inline_skill_agents.append(ag)

    ar_loc = "global" if de_loc in ("global", "eu", "us") else location
    all_ar = _list_agent_registry_items(project=project, location=ar_loc, token=token)
    if skill_tails:
        matched = [x for x in all_ar if str(x.get("name", "")).split("/")[-1] in skill_tails]
    else:
        matched = [x for x in all_ar if _publisher_kind(x) in ("private", "gemini_enterprise")]
        engine_warning = "No explicit skillAgents bound on this engine yet — showing project & Gemini Enterprise Store skills."

    pub_f = (publisher_filter or "all").strip().lower()
    if pub_f != "all":
        matched = [x for x in matched if _publisher_kind(x) == pub_f]

    cat_f = (category or "").strip().lower()
    if cat_f and cat_f != "all":
        matched = [
            x
            for x in matched
            if classify_skill_category(
                str(x.get("name", "")).split("/")[-1],
                str(x.get("displayName") or ""),
                str(x.get("description") or ""),
            )
            == cat_f
        ]

    q = query.strip().lower()
    if q:
        matched = [
            x
            for x in matched
            if q in str(x.get("displayName", "")).lower()
            or q in str(x.get("name", "")).lower()
            or q in str(x.get("description", "")).lower()
        ]
    matched.sort(key=lambda x: str(x.get("displayName") or x.get("name") or "").lower())
    batch = matched[: max(1, min(int(limit or 30), 100))]

    src_label = f"GE Engine · {engine_id}"
    sub_src = f"GE Engine · {engine_id} ({de_loc})"
    skills: list[dict[str, Any]] = []
    errors: list[str] = []
    if engine_warning:
        errors.append(engine_warning)

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        fut_map = {
            pool.submit(
                _hydrate_ar_skill_item,
                item,
                token,
                project,
                build_record,
                parse_frontmatter,
                "skills_store",
                src_label,
                sub_src,
            ): item.get("displayName") or item.get("name", "unknown")
            for item in batch
        }
        for fut in concurrent.futures.as_completed(fut_map):
            lbl = fut_map[fut]
            try:
                rec = fut.result()
                if rec:
                    rec["engine_id"] = engine_id
                    rec["engine_location"] = de_loc
                    skills.append(rec)
            except Exception as exc:
                errors.append(f"{lbl}: {exc}")

    # Also surface any inline Discovery Engine skillAgentDefinition not backed by Agent Registry
    existing_ids = {s["id"] for s in skills}
    for ag in inline_skill_agents:
        dn = str(ag.get("displayName") or ag.get("name", "").split("/")[-1]).strip()
        slug = re.sub(r"[^a-z0-9-]+", "-", dn.lower()).strip("-") or "ge-skill"
        if slug in existing_ids:
            continue
        desc = str(ag.get("description") or f"Gemini Enterprise Skill {dn}")
        instr = str((ag.get("skillAgentDefinition") or {}).get("instruction") or "").strip()
        if not instr:
            continue
        raw_md = f"---\nname: {slug}\ndescription: \"{desc.replace(chr(34), chr(39))}\"\n---\n\n{instr}\n"
        if q and q not in slug and q not in desc.lower():
            continue
        rec = build_record(
            slug=slug,
            urn=str(ag.get("name") or f"urn:skill:ge:{engine_id}:{slug}"),
            scan_state="GE_ENGINE_INLINE",
            skill_filename="SKILL.md",
            raw=raw_md,
            files_inv=[{"path": "SKILL.md", "size_bytes": len(raw_md.encode("utf-8"))}],
            total_b=len(raw_md.encode("utf-8")),
            max_b=len(raw_md.encode("utf-8")),
            max_depth=1,
            display_name=dn,
            override_description=desc,
            source_type="skills_store",
            source_label=src_label,
        )
        rec["sub_source"] = sub_src
        rec["engine_id"] = engine_id
        rec["engine_location"] = de_loc
        rec["engine_agent_resource"] = str(ag.get("name") or "")
        rec["category"] = classify_skill_category(slug, dn, desc, rec["workflow"].get("tools"))
        rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
        if cat_f and cat_f != "all" and rec["category"] != cat_f:
            continue
        skills.append(rec)
        existing_ids.add(slug)

    skills.sort(key=lambda s: s["id"])
    return {
        "skills": skills,
        "source_type": "skills_store",
        "source_label": src_label,
        "matched_total": max(len(matched), len(skills)),
        "engine_agents_scanned": len(agents),
        "location": de_loc,
        "engine_id": engine_id,
        "errors": errors[:5],
    }


def _normalize_ar_skill_id(slug: str) -> str:
    """Normalizes a slug into a valid Agent Registry skillId (lowercase letters, digits, hyphens, starts with letter)."""
    cleaned = re.sub(r"[^a-z0-9-]+", "-", (slug or "custom-skill").strip().lower()).strip("-")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"sk-{cleaned or 'skill'}"
    return cleaned[:60].rstrip("-")


def _poll_ar_operation(op_name: str, headers: dict[str, str], timeout_s: float = 15.0) -> dict[str, Any]:
    import requests  # type: ignore

    if not op_name:
        return {}
    url = f"{AR_BASE}/{op_name}" if not op_name.startswith("http") else op_name
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = requests.get(url, headers=headers, timeout=12)
        if not r.ok:
            return {"status_code": r.status_code}
        obj = r.json()
        if obj.get("done"):
            return obj
        time.sleep(1.0)
    return {"name": op_name, "done": False}


def publish_skill_to_gcp(
    target: str,
    project: str,
    location: str,
    slug: str,
    description: str,
    skill_md_text: str,
    zip_bytes: bytes,
    engine_id: str = "global-gemini-enterprise",
    sharing_scope: str = "ALL_USERS",
    existing_registry_resource: str = "",
) -> dict[str, Any]:
    """Publishes or updates a skill in Google Cloud Agent Registry and/or Gemini Enterprise Skills Store.

    target:
      - `agent_registry`: Creates a new private skill or uploads a new SkillRevision `.zip` to Agent Registry.
      - `skills_store`: Upserts a `skillAgentDefinition` on the target Gemini Enterprise Discovery Engine app.
      - `both`: Executes dual-plane publish to BOTH Agent Registry and Gemini Enterprise Skills Store.
    """
    import requests  # type: ignore

    if not project:
        raise ValueError("GCP Project ID is required to publish a skill.")
    if target not in ("agent_registry", "skills_store", "both"):
        raise ValueError(f"Unsupported publish target '{target}' (expected agent_registry, skills_store, or both).")

    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project,
    }
    b64_zip = base64.b64encode(zip_bytes).decode("ascii")
    results: dict[str, Any] = {
        "target": target,
        "project": project,
        "location": location,
        "slug": slug,
        "warnings": [],
    }

    # Extract Markdown body (without frontmatter) for Discovery Engine skillAgentDefinition.instruction
    m_fm = re.match(r"^---\r?\n[\s\S]*?\r?\n---\r?\n?", skill_md_text)
    body_md = skill_md_text[m_fm.end() :].strip() if m_fm else skill_md_text.strip()

    # 1. Agent Registry Publish / New Revision Upload
    if target in ("agent_registry", "both"):
        ar_loc = (location or "global").strip()
        ar_base = f"{AR_BASE}/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(ar_loc)}/skills"
        ar_skill_id = _normalize_ar_skill_id(slug)

        # Resolve existing resource if editing an existing Agent Registry skill
        target_resource = ""
        if existing_registry_resource and "/skills/" in existing_registry_resource:
            cand_tail = existing_registry_resource.split("/skills/", 1)[1].split("/")[0]
            if cand_tail.startswith("private-"):
                chk = requests.get(f"{ar_base}/{urllib.parse.quote(cand_tail)}", headers=headers, timeout=15)
                if chk.ok:
                    target_resource = f"projects/{project}/locations/{ar_loc}/skills/{cand_tail}"

        if not target_resource:
            chk_default = requests.get(f"{ar_base}/private-{urllib.parse.quote(ar_skill_id)}", headers=headers, timeout=15)
            if chk_default.ok:
                target_resource = f"projects/{project}/locations/{ar_loc}/skills/private-{ar_skill_id}"

        if target_resource:
            rev_id = f"rev-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}"
            rev_url = f"{AR_BASE}/{target_resource}/revisions?skillRevisionId={rev_id}"
            r_rev = requests.post(
                rev_url,
                headers=headers,
                json={"archiveUploadSource": {"archiveContent": b64_zip}},
                timeout=30,
            )
            if not r_rev.ok:
                raise RuntimeError(f"Agent Registry revision upload failed (HTTP {r_rev.status_code}): {r_rev.text[:350]}")
            op_obj = r_rev.json()
            done_op = _poll_ar_operation(str(op_obj.get("name") or ""), headers, timeout_s=12.0) if "operations/" in str(op_obj.get("name") or "") else op_obj
            new_rev_name = f"{target_resource}/revisions/{rev_id}"
            # Update skill metadata + defaultRevision so the new revision goes live immediately
            patch_res = requests.patch(
                f"{AR_BASE}/{target_resource}?updateMask=displayName,description,defaultRevision",
                headers=headers,
                json={"displayName": slug, "description": description, "defaultRevision": new_rev_name},
                timeout=20,
            )
            if not patch_res.ok:
                results["warnings"].append(
                    f"Revision `{rev_id}` uploaded, but setting defaultRevision returned HTTP {patch_res.status_code}: {patch_res.text[:180]}"
                )
            results["agent_registry"] = {
                "action": "updated_revision",
                "resource": target_resource,
                "revision_id": rev_id,
                "operation": done_op.get("name") or op_obj.get("name") or rev_id,
            }
        else:
            create_payload = {
                "displayName": slug,
                "description": description,
                "type": "SIMPLE",
                "targetState": "TARGET_STATE_ACTIVE",
                "initialRevision": {
                    "archiveUploadSource": {"archiveContent": b64_zip},
                },
            }
            r_cr = requests.post(
                f"{ar_base}?skillId={urllib.parse.quote(ar_skill_id)}",
                headers=headers,
                json=create_payload,
                timeout=30,
            )
            if not r_cr.ok:
                raise RuntimeError(f"Agent Registry skill creation failed (HTTP {r_cr.status_code}): {r_cr.text[:350]}")
            op_obj = r_cr.json()
            done_op = _poll_ar_operation(str(op_obj.get("name") or ""), headers, timeout_s=12.0) if "operations/" in str(op_obj.get("name") or "") else op_obj
            created_resource = f"projects/{project}/locations/{ar_loc}/skills/private-{ar_skill_id}"
            results["agent_registry"] = {
                "action": "created",
                "resource": created_resource,
                "skill_id": ar_skill_id,
                "operation": done_op.get("name") or op_obj.get("name") or created_resource,
            }

    # 2. Gemini Enterprise / Discovery Engine Skills Store Upsert
    if target in ("skills_store", "both"):
        de_loc = _de_location_for_endpoint(location)
        de_base = _discovery_engine_base(de_loc)
        eng = (engine_id or "global-gemini-enterprise").strip()
        agents_url = (
            f"{de_base}/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(de_loc)}"
            f"/collections/default_collection/engines/{urllib.parse.quote(eng)}"
            "/assistants/default_assistant/agents"
        )
        scope_val = "ALL_USERS" if sharing_scope == "ALL_USERS" else "PRIVATE"
        de_payload = {
            "displayName": slug,
            "description": description,
            "sharingConfig": {"scope": scope_val},
            "skillAgentDefinition": {"instruction": body_md or skill_md_text},
        }

        # Check existing skillAgentDefinition with matching displayName
        existing_ag_name = ""
        r_list = requests.get(f"{agents_url}?pageSize=100", headers=headers, timeout=20)
        if r_list.ok:
            for ag in r_list.json().get("agents") or []:
                if str(ag.get("displayName") or "").strip().lower() == slug.lower() and (
                    "skillAgentDefinition" in ag or "agent-registry-skill-" in str(ag.get("name") or "")
                ):
                    existing_ag_name = str(ag.get("name") or "")
                    break

        if existing_ag_name:
            r_up = requests.patch(
                f"{de_base}/{existing_ag_name}?updateMask=description,sharingConfig,skillAgentDefinition",
                headers=headers,
                json=de_payload,
                timeout=25,
            )
            if not r_up.ok:
                raise RuntimeError(f"Gemini Enterprise Skills Store update failed (HTTP {r_up.status_code}): {r_up.text[:350]}")
            up_obj = r_up.json()
            results["skills_store"] = {
                "action": "updated",
                "engine_id": eng,
                "location": de_loc,
                "sharing_scope": scope_val,
                "agent_resource": up_obj.get("name") or existing_ag_name,
            }
        else:
            r_new = requests.post(agents_url, headers=headers, json=de_payload, timeout=25)
            if not r_new.ok:
                raise RuntimeError(f"Gemini Enterprise Skills Store creation failed (HTTP {r_new.status_code}): {r_new.text[:350]}")
            new_obj = r_new.json()
            ag_name = str(new_obj.get("name") or "")
            if ag_name and scope_val == "ALL_USERS":
                requests.patch(
                    f"{de_base}/{ag_name}?updateMask=sharingConfig",
                    headers=headers,
                    json={"sharingConfig": {"scope": "ALL_USERS"}},
                    timeout=15,
                )
            results["skills_store"] = {
                "action": "created",
                "engine_id": eng,
                "location": de_loc,
                "sharing_scope": scope_val,
                "agent_resource": ag_name,
            }

    return results


def _resolve_ar_skill_resource(project: str, location: str, skill_resource: str) -> str:
    res = (skill_resource or "").strip().lstrip("/")
    if not res:
        raise ValueError("Agent Registry `skill_resource` or slug is required.")
    if res.startswith("projects/") and "/skills/" in res:
        return res
    loc = (location or "global").strip()
    if not project:
        raise ValueError("GCP Project ID is required.")
    tail = res if res.startswith("private-") else f"private-{_normalize_ar_skill_id(res)}"
    return f"projects/{project}/locations/{loc}/skills/{tail}"


def list_agent_registry_revisions(
    project: str,
    location: str,
    skill_resource: str,
) -> dict[str, Any]:
    """Lists all immutable revisions and current defaultRevision / state of an Agent Registry skill."""
    import requests  # type: ignore

    resource = _resolve_ar_skill_resource(project, location, skill_resource)
    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }

    r_skill = requests.get(f"{AR_BASE}/{resource}", headers=headers, timeout=15)
    if not r_skill.ok:
        raise RuntimeError(f"Agent Registry skill lookup failed (HTTP {r_skill.status_code}): {r_skill.text[:250]}")
    skill_obj = r_skill.json()
    default_rev = str(skill_obj.get("defaultRevision") or "")

    r_revs = requests.get(f"{AR_BASE}/{resource}/revisions?pageSize=100", headers=headers, timeout=20)
    if not r_revs.ok:
        raise RuntimeError(f"Agent Registry revisions list failed (HTTP {r_revs.status_code}): {r_revs.text[:250]}")
    raw_revs = r_revs.json().get("skillRevisions") or r_revs.json().get("revisions") or []

    revisions: list[dict[str, Any]] = []
    for rv in raw_revs:
        rname = str(rv.get("name") or "")
        rid = rname.split("/")[-1] if rname else ""
        revisions.append(
            {
                "name": rname,
                "revision_id": rid,
                "is_default": bool(default_rev and rname == default_rev),
                "create_time": str(rv.get("createTime") or ""),
                "update_time": str(rv.get("updateTime") or ""),
                "scan_state": str((rv.get("scanResult") or {}).get("scanState") or "SCAN_STATE_UNSPECIFIED"),
                "state": str(rv.get("state") or ""),
            }
        )
    revisions.sort(key=lambda x: (not x["is_default"], x["create_time"]), reverse=False)
    return {
        "resource": resource,
        "display_name": str(skill_obj.get("displayName") or resource.split("/")[-1]),
        "state": str(skill_obj.get("state") or "STATE_ACTIVE"),
        "target_state": str(skill_obj.get("targetState") or ""),
        "default_revision": default_rev,
        "revisions": revisions,
    }


def _fetch_ar_revision_skill_md(project: str, rev_resource: str, headers: dict[str, str]) -> str:
    import requests  # type: ignore

    dl_url = f"{AR_BASE}/{rev_resource.lstrip('/')}?alt=media"
    resp = requests.get(dl_url, headers=headers, timeout=25)
    if not resp.ok:
        raise RuntimeError(f"Failed to download revision `{rev_resource}` (HTTP {resp.status_code}): {resp.text[:200]}")
    extracted = _extract_zip_payload(resp.content, fallback_slug="revision")
    if not extracted:
        raise ValueError(f"Revision archive `{rev_resource}` does not contain a `SKILL.md` file.")
    return str(extracted["raw"])


def diff_agent_registry_revisions(
    project: str,
    location: str,
    skill_resource: str,
    rev_a: str,
    rev_b: str,
) -> dict[str, Any]:
    """Downloads two Agent Registry skill revisions and returns a unified diff of `SKILL.md`."""
    resource = _resolve_ar_skill_resource(project, location, skill_resource)
    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }

    res_a = rev_a if "/revisions/" in rev_a else f"{resource}/revisions/{rev_a.strip()}"
    res_b = rev_b if "/revisions/" in rev_b else f"{resource}/revisions/{rev_b.strip()}"
    md_a = _fetch_ar_revision_skill_md(project, res_a, headers)
    md_b = _fetch_ar_revision_skill_md(project, res_b, headers)

    lbl_a = res_a.split("/")[-1]
    lbl_b = res_b.split("/")[-1]
    diff_lines = list(
        difflib.unified_diff(
            md_a.splitlines(keepends=True),
            md_b.splitlines(keepends=True),
            fromfile=f"{lbl_a}/SKILL.md",
            tofile=f"{lbl_b}/SKILL.md",
            n=3,
        )
    )
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "resource": resource,
        "rev_a": res_a,
        "rev_b": res_b,
        "changed": bool(diff_lines),
        "added_lines": added,
        "removed_lines": removed,
        "diff_text": "".join(diff_lines) if diff_lines else "(No textual differences between selected revisions)",
    }


def rollback_agent_registry_revision(
    project: str,
    location: str,
    skill_resource: str,
    target_revision: str,
) -> dict[str, Any]:
    """Rolls back an Agent Registry skill's `defaultRevision` pointer to an earlier immutable revision."""
    import requests  # type: ignore

    resource = _resolve_ar_skill_resource(project, location, skill_resource)
    rev_res = target_revision.strip()
    if not rev_res:
        raise ValueError("`target_revision` is required for rollback.")
    if "/revisions/" not in rev_res:
        rev_res = f"{resource}/revisions/{rev_res}"

    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project,
    }
    resp = requests.patch(
        f"{AR_BASE}/{resource}?updateMask=defaultRevision",
        headers=headers,
        json={"defaultRevision": rev_res},
        timeout=20,
    )
    if not resp.ok:
        raise RuntimeError(f"Agent Registry rollback failed (HTTP {resp.status_code}): {resp.text[:300]}")
    return {
        "status": "rolled_back",
        "resource": resource,
        "default_revision": rev_res,
        "revision_id": rev_res.split("/")[-1],
    }


def set_agent_registry_skill_state(
    project: str,
    location: str,
    skill_resource: str,
    target_state: str,
) -> dict[str, Any]:
    """Updates an Agent Registry skill lifecycle target state (`ACTIVE`, `DISABLED`, `DEPRECATED`, `DECOMMISSIONED`)."""
    import requests  # type: ignore

    resource = _resolve_ar_skill_resource(project, location, skill_resource)
    raw_st = (target_state or "").strip().upper()
    state_map = {
        "ACTIVE": "TARGET_STATE_ACTIVE",
        "TARGET_STATE_ACTIVE": "TARGET_STATE_ACTIVE",
        "DISABLED": "TARGET_STATE_DISABLED",
        "TARGET_STATE_DISABLED": "TARGET_STATE_DISABLED",
        "DEPRECATED": "TARGET_STATE_DEPRECATED",
        "TARGET_STATE_DEPRECATED": "TARGET_STATE_DEPRECATED",
        "DECOMMISSIONED": "TARGET_STATE_DECOMMISSIONED",
        "TARGET_STATE_DECOMMISSIONED": "TARGET_STATE_DECOMMISSIONED",
    }
    norm_state = state_map.get(raw_st)
    if not norm_state:
        raise ValueError("`target_state` must be ACTIVE, DISABLED, DEPRECATED, or DECOMMISSIONED.")

    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project,
    }
    resp = requests.patch(
        f"{AR_BASE}/{resource}?updateMask=targetState",
        headers=headers,
        json={"targetState": norm_state},
        timeout=20,
    )
    if not resp.ok:
        raise RuntimeError(f"Agent Registry state update failed (HTTP {resp.status_code}): {resp.text[:300]}")
    return {
        "status": "state_updated",
        "resource": resource,
        "target_state": norm_state,
    }


def promote_skill_between_projects(
    source_project: str,
    source_location: str,
    target_project: str,
    target_location: str,
    slug: str,
    description: str,
    skill_md_text: str,
    zip_bytes: bytes,
    target_mode: str = "agent_registry",
    target_engine_id: str = "global-gemini-enterprise",
    sharing_scope: str = "ALL_USERS",
) -> dict[str, Any]:
    """Promotes a validated skill bundle across environments (e.g. dev -> staging -> prod GCP projects)."""
    if not target_project:
        raise ValueError("Target GCP Project ID is required for environment promotion.")
    pub_res = publish_skill_to_gcp(
        target=target_mode,
        project=target_project,
        location=target_location or "global",
        slug=slug,
        description=description,
        skill_md_text=skill_md_text,
        zip_bytes=zip_bytes,
        engine_id=target_engine_id,
        sharing_scope=sharing_scope,
        existing_registry_resource="",
    )
    return {
        "status": "promoted",
        "source_project": source_project or "workspace",
        "source_location": source_location or "global",
        "target_project": target_project,
        "target_location": target_location or "global",
        "slug": slug,
        "publish_result": pub_res,
    }


def discover_gcp_mcp_tools(project: str, location: str = "global") -> dict[str, Any]:
    """Probes Google Cloud Agent Registry for registered MCP servers and tool identifiers."""
    import requests  # type: ignore

    if not project:
        raise ValueError("GCP Project ID is required to discover registered MCP tools.")
    token = _get_gcp_access_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Goog-User-Project": project,
    }
    loc = (location or "global").strip()
    base = f"{AR_BASE}/projects/{urllib.parse.quote(project)}/locations/{urllib.parse.quote(loc)}"

    discovered: list[dict[str, str]] = []
    warnings: list[str] = []
    seen: set[str] = set()

    for endpoint, list_key in (("mcpServers", "mcpServers"), ("tools", "tools")):
        try:
            r = requests.get(f"{base}/{endpoint}?pageSize=100", headers=headers, timeout=15)
            if r.status_code in (403, 404):
                warnings.append(f"Agent Registry `{endpoint}` returned HTTP {r.status_code}")
                continue
            r.raise_for_status()
            items = r.json().get(list_key) or []
            for item in items:
                srv_name = str(item.get("displayName") or str(item.get("name") or "").split("/")[-1]).strip()
                nested_tools = item.get("tools") if isinstance(item.get("tools"), list) else []
                if nested_tools:
                    for nt in nested_tools:
                        tname = str(nt.get("name") or nt.get("displayName") or "").strip()
                        if tname and tname not in seen:
                            seen.add(tname)
                            discovered.append(
                                {
                                    "name": tname,
                                    "server": srv_name or "gcp-agent-registry",
                                    "risk": "read",
                                    "description": str(nt.get("description") or "")[:140],
                                }
                            )
                elif srv_name and srv_name not in seen:
                    seen.add(srv_name)
                    discovered.append(
                        {
                            "name": srv_name,
                            "server": f"agent-registry/{endpoint}",
                            "risk": "read",
                            "description": str(item.get("description") or "")[:140],
                        }
                    )
        except Exception as exc:
            warnings.append(f"Agent Registry `{endpoint}` probe failed: {exc}")

    return {
        "project": project,
        "location": loc,
        "discovered_count": len(discovered),
        "tools": discovered,
        "warnings": warnings,
    }


def ingest_uploaded_payload(
    payload: dict[str, Any],
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
) -> list[dict[str, Any]]:
    """Ingests uploaded `.zip` archive (base64), single `SKILL.md`, or multi-file folder bundle."""
    records: list[dict[str, Any]] = []
    filename = str(payload.get("filename") or "uploaded-skill").strip()

    # Case 1: Base64 ZIP archive
    if payload.get("zip_base64"):
        raw_b64 = str(payload["zip_base64"]).strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        zbytes = base64.b64decode(raw_b64)
        if len(zbytes) > MAX_DOWNLOAD_BYTES:
            raise ValueError("Uploaded ZIP exceeds maximum size limit (10 MB).")
        stem = pathlib.PurePosixPath(filename).stem
        extracted = _extract_zip_payload(zbytes, fallback_slug=stem)
        if not extracted:
            raise ValueError("No `SKILL.md` file found inside the uploaded `.zip` archive.")
        meta, _, _ = parse_frontmatter(extracted["raw"])
        slug = str(meta.get("name") or stem or "uploaded-skill").strip().lower()
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "uploaded-skill"
        rec = build_record(
            slug=slug,
            urn=f"urn:skill:upload:zip:{slug}",
            scan_state="UPLOADED_ZIP",
            skill_filename=extracted["skill_filename"],
            raw=extracted["raw"],
            files_inv=extracted["files_inv"],
            total_b=extracted["total_b"],
            max_b=extracted["max_b"],
            max_depth=extracted["max_depth"],
            zip_bytes=extracted["zip_bytes"],
            extra_files=extracted["extra_files"],
            source_type="upload",
            source_label=f"Upload · {filename}",
        )
        rec["sub_source"] = f"Upload · {filename}"
        rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
        rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
        records.append(rec)
        return records

    # Case 2: Multi-file folder upload (`files: [{path, content}]`) — supports multiple skills in one folder!
    if isinstance(payload.get("files"), list) and payload["files"]:
        grouped: dict[str, list[dict[str, str]]] = {}
        for item in payload["files"]:
            rel = str(item.get("path") or "").replace("\\", "/").strip().lstrip("/")
            content = str(item.get("content") or "")
            if not rel:
                continue
            parts = pathlib.PurePosixPath(rel).parts
            if len(parts) >= 2 and parts[-1].lower() == "skill.md":
                grouped.setdefault(str(pathlib.PurePosixPath(*parts[:-1])), [])

        if not grouped:
            grouped[""] = []
        for item in payload["files"]:
            rel = str(item.get("path") or "").replace("\\", "/").strip().lstrip("/")
            content = str(item.get("content") or "")
            if not rel:
                continue
            matched_root = None
            for root in sorted(grouped.keys(), key=len, reverse=True):
                if root == "" or rel == root or rel.startswith(root + "/"):
                    matched_root = root
                    break
            if matched_root is not None:
                sub_rel = rel[len(matched_root) :].lstrip("/") if matched_root else rel
                grouped[matched_root].append({"path": sub_rel, "content": content})

        for root, flist in sorted(grouped.items()):
            md_item = next((f for f in flist if pathlib.PurePosixPath(f["path"]).name.lower() == "skill.md"), None)
            if not md_item:
                continue
            raw_md = md_item["content"]
            meta, _, _ = parse_frontmatter(raw_md)
            folder_hint = pathlib.PurePosixPath(root).name if root else pathlib.PurePosixPath(filename).stem
            slug = str(meta.get("name") or folder_hint or "uploaded-skill").strip().lower()
            slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "uploaded-skill"
            files_inv = [{"path": f["path"], "size_bytes": len(f["content"].encode("utf-8"))} for f in flist]
            extra_files = [f for f in flist if f["path"].lower() != "skill.md"]
            total_b = sum(f["size_bytes"] for f in files_inv)
            max_b = max((f["size_bytes"] for f in files_inv), default=0)
            max_depth = max((len(pathlib.PurePosixPath(f["path"]).parts) for f in files_inv), default=1)
            rec = build_record(
                slug=slug,
                urn=f"urn:skill:upload:folder:{slug}",
                scan_state="UPLOADED_FOLDER",
                skill_filename=pathlib.PurePosixPath(md_item["path"]).name,
                raw=raw_md,
                files_inv=files_inv,
                total_b=total_b,
                max_b=max_b,
                max_depth=max_depth,
                extra_files=extra_files,
                source_type="upload",
                source_label=f"Local Folder · {folder_hint or slug}",
            )
            rec["sub_source"] = f"Local Folder · {folder_hint or slug}"
            rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
            rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
            records.append(rec)
        if not records:
            raise ValueError("No `SKILL.md` files found in the uploaded folder.")
        return records

    # Case 3: Single raw Markdown (`raw_markdown`)
    raw_md = str(payload.get("raw_markdown") or "").strip()
    if not raw_md:
        raise ValueError("Provide a `.zip` file, a folder containing `SKILL.md`, or non-empty Markdown content.")
    meta, _, _ = parse_frontmatter(raw_md)
    slug = str(meta.get("name") or pathlib.PurePosixPath(filename).stem or "uploaded-skill").strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "uploaded-skill"
    raw_bytes = raw_md.encode("utf-8")
    rec = build_record(
        slug=slug,
        urn=f"urn:skill:upload:md:{slug}",
        scan_state="UPLOADED_MD",
        skill_filename="SKILL.md",
        raw=raw_md,
        files_inv=[{"path": "SKILL.md", "size_bytes": len(raw_bytes)}],
        total_b=len(raw_bytes),
        max_b=len(raw_bytes),
        max_depth=1,
        source_type="upload",
        source_label=f"Upload · {filename}",
    )
    rec["sub_source"] = f"Upload · {filename}"
    rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
    rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
    records.append(rec)
    return records


def _validate_ip_address(ip_str: str, host: str = "") -> None:
    """Verifies that an IP address is a public, routable IP address."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise ValueError(f"Invalid IP address ({ip_str}) for host '{host}': {exc}") from exc
    if getattr(ip_obj, "ipv4_mapped", None):
        mapped = ip_obj.ipv4_mapped
        if (
            mapped.is_private
            or mapped.is_loopback
            or mapped.is_link_local
            or mapped.is_reserved
            or mapped.is_multicast
            or mapped.is_unspecified
        ):
            raise ValueError(f"Blocked non-public IP address ({ip_str}) for host '{host}'.")
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    ):
        raise ValueError(f"Blocked non-public IP address ({ip_str}) for host '{host}'.")


def _resolve_and_validate_host(host: str, port: int = 443) -> list[str]:
    """Resolves hostname and verifies that all resolved IPs are safe public addresses."""
    h = host.strip().lower().strip("[]")
    if (
        h in ("localhost", "metadata.google.internal", "metadata")
        or h.endswith(".localhost")
        or h.endswith(".internal")
        or h.endswith(".local")
    ):
        raise ValueError(f"Disallowed host for remote import: '{h}'.")
    try:
        infos = socket.getaddrinfo(h, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname '{h}': {exc}") from exc
    valid_ips: list[str] = []
    for info in infos:
        ip_str = info[4][0]
        _validate_ip_address(ip_str, h)
        if ip_str not in valid_ips:
            valid_ips.append(ip_str)
    if not valid_ips:
        raise ValueError(f"No valid IP addresses found for host '{h}'.")
    return valid_ips


def _validate_safe_https_url(raw_url: str) -> str:
    """Blocks non-HTTPS URLs and private/loopback/link-local/metadata IPs (SSRF protection)."""
    url = raw_url.strip()
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Only public `https://` URLs are allowed for remote skill import.")
    port = parsed.port or 443
    _resolve_and_validate_host(parsed.hostname, port)
    return url


class SafeHTTPSConnection(urllib3.connection.HTTPSConnection):
    """HTTPS connection that pins to a pre-validated public IP address to prevent DNS rebinding / TOCTOU."""

    def _new_conn(self) -> socket.socket:
        port = self.port or 443
        valid_ips = _resolve_and_validate_host(self.host, port)
        self._dns_host = valid_ips[0]
        return super()._new_conn()


class SafeHTTPSConnectionPool(urllib3.connectionpool.HTTPSConnectionPool):
    ConnectionCls = SafeHTTPSConnection


class SafeAdapter(requests.adapters.HTTPAdapter):
    """Adapter configuring SafeHTTPSConnectionPool for HTTPS requests."""

    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any) -> None:
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme["https"] = SafeHTTPSConnectionPool


class BlockedHTTPAdapter(requests.adapters.HTTPAdapter):
    """Rejects all unencrypted HTTP requests."""

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        raise ValueError("Only public `https://` URLs are allowed for remote skill import.")


class SafeSession(requests.Session):
    """Requests Session that validates redirect URLs and enforces IP pinning / SSRF protection."""

    def __init__(self) -> None:
        super().__init__()
        self.max_redirects = 10
        self.mount("https://", SafeAdapter())
        self.mount("http://", BlockedHTTPAdapter())

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        if not request.url:
            raise ValueError("Missing request URL for remote import.")
        _validate_safe_https_url(str(request.url))
        return super().send(request, **kwargs)


def _create_safe_session() -> SafeSession:
    """Creates a new requests.Session configured with SSRF protection, IP pinning, and safe redirects."""
    return SafeSession()


def _normalize_github_url(url: str) -> tuple[str, dict[str, str] | None]:
    """Converts GitHub `blob` URLs to `raw.githubusercontent.com`, or detects GitHub `tree`/repo URLs."""
    cleaned = url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    m_blob = re.match(r"^https://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", cleaned)
    if m_blob:
        owner, repo, branch, path = m_blob.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}", None

    m_tree = re.match(r"^https://github\.com/([^/]+)/([^/]+)(?:/tree/([^/]+)(?:/(.*))?)?$", cleaned)
    if m_tree:
        owner, repo, branch, subpath = m_tree.groups()
        repo = repo[:-4] if repo.endswith(".git") else repo
        return cleaned, {
            "owner": owner,
            "repo": repo,
            "branch": branch or "",
            "path": (subpath or "").strip("/"),
        }

    return url, None


def _github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "google-cloud-skill-viewer-dag-studio",
    }
    gh_tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_tok:
        headers["Authorization"] = f"Bearer {gh_tok}"
    return headers


def _import_github_tree_recursive(
    owner: str,
    repo: str,
    branch: str,
    subpath: str,
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Discovers ALL `SKILL.md` skills recursively in a GitHub repo or subfolder via 1 Git Trees API call."""
    import requests  # type: ignore

    gh_headers = _github_headers()
    resolved_branch = branch
    with _create_safe_session() as gh_sess:
        if not resolved_branch:
            meta_url = f"https://api.github.com/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}"
            _validate_safe_https_url(meta_url)
            mr = gh_sess.get(meta_url, headers=gh_headers, timeout=15)
            if mr.ok:
                resolved_branch = str(mr.json().get("default_branch") or "main")
            else:
                resolved_branch = "main"

        tree_url = (
            f"https://api.github.com/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}"
            f"/git/trees/{urllib.parse.quote(resolved_branch)}?recursive=1"
        )
        _validate_safe_https_url(tree_url)
        tr = gh_sess.get(tree_url, headers=gh_headers, timeout=20)
        if tr.status_code == 404 and not branch and resolved_branch == "main":
            resolved_branch = "master"
            tree_url = (
                f"https://api.github.com/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}"
                "/git/trees/master?recursive=1"
            )
            tr = gh_sess.get(tree_url, headers=gh_headers, timeout=20)
        tr.raise_for_status()
    tree_entries = tr.json().get("tree") or []

    prefix_slash = f"{subpath}/" if subpath else ""
    blobs = [
        item
        for item in tree_entries
        if item.get("type") == "blob"
        and item.get("path")
        and (not subpath or item["path"] == subpath or item["path"].startswith(prefix_slash))
    ]

    # Identify every SKILL.md (or skill.md) file anywhere under the target path
    skill_md_blobs = [
        b for b in blobs if pathlib.PurePosixPath(b["path"]).name.lower() == "skill.md"
    ]
    if not skill_md_blobs:
        raise ValueError(
            f"No `SKILL.md` files found in GitHub repository `{owner}/{repo}`"
            + (f" under `{subpath}`." if subpath else ".")
        )

    skill_md_blobs.sort(key=lambda b: b["path"].lower())
    cap = max(1, min(int(limit or 100), 200))
    selected_md = skill_md_blobs[:cap]

    # Group companion text files (RECIPES.md, scripts/*, references/*, etc.) by skill folder
    skill_roots = sorted(
        {str(pathlib.PurePosixPath(b["path"]).parent) for b in selected_md},
        key=len,
        reverse=True,
    )
    companions_by_root: dict[str, list[dict[str, Any]]] = {r: [] for r in skill_roots}
    allowed_text_exts = {".md", ".txt", ".py", ".sh", ".json", ".yaml", ".yml", ".sql", ".js", ".ts", ".html", ".css"}
    for b in blobs:
        bp = b["path"]
        if pathlib.PurePosixPath(bp).name.lower() == "skill.md":
            continue
        if int(b.get("size") or 0) > 100_000:
            continue
        if pathlib.PurePosixPath(bp).suffix.lower() not in allowed_text_exts:
            continue
        for sr in skill_roots:
            if sr == ".":
                companions_by_root[sr].append(b)
                break
            if bp.startswith(sr + "/"):
                if len(companions_by_root[sr]) < 6:
                    companions_by_root[sr].append(b)
                break

    _validate_safe_https_url("https://raw.githubusercontent.com/")
    raw_sess = _create_safe_session()
    raw_sess.headers.update({"User-Agent": "google-cloud-skill-viewer-dag-studio"})

    def _raw_url(rel_path: str) -> str:
        quoted = "/".join(urllib.parse.quote(seg) for seg in rel_path.split("/"))
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{resolved_branch}/{quoted}"

    def _hydrate_gh_skill(md_blob: dict[str, Any]) -> dict[str, Any] | None:
        md_path = md_blob["path"]
        parent_str = str(pathlib.PurePosixPath(md_path).parent)
        folder_hint = repo if parent_str in (".", "") else pathlib.PurePosixPath(parent_str).name

        rr = raw_sess.get(_raw_url(md_path), timeout=15)
        if not rr.ok:
            return None
        raw_md = rr.text
        meta, _, _ = parse_frontmatter(raw_md)
        slug = str(meta.get("name") or folder_hint).strip().lower()
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or folder_hint.lower()

        md_filename = pathlib.PurePosixPath(md_path).name
        md_bytes = len(raw_md.encode("utf-8"))
        files_inv: list[dict[str, Any]] = [{"path": md_filename, "size_bytes": md_bytes}]
        extra_files: list[dict[str, str]] = []

        for comp in companions_by_root.get(parent_str) or []:
            cp = comp["path"]
            rel = cp[len(parent_str) + 1 :] if parent_str not in (".", "") and cp.startswith(parent_str + "/") else cp
            try:
                cr = raw_sess.get(_raw_url(cp), timeout=12)
                if cr.ok:
                    ctxt = cr.text
                    extra_files.append({"path": rel, "content": ctxt})
                    files_inv.append({"path": rel, "size_bytes": len(ctxt.encode("utf-8"))})
            except Exception:
                continue

        total_b = sum(f["size_bytes"] for f in files_inv)
        max_b = max((f["size_bytes"] for f in files_inv), default=md_bytes)
        max_depth = max((len(pathlib.PurePosixPath(f["path"]).parts) for f in files_inv), default=1)

        rec = build_record(
            slug=slug,
            urn=f"urn:skill:github:{owner}/{repo}:{slug}",
            scan_state="GITHUB_IMPORT",
            skill_filename=md_filename,
            raw=raw_md,
            files_inv=files_inv,
            total_b=total_b,
            max_b=max_b,
            max_depth=max_depth,
            extra_files=extra_files,
            source_type="github",
            source_label=f"GitHub · {owner}/{repo}",
        )
        rec["sub_source"] = f"GitHub · {owner}/{repo}" + (f"/{subpath}" if subpath else "")
        rec["github_url"] = f"https://github.com/{owner}/{repo}/blob/{resolved_branch}/{md_path}"
        rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
        rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
        return rec

    records: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_hydrate_gh_skill, b) for b in selected_md]
        for fut in concurrent.futures.as_completed(futs):
            try:
                rec = fut.result()
                if rec:
                    records.append(rec)
            except Exception:
                continue

    if not records:
        raise ValueError(f"Could not download `SKILL.md` files from GitHub `{owner}/{repo}/{subpath}`.")
    records.sort(key=lambda r: r["id"])
    return records


def import_skills_from_url(
    raw_url: str,
    build_record: Callable[..., dict[str, Any]],
    parse_frontmatter: Callable[[str], tuple[dict[str, Any], str, bool]],
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Imports one or all skills from a GitHub repo/folder/file URL, raw `SKILL.md` URL, or remote `.zip` URL."""
    import requests  # type: ignore

    url = _validate_safe_https_url(raw_url)
    norm_url, gh_tree = _normalize_github_url(url)
    _validate_safe_https_url(norm_url)

    # GitHub repository or subfolder recursive discovery
    if gh_tree is not None:
        return _import_github_tree_recursive(
            owner=gh_tree["owner"],
            repo=gh_tree["repo"],
            branch=gh_tree["branch"],
            subpath=gh_tree["path"],
            build_record=build_record,
            parse_frontmatter=parse_frontmatter,
            limit=limit,
        )

    # Direct raw SKILL.md or .zip URL
    with _create_safe_session() as sess:
        resp = sess.get(norm_url, headers={"User-Agent": "google-cloud-skill-viewer-dag-studio"}, timeout=20, stream=True)
        resp.raise_for_status()
        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_content(chunk_size=65536):
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("Remote skill download exceeded 10 MB size ceiling.")
            chunks.append(chunk)
        content = b"".join(chunks)

    parsed_path = pathlib.PurePosixPath(urllib.parse.urlsplit(norm_url).path)
    host_lbl = urllib.parse.urlsplit(norm_url).hostname or "url"
    src_type = "github" if "github" in host_lbl else "upload"
    src_label = f"GitHub · {host_lbl}" if src_type == "github" else f"URL · {host_lbl}"

    if parsed_path.suffix.lower() == ".zip" or content[:4] == b"PK\x03\x04":
        extracted = _extract_zip_payload(content, fallback_slug=parsed_path.stem or "remote-skill")
        if not extracted:
            raise ValueError("Remote `.zip` archive does not contain a `SKILL.md` file.")
        meta, _, _ = parse_frontmatter(extracted["raw"])
        slug = str(meta.get("name") or parsed_path.stem or "remote-skill").strip().lower()
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "remote-skill"
        rec = build_record(
            slug=slug,
            urn=f"urn:skill:url:zip:{slug}",
            scan_state="URL_ZIP",
            skill_filename=extracted["skill_filename"],
            raw=extracted["raw"],
            files_inv=extracted["files_inv"],
            total_b=extracted["total_b"],
            max_b=extracted["max_b"],
            max_depth=extracted["max_depth"],
            zip_bytes=extracted["zip_bytes"],
            extra_files=extracted["extra_files"],
            source_type=src_type,
            source_label=src_label,
        )
        rec["sub_source"] = src_label
        rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
        rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
        return [rec]

    raw_md = content.decode("utf-8", errors="replace")
    meta, _, _ = parse_frontmatter(raw_md)
    fallback = parsed_path.parent.name if parsed_path.name.lower() == "skill.md" else parsed_path.stem
    slug = str(meta.get("name") or fallback or "remote-skill").strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-") or "remote-skill"
    rb = raw_md.encode("utf-8")
    rec = build_record(
        slug=slug,
        urn=f"urn:skill:url:md:{slug}",
        scan_state="URL_IMPORT",
        skill_filename="SKILL.md",
        raw=raw_md,
        files_inv=[{"path": "SKILL.md", "size_bytes": len(rb)}],
        total_b=len(rb),
        max_b=len(rb),
        max_depth=1,
        source_type=src_type,
        source_label=src_label,
    )
    rec["sub_source"] = src_label
    rec["category"] = classify_skill_category(slug, rec["name"], rec["description"], rec["workflow"].get("tools"))
    rec["category_label"] = CATEGORY_LABELS.get(rec["category"], "General & Ops")
    return [rec]
