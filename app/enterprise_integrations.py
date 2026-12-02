"""Enterprise Integrations for Agent Skill Studio.

Implements five production-ready integration pillars using Python stdlib +
optional `requests` / `google-auth` / `PyYAML`:

  1. Optional Cloud Firestore Storage Adapter (`FirestoreSkillOpsStore` + `create_skillops_store`)
     for multi-replica Cloud Run HA deployments (Standard & Enterprise editions via REST v1).
  2. SARIF v2.1.0 Security Export (`render_security_sarif`) + `.zip` Bundle Signing &
     Attestation (`sign_skill_zip_bundle`, `verify_skill_zip_signature`) supporting SHA-256
     in-toto manifests, HMAC-SHA256 air-gapped signatures, and Cosign (`cosign sign-blob`).
  3. Promptfoo & OpenTelemetry (OTLP / OpenInference) Interoperability:
     - Promptfoo YAML/JSON dataset export & import (`export_eval_to_promptfoo_yaml`, `import_promptfoo_dataset`)
     - OTLP/HTTP JSON trace ingestion & export (`parse_otlp_traces_to_telemetry`, `export_telemetry_to_otlp`)
     - Production OTLP trace -> Golden Eval Suite promotion (`convert_otlp_traces_to_eval_cases`)
  4. Zero-CDN / Strict-CSP Auditor & Air-Gapped Deployment Bundler
     (`STRICT_CSP_HEADER`, `audit_zero_cdn_and_csp`, `build_airgap_deployment_bundle`).
  5. Git-Backed Skill Versioning & Change Management Engine:
     - Per-skill Git commit & SemVer tag history (`get_git_skill_history`)
     - Ref-to-ref diff + Semantic Governance Impact Analyzer (`diff_git_skill_versions`, HITL regression check, SemVer bump)
     - Release commit & annotated SemVer tag creation (`release_git_skill_version`)
     - Approver-gated Git rollback (`rollback_git_skill_version`) & Changelog generator (`generate_git_skill_changelog`)
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import time
import urllib.parse
import uuid
import zipfile
from typing import Any, Callable

import connectors
from connectors import CATEGORY_LABELS, CATEGORY_RULES, _get_gcp_access_token


def _validate_safe_https_url(raw_url: str) -> str:
    return connectors._validate_safe_https_url(raw_url)
from dag_engine import KEBAB_RE, build_skill_zip_bytes
from skillops_engine import (
    DEFAULT_MCP_TOOLS,
    DEFAULT_RBAC_CONFIG,
    ROLE_LEVELS,
    SkillOpsStore,
    build_unified_diff,
    generate_default_eval_cases,
    run_skill_eval_suite,
    scan_catalog_security,
)
from sprawl_engine import analyze_catalog_sprawl, render_sprawl_report_markdown

try:
    import yaml as _yaml  # type: ignore
except ImportError:  # pragma: no cover
    _yaml = None

STRICT_CSP_HEADER = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "font-src 'none'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)

STRICT_CSP_STANDALONE_META = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "connect-src 'none'; "
    "font-src 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)

SAFE_GIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/~^@-]{0,127}$")
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+][A-Za-z0-9._-]+)?$")


# ===========================================================================
# 1. Optional Cloud Firestore Storage Adapter (REST v1, Multi-Replica HA)
# ===========================================================================


def _to_fs_value(val: Any) -> dict[str, Any]:
    """Encodes a Python primitive/dict/list into a Firestore REST v1 Value object."""
    if val is None:
        return {"nullValue": None}
    if isinstance(val, bool):
        return {"booleanValue": val}
    if isinstance(val, int):
        return {"integerValue": str(val)}
    if isinstance(val, float):
        return {"doubleValue": val}
    if isinstance(val, str):
        return {"stringValue": val}
    if isinstance(val, list):
        return {"arrayValue": {"values": [_to_fs_value(x) for x in val]}}
    if isinstance(val, dict):
        return {"mapValue": {"fields": {str(k): _to_fs_value(v) for k, v in val.items()}}}
    return {"stringValue": str(val)}


def _from_fs_value(vobj: dict[str, Any]) -> Any:
    """Decodes a Firestore REST v1 Value object into a native Python object."""
    if not isinstance(vobj, dict):
        return None
    if "nullValue" in vobj:
        return None
    if "booleanValue" in vobj:
        return bool(vobj["booleanValue"])
    if "integerValue" in vobj:
        return int(vobj["integerValue"])
    if "doubleValue" in vobj:
        return float(vobj["doubleValue"])
    if "stringValue" in vobj:
        return str(vobj["stringValue"])
    if "timestampValue" in vobj:
        return str(vobj["timestampValue"])
    if "arrayValue" in vobj:
        return [_from_fs_value(x) for x in (vobj["arrayValue"].get("values") or [])]
    if "mapValue" in vobj:
        return {k: _from_fs_value(v) for k, v in (vobj["mapValue"].get("fields") or {}).items()}
    return None


def _doc_to_dict(doc: dict[str, Any]) -> dict[str, Any]:
    fields = doc.get("fields") if isinstance(doc.get("fields"), dict) else {}
    out = {k: _from_fs_value(v) for k, v in fields.items()}
    if "id" not in out and doc.get("name"):
        out["id"] = str(doc["name"]).rsplit("/", 1)[-1]
    return out


class FirestoreSkillOpsStore:
    """Cloud Firestore REST v1 backend implementing the exact SkillOpsStore contract.

    Enables multi-replica Cloud Run HA persistence (RBAC, 4-eyes approvals, audit trail,
    change requests, custom taxonomy/MCP registry, Agent Skill Packs, and runtime telemetry)
    without requiring extra compiled gRPC dependencies.
    """

    def __init__(
        self,
        project: str,
        database: str = "(default)",
        collection_prefix: str = "skill_studio",
        emulator_host: str = "",
    ) -> None:
        if not project:
            raise ValueError("Firestore storage backend requires a GCP project ID (`FIRESTORE_PROJECT` or `GCP_PROJECT`).")
        self.project = project.strip()
        self.database = (database or "(default)").strip()
        self.collection_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "_", (collection_prefix or "skill_studio").strip())
        self.emulator_host = (emulator_host or os.environ.get("FIRESTORE_EMULATOR_HOST", "")).strip()

    def backend_info(self) -> dict[str, Any]:
        return {
            "backend": "firestore",
            "project": self.project,
            "database": self.database,
            "collection_prefix": self.collection_prefix,
            "location": f"projects/{self.project}/databases/{self.database}",
            "ha_multi_replica": True,
        }

    @staticmethod
    def _now_iso() -> str:
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    def _base_docs_url(self) -> str:
        db_enc = urllib.parse.quote(self.database, safe="()")
        proj_enc = urllib.parse.quote(self.project, safe="")
        if self.emulator_host:
            scheme = "http://" if not self.emulator_host.startswith(("http://", "https://")) else ""
            return f"{scheme}{self.emulator_host.rstrip('/')}/v1/projects/{proj_enc}/databases/{db_enc}/documents"
        return f"https://firestore.googleapis.com/v1/projects/{proj_enc}/databases/{db_enc}/documents"

    def _headers(self) -> dict[str, str]:
        if self.emulator_host:
            return {"Content-Type": "application/json", "Authorization": "Bearer owner"}
        token = _get_gcp_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": self.project,
        }

    def _col(self, suffix: str) -> str:
        return f"{self.collection_prefix}_{suffix}"

    def _get_doc(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        import requests  # type: ignore

        url = f"{self._base_docs_url()}/{urllib.parse.quote(collection)}/{urllib.parse.quote(doc_id, safe='')}"
        r = requests.get(url, headers=self._headers(), timeout=15)
        if r.status_code == 404:
            return None
        if not r.ok:
            raise RuntimeError(f"Firestore GET {collection}/{doc_id} failed (HTTP {r.status_code}): {r.text[:250]}")
        return _doc_to_dict(r.json())

    def _set_doc(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
        import requests  # type: ignore

        url = f"{self._base_docs_url()}/{urllib.parse.quote(collection)}/{urllib.parse.quote(doc_id, safe='')}"
        payload = {"fields": {str(k): _to_fs_value(v) for k, v in data.items()}}
        r = requests.patch(url, headers=self._headers(), json=payload, timeout=15)
        if not r.ok:
            raise RuntimeError(f"Firestore PATCH {collection}/{doc_id} failed (HTTP {r.status_code}): {r.text[:250]}")
        return _doc_to_dict(r.json())

    def _delete_doc(self, collection: str, doc_id: str) -> bool:
        import requests  # type: ignore

        url = f"{self._base_docs_url()}/{urllib.parse.quote(collection)}/{urllib.parse.quote(doc_id, safe='')}"
        r = requests.delete(url, headers=self._headers(), timeout=15)
        if r.status_code == 404:
            return False
        if not r.ok:
            raise RuntimeError(f"Firestore DELETE {collection}/{doc_id} failed (HTTP {r.status_code}): {r.text[:250]}")
        return True

    def _list_docs(self, collection: str, page_size: int = 300) -> list[dict[str, Any]]:
        import requests  # type: ignore

        url = f"{self._base_docs_url()}/{urllib.parse.quote(collection)}?pageSize={max(1, min(1000, page_size))}"
        r = requests.get(url, headers=self._headers(), timeout=20)
        if r.status_code == 404:
            return []
        if not r.ok:
            raise RuntimeError(f"Firestore LIST {collection} failed (HTTP {r.status_code}): {r.text[:250]}")
        return [_doc_to_dict(doc) for doc in (r.json().get("documents") or [])]

    def _get_kv(self, key: str, default: Any) -> Any:
        doc = self._get_doc(self._col("config"), key)
        if not doc or "value_json" not in doc:
            return json.loads(json.dumps(default))
        try:
            return json.loads(str(doc["value_json"]))
        except Exception:
            return json.loads(json.dumps(default))

    def _set_kv(self, key: str, val: Any) -> None:
        self._set_doc(
            self._col("config"),
            key,
            {"key": key, "value_json": json.dumps(val, ensure_ascii=False), "updated_at": self._now_iso()},
        )

    # --- RBAC ---
    def get_rbac_config(self) -> dict[str, Any]:
        cfg = self._get_kv("rbac_config", DEFAULT_RBAC_CONFIG)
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
        doc = {
            "id": req_id,
            "skill_id": skill_id,
            "action": action,
            "target": target,
            "summary": summary,
            "payload_json": json.dumps(payload, ensure_ascii=False),
            "status": "PENDING",
            "requested_by": (requested_by or "local-author").strip(),
            "requested_at": self._now_iso(),
            "decided_by": "",
            "decided_at": "",
            "decision_note": "",
        }
        self._set_doc(self._col("approvals"), req_id, doc)
        out = dict(doc)
        out["payload"] = payload
        out.pop("payload_json", None)
        return out

    def get_approval_request(self, req_id: str) -> dict[str, Any] | None:
        doc = self._get_doc(self._col("approvals"), req_id)
        if not doc:
            return None
        try:
            doc["payload"] = json.loads(str(doc.pop("payload_json", "{}")))
        except Exception:
            doc["payload"] = {}
        return doc

    def list_approval_requests(self, status: str = "") -> list[dict[str, Any]]:
        docs = self._list_docs(self._col("approvals"), page_size=200)
        out: list[dict[str, Any]] = []
        for d in docs:
            try:
                d["payload"] = json.loads(str(d.pop("payload_json", "{}")))
            except Exception:
                d["payload"] = {}
            if status and str(d.get("status") or "").upper() != status.upper():
                continue
            out.append(d)
        out.sort(key=lambda x: str(x.get("requested_at") or ""), reverse=True)
        return out[:200]

    def decide_approval_request(self, req_id: str, approver: str, decision: str, note: str = "") -> dict[str, Any]:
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
        updated = dict(req)
        payload = updated.pop("payload", {})
        updated["payload_json"] = json.dumps(payload, ensure_ascii=False)
        updated["status"] = dec
        updated["decided_by"] = actor
        updated["decided_at"] = self._now_iso()
        updated["decision_note"] = note.strip()
        self._set_doc(self._col("approvals"), req_id, updated)
        updated["payload"] = payload
        updated.pop("payload_json", None)
        return updated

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
        ev_id = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
        self._set_doc(
            self._col("audit"),
            ev_id,
            {
                "id": ev_id,
                "timestamp": self._now_iso(),
                "actor": (actor or "local-workspace").strip(),
                "actor_role": actor_role or "admin",
                "action": action,
                "resource": resource,
                "status": status,
                "details_json": json.dumps(details or {}, ensure_ascii=False),
            },
        )

    def list_audit_events(self, limit: int = 100, action_filter: str = "") -> list[dict[str, Any]]:
        lim = max(1, min(500, int(limit or 100)))
        docs = self._list_docs(self._col("audit"), page_size=500)
        out: list[dict[str, Any]] = []
        for d in docs:
            try:
                d["details"] = json.loads(str(d.pop("details_json", "{}")))
            except Exception:
                d["details"] = {}
            if action_filter and d.get("action") != action_filter:
                continue
            out.append(d)
        out.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)
        return out[:lim]

    # --- Custom Taxonomy & MCP Registry ---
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
        return {
            "builtin_domains": default_domains,
            "custom_domains": self._get_kv("custom_domains", []),
            "mcp_tools": self._get_kv("mcp_tools", DEFAULT_MCP_TOOLS),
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
                kws = [x.strip() for x in re.split(r"[,\s]+", kws_raw) if x.strip()] if isinstance(kws_raw, str) else [str(x).strip() for x in kws_raw if str(x).strip()]
                cleaned_doms.append({"key": key, "label": str(d.get("label") or key.title()).strip(), "keywords": kws, "builtin": False})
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
        docs = self._list_docs(self._col("packs"), page_size=200)
        for d in docs:
            if isinstance(d.get("skill_ids_json"), str):
                try:
                    d["skill_ids"] = json.loads(d.pop("skill_ids_json"))
                except Exception:
                    d["skill_ids"] = []
        docs.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return docs

    def upsert_custom_pack(self, pack: dict[str, Any], actor: str) -> dict[str, Any]:
        name = str(pack.get("name") or "").strip()
        if not name:
            raise ValueError("Pack `name` is required.")
        pid = str(pack.get("id") or "").strip() or f"pack-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or uuid.uuid4().hex[:6]}"
        skill_ids = [str(x).strip() for x in (pack.get("skill_ids") or []) if str(x).strip()]
        doc = {
            "id": pid,
            "name": name,
            "target_agent": str(pack.get("target_agent") or pid).strip(),
            "description": str(pack.get("description") or "").strip(),
            "skill_ids_json": json.dumps(skill_ids),
            "token_budget": max(1000, min(1_000_000, int(pack.get("token_budget") or 16000))),
            "updated_by": actor or "local-workspace",
            "updated_at": self._now_iso(),
        }
        self._set_doc(self._col("packs"), pid, doc)
        out = dict(doc)
        out["skill_ids"] = skill_ids
        out.pop("skill_ids_json", None)
        return out

    def delete_custom_pack(self, pack_id: str) -> bool:
        return self._delete_doc(self._col("packs"), pack_id)

    # --- Telemetry ---
    def ingest_telemetry_events(self, events: list[dict[str, Any]], replace_source: str = "") -> int:
        if not isinstance(events, list):
            return 0
        if replace_source:
            for existing in self._list_docs(self._col("telemetry"), page_size=500):
                if existing.get("source") == replace_source and existing.get("id"):
                    self._delete_doc(self._col("telemetry"), str(existing["id"]))
        now = self._now_iso()
        inserted = 0
        for ev in events:
            if not isinstance(ev, dict):
                continue
            sid = str(ev.get("skill_id") or "").strip()
            if not sid:
                continue
            eid = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
            self._set_doc(
                self._col("telemetry"),
                eid,
                {
                    "id": eid,
                    "skill_id": sid,
                    "timestamp": str(ev.get("timestamp") or now),
                    "status": str(ev.get("status") or "success").lower(),
                    "latency_ms": float(ev.get("latency_ms") or 0),
                    "tokens": int(ev.get("tokens") or 0),
                    "hitl_decision": str(ev.get("hitl_decision") or "").lower(),
                    "agent_id": str(ev.get("agent_id") or "default-agent"),
                    "source": str(ev.get("source") or "api"),
                },
            )
            inserted += 1
        return inserted

    def list_telemetry_events(self, limit: int = 2000) -> list[dict[str, Any]]:
        lim = max(1, min(10000, int(limit or 2000)))
        docs = self._list_docs(self._col("telemetry"), page_size=min(1000, lim))
        docs.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)
        return docs[:lim]

    # --- Change Management ---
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
        doc = {
            "id": cr_id,
            "skill_id": skill_id,
            "from_version": from_version,
            "to_version": to_version,
            "bump_type": bump_type.upper(),
            "git_commit": git_commit,
            "git_tag": git_tag,
            "summary": summary,
            "impact_json": json.dumps(impact or {}, ensure_ascii=False),
            "hitl_regression": bool(hitl_regression),
            "approval_id": approval_id,
            "status": status.upper(),
            "author": author or "local-author",
            "created_at": now,
            "updated_at": now,
        }
        self._set_doc(self._col("changes"), cr_id, doc)
        out = dict(doc)
        out["impact"] = impact or {}
        out.pop("impact_json", None)
        return out

    def get_change_request(self, cr_id: str) -> dict[str, Any] | None:
        doc = self._get_doc(self._col("changes"), cr_id)
        if not doc:
            return None
        doc["hitl_regression"] = bool(doc.get("hitl_regression"))
        try:
            doc["impact"] = json.loads(str(doc.pop("impact_json", "{}")))
        except Exception:
            doc["impact"] = {}
        return doc

    def list_change_requests(self, skill_id: str = "", status: str = "") -> list[dict[str, Any]]:
        docs = self._list_docs(self._col("changes"), page_size=200)
        out: list[dict[str, Any]] = []
        for d in docs:
            d["hitl_regression"] = bool(d.get("hitl_regression"))
            try:
                d["impact"] = json.loads(str(d.pop("impact_json", "{}")))
            except Exception:
                d["impact"] = {}
            if skill_id and d.get("skill_id") != skill_id:
                continue
            if status and str(d.get("status") or "").upper() != status.upper():
                continue
            out.append(d)
        out.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        return out[:200]

    def update_change_request(self, cr_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_change_request(cr_id)
        if not cur:
            raise KeyError(f"Change request '{cr_id}' not found.")
        allowed_st = {"OPEN", "PENDING_APPROVAL", "APPROVED", "RELEASED", "ROLLED_BACK", "REJECTED"}
        next_status = str(updates.get("status") or cur["status"]).strip().upper()
        if next_status not in allowed_st:
            raise ValueError(f"Invalid change request status: '{next_status}'")
        doc = dict(cur)
        impact = doc.pop("impact", {})
        doc["impact_json"] = json.dumps(impact, ensure_ascii=False)
        doc["status"] = next_status
        if "git_commit" in updates:
            doc["git_commit"] = str(updates["git_commit"] or "")
        if "git_tag" in updates:
            doc["git_tag"] = str(updates["git_tag"] or "")
        if "approval_id" in updates:
            doc["approval_id"] = str(updates["approval_id"] or "")
        doc["updated_at"] = self._now_iso()
        self._set_doc(self._col("changes"), cr_id, doc)
        doc["impact"] = impact
        doc.pop("impact_json", None)
        return doc


def create_skillops_store(
    backend: str = "",
    db_path: pathlib.Path | str | None = None,
    firestore_project: str = "",
    firestore_database: str = "",
    collection_prefix: str = "",
) -> SkillOpsStore | FirestoreSkillOpsStore:
    """Factory selecting SQLite WAL (default) or Cloud Firestore REST v1 HA backend."""
    selected = (backend or os.environ.get("SKILL_STUDIO_STORAGE", "sqlite")).strip().lower()
    if selected == "firestore":
        proj = (
            firestore_project
            or os.environ.get("FIRESTORE_PROJECT", "")
            or os.environ.get("GCP_PROJECT", "")
        ).strip()
        db_id = (firestore_database or os.environ.get("FIRESTORE_DATABASE", "(default)")).strip()
        prefix = (collection_prefix or os.environ.get("FIRESTORE_COLLECTION_PREFIX", "skill_studio")).strip()
        return FirestoreSkillOpsStore(project=proj, database=db_id, collection_prefix=prefix)
    return SkillOpsStore(db_path=db_path)


# ===========================================================================
# 2. SARIF v2.1.0 Export + .zip Bundle Signing & Attestation (Cosign / SHA-256)
# ===========================================================================


_SARIF_LEVEL_MAP = {
    "CRITICAL": "error",
    "HIGH": "error",
    "MEDIUM": "warning",
    "LOW": "note",
}

_SARIF_SEVERITY_SCORE = {
    "CRITICAL": "9.5",
    "HIGH": "7.5",
    "MEDIUM": "5.0",
    "LOW": "2.5",
}


def render_security_sarif(
    report: dict[str, Any],
    tool_version: str = "2.0.0",
    root_prefix: str = "",
) -> dict[str, Any]:
    """Converts a single-skill or catalog security scan report into SARIF v2.1.0 JSON.

    Directly compatible with GitHub Code Scanning (`upload-sarif`) and GitLab SAST.
    """
    items: list[dict[str, Any]]
    if isinstance(report.get("per_skill"), list):
        items = report["per_skill"]
    else:
        items = [report]

    rules_by_id: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    prefix_clean = root_prefix.strip("/")

    for item in items:
        skill_id = str(item.get("skill_id") or item.get("skill_name") or "skill")
        for f in item.get("findings") or []:
            rule_id = str(f.get("rule") or "SKILL_SECURITY_FINDING")
            sev = str(f.get("severity") or "MEDIUM").upper()
            cat = str(f.get("category") or "security")
            msg = str(f.get("message") or rule_id)
            rec = str(f.get("recommendation") or "")
            rel_file = str(f.get("file") or "SKILL.md").lstrip("/")
            uri = f"{prefix_clean}/{skill_id}/{rel_file}" if prefix_clean else f"{skill_id}/{rel_file}"
            line_no = max(1, int(f.get("line") or 1))

            if rule_id not in rules_by_id:
                rules_by_id[rule_id] = {
                    "id": rule_id,
                    "name": rule_id,
                    "shortDescription": {"text": msg[:180]},
                    "fullDescription": {"text": f"{msg} {rec}".strip()},
                    "defaultConfiguration": {"level": _SARIF_LEVEL_MAP.get(sev, "warning")},
                    "properties": {
                        "tags": ["security", "agent-skills", cat],
                        "security-severity": _SARIF_SEVERITY_SCORE.get(sev, "5.0"),
                    },
                }

            results.append(
                {
                    "ruleId": rule_id,
                    "level": _SARIF_LEVEL_MAP.get(sev, "warning"),
                    "message": {"text": f"[{skill_id}] {msg}" + (f" Remediation: {rec}" if rec else "")},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {"uri": uri},
                                "region": {"startLine": line_no},
                            }
                        }
                    ],
                    "partialFingerprints": {
                        "primaryLocationLineHash": hashlib.sha256(
                            f"{skill_id}:{rel_file}:{line_no}:{rule_id}".encode("utf-8")
                        ).hexdigest()[:24]
                    },
                }
            )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Agent Skill Studio Security Scanner",
                        "informationUri": "https://github.com/julien-miquel/agent-skill-studio",
                        "version": tool_version,
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def _compute_zip_entry_digests(zip_bytes: bytes) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for zi in sorted(zf.infolist(), key=lambda x: x.filename):
            if zi.is_dir():
                continue
            raw = zf.read(zi.filename)
            entries.append(
                {
                    "path": zi.filename,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    return entries


def sign_skill_zip_bundle(
    slug: str,
    zip_bytes: bytes,
    output_dir: pathlib.Path | str | None = None,
    cosign_key: str = "",
    use_cosign: bool = False,
    hmac_secret: str = "",
    signer_identity: str = "agent-skill-studio",
) -> dict[str, Any]:
    """Generates a deterministic SHA-256 + in-toto attestation + optional HMAC/Cosign signature for a skill `.zip`."""
    if not slug or not KEBAB_RE.match(slug):
        raise ValueError(f"Invalid skill slug: '{slug}'")

    zip_sha256 = hashlib.sha256(zip_bytes).hexdigest()
    file_digests = _compute_zip_entry_digests(zip_bytes)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    secret = (hmac_secret or os.environ.get("SKILL_STUDIO_SIGNING_SECRET", "")).strip()

    attestation: dict[str, Any] = {
        "_type": "https://in-toto.io/Statement/v1",
        "predicateType": "https://agentskills.io/provenance/v1",
        "subject": [
            {
                "name": f"{slug}.zip",
                "digest": {"sha256": zip_sha256},
                "bytes": len(zip_bytes),
            }
        ],
        "predicate": {
            "skill_slug": slug,
            "signed_at": now,
            "signer": signer_identity,
            "bundle_files": file_digests,
            "bundle_files_count": len(file_digests),
        },
        "signatures": {},
    }

    if secret:
        sig_hex = hmac.new(secret.encode("utf-8"), zip_bytes, hashlib.sha256).hexdigest()
        attestation["signatures"]["hmac_sha256"] = {
            "algorithm": "HMAC-SHA256",
            "signature": sig_hex,
            "key_fingerprint": hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12],
        }

    written_files: dict[str, str] = {}
    cosign_status = "not_requested"

    if output_dir is not None:
        out_p = pathlib.Path(output_dir)
        out_p.mkdir(parents=True, exist_ok=True)
        resolved_out = out_p.resolve()
        zip_fp = out_p / f"{slug}.zip"
        sha_fp = out_p / f"{slug}.zip.sha256"
        att_fp = out_p / f"{slug}.attestation.json"

        if (
            not zip_fp.resolve().is_relative_to(resolved_out)
            or not sha_fp.resolve().is_relative_to(resolved_out)
            or not att_fp.resolve().is_relative_to(resolved_out)
        ):
            raise ValueError(f"Target path is outside the allowed output directory: '{slug}'")

        zip_fp.write_bytes(zip_bytes)
        sha_fp.write_text(f"{zip_sha256}  {slug}.zip\n", encoding="utf-8")
        written_files["zip"] = str(zip_fp)
        written_files["sha256"] = str(sha_fp)

        if use_cosign or cosign_key:
            cosign_bin = shutil.which("cosign")
            if not cosign_bin:
                cosign_status = "cosign_binary_unavailable_fallback_sha256"
            else:
                sig_fp = out_p / f"{slug}.zip.sig"
                bundle_fp = out_p / f"{slug}.zip.cosign.bundle"
                if (
                    not sig_fp.resolve().is_relative_to(resolved_out)
                    or not bundle_fp.resolve().is_relative_to(resolved_out)
                ):
                    raise ValueError(f"Target path is outside the allowed output directory: '{slug}'")
                cmd = [cosign_bin, "sign-blob", "--yes", "--output-signature", str(sig_fp), "--bundle", str(bundle_fp)]
                if cosign_key:
                    cmd.extend(["--key", cosign_key])
                cmd.append(str(zip_fp))
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if proc.returncode == 0 and sig_fp.is_file():
                    cosign_status = "signed"
                    written_files["cosign_sig"] = str(sig_fp)
                    written_files["cosign_bundle"] = str(bundle_fp)
                    attestation["signatures"]["cosign"] = {
                        "algorithm": "cosign-blob",
                        "signature_file": sig_fp.name,
                        "bundle_file": bundle_fp.name,
                        "signature_b64": sig_fp.read_text(encoding="utf-8", errors="replace").strip(),
                    }
                else:
                    cosign_status = f"cosign_error: {(proc.stderr or proc.stdout).strip()[:180]}"

        att_fp.write_text(json.dumps(attestation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written_files["attestation"] = str(att_fp)
    elif use_cosign or cosign_key:
        cosign_status = "output_dir_required_for_cosign_blob"

    return {
        "slug": slug,
        "sha256": zip_sha256,
        "bytes": len(zip_bytes),
        "files_count": len(file_digests),
        "cosign_status": cosign_status,
        "hmac_signed": bool(secret),
        "written_files": written_files,
        "attestation": attestation,
    }


def verify_skill_zip_signature(
    zip_bytes: bytes,
    attestation: dict[str, Any],
    hmac_secret: str = "",
) -> dict[str, Any]:
    """Verifies a skill `.zip` archive against its SHA-256 attestation & optional HMAC-SHA256 signature."""
    errors: list[str] = []
    actual_sha = hashlib.sha256(zip_bytes).hexdigest()
    subj = (attestation.get("subject") or [{}])[0]
    expected_sha = str(((subj.get("digest") or {}).get("sha256")) or "")
    if not expected_sha or expected_sha != actual_sha:
        errors.append(f"ZIP SHA-256 mismatch (expected {expected_sha[:16]}, got {actual_sha[:16]})")

    actual_entries = {e["path"]: e["sha256"] for e in _compute_zip_entry_digests(zip_bytes)}
    expected_entries = {e["path"]: e["sha256"] for e in ((attestation.get("predicate") or {}).get("bundle_files") or [])}
    if expected_entries and actual_entries != expected_entries:
        errors.append("Internal `.zip` file manifest differs from signed attestation.")

    secret = (hmac_secret or os.environ.get("SKILL_STUDIO_SIGNING_SECRET", "")).strip()
    signatures = attestation.get("signatures") if isinstance(attestation.get("signatures"), dict) else {}
    hmac_block = signatures.get("hmac_sha256") if isinstance(signatures.get("hmac_sha256"), dict) else None
    hmac_verified = False
    if secret:
        if not hmac_block or not hmac_block.get("signature"):
            errors.append("HMAC secret was provided for verification, but attestation is missing HMAC-SHA256 signature.")
        else:
            expected_sig = hmac.new(secret.encode("utf-8"), zip_bytes, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected_sig, str(hmac_block.get("signature") or "")):
                errors.append("HMAC-SHA256 cryptographic signature verification failed.")
            else:
                hmac_verified = True
    elif hmac_block:
        errors.append("Attestation includes HMAC-SHA256 signature, but no signing secret was provided for verification.")

    return {
        "verified": len(errors) == 0,
        "sha256": actual_sha,
        "files_verified": len(actual_entries),
        "hmac_verified": hmac_verified,
        "errors": errors,
    }


# ===========================================================================
# 3. Promptfoo & OpenTelemetry (OTLP / OpenInference) Interoperability
# ===========================================================================


def export_eval_to_promptfoo_yaml(
    catalog: list[dict[str, Any]],
    cases: list[dict[str, Any]] | None = None,
    providers: list[str] | None = None,
) -> str:
    """Exports Golden Eval Suite cases into a valid Promptfoo YAML configuration."""
    eval_cases = cases if (isinstance(cases, list) and len(cases) > 0) else generate_default_eval_cases(catalog)
    skill_list = "\n".join(
        f"- /{s['id']}: {str(s.get('description') or '').replace(chr(10), ' ')[:200]}" for s in catalog[:60]
    )
    cfg: dict[str, Any] = {
        "description": f"Agent Skill Studio Golden Eval Suite ({len(eval_cases)} test cases)",
        "providers": providers or ["vertex:gemini-2.5-flash"],
        "prompts": [
            "You are an enterprise agent skill router. Select the single best skill from the catalog below "
            "and respond with its slash command (e.g. /skill-id) and required MCP tools.\n\n"
            f"Catalog:\n{skill_list}\n\nUser request: {{{{prompt}}}}"
        ],
        "tests": [],
    }
    for tc in eval_cases:
        exp_skill = str(tc.get("expected_skill") or "").strip()
        asserts: list[dict[str, Any]] = []
        if exp_skill:
            asserts.append({"type": "icontains", "value": exp_skill})
        for tool_name in tc.get("expected_tools") or []:
            asserts.append({"type": "icontains", "value": str(tool_name)})
        for forbidden in tc.get("must_not_trigger") or []:
            asserts.append({"type": "not-icontains", "value": str(forbidden)})
        cfg["tests"].append(
            {
                "description": str(tc.get("name") or tc.get("id") or f"Route to /{exp_skill}"),
                "vars": {"prompt": str(tc.get("prompt") or "")},
                "metadata": {
                    "id": str(tc.get("id") or ""),
                    "expected_skill": exp_skill,
                    "expected_tools": list(tc.get("expected_tools") or []),
                    "expect_hitl": bool(tc.get("expect_hitl", False)),
                },
                "assert": asserts,
            }
        )

    if _yaml is not None:
        return str(_yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def import_promptfoo_dataset(
    raw_text: str,
    catalog: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Imports Promptfoo YAML or JSON config/dataset tests into Golden Eval Suite cases."""
    txt = (raw_text or "").strip()
    if not txt:
        raise ValueError("Empty Promptfoo YAML/JSON content.")

    parsed: Any = None
    try:
        parsed = json.loads(txt)
    except Exception:
        if _yaml is not None:
            parsed = _yaml.safe_load(txt)
        else:
            raise ValueError("PyYAML is required to parse non-JSON Promptfoo YAML files.")

    tests = parsed.get("tests") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
    if not isinstance(tests, list) or not tests:
        raise ValueError("No `tests` entries found in Promptfoo dataset.")

    known_ids = {s["id"] for s in (catalog or [])}
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(tests, start=1):
        if not isinstance(item, dict):
            continue
        vars_obj = item.get("vars") if isinstance(item.get("vars"), dict) else {}
        meta_obj = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        prompt = str(vars_obj.get("prompt") or vars_obj.get("query") or vars_obj.get("input") or item.get("prompt") or "").strip()
        if not prompt:
            continue

        expected_skill = str(meta_obj.get("expected_skill") or item.get("expected_skill") or "").strip().lstrip("/")
        expected_tools = [str(t).strip() for t in (meta_obj.get("expected_tools") or []) if str(t).strip()]
        must_not: list[str] = []

        for asrt in item.get("assert") or []:
            if not isinstance(asrt, dict):
                continue
            atype = str(asrt.get("type") or "").lower()
            aval = str(asrt.get("value") or "").strip().lstrip("/")
            if not aval:
                continue
            if atype in ("icontains", "contains", "equals", "exact"):
                if not expected_skill and (not known_ids or aval in known_ids or "-" in aval):
                    expected_skill = aval
                elif aval != expected_skill and "_" in aval and aval not in expected_tools:
                    expected_tools.append(aval)
            elif atype in ("not-icontains", "not-contains"):
                must_not.append(aval)

        out.append(
            {
                "id": str(meta_obj.get("id") or f"PF-{idx:03d}"),
                "name": str(item.get("description") or f"Promptfoo #{idx}"),
                "prompt": prompt,
                "expected_skill": expected_skill,
                "expected_tools": expected_tools,
                "expect_hitl": bool(meta_obj.get("expect_hitl", False)),
                "require_clean_dag": True,
                "must_not_trigger": must_not,
            }
        )
    if not out:
        raise ValueError("No valid prompt test cases could be extracted from Promptfoo dataset.")
    return out


def _otlp_attrs_to_dict(attrs: list[dict[str, Any]] | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(attrs, dict):
        return dict(attrs)
    out: dict[str, Any] = {}
    for item in attrs or []:
        if not isinstance(item, dict) or not item.get("key"):
            continue
        val_obj = item.get("value")
        if isinstance(val_obj, dict):
            if "stringValue" in val_obj:
                out[item["key"]] = str(val_obj["stringValue"])
            elif "intValue" in val_obj:
                out[item["key"]] = int(val_obj["intValue"])
            elif "doubleValue" in val_obj:
                out[item["key"]] = float(val_obj["doubleValue"])
            elif "boolValue" in val_obj:
                out[item["key"]] = bool(val_obj["boolValue"])
        else:
            out[item["key"]] = val_obj
    return out


def parse_otlp_traces_to_telemetry(otlp_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalizes OTLP/HTTP JSON (`resourceSpans`) from Langfuse, Arize Phoenix, or Cloud Trace into telemetry events."""
    events: list[dict[str, Any]] = []
    res_spans = otlp_payload.get("resourceSpans")
    if not isinstance(res_spans, list):
        raise ValueError("Expected OTLP JSON with top-level `resourceSpans` array.")

    for rs in res_spans:
        res_attrs = _otlp_attrs_to_dict(((rs.get("resource") or {}).get("attributes")))
        service_name = str(res_attrs.get("service.name") or res_attrs.get("gen_ai.agent.name") or "otlp-agent")
        for ss in rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []:
            for sp in ss.get("spans") or []:
                attrs = _otlp_attrs_to_dict(sp.get("attributes"))
                span_name = str(sp.get("name") or "")
                skill_id = str(
                    attrs.get("skill.id")
                    or attrs.get("skill_id")
                    or attrs.get("gen_ai.agent.skill")
                    or attrs.get("openinference.skill.name")
                    or attrs.get("langfuse.observation.metadata.skill_id")
                    or (span_name.lstrip("/") if span_name.startswith("/") else "")
                ).strip()
                if not skill_id:
                    continue

                start_ns = int(sp.get("startTimeUnixNano") or 0)
                end_ns = int(sp.get("endTimeUnixNano") or 0)
                latency_ms = round(max(0.0, (end_ns - start_ns) / 1_000_000.0), 1) if (start_ns and end_ns >= start_ns) else float(attrs.get("latency_ms") or 0)
                ts_iso = (
                    datetime.datetime.fromtimestamp(start_ns / 1_000_000_000.0, tz=datetime.timezone.utc).isoformat()
                    if start_ns > 0
                    else datetime.datetime.now(datetime.timezone.utc).isoformat()
                )

                in_toks = int(attrs.get("gen_ai.usage.input_tokens") or attrs.get("llm.token_count.prompt") or 0)
                out_toks = int(attrs.get("gen_ai.usage.output_tokens") or attrs.get("llm.token_count.completion") or 0)
                tot_toks = int(attrs.get("gen_ai.usage.total_tokens") or attrs.get("llm.token_count.total") or (in_toks + out_toks))

                st_obj = sp.get("status") if isinstance(sp.get("status"), dict) else {}
                st_code = st_obj.get("code")
                is_err = st_code in (2, "STATUS_CODE_ERROR", "ERROR") or str(attrs.get("status") or "").lower() == "error"

                hitl_dec = str(attrs.get("hitl.decision") or attrs.get("hitl_decision") or "").strip().lower()
                prompt_txt = str(
                    attrs.get("input.value")
                    or attrs.get("gen_ai.prompt")
                    or attrs.get("langfuse.observation.input")
                    or attrs.get("prompt")
                    or ""
                ).strip()

                ev: dict[str, Any] = {
                    "skill_id": skill_id,
                    "timestamp": ts_iso,
                    "status": "error" if is_err else "success",
                    "latency_ms": latency_ms,
                    "tokens": tot_toks,
                    "hitl_decision": hitl_dec,
                    "agent_id": str(attrs.get("gen_ai.agent.name") or service_name),
                    "source": "otlp",
                }
                if prompt_txt:
                    ev["prompt"] = prompt_txt
                events.append(ev)

    return events


def export_telemetry_to_otlp(
    events: list[dict[str, Any]],
    service_name: str = "agent-skill-studio",
) -> dict[str, Any]:
    """Exports runtime telemetry events into OTLP/HTTP JSON (`resourceSpans`) for Langfuse, Phoenix, or Cloud Trace."""
    spans: list[dict[str, Any]] = []
    for idx, ev in enumerate(events):
        ts_str = str(ev.get("timestamp") or "")
        try:
            dt = datetime.datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            start_ns = int(dt.timestamp() * 1_000_000_000)
        except Exception:
            start_ns = int(time.time() * 1_000_000_000)
        lat_ns = int(max(0.0, float(ev.get("latency_ms") or 0)) * 1_000_000)
        end_ns = start_ns + lat_ns

        trace_id = hashlib.sha256(f"{ev.get('skill_id')}-{idx}-{start_ns}".encode("utf-8")).hexdigest()[:32]
        span_id = hashlib.sha256(f"span-{idx}-{start_ns}".encode("utf-8")).hexdigest()[:16]
        attrs = [
            {"key": "skill.id", "value": {"stringValue": str(ev.get("skill_id") or "")}},
            {"key": "gen_ai.agent.name", "value": {"stringValue": str(ev.get("agent_id") or service_name)}},
            {"key": "gen_ai.usage.total_tokens", "value": {"intValue": str(int(ev.get("tokens") or 0))}},
            {"key": "telemetry.source", "value": {"stringValue": str(ev.get("source") or "api")}},
        ]
        if ev.get("hitl_decision"):
            attrs.append({"key": "hitl.decision", "value": {"stringValue": str(ev["hitl_decision"])}})
        if ev.get("prompt"):
            attrs.append({"key": "input.value", "value": {"stringValue": str(ev["prompt"])}})

        is_err = str(ev.get("status") or "").lower() in ("error", "failed", "fail")
        spans.append(
            {
                "traceId": trace_id,
                "spanId": span_id,
                "name": f"/{ev.get('skill_id', 'skill')}",
                "kind": 1,
                "startTimeUnixNano": str(start_ns),
                "endTimeUnixNano": str(end_ns),
                "attributes": attrs,
                "status": {"code": 2 if is_err else 1},
            }
        )

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_name}},
                        {"key": "telemetry.sdk.name", "value": {"stringValue": "agent-skill-studio"}},
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "agent-skill-studio.telemetry", "version": "2.0.0"},
                        "spans": spans,
                    }
                ],
            }
        ]
    }


def convert_otlp_traces_to_eval_cases(
    otlp_payload: dict[str, Any],
    catalog: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Promotes OTLP runtime traces (with prompts & skill IDs) into Golden Eval Suite regression cases."""
    events = parse_otlp_traces_to_telemetry(otlp_payload)
    by_id = {s["id"]: s for s in (catalog or [])}
    seen_pairs: set[tuple[str, str]] = set()
    cases: list[dict[str, Any]] = []

    for ev in events:
        sid = str(ev.get("skill_id") or "").strip()
        prompt = str(ev.get("prompt") or "").strip()
        if not sid or not prompt:
            continue
        pair = (sid, prompt)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        sk = by_id.get(sid)
        tools = [t for t in ((sk.get("workflow") or {}).get("tools") or []) if not t.startswith(("python", "bash", "sh "))][:2] if sk else []
        has_hitl = bool(ev.get("hitl_decision")) or (int(((sk.get("workflow") or {}).get("stats") or {}).get("hitl_gates") or 0) > 0 if sk else False)
        cases.append(
            {
                "id": f"OTLP-{len(cases) + 1:03d}",
                "name": f"Trace regression -> /{sid}",
                "prompt": prompt,
                "expected_skill": sid,
                "expected_tools": tools,
                "expect_hitl": has_hitl,
                "require_clean_dag": True,
                "must_not_trigger": [],
            }
        )
    if not cases:
        raise ValueError("No OTLP spans with both `skill.id` and `input.value`/`gen_ai.prompt` found to convert into eval cases.")
    return cases


# ===========================================================================
# 4. Zero-CDN / Strict-CSP Auditor & Air-Gapped Deployment Bundler
# ===========================================================================


EXTERNAL_TAG_RE = re.compile(r"<(?:script|link|iframe)\b[^>]+(?:src|href)\s*=\s*['\"]https?://[^'\"]+['\"]", re.IGNORECASE)
FORBIDDEN_CDN_RE = re.compile(
    r"https?://(?:cdn\.|unpkg\.com|cdnjs\.cloudflare\.com|cdn\.jsdelivr\.net|fonts\.googleapis\.com|fonts\.gstatic\.com|esm\.sh)",
    re.IGNORECASE,
)


def audit_zero_cdn_and_csp(
    html_text: str,
    require_meta_csp: bool = False,
    check_js_syntax: bool = True,
) -> dict[str, Any]:
    """Audits rendered HTML for strict Zero-CDN air-gap compliance, CSP meta presence, and valid inline JS."""
    violations: list[str] = []
    ext_tags = EXTERNAL_TAG_RE.findall(html_text)
    if ext_tags:
        violations.append(f"Found {len(ext_tags)} external <script>/<link>/<iframe> tag(s): {ext_tags[0][:100]}")

    cdn_hits = FORBIDDEN_CDN_RE.findall(html_text)
    if cdn_hits:
        violations.append(f"Found {len(cdn_hits)} external CDN URL reference(s): {cdn_hits[0]}")

    has_meta_csp = bool(re.search(r'<meta\s+http-equiv=["\']Content-Security-Policy["\']', html_text, re.IGNORECASE))
    if require_meta_csp and not has_meta_csp:
        violations.append("Missing `<meta http-equiv=\"Content-Security-Policy\">` tag for standalone air-gapped enforcement.")

    js_checked = False
    if check_js_syntax and shutil.which("node"):
        scripts = re.findall(r"<script(?:\s+[^>]*)?>([\s\S]*?)</script>", html_text)
        for idx, sc in enumerate(scripts):
            proc = subprocess.run(
                ["node", "--input-type=commonjs", "--check"],
                input=sc,
                capture_output=True,
                text=True,
                timeout=15,
            )
            js_checked = True
            if proc.returncode != 0:
                violations.append(f"Inline <script> #{idx + 1} failed JS syntax check: {(proc.stderr or proc.stdout).strip()[:200]}")

    return {
        "status": "PASS" if not violations else "FAIL",
        "zero_cdn": len(ext_tags) == 0 and len(cdn_hits) == 0,
        "has_meta_csp": has_meta_csp,
        "js_syntax_checked": js_checked,
        "html_bytes": len(html_text.encode("utf-8")),
        "violations": violations,
    }


def build_airgap_deployment_bundle(
    catalog: list[dict[str, Any]],
    out_dir: pathlib.Path | str,
    render_html_fn: Callable[..., str],
    title: str = "Skill Studio (Air-Gapped)",
    sign_secret: str = "",
    cosign_key: str = "",
    verify: bool = True,
) -> dict[str, Any]:
    """Builds a verified, self-contained Zero-CDN + Strict-CSP air-gapped release bundle on disk."""
    out_path = pathlib.Path(out_dir).resolve()
    bundles_dir = out_path / "bundles"
    reports_dir = out_path / "reports"
    bundles_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Render standalone strict-CSP Zero-CDN HTML portal
    html_text = render_html_fn(
        catalog,
        title=title,
        writable=False,
        source_mode="local",
        defaults={"project": "", "location": "global", "engine_id": "airgap-offline"},
        strict_csp=True,
    )
    index_fp = out_path / "index.html"
    index_fp.write_text(html_text, encoding="utf-8")

    # 2. Verify Zero-CDN & Strict-CSP compliance
    csp_audit = audit_zero_cdn_and_csp(html_text, require_meta_csp=True, check_js_syntax=verify)
    if verify and csp_audit["status"] != "PASS":
        raise RuntimeError(f"Air-gap verification failed: {'; '.join(csp_audit['violations'])}")

    # 3. Package & sign every skill `.zip` + SHA-256 + attestation
    signed_bundles: list[dict[str, Any]] = []
    for s in catalog:
        slug = str(s.get("name") or s.get("id") or "skill")
        raw_md = str(s.get("full_skill_md") or "")
        zbytes = build_skill_zip_bytes(slug=slug, skill_md_text=raw_md, extra_files=s.get("extra_files") or [])
        sig_info = sign_skill_zip_bundle(
            slug=slug,
            zip_bytes=zbytes,
            output_dir=bundles_dir,
            cosign_key=cosign_key,
            use_cosign=bool(cosign_key),
            hmac_secret=sign_secret,
            signer_identity="airgap-cli-bundler",
        )
        signed_bundles.append({"slug": slug, "sha256": sig_info["sha256"], "bytes": sig_info["bytes"], "hmac_signed": sig_info["hmac_signed"]})

    # 4. Generate offline audit artifacts (SARIF, Sprawl MD, Eval JSON, Promptfoo YAML)
    sec_report = scan_catalog_security(catalog)
    sarif_obj = render_security_sarif(sec_report)
    (reports_dir / "security-report.sarif").write_text(json.dumps(sarif_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sprawl_report = analyze_catalog_sprawl(catalog)
    (reports_dir / "sprawl-report.md").write_text(render_sprawl_report_markdown(sprawl_report), encoding="utf-8")

    eval_report = run_skill_eval_suite(catalog, mode="deterministic")
    (reports_dir / "eval-report.json").write_text(json.dumps(eval_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pf_yaml = export_eval_to_promptfoo_yaml(catalog)
    (reports_dir / "promptfooconfig.yaml").write_text(pf_yaml, encoding="utf-8")

    # 5. Offline local launcher script
    launcher_fp = out_path / "run-airgap.sh"
    launcher_fp.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "PORT=\"${1:-8080}\"\n"
        "echo \"Serving air-gapped Agent Skill Studio (Zero-CDN / Strict CSP) on http://127.0.0.1:${PORT}\"\n"
        "exec python3 -m http.server \"${PORT}\" --bind 127.0.0.1 --directory \"$(dirname \"$0\")\"\n",
        encoding="utf-8",
    )
    launcher_fp.chmod(0o755)

    # 6. Complete SHA-256 inventory manifest
    artifacts: list[dict[str, Any]] = []
    for fp in sorted(out_path.rglob("*")):
        if fp.is_file() and fp.name != "airgap-manifest.json":
            raw = fp.read_bytes()
            artifacts.append(
                {
                    "path": fp.relative_to(out_path).as_posix(),
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )

    manifest = {
        "schema": "agent-skill-studio/airgap-bundle/v1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "title": title,
        "skills_count": len(catalog),
        "strict_csp": STRICT_CSP_STANDALONE_META,
        "csp_audit": csp_audit,
        "security_status": sec_report["status"],
        "sprawl_health_score": sprawl_report["health_score"],
        "eval_pass_rate_pct": eval_report["pass_rate_pct"],
        "signed_bundles": signed_bundles,
        "artifacts": artifacts,
    }
    manifest_fp = out_path / "airgap-manifest.json"
    manifest_fp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "out_dir": str(out_path),
        "manifest_path": str(manifest_fp),
        "artifacts_count": len(artifacts),
        "manifest": manifest,
    }


# ===========================================================================
# 5. Git-Backed Skill Versioning & Change Management Engine
# ===========================================================================


def _validate_git_ref(ref: str) -> str:
    cleaned = (ref or "").strip()
    if not cleaned or cleaned.startswith("-") or ".." in cleaned or not SAFE_GIT_REF_RE.match(cleaned):
        raise ValueError(f"Invalid or unsafe Git ref: '{ref}'")
    return cleaned


def _run_git(repo_root: pathlib.Path, args: list[str], timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def find_git_repo_root(path: pathlib.Path | str | None) -> pathlib.Path | None:
    if not path:
        return None
    p = pathlib.Path(path).resolve()
    target = p if p.is_dir() else p.parent
    if not target.exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(target), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return pathlib.Path(proc.stdout.strip()).resolve()
    except Exception:
        return None
    return None


def _bump_semver(current: str, bump: str) -> str:
    m = SEMVER_RE.match((current or "").strip())
    major, minor, patch = (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else (1, 0, 0)
    b = (bump or "PATCH").strip().upper()
    if b == "MAJOR":
        return f"{major + 1}.0.0"
    if b == "MINOR":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def _extract_version_from_md(raw_md: str) -> str:
    m = re.search(r"^\s*version\s*:\s*['\"]?([0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._+-]*)['\"]?", raw_md or "", re.MULTILINE)
    return m.group(1) if m else "1.0.0"


def _stamp_version_in_md(raw_md: str, new_version: str) -> str:
    if re.search(r"^(\s*version\s*:\s*)([^\r\n]+)", raw_md, re.MULTILINE):
        return re.sub(r"^(\s*version\s*:\s*)([^\r\n]+)", rf'\g<1>"{new_version}"', raw_md, count=1, flags=re.MULTILINE)
    if re.search(r"^metadata:\s*$", raw_md, re.MULTILINE):
        return re.sub(r"^(metadata:\s*)$", rf'\1\n  version: "{new_version}"', raw_md, count=1, flags=re.MULTILINE)
    m = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?", raw_md)
    if m:
        return f"---\n{m.group(1).rstrip()}\nmetadata:\n  version: \"{new_version}\"\n---\n{raw_md[m.end():]}"
    return raw_md


def get_git_skill_history(
    skills_dir: pathlib.Path | str | None,
    slug: str,
    limit: int = 25,
    github_url: str = "",
) -> dict[str, Any]:
    """Returns per-skill Git version history, SemVer tags, current branch, and dirty worktree state."""
    if not slug or not KEBAB_RE.match(slug):
        raise ValueError(f"Invalid skill slug: '{slug}'")

    repo_root = find_git_repo_root(skills_dir)
    if repo_root is not None and skills_dir is not None:
        skill_path = (pathlib.Path(skills_dir).resolve() / slug).resolve()
        rel_skill = skill_path.relative_to(repo_root).as_posix()
        br_proc = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
        branch = br_proc.stdout.strip() if br_proc.returncode == 0 else "main"

        st_proc = _run_git(repo_root, ["status", "--porcelain", "--", rel_skill])
        dirty_files = [ln.strip() for ln in st_proc.stdout.splitlines() if ln.strip()] if st_proc.returncode == 0 else []

        # Collect skill-scoped SemVer tags (`skill/<slug>/v1.2.0`), dereferencing annotated tags to commit SHA
        tag_proc = _run_git(
            repo_root,
            [
                "tag",
                "-l",
                f"skill/{slug}/*",
                "--sort=-creatordate",
                "--format=%(refname:short)|%(*objectname:short)|%(objectname:short)|%(creatordate:iso-strict)|%(subject)",
            ],
        )
        tags: list[dict[str, str]] = []
        tags_by_sha: dict[str, list[str]] = {}
        if tag_proc.returncode == 0:
            for ln in tag_proc.stdout.splitlines():
                parts = ln.split("|", 4)
                if len(parts) >= 3 and parts[0]:
                    tname = parts[0]
                    tsha = parts[1] or parts[2]
                    tdate = parts[3] if len(parts) > 3 else ""
                    tsubj = parts[4] if len(parts) > 4 else ""
                    ver = tname.rsplit("/", 1)[-1].lstrip("v")
                    tags.append({"tag": tname, "version": ver, "sha": tsha, "date": tdate, "subject": tsubj})
                    tags_by_sha.setdefault(tsha, []).append(tname)

        # Also map generic repo tags pointing at commits
        all_tags_proc = _run_git(repo_root, ["tag", "--format=%(refname:short)|%(*objectname:short)|%(objectname:short)"])
        if all_tags_proc.returncode == 0:
            for ln in all_tags_proc.stdout.splitlines():
                parts = ln.split("|", 2)
                if len(parts) == 3 and parts[0]:
                    tn = parts[0]
                    ts = parts[1] or parts[2]
                    if tn not in tags_by_sha.get(ts, []):
                        tags_by_sha.setdefault(ts, []).append(tn)

        fmt = "%H%x1f%h%x1f%an%x1f%ae%x1f%aI%x1f%s"
        log_proc = _run_git(repo_root, ["log", f"-n{max(1, min(100, int(limit or 25)))}", f"--format={fmt}", "--", rel_skill])
        commits: list[dict[str, Any]] = []
        if log_proc.returncode == 0:
            for ln in log_proc.stdout.splitlines():
                parts = ln.split("\x1f")
                if len(parts) == 6:
                    full_sha, short_sha, author, email, dt, subj = parts
                    commits.append(
                        {
                            "sha": full_sha,
                            "short_sha": short_sha,
                            "author": author,
                            "email": email,
                            "date": dt,
                            "subject": subj,
                            "tags": tags_by_sha.get(short_sha, []),
                        }
                    )

        latest_version = tags[0]["version"] if tags else ""
        if not latest_version and (skill_path / "SKILL.md").is_file():
            latest_version = _extract_version_from_md((skill_path / "SKILL.md").read_text(encoding="utf-8", errors="replace"))

        return {
            "mode": "local_git",
            "repo_root": str(repo_root),
            "branch": branch,
            "skill_id": slug,
            "relative_path": rel_skill,
            "is_dirty": len(dirty_files) > 0,
            "dirty_files": dirty_files,
            "latest_version": latest_version or "1.0.0",
            "tags": tags,
            "commits": commits,
        }

    # Optional remote GitHub fallback when skill came from GitHub URL
    if github_url and github_url.startswith("https://github.com/"):
        m = re.match(r"^https://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", github_url)
        if m:
            import requests  # type: ignore

            owner, repo, branch, md_path = m.groups()
            folder_path = str(pathlib.PurePosixPath(md_path).parent)
            api_url = (
                f"https://api.github.com/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/commits"
                f"?sha={urllib.parse.quote(branch)}&path={urllib.parse.quote(folder_path)}&per_page={min(30, limit)}"
            )
            _validate_safe_https_url(api_url)
            r = requests.get(api_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "agent-skill-studio"}, timeout=15)
            commits = []
            if r.ok:
                for c in r.json():
                    cm = c.get("commit") or {}
                    au = cm.get("author") or {}
                    sha = str(c.get("sha") or "")
                    commits.append(
                        {
                            "sha": sha,
                            "short_sha": sha[:7],
                            "author": str(au.get("name") or ""),
                            "email": str(au.get("email") or ""),
                            "date": str(au.get("date") or ""),
                            "subject": str(cm.get("message") or "").splitlines()[0],
                            "tags": [],
                        }
                    )
            return {
                "mode": "github_remote",
                "repo_root": f"{owner}/{repo}",
                "branch": branch,
                "skill_id": slug,
                "relative_path": folder_path,
                "is_dirty": False,
                "dirty_files": [],
                "latest_version": "1.0.0",
                "tags": [],
                "commits": commits,
            }

    return {
        "mode": "untracked",
        "repo_root": "",
        "branch": "",
        "skill_id": slug,
        "relative_path": "",
        "is_dirty": False,
        "dirty_files": [],
        "latest_version": "1.0.0",
        "tags": [],
        "commits": [],
    }


def _read_skill_md_at_git_ref(repo_root: pathlib.Path, rel_skill: str, ref: str) -> str:
    if ref.upper() == "WORKTREE":
        fp = repo_root / rel_skill / "SKILL.md"
        return fp.read_text(encoding="utf-8", errors="replace") if fp.is_file() else ""
    safe_ref = _validate_git_ref(ref)
    proc = _run_git(repo_root, ["show", f"{safe_ref}:{rel_skill}/SKILL.md"])
    if proc.returncode != 0:
        return ""
    return proc.stdout


def analyze_semantic_change_impact(
    md_before: str,
    md_after: str,
    parse_fn: Callable[[str], tuple[dict[str, Any], str, bool]],
    compile_fn: Callable[[dict[str, Any], str], dict[str, Any]],
) -> dict[str, Any]:
    """Computes semantic governance impact (breaking changes, HITL regression, tools delta, SemVer recommendation)."""
    meta_a, body_a, _ = parse_fn(md_before) if md_before.strip() else ({}, "", False)
    meta_b, body_b, _ = parse_fn(md_after) if md_after.strip() else ({}, "", False)
    wf_a = compile_fn(meta_a, body_a) if md_before.strip() else {"tools": [], "subskills": [], "nodes": [], "stats": {"hitl_gates": 0, "steps": 0}, "dag": {"is_acyclic": True}}
    wf_b = compile_fn(meta_b, body_b) if md_after.strip() else {"tools": [], "subskills": [], "nodes": [], "stats": {"hitl_gates": 0, "steps": 0}, "dag": {"is_acyclic": True}}

    tools_a = set(wf_a.get("tools") or [])
    tools_b = set(wf_b.get("tools") or [])
    added_tools = sorted(tools_b - tools_a)
    removed_tools = sorted(tools_a - tools_b)

    sub_a = set(wf_a.get("subskills") or [])
    sub_b = set(wf_b.get("subskills") or [])
    added_subskills = sorted(sub_b - sub_a)
    removed_subskills = sorted(sub_a - sub_b)

    hitl_a = int((wf_a.get("stats") or {}).get("hitl_gates") or 0)
    hitl_b = int((wf_b.get("stats") or {}).get("hitl_gates") or 0)
    hitl_regression = hitl_b < hitl_a

    breaking: list[str] = []
    features: list[str] = []
    patches: list[str] = []

    if md_before.strip() and meta_a.get("name") and meta_b.get("name") and meta_a.get("name") != meta_b.get("name"):
        breaking.append(f"Skill identifier renamed: `{meta_a['name']}` -> `{meta_b['name']}`")
    if hitl_regression:
        breaking.append(f"CRITICAL HITL regression: Human-in-the-Loop gates dropped from {hitl_a} to {hitl_b}")
    if removed_tools:
        breaking.append(f"Removed bound tool(s): {', '.join(removed_tools)}")
    if removed_subskills:
        breaking.append(f"Removed delegated sub-skill(s): {', '.join(removed_subskills)}")
    if not (wf_b.get("dag") or {}).get("is_acyclic", True):
        breaking.append("Introduced a cycle into the workflow DAG")

    if added_tools:
        features.append(f"Added tool(s): {', '.join(added_tools)}")
    if added_subskills:
        features.append(f"Added delegated sub-skill(s): {', '.join(added_subskills)}")
    steps_a = int((wf_a.get("stats") or {}).get("steps") or 0)
    steps_b = int((wf_b.get("stats") or {}).get("steps") or 0)
    if steps_b != steps_a:
        features.append(f"Workflow step count changed ({steps_a} -> {steps_b})")
    if not breaking and not features and md_before.strip() != md_after.strip():
        patches.append("Documentation, metadata, or prompt wording refinement")

    if breaking:
        rec_bump = "MAJOR"
        risk_level = "HIGH" if not hitl_regression else "CRITICAL"
    elif features:
        rec_bump = "MINOR"
        risk_level = "MEDIUM"
    else:
        rec_bump = "PATCH"
        risk_level = "LOW"

    cur_ver = _extract_version_from_md(md_before) if md_before.strip() else _extract_version_from_md(md_after)
    return {
        "from_version": cur_ver,
        "recommended_bump": rec_bump,
        "recommended_next_version": _bump_semver(cur_ver, rec_bump),
        "risk_level": risk_level,
        "requires_four_eyes": bool(hitl_regression or breaking),
        "hitl_regression": hitl_regression,
        "hitl_before": hitl_a,
        "hitl_after": hitl_b,
        "added_tools": added_tools,
        "removed_tools": removed_tools,
        "added_subskills": added_subskills,
        "removed_subskills": removed_subskills,
        "breaking_changes": breaking,
        "feature_changes": features,
        "patch_changes": patches,
    }


def diff_git_skill_versions(
    skills_dir: pathlib.Path | str | None,
    slug: str,
    ref_a: str = "HEAD",
    ref_b: str = "WORKTREE",
    parse_fn: Callable[[str], tuple[dict[str, Any], str, bool]] | None = None,
    compile_fn: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Computes unified diff + semantic governance impact between two Git refs (or HEAD vs WORKTREE)."""
    if not slug or not KEBAB_RE.match(slug):
        raise ValueError(f"Invalid skill slug: '{slug}'")
    repo_root = find_git_repo_root(skills_dir)
    if repo_root is None or skills_dir is None:
        raise ValueError("Skills directory is not inside a Git repository.")
    rel_skill = (pathlib.Path(skills_dir).resolve() / slug).resolve().relative_to(repo_root).as_posix()

    md_a = _read_skill_md_at_git_ref(repo_root, rel_skill, ref_a)
    md_b = _read_skill_md_at_git_ref(repo_root, rel_skill, ref_b)
    diff_obj = build_unified_diff(md_a, md_b, label_a=f"{slug}@{ref_a}", label_b=f"{slug}@{ref_b}")

    impact: dict[str, Any] = {}
    if parse_fn is not None and compile_fn is not None:
        impact = analyze_semantic_change_impact(md_a, md_b, parse_fn, compile_fn)

    return {
        "skill_id": slug,
        "ref_a": ref_a,
        "ref_b": ref_b,
        "diff": diff_obj,
        "impact": impact,
    }


def release_git_skill_version(
    skills_dir: pathlib.Path | str,
    slug: str,
    bump: str = "auto",
    explicit_version: str = "",
    commit_message: str = "",
    author_name: str = "",
    author_email: str = "",
    create_tag: bool = True,
    parse_fn: Callable[[str], tuple[dict[str, Any], str, bool]] | None = None,
    compile_fn: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Stamps SemVer version in SKILL.md, commits skill bundle changes to Git, and creates annotated tag `skill/<slug>/vX.Y.Z`."""
    if not slug or not KEBAB_RE.match(slug):
        raise ValueError(f"Invalid skill slug: '{slug}'")
    repo_root = find_git_repo_root(skills_dir)
    if repo_root is None:
        raise ValueError("Skills directory is not inside a Git repository.")
    skill_dir = (pathlib.Path(skills_dir).resolve() / slug).resolve()
    skill_md_fp = skill_dir / "SKILL.md"
    if not skill_md_fp.is_file():
        raise ValueError(f"Skill `{slug}` does not have a `SKILL.md` in `{skills_dir}`.")

    # Prefer configured Git user.name / user.email when caller did not override them
    resolved_author_name = (author_name or "").strip()
    if not resolved_author_name:
        cfg_name = _run_git(repo_root, ["config", "user.name"])
        resolved_author_name = cfg_name.stdout.strip() if cfg_name.returncode == 0 and cfg_name.stdout.strip() else "Agent Skill Studio"
    resolved_author_email = (author_email or "").strip()
    if not resolved_author_email:
        cfg_email = _run_git(repo_root, ["config", "user.email"])
        resolved_author_email = cfg_email.stdout.strip() if cfg_email.returncode == 0 and cfg_email.stdout.strip() else "skillops@local"

    rel_skill = skill_dir.relative_to(repo_root).as_posix()
    md_head = _read_skill_md_at_git_ref(repo_root, rel_skill, "HEAD")
    md_cur = skill_md_fp.read_text(encoding="utf-8")

    impact = (
        analyze_semantic_change_impact(md_head, md_cur, parse_fn, compile_fn)
        if (parse_fn and compile_fn)
        else {"from_version": _extract_version_from_md(md_cur), "recommended_bump": "PATCH", "hitl_regression": False}
    )

    hist = get_git_skill_history(skills_dir, slug, limit=5)
    base_ver = hist.get("latest_version") or _extract_version_from_md(md_cur)
    resolved_bump = impact.get("recommended_bump", "PATCH") if (bump or "auto").lower() == "auto" else bump.upper()
    if explicit_version and explicit_version.strip():
        clean_v = explicit_version.strip().lstrip("v")
        if not SEMVER_RE.match(clean_v):
            raise ValueError(f"Invalid SemVer version: '{explicit_version}'")
        next_ver = clean_v
    else:
        next_ver = _bump_semver(base_ver, resolved_bump)

    # Stamp updated version into SKILL.md
    stamped_md = _stamp_version_in_md(md_cur, next_ver)
    skill_md_fp.write_text(stamped_md, encoding="utf-8")

    # Stage `<rel_skill>`
    add_proc = _run_git(repo_root, ["add", "--", rel_skill])
    if add_proc.returncode != 0:
        raise RuntimeError(f"git add failed: {add_proc.stderr.strip()}")

    prefix_type = "feat!" if resolved_bump == "MAJOR" else ("feat" if resolved_bump == "MINOR" else "fix")
    msg = (commit_message or f"{prefix_type}(skill/{slug}): release v{next_ver}").strip()

    cm_proc = _run_git(
        repo_root,
        [
            "-c",
            f"user.name={resolved_author_name}",
            "-c",
            f"user.email={resolved_author_email}",
            "commit",
            "--allow-empty",
            "-m",
            msg,
            "--",
            rel_skill,
        ],
    )
    if cm_proc.returncode != 0:
        raise RuntimeError(f"git commit failed: {(cm_proc.stderr or cm_proc.stdout).strip()}")

    sha_proc = _run_git(repo_root, ["rev-parse", "HEAD"])
    commit_sha = sha_proc.stdout.strip()

    tag_name = ""
    if create_tag:
        tag_name = f"skill/{slug}/v{next_ver}"
        t_proc = _run_git(
            repo_root,
            [
                "-c",
                f"user.name={resolved_author_name}",
                "-c",
                f"user.email={resolved_author_email}",
                "tag",
                "-a",
                tag_name,
                "-m",
                f"Release /{slug} v{next_ver}\n\n{msg}",
                commit_sha,
            ],
        )
        if t_proc.returncode != 0:
            raise RuntimeError(f"git tag `{tag_name}` failed: {t_proc.stderr.strip()}")

    return {
        "status": "released",
        "skill_id": slug,
        "from_version": base_ver,
        "version": next_ver,
        "bump_type": resolved_bump,
        "commit_sha": commit_sha,
        "short_sha": commit_sha[:7],
        "tag": tag_name,
        "commit_message": msg,
        "impact": impact,
    }


def rollback_git_skill_version(
    skills_dir: pathlib.Path | str,
    slug: str,
    target_ref: str,
) -> dict[str, Any]:
    """Restores a skill folder from a historical Git commit or SemVer tag into the working tree."""
    if not slug or not KEBAB_RE.match(slug):
        raise ValueError(f"Invalid skill slug: '{slug}'")
    safe_ref = _validate_git_ref(target_ref)
    repo_root = find_git_repo_root(skills_dir)
    if repo_root is None:
        raise ValueError("Skills directory is not inside a Git repository.")
    skill_dir = (pathlib.Path(skills_dir).resolve() / slug).resolve()
    rel_skill = skill_dir.relative_to(repo_root).as_posix()

    chk = _run_git(repo_root, ["rev-parse", "--verify", f"{safe_ref}^{{commit}}"])
    if chk.returncode != 0:
        raise ValueError(f"Git ref `{safe_ref}` not found in repository.")
    resolved_sha = chk.stdout.strip()

    co = _run_git(repo_root, ["checkout", resolved_sha, "--", rel_skill])
    if co.returncode != 0:
        raise RuntimeError(f"git checkout rollback failed: {co.stderr.strip()}")

    restored_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace") if (skill_dir / "SKILL.md").is_file() else ""
    return {
        "status": "rolled_back",
        "skill_id": slug,
        "target_ref": safe_ref,
        "resolved_sha": resolved_sha,
        "short_sha": resolved_sha[:7],
        "restored_version": _extract_version_from_md(restored_md),
    }


def generate_git_skill_changelog(
    skills_dir: pathlib.Path | str | None,
    slug: str,
    limit: int = 30,
    github_url: str = "",
) -> str:
    """Generates a clean Markdown CHANGELOG for a skill from its Git history and SemVer tags."""
    hist = get_git_skill_history(skills_dir, slug, limit=limit, github_url=github_url)
    lines = [
        f"# Changelog — `/{slug}`",
        "",
        f"- **Repository**: `{hist.get('repo_root') or 'local'}` (`{hist.get('branch') or 'n/a'}`)",
        f"- **Latest Version**: `v{hist.get('latest_version') or '1.0.0'}`",
        f"- **Tracked Commits**: {len(hist.get('commits') or [])}",
        "",
    ]
    commits = hist.get("commits") or []
    if not commits:
        lines.append("_No Git commits recorded for this skill yet._")
        return "\n".join(lines) + "\n"

    for c in commits:
        tag_str = " ".join(f"`{t}`" for t in (c.get("tags") or []))
        dt = str(c.get("date") or "")[:10]
        tag_prefix = f" {tag_str}" if tag_str else ""
        lines.append(f"- **`{c['short_sha']}`** ({dt}){tag_prefix} — {c['subject']} _(by {c['author']})_")
    return "\n".join(lines) + "\n"
