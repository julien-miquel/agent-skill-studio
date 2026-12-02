"""Zero-CDN HTML shell for Agent Skill Studio.

Renders a self-contained HTML page (strict CSP / `about:srcdoc` safe, zero external
CDN scripts) with:
  - Top navigation bar with sidebar toggle, source status, governance health indicator,
    `popover="auto"` Connect menu, `+ New skill`, theme toggle, and identity badge
  - Collapsible catalog sidebar with search and expandable filter controls
  - Native `<dialog>` modals for connecting sources, publishing to Google Cloud,
    creating/deleting skills, assigning governance owners, and binding MCP tools
"""

from __future__ import annotations

import html
import json
from typing import Any

from portal_script import PORTAL_JS
from portal_skillops_js import PORTAL_SKILLOPS_JS
from portal_sprawl_js import PORTAL_SPRAWL_JS
from portal_styles import PORTAL_CSS


def render_portal_html(
    catalog: list[dict[str, Any]],
    dep_graph: dict[str, Any],
    title: str = "Skill Studio",
    writable: bool = False,
    source_mode: str = "local",
    defaults: dict[str, str] | None = None,
    iap_user: str = "",
    strict_csp: bool = False,
    storage_backend: dict[str, Any] | None = None,
) -> str:
    """Renders a 100% self-contained, zero-CDN HTML portal (strict CSP safe)."""
    safe_catalog_json = json.dumps(catalog, ensure_ascii=False).replace("</", "<\\/")
    safe_graph_json = json.dumps(dep_graph, ensure_ascii=False).replace("</", "<\\/")
    safe_caps_json = json.dumps(
        {
            "writable": bool(writable),
            "source": source_mode,
            "defaults": defaults or {"project": "", "location": "global", "engine_id": "global-gemini-enterprise"},
            "iap_user": iap_user or "",
            "strict_csp": bool(strict_csp),
            "storage_backend": storage_backend or {"backend": "sqlite", "ha_multi_replica": False},
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    escaped_title = html.escape(title)
    csp_meta = (
        '\n  <meta http-equiv="Content-Security-Policy" content="'
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'none'; font-src 'none'; object-src 'none'; "
        "base-uri 'none'; form-action 'none'\">"
        if strict_csp
        else ""
    )

    js_block = (
        PORTAL_JS.replace("__SPRAWL_JS__", PORTAL_SPRAWL_JS)
        .replace("__SKILLOPS_JS__", PORTAL_SKILLOPS_JS)
        .replace("__CATALOG_JSON__", safe_catalog_json)
        .replace("__DEP_GRAPH_JSON__", safe_graph_json)
        .replace("__CAPABILITIES_JSON__", safe_caps_json)
    )

    page = _HTML_SHELL
    page = page.replace("__CSP_META__", csp_meta)
    page = page.replace("__TITLE__", escaped_title)
    page = page.replace("__PORTAL_CSS__", PORTAL_CSS)
    page = page.replace("__PORTAL_JS__", js_block)
    return page


_HTML_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="color-scheme" content="light dark">__CSP_META__
  <script data-fouc-theme>
    try {
      const s = localStorage.getItem("color-scheme");
      if (s === "light" || s === "dark") {
        document.querySelector('meta[name="color-scheme"]').content = s;
        document.documentElement.style.colorScheme = s;
      }
    } catch (_) {}
  </script>
  <title>__TITLE__</title>
  <style>__PORTAL_CSS__</style>
</head>
<body>
  <!-- Top Navigation Bar -->
  <header class="topbar">
    <div class="topbar-left">
      <button type="button" class="icon-btn" id="btn-toggle-sidebar" aria-label="Toggle skill catalog sidebar" title="Toggle sidebar">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <path d="M4 6h16M4 12h16M4 18h16"/>
        </svg>
      </button>

      <div class="brand-group">
        <div class="brand-mark" aria-hidden="true">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
            <circle cx="5" cy="12" r="3" fill="#4285F4"/>
            <circle cx="19" cy="6" r="3" fill="#34A853"/>
            <circle cx="19" cy="18" r="3" fill="#FBBC04"/>
            <path d="M7.8 10.8L16.2 7.2M7.8 13.2L16.2 16.8" stroke="#EA4335" stroke-width="2.1" stroke-linecap="round"/>
          </svg>
        </div>
        <h1 class="brand-name">__TITLE__</h1>
      </div>

      <span class="topbar-sep" aria-hidden="true"></span>

      <button type="button" class="status-chip" id="btn-source-status" title="Manage connected skill sources">
        <span class="status-dot" aria-hidden="true"></span>
        <span id="connected-summary-text">Loading…</span>
      </button>

      <button type="button" class="sprawl-health-btn healthy" id="btn-topbar-sprawl" title="Open Governance &amp; Sprawl Center">
        <span class="sprawl-dot" aria-hidden="true"></span>
        <span id="topbar-sprawl-text">Health 100</span>
      </button>
    </div>

    <div class="topbar-right">
      <button type="button" class="btn-secondary btn-sm" id="btn-add-menu" popovertarget="menu-add-sources" aria-haspopup="menu">
        <svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
          <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
        </svg>
        <span>Connect</span>
        <svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="width:12px;height:12px;opacity:.7;">
          <path d="m6 9 6 6 6-6"/>
        </svg>
      </button>

      <button type="button" class="btn-action btn-sm" id="btn-new-skill">
        <svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">
          <path d="M12 5v14M5 12h14"/>
        </svg>
        <span>New skill</span>
      </button>

      <button type="button" class="icon-btn" id="btn-theme-toggle" aria-label="Toggle color theme" title="Switch light / dark theme">
        <span class="theme-icon-dark">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"/>
          </svg>
          <span class="visually-hidden">Switch to dark theme</span>
        </span>
        <span class="theme-icon-light">
          <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="4"/>
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>
          </svg>
          <span class="visually-hidden">Switch to light theme</span>
        </span>
      </button>

      <span id="iap-user-pill" class="iap-pill local">Workspace</span>
    </div>
  </header>

  <!-- Native Popover Menu: Connect / Import Skill Sources -->
  <div id="menu-add-sources" popover="auto" class="g-menu" role="menu" aria-label="Connect or import skills">
    <div class="g-menu-section">Google Cloud</div>
    <button type="button" class="g-menu-item" id="btn-connect-sources" role="menuitem">
      <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>
      </svg>
      <div>
        <div>Agent Registry</div>
        <span class="g-menu-sub">Private org &amp; published catalogs</span>
      </div>
    </button>
    <button type="button" class="g-menu-item" id="btn-quick-store" role="menuitem">
      <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>
        <polyline points="9 22 9 12 15 12 15 22"/>
      </svg>
      <div>
        <div>Skills Store &amp; GE Engines</div>
        <span class="g-menu-sub">Gemini Enterprise &amp; GCP Official</span>
      </div>
    </button>
    <div class="g-menu-sep" role="separator"></div>
    <div class="g-menu-section">Repositories &amp; Files</div>
    <button type="button" class="g-menu-item" id="btn-quick-github" role="menuitem">
      <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
        <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
      </svg>
      <div>
        <div>GitHub repo or URL</div>
        <span class="g-menu-sub">Recursive folder &amp; SKILL.md import</span>
      </div>
    </button>
    <button type="button" class="g-menu-item" id="btn-quick-local" role="menuitem">
      <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
      </svg>
      <div>
        <div>Local folder</div>
        <span class="g-menu-sub">Browser picker or server path</span>
      </div>
    </button>
    <button type="button" class="g-menu-item" id="btn-quick-upload" role="menuitem">
      <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
        <polyline points="17 8 12 3 7 8"/>
        <line x1="12" y1="3" x2="12" y2="15"/>
      </svg>
      <div>
        <div>Upload .zip or SKILL.md</div>
        <span class="g-menu-sub">Drop archive or paste Markdown</span>
      </div>
    </button>
  </div>

  <!-- Main Workspace Shell -->
  <div class="shell">
    <aside aria-label="Skill Catalog">
      <div class="sidebar-search-row">
        <div class="search-wrap">
          <svg class="ico-sm search-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
          </svg>
          <input type="search" id="search-input" aria-label="Search skills" placeholder="Search skills, tools…">
        </div>
        <button type="button" class="filter-toggle-btn" id="btn-toggle-filters" aria-expanded="false" aria-controls="sidebar-subfilters" title="Show or hide catalog filters">
          <svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>
          </svg>
          <span class="filter-badge-dot" id="filter-active-badge" style="display:none;">0</span>
        </button>
      </div>
      <div class="source-chips" id="source-chips" role="group" aria-label="Filter by source"></div>
      <div class="subfilter-bar collapsed" id="sidebar-subfilters" aria-label="Catalog filters"></div>
      <div class="filter-count-row" id="sidebar-count"></div>
      <div class="skill-list" id="skill-list"></div>
    </aside>

    <main id="main-view"></main>
  </div>

  <!-- Global Drag & Drop Overlay -->
  <div class="global-drop-overlay" id="global-drop-overlay" aria-hidden="true">
    <div class="global-drop-box">
      <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="var(--g-blue)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
        <polyline points="17 8 12 3 7 8"/>
        <line x1="12" y1="3" x2="12" y2="15"/>
      </svg>
      <h2>Drop skill bundle here</h2>
      <p>Supports Agent Registry <code>.zip</code> archives and <code>SKILL.md</code> files for instant DAG compilation.</p>
    </div>
  </div>

  <!-- Toast Stack -->
  <div class="toast-stack" id="toast-stack"></div>

  <!-- Native Modal Dialog: Connect Skill Sources Hub -->
  <dialog id="dlg-sources" closedby="any" aria-labelledby="dlg-sources-title">
    <div class="dlg-head">
      <h1 id="dlg-sources-title">Connect Skill Sources</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-sources" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div class="dlg-body">
      <div class="conn-tabs" role="tablist" aria-label="Skill source connectors">
        <button type="button" class="conn-tab active" data-conn-tab="agent_registry">Agent Registry</button>
        <button type="button" class="conn-tab" data-conn-tab="skills_store">Skills Store &amp; GE</button>
        <button type="button" class="conn-tab" data-conn-tab="github">GitHub / URL</button>
        <button type="button" class="conn-tab" data-conn-tab="local">Local Folder</button>
        <button type="button" class="conn-tab" data-conn-tab="upload">Upload</button>
      </div>

      <div id="conn-status-msg" style="font-size:12px;color:var(--g-blue);font-weight:500;margin-bottom:10px;"></div>

      <!-- Tab 1: Google Cloud Agent Registry -->
      <div class="conn-panel active" data-conn-panel="agent_registry">
        <div class="discover-strip">
          <div class="discover-counts" id="discover-summary-ar">
            <span>Discover available GCP locations, Gemini Enterprise engines &amp; catalog counts.</span>
          </div>
          <button type="button" class="btn-secondary btn-xs" id="btn-discover-ar">Discover locations</button>
        </div>
        <form id="form-conn-ar">
          <div class="form-grid-2">
            <div class="field">
              <label for="conn-ar-project">GCP Project ID</label>
              <input type="text" id="conn-ar-project" required placeholder="my-gcp-project">
            </div>
            <div class="field">
              <label for="conn-ar-location">Agent Registry Location</label>
              <select id="conn-ar-location">
                <option value="global" selected>global</option>
                <option value="eu">eu</option>
                <option value="us">us</option>
                <option value="europe-west9">europe-west9</option>
                <option value="europe-west1">europe-west1</option>
                <option value="us-central1">us-central1</option>
              </select>
            </div>
          </div>
          <div class="form-grid-3">
            <div class="field">
              <label for="conn-ar-scope">Publisher / Scope</label>
              <select id="conn-ar-scope">
                <option value="private" selected>Private Enterprise (Org)</option>
                <option value="gemini_enterprise">Gemini Enterprise Store</option>
                <option value="google_cloud">Google Cloud Official</option>
                <option value="all">All Registry Publishers</option>
              </select>
            </div>
            <div class="field">
              <label for="conn-ar-category">Domain Category</label>
              <select id="conn-ar-category">
                <option value="all" selected>All Categories</option>
                <option value="bigquery">BigQuery &amp; Data</option>
                <option value="cloud-run">Cloud Run &amp; Infra</option>
                <option value="vertex-ai">Vertex AI &amp; Agents</option>
                <option value="marketing">Marketing &amp; Growth</option>
                <option value="finance">Finance &amp; ERP</option>
                <option value="security">Security &amp; Governance</option>
                <option value="workspace">Google Workspace</option>
                <option value="design-ui">Design &amp; Motion UI</option>
                <option value="science">Life Sciences</option>
                <option value="general">General &amp; Ops</option>
              </select>
            </div>
            <div class="field">
              <label for="conn-ar-mode">Load Mode</label>
              <select id="conn-ar-mode">
                <option value="merge" selected>Merge into workspace</option>
                <option value="replace">Replace workspace</option>
              </select>
            </div>
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="conn-ar-query">Keyword Filter (optional)</label>
              <input type="text" id="conn-ar-query" placeholder="marketing, sap, finance…">
            </div>
            <div class="field">
              <label for="conn-ar-limit">Max Skills</label>
              <input type="number" id="conn-ar-limit" value="24" min="1" max="100">
            </div>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:8px;">
            <button type="button" class="btn-secondary" data-close-dialog="dlg-sources">Cancel</button>
            <button type="submit" class="btn-action" id="btn-submit-ar">Connect Agent Registry</button>
          </div>
        </form>
      </div>

      <!-- Tab 2: Gemini Enterprise & Google Cloud Skills Store -->
      <div class="conn-panel" data-conn-panel="skills_store">
        <div class="discover-strip">
          <div class="discover-counts" id="discover-summary-store">
            <span>Auto-detect available locations (<code>global</code>, <code>eu</code>, <code>us</code>) &amp; live Gemini Enterprise engines.</span>
          </div>
          <button type="button" class="btn-secondary btn-xs" id="btn-discover-store">Discover engines</button>
        </div>
        <div class="store-card-grid">
          <div class="store-card selected" data-store-cat="gemini_enterprise">
            <strong>Gemini Enterprise Store</strong>
            <p>Curated business &amp; workflow skills (<code>discoveryengine</code>).</p>
          </div>
          <div class="store-card" data-store-cat="google_cloud">
            <strong>Google Cloud Official</strong>
            <p>First-party GCP BigQuery, Cloud Run &amp; Vertex skills.</p>
          </div>
          <div class="store-card" data-store-cat="gemini_engine">
            <strong>Live GE Engine Skills</strong>
            <p>Skills attached to a specific Discovery Engine app.</p>
          </div>
        </div>
        <form id="form-conn-store">
          <div class="form-grid-3">
            <div class="field">
              <label for="conn-store-project">GCP Project ID</label>
              <input type="text" id="conn-store-project" required placeholder="my-gcp-project">
            </div>
            <div class="field">
              <label for="conn-store-location">Location</label>
              <select id="conn-store-location">
                <option value="global" selected>global</option>
                <option value="eu">eu</option>
                <option value="us">us</option>
              </select>
            </div>
            <div class="field" id="conn-store-engine-wrap" style="display:none;">
              <label for="conn-store-engine">Gemini Enterprise Engine</label>
              <select id="conn-store-engine">
                <option value="global-gemini-enterprise" selected>global-gemini-enterprise (global)</option>
              </select>
            </div>
            <div class="field" id="conn-store-pub-wrap">
              <label for="conn-store-pub">Publisher</label>
              <select id="conn-store-pub">
                <option value="all" selected>All in Selected Store</option>
                <option value="private">Private Org Only</option>
                <option value="gemini_enterprise">Gemini Enterprise Publisher</option>
                <option value="google_cloud">Google Cloud Publisher</option>
              </select>
            </div>
          </div>
          <div class="form-grid-3">
            <div class="field">
              <label for="conn-store-category">Domain Category</label>
              <select id="conn-store-category">
                <option value="all" selected>All Categories</option>
                <option value="bigquery">BigQuery &amp; Data</option>
                <option value="cloud-run">Cloud Run &amp; Infra</option>
                <option value="vertex-ai">Vertex AI &amp; Agents</option>
                <option value="marketing">Marketing &amp; Growth</option>
                <option value="finance">Finance &amp; ERP</option>
                <option value="security">Security &amp; Governance</option>
                <option value="workspace">Google Workspace</option>
                <option value="design-ui">Design &amp; Motion UI</option>
                <option value="science">Life Sciences</option>
                <option value="general">General &amp; Ops</option>
              </select>
            </div>
            <div class="field">
              <label for="conn-store-query">Keyword Filter</label>
              <input type="text" id="conn-store-query" placeholder="bigquery, finance, cloud-run…">
            </div>
            <div class="field">
              <label for="conn-store-mode">Load Mode</label>
              <select id="conn-store-mode">
                <option value="merge" selected>Merge into workspace</option>
                <option value="replace">Replace workspace</option>
              </select>
            </div>
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="conn-store-limit">Max Skills</label>
              <input type="number" id="conn-store-limit" value="24" min="1" max="100">
            </div>
            <div class="field" id="conn-store-custom-engine-wrap" style="display:none;">
              <label for="conn-store-engine-custom">Custom Engine ID Override</label>
              <input type="text" id="conn-store-engine-custom" placeholder="Leave blank to use dropdown">
            </div>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:8px;">
            <button type="button" class="btn-secondary" data-close-dialog="dlg-sources">Cancel</button>
            <button type="submit" class="btn-action" id="btn-submit-store">Connect Skills Store</button>
          </div>
        </form>
      </div>

      <!-- Tab 3: GitHub Repository / Folder / File / ZIP URL -->
      <div class="conn-panel" data-conn-panel="github">
        <p style="margin:0 0 12px;font-size:12.5px;color:var(--text-muted);line-height:1.5;">
          Recursively load skills from any public GitHub repository, subfolder (<code>/tree/&lt;branch&gt;/&lt;folder&gt;</code>), single <code>SKILL.md</code>, or remote <code>.zip</code> bundle.
        </p>
        <form id="form-conn-url">
          <div class="field">
            <label for="conn-url-input">GitHub Repository, Subfolder, or HTTPS URL</label>
            <input type="url" id="conn-url-input" required placeholder="https://github.com/emilkowalski/skills/tree/main/skills">
            <div class="preset-row">
              <button type="button" class="preset-btn" data-url-preset="https://github.com/emilkowalski/skills/tree/main/skills">emilkowalski/skills (20 skills)</button>
              <button type="button" class="preset-btn" data-url-preset="https://github.com/julien-miquel/agent-skill-studio/tree/main/examples">Flagship DAG Examples</button>
            </div>
          </div>
          <div class="form-grid-2">
            <div class="field">
              <label for="conn-url-limit">Max Skills (Recursive)</label>
              <input type="number" id="conn-url-limit" value="100" min="1" max="200">
            </div>
            <div class="field">
              <label for="conn-url-mode">Load Mode</label>
              <select id="conn-url-mode">
                <option value="merge" selected>Merge into workspace</option>
                <option value="replace">Replace workspace</option>
              </select>
            </div>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button type="button" class="btn-secondary" data-close-dialog="dlg-sources">Cancel</button>
            <button type="submit" class="btn-action" id="btn-submit-url">Import from GitHub / URL</button>
          </div>
        </form>
      </div>

      <!-- Tab 4: Local Directory / Browser Folder Picker -->
      <div class="conn-panel" data-conn-panel="local">
        <div class="field">
          <label for="browser-folder-input">Select Local Folder from Your Device</label>
          <span class="hint">Works on both Cloud Run and local servers. Choose any folder containing <code>&lt;slug&gt;/SKILL.md</code> bundles.</span>
          <input type="file" id="browser-folder-input" webkitdirectory directory multiple>
        </div>
        <hr style="border:none;border-top:1px solid var(--border);margin:14px 0;">
        <form id="form-conn-local">
          <div class="form-grid-2">
            <div class="field">
              <label for="conn-local-dir">Server Directory Path</label>
              <input type="text" id="conn-local-dir" placeholder="./examples or /app/skills">
            </div>
            <div class="field">
              <label for="conn-local-mode">Load Mode</label>
              <select id="conn-local-mode">
                <option value="merge" selected>Merge into workspace</option>
                <option value="replace">Replace workspace</option>
              </select>
            </div>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button type="button" class="btn-secondary" data-close-dialog="dlg-sources">Cancel</button>
            <button type="submit" class="btn-action">Load Server Directory</button>
          </div>
        </form>
      </div>

      <!-- Tab 5: Upload (.zip / SKILL.md / Paste) -->
      <div class="conn-panel" data-conn-panel="upload">
        <div class="dropzone" id="upload-dropzone">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="var(--g-blue)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
            <polyline points="17 8 12 3 7 8"/>
            <line x1="12" y1="3" x2="12" y2="15"/>
          </svg>
          <div class="dropzone-title">Drop <code>.zip</code> bundles or <code>SKILL.md</code> files</div>
          <div class="dropzone-sub">or click to browse from your device</div>
          <input type="file" id="upload-file-input" accept=".zip,.md,.txt,application/zip,text/markdown" multiple style="display:none;">
        </div>
        <form id="form-upload-md">
          <div class="field">
            <label for="upload-raw-md">Or Paste Raw <code>SKILL.md</code></label>
            <textarea
              id="upload-raw-md"
              required
              style="min-height:140px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;"
              placeholder="---&#10;name: custom-dag-skill&#10;description: &quot;Acyclic DAG skill workflow...&quot;&#10;---&#10;&#10;## 1. Parallel Phase&#10;- **[SPLIT1]** `(type: parallel | after: TRIG)` Split workflow"
            ></textarea>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button type="button" class="btn-secondary" data-close-dialog="dlg-sources">Cancel</button>
            <button type="submit" class="btn-action">Import &amp; Compile</button>
          </div>
        </form>
      </div>
    </div>
  </dialog>

  <!-- Native Modal Dialog: Publish / Update Skill in Google Cloud -->
  <dialog id="dlg-publish" closedby="any" aria-labelledby="dlg-publish-title">
    <div class="dlg-head">
      <h1 id="dlg-publish-title">Publish to Google Cloud</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-publish" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form id="form-publish-skill">
      <div class="dlg-body">
        <div id="pub-preflight-bar" class="discover-strip"></div>

        <label style="display:block;font-size:12px;font-weight:500;margin-bottom:8px;">Publish Target</label>
        <div class="store-card-grid">
          <div class="store-card selected" data-pub-target="agent_registry">
            <strong>Agent Registry</strong>
            <p>Creates skill or uploads new immutable <code>.zip</code> revision.</p>
          </div>
          <div class="store-card" data-pub-target="skills_store">
            <strong>Gemini Enterprise Store</strong>
            <p>Upserts live <code>skillAgentDefinition</code> on an Engine.</p>
          </div>
          <div class="store-card" data-pub-target="both">
            <strong>Dual-Plane Sync</strong>
            <p>Publishes to Agent Registry AND Gemini Enterprise Store.</p>
          </div>
        </div>

        <div class="form-grid-3">
          <div class="field">
            <label for="pub-project">GCP Project ID</label>
            <input type="text" id="pub-project" required placeholder="my-gcp-project">
          </div>
          <div class="field">
            <label for="pub-location">Location</label>
            <select id="pub-location">
              <option value="global" selected>global</option>
              <option value="eu">eu</option>
              <option value="us">us</option>
            </select>
          </div>
          <div class="field" id="pub-engine-wrap" style="display:none;">
            <label for="pub-engine">Gemini Enterprise Engine</label>
            <select id="pub-engine">
              <option value="global-gemini-enterprise" selected>global-gemini-enterprise (global)</option>
            </select>
          </div>
          <div class="field" id="pub-scope-wrap" style="display:none;">
            <label for="pub-scope">Sharing Scope</label>
            <select id="pub-scope">
              <option value="ALL_USERS" selected>ALL_USERS (Org-wide)</option>
              <option value="PRIVATE">PRIVATE (Owner only)</option>
            </select>
          </div>
        </div>

        <div id="pub-result-box" style="display:none;padding:10px 14px;border-radius:10px;font-size:12px;line-height:1.5;margin-top:4px;white-space:pre-line;"></div>
      </div>
      <div class="dlg-foot">
        <button type="button" class="btn-secondary btn-sm" id="btn-discover-pub">Refresh locations</button>
        <button type="button" class="btn-secondary" data-close-dialog="dlg-publish">Cancel</button>
        <button type="submit" class="btn-action" id="btn-submit-publish">Publish now</button>
      </div>
    </form>
  </dialog>

  <!-- Native Modal Dialog: Create New Skill -->
  <dialog id="dlg-new-skill" closedby="any" aria-labelledby="dlg-new-title">
    <div class="dlg-head">
      <h1 id="dlg-new-title">Create New Skill</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-new-skill" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form id="form-new-skill">
      <div class="dlg-body">
        <div class="field">
          <label for="new-skill-slug">Skill Identifier (kebab-case)</label>
          <span id="new-slug-hint" class="hint">Lowercase letters, digits, and hyphens only, 1–64 chars (e.g. supplier-risk-dag).</span>
          <input
            type="text"
            id="new-skill-slug"
            name="slug"
            required
            pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$"
            maxlength="64"
            placeholder="parallel-finance-dag"
            aria-describedby="new-slug-hint"
            autofocus
          >
          <div class="error-msg">Enter a valid kebab-case slug (e.g. parallel-finance-dag).</div>
        </div>
        <div class="field">
          <label for="new-skill-desc">Description (for Gemini Agent &amp; Agent Registry)</label>
          <span id="new-desc-hint" class="hint">Describe trigger conditions and expected outputs (max 1,024 chars).</span>
          <textarea
            id="new-skill-desc"
            name="description"
            required
            maxlength="1024"
            placeholder="Orchestrates parallel BigQuery, FX, and compliance checks with a transparent approval gate."
            aria-describedby="new-desc-hint"
          ></textarea>
          <div class="error-msg">Description is required (1–1,024 chars).</div>
        </div>
        <div class="field">
          <label>Starter Blueprint</label>
          <div class="template-grid" id="template-grid"></div>
        </div>
      </div>
      <div class="dlg-foot">
        <button type="button" class="btn-secondary" data-close-dialog="dlg-new-skill">Cancel</button>
        <button type="submit" class="btn-action">Create in Studio</button>
      </div>
    </form>
  </dialog>

  <!-- Native Modal Dialog: Confirm Delete -->
  <dialog id="dlg-delete-skill" closedby="closerequest" aria-labelledby="dlg-delete-title">
    <div class="dlg-head">
      <h1 id="dlg-delete-title">Delete Skill?</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-delete-skill" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form method="dialog">
      <div class="dlg-body">
        <p id="delete-confirm-text" style="margin:0;font-size:13px;line-height:1.55;color:var(--text-muted);"></p>
      </div>
      <div class="dlg-foot">
        <button type="submit" value="cancel" class="btn-secondary" autofocus>Cancel</button>
        <button type="submit" value="confirm" class="btn-danger">Delete</button>
      </div>
    </form>
  </dialog>

  <!-- Native Modal Dialog: Assign Owner & Governance Metadata -->
  <dialog id="dlg-assign-owner" closedby="any" aria-labelledby="dlg-owner-title">
    <div class="dlg-head">
      <h1 id="dlg-owner-title">Assign Owner &amp; Governance Metadata</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-assign-owner" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form id="form-assign-owner">
      <div class="dlg-body">
        <p id="assign-owner-scope" style="margin:0 0 12px;font-size:12.5px;color:var(--text-muted);line-height:1.45;"></p>
        <div class="form-grid-2">
          <div class="field">
            <label for="gov-owner-input">Owner (Email, Handle, or Lead)</label>
            <input type="text" id="gov-owner-input" required placeholder="finops-lead@company.com" autofocus>
            <div class="error-msg">Provide a concrete owner (not a generic placeholder).</div>
          </div>
          <div class="field">
            <label for="gov-team-input">Owning Team / Domain</label>
            <input type="text" id="gov-team-input" placeholder="fpna-platform">
          </div>
        </div>
        <div class="form-grid-3">
          <div class="field">
            <label for="gov-version-input">SemVer Version</label>
            <input type="text" id="gov-version-input" placeholder="1.0.0" value="1.0.0">
          </div>
          <div class="field">
            <label for="gov-lifecycle-select">Lifecycle</label>
            <select id="gov-lifecycle-select">
              <option value="active" selected>active</option>
              <option value="experimental">experimental</option>
              <option value="deprecated">deprecated</option>
            </select>
          </div>
          <div class="field">
            <label for="gov-review-date">Last Reviewed (ISO)</label>
            <input type="date" id="gov-review-date">
          </div>
        </div>
      </div>
      <div class="dlg-foot">
        <button type="button" class="btn-secondary" data-close-dialog="dlg-assign-owner">Cancel</button>
        <button type="submit" class="btn-action" id="btn-submit-owner">Save metadata</button>
      </div>
    </form>
  </dialog>

  <!-- Native Modal Dialog: Bind MCP Tool to Tool-Disconnected Skill -->
  <dialog id="dlg-bind-tool" closedby="any" aria-labelledby="dlg-bind-tool-title">
    <div class="dlg-head">
      <h1 id="dlg-bind-tool-title">Bind MCP Tool to Skill</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-bind-tool" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form id="form-bind-tool">
      <div class="dlg-body">
        <p id="bind-tool-scope" style="margin:0 0 12px;font-size:12.5px;color:var(--text-muted);line-height:1.45;"></p>
        <div class="field">
          <label for="bind-tool-input">MCP / ADK Tool Identifier</label>
          <span class="hint">Adds the tool to YAML <code>allowed-tools</code> and appends a grounded execution step to <code>SKILL.md</code>.</span>
          <input type="text" id="bind-tool-input" required pattern="^[A-Za-z][A-Za-z0-9_.:-]{1,63}$" placeholder="bigquery_execute_sql_readonly" autofocus>
          <div class="error-msg">Enter a valid identifier (e.g. bigquery_execute_sql_readonly).</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
          <button type="button" class="trait-pill" data-tool-preset="bigquery_execute_sql_readonly">bigquery_execute_sql_readonly</button>
          <button type="button" class="trait-pill" data-tool-preset="drive_search_files">drive_search_files</button>
          <button type="button" class="trait-pill" data-tool-preset="gmail_create_draft">gmail_create_draft</button>
          <button type="button" class="trait-pill" data-tool-preset="create_connected_sheet">create_connected_sheet</button>
        </div>
      </div>
      <div class="dlg-foot">
        <button type="button" class="btn-secondary" data-close-dialog="dlg-bind-tool">Cancel</button>
        <button type="submit" class="btn-action">Bind tool &amp; recompile</button>
      </div>
    </form>
  </dialog>

  <!-- Native Modal Dialog: Open GitOps Pull Request / Merge Request -->
  <dialog id="dlg-git-pr" closedby="any" aria-labelledby="dlg-git-pr-title">
    <div class="dlg-head">
      <h1 id="dlg-git-pr-title">Open GitOps Pull Request / Merge Request</h1>
      <button type="button" class="dlg-close" data-close-dialog="dlg-git-pr" aria-label="Close modal">
        <svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <form id="form-git-pr">
      <div class="dlg-body">
        <div id="git-pr-preflight" class="discover-strip"></div>
        <div class="form-grid-2">
          <div class="field">
            <label for="git-pr-provider">Git Provider</label>
            <select id="git-pr-provider">
              <option value="github" selected>GitHub (REST v3 PR)</option>
              <option value="gitlab">GitLab (REST v4 MR)</option>
            </select>
          </div>
          <div class="field">
            <label for="git-pr-repo">Repository (<code>owner/repo</code> or HTTPS URL)</label>
            <input type="text" id="git-pr-repo" required placeholder="org/agent-skills-repo">
          </div>
        </div>
        <div class="form-grid-3">
          <div class="field">
            <label for="git-pr-base">Base Branch</label>
            <input type="text" id="git-pr-base" value="main" required>
          </div>
          <div class="field">
            <label for="git-pr-branch">Feature Branch</label>
            <input type="text" id="git-pr-branch" placeholder="skillops/my-skill">
          </div>
          <div class="field">
            <label for="git-pr-dir">Target Directory</label>
            <input type="text" id="git-pr-dir" value="skills">
          </div>
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="git-pr-title">PR / MR Title</label>
            <input type="text" id="git-pr-title" required placeholder="feat(skill): update skill bundle">
          </div>
          <div class="field">
            <label for="git-pr-token">Access Token (optional if set on server)</label>
            <input type="password" id="git-pr-token" placeholder="ghp_… or glpat-…">
          </div>
        </div>
        <label style="display:flex;align-items:center;gap:8px;font-size:12.5px;margin-top:4px;cursor:pointer;">
          <input type="checkbox" id="git-pr-dry-run" checked>
          <span><strong>Dry-Run Preview</strong> — validate branch, file manifest &amp; security gate without pushing</span>
        </label>
        <div id="git-pr-result" style="display:none;padding:10px 14px;border-radius:10px;font-size:12px;line-height:1.5;margin-top:10px;white-space:pre-line;"></div>
      </div>
      <div class="dlg-foot">
        <button type="button" class="btn-secondary" data-close-dialog="dlg-git-pr">Cancel</button>
        <button type="submit" class="btn-action" id="btn-submit-git-pr">Run GitOps PR</button>
      </div>
    </form>
  </dialog>

  <script>__PORTAL_JS__</script>
</body>
</html>
"""
