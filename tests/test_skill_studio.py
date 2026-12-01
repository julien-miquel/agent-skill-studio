"""Hermetic unit tests for Agent Skill Studio."""

from __future__ import annotations

import base64
import http.client
import importlib.util
import io
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
APP_PATH = REPO_ROOT / "app" / "app.py"

spec = importlib.util.spec_from_file_location("agent_skill_studio_app", APP_PATH)
assert spec and spec.loader
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class AgentSkillStudioTest(unittest.TestCase):
    def test_examples_pass_compliance_and_preserve_if_else_and_dag(self) -> None:
        examples_dir = REPO_ROOT / "examples"
        catalog = app.load_skills_from_directory(examples_dir)
        self.assertEqual(
            [s["id"] for s in catalog],
            ["enterprise-dag-orchestrator", "fx-reconciliation", "monthly-ebit-flash-close"],
        )

        # 1. Flagship Acyclic DAG orchestrator: Fan-Out x3 -> Fan-In ALL -> IF/ELSE -> HITL + Guardrail
        orch = next(s for s in catalog if s["id"] == "enterprise-dag-orchestrator")
        self.assertTrue(all(c["status"] == "PASS" for c in orch["compliance"]), msg=orch["compliance"])
        self.assertTrue(orch["workflow"]["dag"]["is_acyclic"])
        self.assertEqual(orch["workflow"]["dag"]["max_parallelism"], 3)
        self.assertIn("SPLIT1", orch["workflow"]["dag"]["fan_out_nodes"])
        self.assertIn("JOIN1", orch["workflow"]["dag"]["fan_in_nodes"])
        self.assertEqual(orch["workflow"]["subskills"], ["fx-reconciliation"])

        # 2. Monthly EBIT Flash Close preserves English IF/ELSE branches cleanly
        ebit = next(s for s in catalog if s["id"] == "monthly-ebit-flash-close")
        self.assertTrue(all(c["status"] == "PASS" for c in ebit["compliance"]), msg=ebit["compliance"])
        self.assertIn("bigquery_execute_sql_readonly", ebit["workflow"]["tools"])
        self.assertIn("create_connected_sheet", ebit["workflow"]["tools"])
        self.assertIn("gmail_create_draft", ebit["workflow"]["tools"])
        self.assertTrue(any("scripts/compute_variance.py" in t for t in ebit["workflow"]["tools"]))
        self.assertEqual(ebit["workflow"]["subskills"], ["fx-reconciliation"])

        yes_nodes = [n for n in ebit["workflow"]["nodes"] if n.get("branch") == "YES"]
        else_nodes = [n for n in ebit["workflow"]["nodes"] if n.get("branch") == "ELSE"]
        self.assertEqual(len(yes_nodes), 2)
        self.assertEqual(len(else_nodes), 1)
        self.assertIn("WITHIN_TOLERANCE", else_nodes[0]["label"])

        # 3. FX Reconciliation passes 100% compliance
        fx = next(s for s in catalog if s["id"] == "fx-reconciliation")
        self.assertTrue(all(c["status"] == "PASS" for c in fx["compliance"]), msg=fx["compliance"])
        fx_yes = [n for n in fx["workflow"]["nodes"] if n.get("branch") == "YES"]
        fx_else = [n for n in fx["workflow"]["nodes"] if n.get("branch") == "ELSE"]
        self.assertEqual(len(fx_yes), 1)
        self.assertEqual(len(fx_else), 1)

        # 4. Dependency graph links both orchestrator & monthly-ebit-flash-close -> fx-reconciliation
        graph = app.build_dependency_graph(catalog)
        edge_pairs = {(e["source"], e["target"], e["external"]) for e in graph["edges"]}
        self.assertIn(("enterprise-dag-orchestrator", "fx-reconciliation", False), edge_pairs)
        self.assertIn(("monthly-ebit-flash-close", "fx-reconciliation", False), edge_pairs)

    def test_bilingual_french_si_sinon_and_unquoted_colon_still_parse(self) -> None:
        raw = (
            "---\n"
            "name: bilingual-sample-skill\n"
            "description: Synthétise un corpus client. Déclencheurs : « diagnostic », « risques ».\n"
            "---\n\n"
            "## Étapes\n"
            "1. Appeler `match_atomic_agents_and_references` puis passer la main au skill `deal-cockpit-skill`.\n"
            "- **Si** l'écart dépasse 3 % :\n"
            "  1. Demander une validation humaine explicite.\n"
            "- **Sinon** :\n"
            "  1. Publier les taux normalisés.\n"
        )
        meta, body, has_fm = app.parse_frontmatter(raw)
        self.assertTrue(has_fm)
        self.assertEqual(meta["name"], "bilingual-sample-skill")
        wf = app.compile_skill_workflow(meta, body)
        self.assertIn("match_atomic_agents_and_references", wf["tools"])
        self.assertIn("deal-cockpit-skill", wf["subskills"])
        yes_nodes = [n for n in wf["nodes"] if n.get("branch") == "YES"]
        else_nodes = [n for n in wf["nodes"] if n.get("branch") == "ELSE"]
        self.assertEqual(len(yes_nodes), 1)
        self.assertEqual(len(else_nodes), 1)

    def test_guardrail_not_misclassified_as_hitl(self) -> None:
        raw = (
            "---\n"
            "name: sap-guardrail-test\n"
            "description: Ensures negative prohibition rules stay guardrails instead of HITL gates.\n"
            "---\n\n"
            "## Rules\n"
            "1. Never expose internal approval tokens (`HITL-...`) to end users.\n"
            "2. Pause for explicit Human-in-the-Loop approval before writing to SAP.\n"
        )
        meta, body, has_fm = app.parse_frontmatter(raw)
        self.assertTrue(has_fm)
        wf = app.compile_skill_workflow(meta, body)
        kinds = [n["kind"] for n in wf["nodes"]]
        self.assertEqual(kinds, ["trigger", "guardrail", "hitl"])

    def test_zero_cdn_portal_ui_popovers_and_valid_js_syntax(self) -> None:
        catalog = app.load_skills_from_directory(REPO_ROOT / "examples")
        rendered = app.render_portal_html(
            catalog,
            title="Skill Studio",
            writable=True,
            iap_user="alice@example.com",
        )
        self.assertIn('<html lang="en">', rendered)
        self.assertNotIn("<script src=", rendered.lower())
        self.assertNotIn("https://cdn.", rendered.lower())
        self.assertIn('"project": ""', rendered)
        self.assertIn("Agent Registry", rendered)
        self.assertIn("Connect Skill Sources", rendered)
        self.assertIn("alice@example.com", rendered)

        # Theme, accessibility, popover, dialog, and client-side engine checks
        self.assertIn('<meta name="color-scheme" content="light dark">', rendered)
        self.assertIn("overscroll-behavior: contain", rendered)
        self.assertIn("overflow: hidden;", rendered)
        self.assertIn('popover="auto"', rendered)
        self.assertIn('popovertarget="menu-add-sources"', rendered)
        self.assertIn('popovertarget="menu-skill-actions"', rendered)
        self.assertIn('class="meta-disclosure"', rendered)
        self.assertIn('class="policy-disclosure"', rendered)
        self.assertIn('id="btn-toggle-sidebar"', rendered)
        self.assertIn('id="btn-toggle-filters"', rendered)
        self.assertIn('<dialog id="dlg-new-skill" closedby="any"', rendered)
        self.assertIn('<dialog id="dlg-sources" closedby="any"', rendered)
        self.assertIn('<dialog id="dlg-publish" closedby="any"', rendered)
        self.assertIn("closedBy' in HTMLDialogElement.prototype", rendered)
        self.assertIn(":is(:user-invalid, .user-invalid-fallback)", rendered)
        self.assertIn("aria-live', 'polite'", rendered)
        self.assertIn("Clipboard copy denied by browser", rendered)
        self.assertIn("function validateDagAcyclicJS(", rendered)
        self.assertIn("function compileMermaidSourceJS(", rendered)
        self.assertIn("function renderCompiledMermaidSVG(", rendered)
        self.assertIn("function buildZipBlob(", rendered)
        self.assertIn("function startSimulation(", rendered)
        self.assertIn("function addEdgeWithCycleGuard(", rendered)
        self.assertIn("function discoverGcpSources(", rendered)
        self.assertIn('min="10" max="200"', rendered)
        self.assertIn("sidebar-subfilters", rendered)
        self.assertIn("emilkowalski/skills/tree/main/skills", rendered)

        if shutil.which("node"):
            scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", rendered)
            self.assertGreaterEqual(len(scripts), 2)
            for idx, js_src in enumerate(scripts):
                proc = subprocess.run(
                    ["node", "--input-type=commonjs", "--check"],
                    input=js_src,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=f"Script #{idx} syntax error: {proc.stderr}")

    def test_zip_ingestion_and_lowercase_filename_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            zpath = tmp_path / "legacy-skill.zip"
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(
                    "skill.md",
                    "---\nname: legacy-skill\ndescription: Archive with lowercase filename.\n---\n\n## Steps\n1. Verify inputs.\n",
                )
            catalog = app.load_skills_from_directory(tmp_path)
            self.assertEqual(len(catalog), 1)
            statuses = [c["status"] for c in catalog[0]["compliance"]]
            self.assertIn("WARN", statuses)
            self.assertNotIn("FAIL", statuses)

    def test_comparison_operators_survive_in_labels_and_mermaid(self) -> None:
        raw = (
            "---\n"
            "name: operator-label-test\n"
            "description: Verifies comparison operators remain readable.\n"
            "---\n\n"
            "## Checks\n"
            "1. Stale rate (> 24 h): alert the controller.\n"
            "2. Minor variance (< 1 %): continue.\n"
        )
        meta, body, has_fm = app.parse_frontmatter(raw)
        self.assertTrue(has_fm)
        wf = app.compile_skill_workflow(meta, body)
        labels = [n["label"] for n in wf["nodes"]]
        self.assertTrue(any("(> 24 h)" in lb for lb in labels))
        self.assertTrue(any("(< 1 %)" in lb for lb in labels))
        self.assertIn("(> 24 h)", wf["mermaid"])
        self.assertIn("(#lt; 1 %)", wf["mermaid"])
        self.assertNotIn("(< 1 %)", wf["mermaid"])

    def test_dag_cycle_detection_blocks_self_loop_and_multihop_cycles(self) -> None:
        nodes_self = [{"id": "TRIG", "kind": "trigger"}, {"id": "S1", "kind": "step"}]
        edges_self = [{"from": "TRIG", "to": "S1", "label": ""}, {"from": "S1", "to": "S1", "label": ""}]
        res_self = app.validate_dag_acyclic(nodes_self, edges_self)
        self.assertFalse(res_self["is_acyclic"])
        self.assertIn(["S1", "S1"], res_self["cycles"])

        nodes_3 = [
            {"id": "TRIG", "kind": "trigger"},
            {"id": "S1", "kind": "step"},
            {"id": "S2", "kind": "tool"},
            {"id": "S3", "kind": "merge"},
        ]
        edges_3 = [
            {"from": "TRIG", "to": "S1", "label": ""},
            {"from": "S1", "to": "S2", "label": ""},
            {"from": "S2", "to": "S3", "label": ""},
            {"from": "S3", "to": "S1", "label": ""},
        ]
        res_3 = app.validate_dag_acyclic(nodes_3, edges_3)
        self.assertFalse(res_3["is_acyclic"])
        self.assertTrue(len(res_3["cycles"]) >= 1)
        self.assertEqual(res_3["cycles"][0][0], res_3["cycles"][0][-1])

        with self.assertRaises(ValueError):
            app.serialize_workflow_to_skill_md(
                {"name": "cyclic-demo", "description": "Test cycle", "nodes": nodes_3, "edges": edges_3}
            )

        cyclic_md = (
            "---\n"
            "name: cyclic-hand-skill\n"
            'description: "Cycle audit test"\n'
            "---\n\n"
            "## 1. Loop\n"
            "- **[S1]** `(type: step | after: TRIG, S2)` Step 1\n"
            "- **[S2]** `(type: step | after: S1)` Step 2\n"
        )
        meta, body, has_fm = app.parse_frontmatter(cyclic_md)
        wf = app.compile_skill_workflow(meta, body)
        self.assertFalse(wf["dag"]["is_acyclic"])
        checks = app.validate_agent_registry_compliance(
            "cyclic-hand-skill", "SKILL.md", cyclic_md, meta, has_fm, len(cyclic_md), len(cyclic_md), 1, workflow=wf
        )
        self.assertTrue(any(c["status"] == "FAIL" and "cyclic" in c["rule"].lower() for c in checks))

    def test_dag_fan_out_fan_in_waves_and_lossless_english_roundtrip(self) -> None:
        payload = {
            "name": "multi-source-dag-workflow",
            "description": "Orchestrates 3 parallel branches (BigQuery, sub-skill, script), Fan-In merge, and CFO approval gate.",
            "license": "Apache-2.0",
            "trigger_type": "schedule",
            "trigger_schedule": "0 7 * * 1-5",
            "input_variables": ["closing_period (string, required)"],
            "allowed_tools": ["bigquery_execute_sql_readonly", "gmail_create_draft"],
            "nodes": [
                {"id": "TRIG", "kind": "trigger", "phase": "Trigger", "label": "/multi-source-dag-workflow", "detail": "Trigger"},
                {"id": "SPLIT1", "kind": "parallel", "phase": "1. Fan-Out", "label": "Start 3 parallel branches", "detail": "Start 3 parallel branches."},
                {"id": "S2", "kind": "tool", "phase": "1. Fan-Out", "label": "Extract BigQuery ledger", "detail": "Call `bigquery_execute_sql_readonly` on `vw_ebit`.\nFilter by `{{closing_period}}`.", "tools": ["bigquery_execute_sql_readonly"], "output_var": "bq_df"},
                {"id": "S3", "kind": "subskill", "phase": "1. Fan-Out", "label": "Normalize FX via @fx-reconciliation", "detail": "Delegate to `@fx-reconciliation`.", "subskills": ["fx-reconciliation"], "output_var": "fx_df"},
                {"id": "S4", "kind": "tool", "phase": "1. Fan-Out", "label": "Local policy script audit", "detail": "Run `python3 scripts/check_rules.py`.", "tools": ["python3 scripts/check_rules.py"], "output_var": "rules_ok"},
                {"id": "JOIN1", "kind": "merge", "phase": "2. Fan-In", "label": "Consolidate all 3 streams", "detail": "Merge `bq_df`, `fx_df`, and `rules_ok`.", "join_policy": "all", "output_var": "summary"},
                {"id": "COND1", "kind": "branch", "phase": "2. Fan-In", "label": "IF variance > 5% ?", "detail": "IF variance > 5% ?"},
                {"id": "HITL1", "kind": "hitl", "phase": "3. Action", "label": "CFO human approval", "detail": "Pause for explicit CFO human approval."},
                {"id": "S8", "kind": "tool", "phase": "3. Action", "label": "Gmail draft", "detail": "Call `gmail_create_draft`.", "tools": ["gmail_create_draft"]},
                {"id": "END1", "kind": "stop", "phase": "3. Action", "label": "Finalize close package", "detail": "Finalize close package and archive."},
            ],
            "edges": [
                {"from": "TRIG", "to": "SPLIT1", "label": ""},
                {"from": "SPLIT1", "to": "S2", "label": ""},
                {"from": "SPLIT1", "to": "S3", "label": ""},
                {"from": "SPLIT1", "to": "S4", "label": ""},
                {"from": "S2", "to": "JOIN1", "label": ""},
                {"from": "S3", "to": "JOIN1", "label": ""},
                {"from": "S4", "to": "JOIN1", "label": ""},
                {"from": "JOIN1", "to": "COND1", "label": ""},
                {"from": "COND1", "to": "HITL1", "label": "YES"},
                {"from": "COND1", "to": "S8", "label": "ELSE"},
                {"from": "HITL1", "to": "END1", "label": ""},
                {"from": "S8", "to": "END1", "label": ""},
            ],
        }

        md_text = app.serialize_workflow_to_skill_md(payload)
        self.assertIn("after: SPLIT1", md_text)
        self.assertIn("output: bq_df", md_text)
        self.assertIn("join: all", md_text)

        meta, body, has_fm = app.parse_frontmatter(md_text)
        self.assertTrue(has_fm)
        wf = app.compile_skill_workflow(meta, body)
        dag = wf["dag"]
        self.assertTrue(dag["is_acyclic"])
        self.assertEqual(dag["max_parallelism"], 3)
        self.assertEqual(set(dag["waves"][2]), {"S2", "S3", "S4"})
        self.assertEqual(dag["waves"][3], ["JOIN1"])
        orig_edge_set = {(e["from"], e["to"], e["label"]) for e in payload["edges"]}
        parsed_edge_set = {(e["from"], e["to"], e["label"]) for e in wf["edges"]}
        self.assertEqual(parsed_edge_set, orig_edge_set)

        checks = app.validate_agent_registry_compliance(
            "multi-source-dag-workflow", "SKILL.md", md_text, meta, has_fm, len(md_text.encode()), len(md_text.encode()), 1, workflow=wf
        )
        self.assertTrue(all(c["status"] == "PASS" for c in checks), msg=checks)

    def test_studio_crud_multi_source_upload_iap_and_ssrf_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = pathlib.Path(tmp)
            app.PortalHandler.skills_dir = tmp_dir
            app.PortalHandler.writable = True
            app.PortalHandler.source_mode = "local"
            app.PortalHandler.catalog = app.load_skills_from_directory(tmp_dir)
            app.PortalHandler.portal_title = "Studio CRUD Test"

            server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.PortalHandler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def req(method: str, path: str, body: dict | None = None, extra_headers: dict[str, str] | None = None) -> tuple[int, bytes]:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    headers = {"Content-Type": "application/json"} if body is not None else {}
                    if extra_headers:
                        headers.update(extra_headers)
                    payload = json.dumps(body).encode("utf-8") if body is not None else None
                    conn.request(method, path, body=payload, headers=headers)
                    resp = conn.getresponse()
                    data = resp.read()
                    conn.close()
                    return resp.status, data

                # 1. Capabilities + IAP header extraction
                st, raw = req("GET", "/api/capabilities", extra_headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:alice@example.com"})
                self.assertEqual(st, 200)
                caps = json.loads(raw)
                self.assertTrue(caps["writable"])
                self.assertEqual(caps["iap_user"], "alice@example.com")
                self.assertIn("agent_registry", caps["connectors"])
                self.assertIn("skills_store", caps["connectors"])

                # 2. Validate DAG rejects cycle with 422
                st, raw = req(
                    "POST",
                    "/api/validate-dag",
                    {
                        "name": "bad-dag",
                        "description": "Cyclic test",
                        "nodes": [{"id": "TRIG", "kind": "trigger"}, {"id": "A", "kind": "step"}, {"id": "B", "kind": "step"}],
                        "edges": [
                            {"from": "TRIG", "to": "A", "label": ""},
                            {"from": "A", "to": "B", "label": ""},
                            {"from": "B", "to": "A", "label": ""},
                        ],
                    },
                )
                self.assertEqual(st, 422)
                self.assertFalse(json.loads(raw)["dag"]["is_acyclic"])

                # 3. Create valid parallel DAG skill
                create_payload = {
                    "name": "studio-dag-alpha",
                    "description": "Created from visual DAG Studio.",
                    "nodes": [
                        {"id": "TRIG", "kind": "trigger", "phase": "Trigger", "label": "/studio-dag-alpha", "detail": "Start"},
                        {"id": "P1", "kind": "parallel", "phase": "1. Parallel", "label": "Fan-Out", "detail": "Split"},
                        {"id": "A1", "kind": "tool", "phase": "1. Parallel", "label": "Branch A", "detail": "Call `bigquery_execute_sql_readonly`.", "tools": ["bigquery_execute_sql_readonly"]},
                        {"id": "A2", "kind": "step", "phase": "1. Parallel", "label": "Branch B", "detail": "Analyze text"},
                        {"id": "M1", "kind": "merge", "phase": "2. Merge", "label": "Merge A+B", "detail": "Combine A and B", "join_policy": "all"},
                    ],
                    "edges": [
                        {"from": "TRIG", "to": "P1", "label": ""},
                        {"from": "P1", "to": "A1", "label": ""},
                        {"from": "P1", "to": "A2", "label": ""},
                        {"from": "A1", "to": "M1", "label": ""},
                        {"from": "A2", "to": "M1", "label": ""},
                    ],
                    "extra_files": [{"path": "scripts/helper.py", "content": "print('ok')\n"}],
                }
                st, raw = req("POST", "/api/skills", create_payload)
                self.assertEqual(st, 201, msg=raw)
                created = json.loads(raw)["skill"]
                self.assertEqual(created["id"], "studio-dag-alpha")

                # 4. Upload .zip via POST /api/import/upload
                zbytes = app.build_skill_zip_bytes(
                    "uploaded-dag",
                    "---\nname: uploaded-dag\ndescription: Uploaded ZIP DAG skill.\n---\n\n## 1. Run\n- **[S1]** `(type: tool | after: TRIG)` Call `bigquery_execute_sql_readonly`.\n",
                )
                st, raw = req("POST", "/api/import/upload", {"filename": "uploaded-dag.zip", "zip_base64": base64.b64encode(zbytes).decode("ascii")})
                self.assertEqual(st, 200, msg=raw)
                up = json.loads(raw)
                self.assertEqual(up["count"], 1)
                self.assertEqual(up["skills"][0]["source_type"], "upload")
                self.assertEqual(up["skills"][0]["id"], "uploaded-dag")

                # 5. Upload multi-file folder bundle
                st, raw = req(
                    "POST",
                    "/api/import/upload",
                    {
                        "filename": "folder",
                        "files": [
                            {"path": "my-skills/folder-dag/SKILL.md", "content": "---\nname: folder-dag\ndescription: From browser folder picker.\n---\n\n## 1. Step\n1. Run check.\n"},
                            {"path": "my-skills/folder-dag/scripts/run.py", "content": "print(1)\n"},
                        ],
                    },
                )
                self.assertEqual(st, 200, msg=raw)
                self.assertEqual(json.loads(raw)["skills"][0]["id"], "folder-dag")

                # 6. Connect local source dynamically via POST /api/sources/connect
                st, raw = req("POST", "/api/sources/connect", {"source": "local", "skills_dir": str(REPO_ROOT / "examples")})
                self.assertEqual(st, 200, msg=raw)
                conn_data = json.loads(raw)
                self.assertEqual(len(conn_data["skills"]), 3)

                # 7. SSRF protection rejects metadata IP & non-HTTPS URLs on /api/import/url
                st, _ = req("POST", "/api/import/url", {"url": "http://169.254.169.254/computeMetadata/v1/"})
                self.assertEqual(st, 400)
                st, _ = req("POST", "/api/import/url", {"url": "https://localhost/SKILL.md"})
                self.assertEqual(st, 400)

                # 8. On-the-fly ZIP export endpoint
                st, zout = req("POST", "/api/export-zip", {"name": "on-the-fly-dag", "full_skill_md": "---\nname: on-the-fly-dag\ndescription: Test.\n---\n\n## 1. Step\n1. Ok.\n"})
                self.assertEqual(st, 200)
                with zipfile.ZipFile(io.BytesIO(zout), "r") as zf:
                    self.assertIn("on-the-fly-dag/SKILL.md", zf.namelist())

                # 8b. Cloud publish endpoint blocks cyclic DAG with 422 before hitting GCP
                st, raw = req(
                    "POST",
                    "/api/sources/publish",
                    {
                        "target": "agent_registry",
                        "project": "demo-project",
                        "location": "global",
                        "name": "bad-publish-dag",
                        "description": "Cyclic test",
                        "nodes": [{"id": "TRIG", "kind": "trigger"}, {"id": "A", "kind": "step"}, {"id": "B", "kind": "step"}],
                        "edges": [
                            {"from": "TRIG", "to": "A", "label": ""},
                            {"from": "A", "to": "B", "label": ""},
                            {"from": "B", "to": "A", "label": ""},
                        ],
                    },
                )
                self.assertEqual(st, 422)
                self.assertIn("cycle", json.loads(raw)["error"].lower())

                # 9. Delete cleanup
                st, _ = req("DELETE", "/api/skill/studio-dag-alpha")
                self.assertEqual(st, 200)
            finally:
                server.shutdown()
                server.server_close()
                app.PortalHandler.writable = False
                app.PortalHandler.skills_dir = None

    def test_connectors_regional_routing_github_normalization_and_categories(self) -> None:
        import connectors

        self.assertEqual(connectors._discovery_engine_base("global"), "https://discoveryengine.googleapis.com/v1alpha")
        self.assertEqual(connectors._discovery_engine_base("eu"), "https://eu-discoveryengine.googleapis.com/v1alpha")
        self.assertEqual(connectors._discovery_engine_base("europe-west9"), "https://eu-discoveryengine.googleapis.com/v1alpha")
        self.assertEqual(connectors._discovery_engine_base("us"), "https://us-discoveryengine.googleapis.com/v1alpha")
        self.assertEqual(connectors._discovery_engine_base("us-central1"), "https://us-discoveryengine.googleapis.com/v1alpha")

        _, gh_tree = connectors._normalize_github_url("https://github.com/emilkowalski/skills/tree/main/skills")
        self.assertEqual(gh_tree, {"owner": "emilkowalski", "repo": "skills", "branch": "main", "path": "skills"})

        _, gh_root = connectors._normalize_github_url("https://github.com/emilkowalski/skills")
        self.assertEqual(gh_root, {"owner": "emilkowalski", "repo": "skills", "branch": "", "path": ""})

        self.assertEqual(connectors.classify_skill_category("animate-expo", "Animate Expo", "Spring animations for mobile UI"), "design-ui")
        self.assertEqual(connectors.classify_skill_category("monthly-ebit-flash-close", "EBIT", "BigQuery ledger", ["bigquery_execute_sql_readonly"]), "bigquery")
        self.assertEqual(connectors.classify_skill_category("fx-reconciliation", "FX", "Foreign exchange closing"), "finance")

    def test_subskill_extraction_excludes_css_at_rules_and_npm_scopes(self) -> None:
        css_and_ts_step = (
            "Respect `@media (prefers-reduced-motion: reduce)` and avoid `@keyframes` jitter. "
            "Use `@starting-style`, `@property`, `@layer`, and import `@base-ui/react` or `@radix-ui/dialog`. "
            "Annotate Swift with `@MainActor`, `@Observable`, `@Sendable`, `@State`, `@available(iOS 17, *)`. "
            "Contact user@example.com or delegate to `@fx-reconciliation`, `@choreograph`, and `audit-helper/SKILL.md`."
        )
        _, subskills = app.extract_tools_and_subskills(css_and_ts_step, set())
        self.assertEqual(subskills, ["fx-reconciliation", "choreograph", "audit-helper"])

    def test_sprawl_four_pillar_detection_and_known_tools_allowlist(self) -> None:
        import sprawl_engine

        clean_catalog = app.load_skills_from_directory(REPO_ROOT / "examples")
        clean_report = sprawl_engine.analyze_catalog_sprawl(clean_catalog)
        self.assertEqual(clean_report["health_score"], 100)
        self.assertEqual(clean_report["grade"], "A")

        sprawl_catalog = clean_catalog + app.build_sprawl_demo_pack_skills()
        report = sprawl_engine.analyze_catalog_sprawl(
            sprawl_catalog,
            known_tools=["bigquery_execute_sql_readonly", "create_connected_sheet", "gmail_create_draft"],
            stale_days=90,
        )
        sm = report["summary"]
        self.assertLess(report["health_score"], 50)
        self.assertGreaterEqual(sm["overlap_pairs"], 2)
        self.assertGreaterEqual(sm["critical_overlaps"], 2)
        self.assertEqual(sm["drift_groups"], 1)
        self.assertTrue(report["drift_groups"][0]["hitl_regression"])
        self.assertGreaterEqual(sm["structural_drifts"], 3)
        self.assertGreaterEqual(sm["unowned_skills"], 3)
        self.assertGreaterEqual(sm["stale_skills"], 2)
        self.assertEqual(sm["tool_disconnected"], 1)
        self.assertGreaterEqual(sm["unguarded_mutations"], 2)

        inv_sig = report["per_skill"]["invoice-anomaly-triage"]
        self.assertIn("scripts/detect_duplicates.py", inv_sig["missing_scripts"])
        self.assertIn("sap-erp-poster", inv_sig["broken_subskills"])
        self.assertIn("bigquery_execute_sql_readonly", inv_sig["undeclared_invoked_tools"])
        self.assertIn("stripe_refund_charge", inv_sig["unused_declared_tools"])
        self.assertIn("stripe_refund_charge", inv_sig["unregistered_tools"])

        md_report = sprawl_engine.render_sprawl_report_markdown(report)
        self.assertIn("# Skill Sprawl Governance Audit Report", md_report)
        self.assertIn("ebit-close-legacy", md_report)

    def test_sprawl_prompt_routing_collision_and_remediations_fix_sprawl(self) -> None:
        import sprawl_engine

        catalog = app.load_skills_from_directory(REPO_ROOT / "examples") + app.build_sprawl_demo_pack_skills()
        by_id = {s["id"]: s for s in catalog}

        before = sprawl_engine.simulate_prompt_routing(catalog, "monthly flash sales ebit close bigquery ledger")
        self.assertEqual(before["routing_status"], "AMBIGUOUS_COLLISION")
        top2 = {before["candidates"][0]["name"], before["candidates"][1]["name"]}
        self.assertEqual(top2, {"ebit-close-legacy", "monthly-ebit-flash-close"})

        dis = sprawl_engine.remediate_skill_markdown(
            by_id["monthly-ebit-flash-close"],
            "add_disambiguation",
            peer_skill=by_id["ebit-close-legacy"],
        )
        self.assertIn("Do NOT use", dis["full_skill_md"])
        self.assertIn("## Routing Boundaries", dis["full_skill_md"])

        merged = sprawl_engine.remediate_skill_markdown(
            by_id["monthly-ebit-flash-close"],
            "merge_skills",
            peer_skill=by_id["ebit-close-legacy"],
        )
        self.assertIn("deprecated_peer_md", merged)
        m_meta, _, _ = app.parse_frontmatter(merged["full_skill_md"])
        p_meta, _, _ = app.parse_frontmatter(merged["deprecated_peer_md"])
        self.assertEqual(m_meta["metadata"]["version"], "1.3.0")
        self.assertEqual(p_meta["metadata"]["lifecycle"], "deprecated")
        self.assertEqual(p_meta["metadata"]["superseded_by"], "monthly-ebit-flash-close")

        def _recompile(orig: dict, raw_md: str) -> dict:
            b = raw_md.encode("utf-8")
            return app._build_skill_record(
                slug=orig["id"],
                urn=orig["urn"],
                scan_state="REMEDIATED",
                skill_filename="SKILL.md",
                raw=raw_md,
                files_inv=[{"path": "SKILL.md", "size_bytes": len(b)}],
                total_b=len(b),
                max_b=len(b),
                max_depth=1,
            )

        updated_catalog = [
            _recompile(s, merged["full_skill_md"]) if s["id"] == "monthly-ebit-flash-close"
            else _recompile(s, merged["deprecated_peer_md"]) if s["id"] == "ebit-close-legacy"
            else s
            for s in catalog
        ]
        after = sprawl_engine.simulate_prompt_routing(updated_catalog, "monthly flash sales ebit close bigquery ledger")
        self.assertEqual(after["routing_status"], "CLEAR_WINNER")
        self.assertEqual(after["candidates"][0]["name"], "monthly-ebit-flash-close")

        synced = sprawl_engine.remediate_skill_markdown(by_id["invoice-anomaly-triage"], "sync_allowed_tools")
        s_meta, _, _ = app.parse_frontmatter(synced["full_skill_md"])
        self.assertEqual(s_meta["allowed-tools"], ["bigquery_execute_sql_readonly"])

        owned = sprawl_engine.remediate_skill_markdown(
            by_id["q3-pipeline-auto-updater"],
            "assign_owner",
            params={"owner": "revops@acme.io", "team": "revops", "version": "1.1.0"},
        )
        o_meta, _, _ = app.parse_frontmatter(owned["full_skill_md"])
        self.assertEqual(o_meta["metadata"]["owner"], "revops@acme.io")
        self.assertEqual(o_meta["metadata"]["team"], "revops")

        bound = sprawl_engine.remediate_skill_markdown(
            by_id["executive-memo-style-guide"],
            "bind_tool_stub",
            params={"tool_name": "gmail_create_draft"},
        )
        b_rec = _recompile(by_id["executive-memo-style-guide"], bound["full_skill_md"])
        b_rep = sprawl_engine.analyze_catalog_sprawl([b_rec])
        self.assertFalse(b_rep["per_skill"]["executive-memo-style-guide"]["is_tool_disconnected"])

    def test_sprawl_http_endpoints_and_cli_gate(self) -> None:
        catalog = app.load_skills_from_directory(REPO_ROOT / "examples")
        app.PortalHandler.catalog = catalog
        app.PortalHandler.writable = False
        app.PortalHandler.skills_dir = None
        server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.PortalHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        def req(method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
            if data is not None:
                r.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(r, timeout=5) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as err:
                return err.code, err.read()

        try:
            st, raw = req("GET", "/api/sprawl")
            self.assertEqual(st, 200)
            self.assertEqual(json.loads(raw)["health_score"], 100)

            st, raw_md = req("GET", "/api/sprawl?format=md")
            self.assertEqual(st, 200)
            self.assertIn(b"# Skill Sprawl Governance Audit Report", raw_md)

            st, raw_demo = req("GET", "/api/sprawl/demo-pack")
            self.assertEqual(st, 200)
            demo_skills = json.loads(raw_demo)["skills"]
            self.assertEqual(len(demo_skills), 5)

            combined = catalog + demo_skills
            st, raw_an = req("POST", "/api/sprawl/analyze", {"skills": combined, "stale_days": 90})
            self.assertEqual(st, 200)
            self.assertLess(json.loads(raw_an)["health_score"], 50)

            st, raw_rt = req(
                "POST",
                "/api/sprawl/route-test",
                {"skills": combined, "prompt": "monthly flash sales ebit close bigquery ledger"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(json.loads(raw_rt)["routing_status"], "AMBIGUOUS_COLLISION")

            st, raw_rem = req(
                "POST",
                "/api/sprawl/remediate",
                {
                    "skill": demo_skills[2],
                    "action": "assign_owner",
                    "params": {"owner": "ops-lead@acme.io", "team": "revops"},
                },
            )
            self.assertEqual(st, 200, msg=raw_rem)
            self.assertEqual(json.loads(raw_rem)["skill"]["metadata"]["owner"], "ops-lead@acme.io")
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(
            app.main(["sprawl", "--skills-dir", str(REPO_ROOT / "examples"), "--fail-below", "90", "--format", "json"]),
            0,
        )


if __name__ == "__main__":
    unittest.main()
