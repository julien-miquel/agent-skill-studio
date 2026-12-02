"""Zero-CDN client-side JavaScript engine for Agent Skill Studio.

Includes:
  - Light/dark theme controller with persisted preference and cross-tab sync
  - Native `popover="auto"` positioning + zero-CDN fallback for browsers without Popover API
  - Kahn's topological sort + 3-color DFS Cycle Guard (`validateDagAcyclicJS`)
  - Lossless English `SKILL.md` serializer & Mermaid source generator
  - Pure-JS Zero-CDN Mermaid Flowchart Compiler & Visual SVG Renderer (TD & LR, subgraphs, classDef, sync to DAG)
  - Enterprise Clustered Layered Dependency Graph (Sugiyama layers, barycenter crossing reduction, focus highlighting)
  - 10%–200% Zoom Engine (native range slider, Fit-to-View, presets, Ctrl/Cmd wheel)
  - Pure-JS CRC32 + PKZIP bundle builder (`buildZipBlob`)
  - Interactive Wave-by-Wave Dry-Run Simulator (parallel waves + IF/ELSE + Transparent Human Validation Gate)
  - Multi-Source Connector Hub (Agent Registry, Skills Store & GE, Recursive GitHub Repo, Local/Folder, Upload)
  - Live GCP Locations/Engines Discovery & Cloud Publish / Update back to Agent Registry and Gemini Enterprise
"""

PORTAL_JS = r"""
  (() => {
    const INITIAL_CATALOG = __CATALOG_JSON__;
    const INITIAL_CAPS = __CAPABILITIES_JSON__;

    let CATALOG = INITIAL_CATALOG.map(s => JSON.parse(JSON.stringify(s)));
    let CAPS = Object.assign({
      writable: false,
      source: 'local',
      defaults: { project: '', location: 'global', engine_id: 'global-gemini-enterprise', skills_dir: '' },
      iap_user: '',
      storage_backend: { backend: 'sqlite', ha_multi_replica: false },
    }, INITIAL_CAPS || {});

    const STATE = {
      activeId: CATALOG.length ? CATALOG[0].id : null,
      activeTab: 'flow', // 'flow' | 'studio' | 'deps' | 'code' | 'audit' | 'sprawl'
      selectedNodeId: null,
      sidebarCollapsed: false,
      filtersOpen: false,
      sourceFilter: 'all',
      subSourceFilter: 'all',
      categoryFilter: 'all',
      traitFilter: 'all',
      searchQuery: '',
      zooms: { flow: 0.85, studio: 0.72, deps: 0.85, mermaid: 0.9 },
      dirtyIds: new Set(),
      undoStacks: {},
      redoStacks: {},
      customPos: {},
      sim: null,
      newTemplateKey: 'parallel_dag',
      storeCatalogKey: 'gemini_enterprise',
      publishTargetKey: 'agent_registry',
      activeConnTab: 'agent_registry',
      pendingDeleteId: null,
      // Dependency graph state
      depViewMode: 'clustered', // 'connected' | 'clustered'
      depFocusId: null,
      depSourceFilter: 'all',
      depCategoryFilter: 'all',
      depSearch: '',
      depShowExternal: true,
      // Mermaid compiler state
      codeSubView: 'split', // 'split' | 'visual' | 'skillmd'
      mermaidDir: 'TD', // 'TD' | 'LR'
      mermaidDraftBySkill: {},
      // Live GCP discovery cache by project
      discoveredByProject: {},
      // Governance & Skill Sprawl Center state
      sprawlSubView: 'overlaps', // 'overlaps' | 'drift' | 'ownership' | 'disconnected'
      sprawlRoutePrompt: '',
      sprawlStaleDays: 90,
      sprawlOverlapThreshold: 0.32,
      sprawlKnownTools: '',
      pendingOwnerSkillIds: [],
      pendingBindToolSkillId: null,
      // SkillOps multi-file, security & enterprise lifecycle state
      activeFileBySkill: {},
      securityCacheBySkill: {},
      attestationBySkill: {},
      skillopsSubView: 'packs',
      skillops: {
        packs: null,
        evalMode: 'deterministic',
        evalCasesText: '',
        evalResult: null,
        revisions: null,
        diffResult: null,
        telemetry: null,
        gitHistory: null,
        gitSkillId: '',
        gitDiff: null,
        gitChangelog: '',
        changes: [],
        airgapAudit: null,
        rbac: null,
        approvals: [],
        audit: [],
        taxonomy: null,
      },
    };

    const SUPPORTS_POPOVER = 'popover' in HTMLElement.prototype;

    function positionPopoverNearTrigger(pop, trigger) {
      if (!pop || !trigger) return;
      const r = trigger.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const popW = Math.max(pop.offsetWidth || 236, 220);
      const popH = Math.min(pop.offsetHeight || 260, vh - 24);
      let left = r.right - popW;
      if (left < 12) left = Math.min(r.left, vw - popW - 12);
      if (left + popW > vw - 12) left = vw - popW - 12;
      let top = r.bottom + 6;
      if (top + popH > vh - 12 && r.top - popH - 6 > 12) top = r.top - popH - 6;
      pop.style.left = `${Math.max(12, Math.round(left))}px`;
      pop.style.top = `${Math.max(12, Math.round(top))}px`;
    }

    function closePopover(id) {
      const pop = document.getElementById(id);
      if (!pop) return;
      if (SUPPORTS_POPOVER && typeof pop.hidePopover === 'function') {
        try { if (pop.matches(':popover-open')) pop.hidePopover(); } catch (_) {}
      } else {
        pop.classList.remove(':popover-open');
      }
    }

    function wirePopovers(root = document) {
      root.querySelectorAll('[popovertarget]').forEach(btn => {
        if (btn.dataset.popWired) return;
        btn.dataset.popWired = '1';
        const targetId = btn.getAttribute('popovertarget');
        const pop = document.getElementById(targetId);
        if (!pop) return;
        if (SUPPORTS_POPOVER) {
          pop.addEventListener('beforetoggle', (ev) => {
            if (ev.newState === 'open') {
              requestAnimationFrame(() => positionPopoverNearTrigger(pop, btn));
            }
          });
        } else {
          btn.addEventListener('click', (ev) => {
            ev.stopPropagation();
            const isOpen = pop.classList.contains(':popover-open');
            document.querySelectorAll('[popover].\\:popover-open').forEach(p => p.classList.remove(':popover-open'));
            if (!isOpen) {
              pop.classList.add(':popover-open');
              positionPopoverNearTrigger(pop, btn);
            }
          });
        }
      });
    }

    const UI_ICO = {
      play: '<svg class="ico-sm" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>',
      cloud: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>',
      download: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
      save: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>',
      more: '<svg class="ico" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="5" r="1.75"/><circle cx="12" cy="12" r="1.75"/><circle cx="12" cy="19" r="1.75"/></svg>',
      info: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
      undo: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>',
      redo: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 14 20 9 15 4"/><path d="M4 20v-7a4 4 0 0 1 4-4h12"/></svg>',
      layout: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/></svg>',
      copy: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
      trash: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>',
      file: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
      shield: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
      sliders: '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>',
    };


    const NODE_TYPES = {
      trigger:   { label: 'Trigger',          accent: '#1A73E8', tint: 'var(--tint-blue-bg)',   badge: 'TRIGGER' },
      step:      { label: 'LLM Step',         accent: '#64748B', tint: 'var(--bg-subtle)',      badge: 'STEP' },
      tool:      { label: 'MCP Tool / Script',accent: '#137333', tint: 'var(--tint-green-bg)',  badge: 'TOOL' },
      parallel:  { label: 'Parallel Fan-Out', accent: '#0284C7', tint: 'var(--tint-cyan-bg)',   badge: 'FAN-OUT' },
      merge:     { label: 'Fan-In Merge',     accent: '#4F46E5', tint: 'var(--tint-indigo-bg)', badge: 'FAN-IN' },
      branch:    { label: 'IF Condition',     accent: '#D97706', tint: 'var(--tint-amber-bg)',  badge: 'BRANCH' },
      subskill:  { label: 'Sub-Skill',        accent: '#7C3AED', tint: 'var(--tint-purple-bg)', badge: 'SUB-SKILL' },
      hitl:      { label: 'Human Gate',       accent: '#E37400', tint: 'var(--tint-amber-bg)',  badge: 'HUMAN GATE' },
      guardrail: { label: 'Guardrail',        accent: '#475569', tint: 'var(--bg-subtle)',      badge: 'GUARDRAIL' },
      stop:      { label: 'Stop / Output',    accent: '#D93025', tint: 'var(--tint-red-bg)',    badge: 'OUTPUT' },
    };

    const SOURCE_ACCENTS = {
      agent_registry: '#1A73E8',
      skills_store:   '#7C3AED',
      local:          '#137333',
      github:         '#0284C7',
      upload:         '#D97706',
      external:       '#9333EA',
    };

    const TEMPLATES = [
      {
        key: 'parallel_dag',
        title: 'Parallel Fan-Out / Fan-In Acyclic DAG + Human Gate',
        desc: 'Launches 3 concurrent streams (BigQuery, Sub-Skill, Script), merges with Fan-In ALL, routes via IF/ELSE, and pauses for CFO Human Approval.',
        build: (slug, desc) => ({
          trigger_type: 'schedule',
          trigger_schedule: '0 7 * * 1-5',
          input_variables: ['closing_period (string, required)', 'entity_scope (string, optional, default=GLOBAL)'],
          nodes: [
            { id: 'TRIG', kind: 'trigger', phase: 'Trigger', label: '/' + slug, detail: desc, tools: [], subskills: [] },
            { id: 'SPLIT1', kind: 'parallel', phase: '1. Parallel Verification (Fan-Out)', label: 'Launch 3 concurrent verification streams', detail: 'Execute BigQuery, FX sub-skill, and threshold audit concurrently.', tools: [], subskills: [] },
            { id: 'BQ1', kind: 'tool', phase: '1. Parallel Verification (Fan-Out)', label: 'Query BigQuery ledger variance', detail: 'Call `bigquery_execute_sql_readonly` on `finance_mart.vw_monthly_ebit_flash`.', tools: ['bigquery_execute_sql_readonly'], subskills: [], output_var: 'ledger_df' },
            { id: 'FX1', kind: 'subskill', phase: '1. Parallel Verification (Fan-Out)', label: 'Normalize FX via @fx-reconciliation', detail: 'Delegate multi-currency closing rate check to `@fx-reconciliation`.', tools: [], subskills: ['fx-reconciliation'], output_var: 'fx_df' },
            { id: 'AUD1', kind: 'tool', phase: '1. Parallel Verification (Fan-Out)', label: 'Run deterministic policy audit script', detail: 'Execute `python3 scripts/check_thresholds.py` against local thresholds.', tools: ['python3 scripts/check_thresholds.py'], subskills: [], output_var: 'policy_flags' },
            { id: 'JOIN1', kind: 'merge', phase: '2. Convergence & Routing (Fan-In)', label: 'Consolidate all 3 verification streams', detail: 'Merge `ledger_df`, `fx_df`, and `policy_flags` when all branches complete.', tools: [], subskills: [], join_policy: 'all', output_var: 'consolidated_brief' },
            { id: 'COND1', kind: 'branch', phase: '2. Convergence & Routing (Fan-In)', label: 'IF variance > 5.0% OR stale FX > 24 h ?', detail: 'variance > 5.0% OR stale FX > 24 h', tools: [], subskills: [] },
            { id: 'HITL1', kind: 'hitl', phase: '3. Governed Execution', label: 'Request explicit Human-in-the-Loop approval', detail: 'Pause and present exact variance figures to the CFO for explicit sign-off.', tools: [], subskills: [], branch: 'YES' },
            { id: 'DRAFT1', kind: 'tool', phase: '3. Governed Execution', label: 'Draft routine summary via Gmail', detail: 'Call `gmail_create_draft` to prepare the automated within-tolerance summary.', tools: ['gmail_create_draft'], subskills: [], branch: 'ELSE' },
            { id: 'END1', kind: 'stop', phase: '3. Governed Execution', label: 'Publish Connected Sheet & archive close', detail: 'Call `create_connected_sheet` and finalize the auditable close package.', tools: ['create_connected_sheet'], subskills: [] },
          ],
          edges: [
            { from: 'TRIG', to: 'SPLIT1', label: '' },
            { from: 'SPLIT1', to: 'BQ1', label: '' },
            { from: 'SPLIT1', to: 'FX1', label: '' },
            { from: 'SPLIT1', to: 'AUD1', label: '' },
            { from: 'BQ1', to: 'JOIN1', label: '' },
            { from: 'FX1', to: 'JOIN1', label: '' },
            { from: 'AUD1', to: 'JOIN1', label: '' },
            { from: 'JOIN1', to: 'COND1', label: '' },
            { from: 'COND1', to: 'HITL1', label: 'YES' },
            { from: 'COND1', to: 'DRAFT1', label: 'ELSE' },
            { from: 'HITL1', to: 'END1', label: '' },
            { from: 'DRAFT1', to: 'END1', label: '' },
          ],
        }),
      },
      {
        key: 'workspace_triage',
        title: 'Workspace Triage + Conditional Escalation',
        desc: 'Scans Gmail & Drive evidence, evaluates risk severity, applies a compliance guardrail, and pauses for human confirmation.',
        build: (slug, desc) => ({
          trigger_type: 'manual',
          input_variables: ['customer_account (string, required)'],
          nodes: [
            { id: 'TRIG', kind: 'trigger', phase: 'Trigger', label: '/' + slug, detail: desc, tools: [], subskills: [] },
            { id: 'S1', kind: 'tool', phase: '1. Context Gathering', label: 'Search Drive & Gmail context', detail: 'Call `drive_search_files` and `gmail_search_messages` for `{{customer_account}}`.', tools: ['drive_search_files', 'gmail_search_messages'], subskills: [], output_var: 'context_pack' },
            { id: 'COND1', kind: 'branch', phase: '2. Risk Assessment', label: 'IF SLA breach risk detected ?', detail: 'SLA breach risk detected', tools: [], subskills: [] },
            { id: 'HITL1', kind: 'hitl', phase: '3. Action', label: 'Confirm executive escalation with owner', detail: 'Pause for explicit human confirmation before sending escalation.', tools: [], subskills: [], branch: 'YES' },
            { id: 'G1', kind: 'guardrail', phase: '3. Action', label: 'Never leak confidential contract pricing externally', detail: 'Never expose confidential contract terms outside approved workspace domains.', tools: [], subskills: [] },
            { id: 'S2', kind: 'tool', phase: '3. Action', label: 'Draft response in Gmail', detail: 'Call `gmail_create_draft` with grounded citations.', tools: ['gmail_create_draft'], subskills: [], branch: 'ELSE' },
          ],
          edges: [
            { from: 'TRIG', to: 'S1', label: '' },
            { from: 'S1', to: 'COND1', label: '' },
            { from: 'COND1', to: 'HITL1', label: 'YES' },
            { from: 'HITL1', to: 'G1', label: '' },
            { from: 'COND1', to: 'S2', label: 'ELSE' },
          ],
        }),
      },
      {
        key: 'blank_dag',
        title: 'Blank Acyclic DAG Starter',
        desc: 'Minimal Trigger → Step skeleton ready for custom visual DAG authoring.',
        build: (slug, desc) => ({
          trigger_type: 'manual',
          input_variables: [],
          nodes: [
            { id: 'TRIG', kind: 'trigger', phase: 'Trigger', label: '/' + slug, detail: desc, tools: [], subskills: [] },
            { id: 'S1', kind: 'step', phase: '1. Execution', label: 'Define your first workflow step', detail: 'Edit this node in the inspector or add Parallel / Tool / Human Gate blocks.', tools: [], subskills: [] },
          ],
          edges: [{ from: 'TRIG', to: 'S1', label: '' }],
        }),
      },
    ];

    /* ========= Theme Toggle (Light / Dark + cross-tab sync) ========= */
    function initThemeToggle() {
      const meta = document.querySelector('meta[name="color-scheme"]');
      const btn = document.getElementById('btn-theme-toggle');
      if (!meta || !btn) return;
      const getSystem = () => (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
      const getStored = () => {
        try {
          const v = localStorage.getItem('color-scheme');
          return v === 'light' || v === 'dark' ? v : null;
        } catch (_) { return null; }
      };
      const applyScheme = (stored) => {
        const val = stored || 'light dark';
        meta.content = val;
        document.documentElement.style.colorScheme = val;
      };
      applyScheme(getStored());

      btn.addEventListener('click', () => {
        const system = getSystem();
        const currentRendered = getStored() || system;
        const target = currentRendered === 'dark' ? 'light' : 'dark';
        let nextStored = null;
        if (target !== system) {
          nextStored = target;
          try { localStorage.setItem('color-scheme', target); } catch (_) {}
        } else {
          try { localStorage.removeItem('color-scheme'); } catch (_) {}
        }
        applyScheme(nextStored);
        showToast('info', nextStored ? `Switched to ${nextStored} theme` : 'Theme set to system preference');
      });

      window.addEventListener('storage', (ev) => {
        if (ev.key === 'color-scheme') {
          const v = ev.newValue === 'light' || ev.newValue === 'dark' ? ev.newValue : null;
          applyScheme(v);
        }
      });
    }

    /* ========= Utilities ========= */
    function esc(str) {
      return String(str == null ? '' : str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function safeSetHTML(el, markup) {
      if (el) el.innerHTML = markup;
    }

    function overallStatus(checks) {
      const arr = Array.isArray(checks) ? checks : [];
      if (arr.some(c => c.status === 'FAIL')) return 'FAIL';
      if (arr.some(c => c.status === 'WARN')) return 'WARN';
      return 'PASS';
    }

    function getActiveSkill() {
      return CATALOG.find(s => s.id === STATE.activeId) || null;
    }

    function sourceMetaBadge(s) {
      const t = s.source_type || 'local';
      const lbl = s.sub_source || s.source_label || (
        t === 'agent_registry' ? 'Agent Registry' :
        t === 'skills_store' ? 'Skills Store' :
        t === 'upload' ? 'Uploaded' :
        t === 'github' ? 'GitHub' : 'Local'
      );
      return `<span class="src-pill ${esc(t)}" title="${esc(lbl)}">${esc(lbl)}</span>`;
    }

    function clampZoom(z) {
      return Math.max(0.10, Math.min(2.00, Math.round(z * 100) / 100));
    }

    function getZoom(key) {
      return clampZoom(STATE.zooms[key] || 1.0);
    }

    /* ========= Acyclic DAG Engine (Kahn + 3-Color DFS) ========= */
    function validateDagAcyclicJS(nodes, edges) {
      const nodeIds = [];
      const nodeSet = new Set();
      (nodes || []).forEach(n => {
        const id = String(n.id || '').trim();
        if (id && !nodeSet.has(id)) { nodeIds.push(id); nodeSet.add(id); }
      });

      const adj = {};
      const inDeg = {};
      const outDeg = {};
      nodeIds.forEach(id => { adj[id] = []; inDeg[id] = 0; outDeg[id] = 0; });

      const dangling = [];
      const seen = new Set();
      const cycles = [];

      (edges || []).forEach(e => {
        const src = String(e.from || '').trim();
        const dst = String(e.to || '').trim();
        const lbl = String(e.label || '').trim();
        if (!nodeSet.has(src) || !nodeSet.has(dst)) {
          dangling.push({ from: src, to: dst, label: lbl });
          return;
        }
        const k = `${src}|${dst}|${lbl}`;
        if (seen.has(k)) return;
        seen.add(k);
        if (src === dst) cycles.push([src, dst]);
        if (!adj[src].includes(dst)) {
          adj[src].push(dst);
          inDeg[dst] += 1;
          outDeg[src] += 1;
        }
      });

      const workIn = Object.assign({}, inDeg);
      const q = nodeIds.filter(id => workIn[id] === 0);
      const topo = [];
      const level = {};
      nodeIds.forEach(id => { level[id] = 0; });

      while (q.length) {
        const u = q.shift();
        topo.push(u);
        adj[u].forEach(v => {
          if (level[u] + 1 > level[v]) level[v] = level[u] + 1;
          workIn[v] -= 1;
          if (workIn[v] === 0) q.push(v);
        });
      }

      const isAcyclic = topo.length === nodeIds.length && cycles.length === 0;
      if (!isAcyclic && cycles.length === 0) {
        const color = {};
        nodeIds.forEach(id => { color[id] = 0; });
        const stack = [];
        const pos = {};
        const sigs = new Set();
        const dfs = (u) => {
          color[u] = 1;
          pos[u] = stack.length;
          stack.push(u);
          adj[u].forEach(v => {
            if (color[v] === 1) {
              const path = stack.slice(pos[v]).concat([v]);
              const core = path.slice(0, -1);
              let minIdx = 0;
              for (let i = 1; i < core.length; i++) if (core[i] < core[minIdx]) minIdx = i;
              const sig = core.slice(minIdx).concat(core.slice(0, minIdx)).join('->');
              if (!sigs.has(sig) && cycles.length < 6) { sigs.add(sig); cycles.push(path); }
            } else if (color[v] === 0) {
              dfs(v);
            }
          });
          stack.pop();
          delete pos[u];
          color[u] = 2;
        };
        nodeIds.forEach(id => { if (color[id] === 0 && workIn[id] > 0) dfs(id); });
        if (!cycles.length) nodeIds.forEach(id => { if (color[id] === 0) dfs(id); });
      }

      const waveMap = {};
      (isAcyclic ? topo : nodeIds).forEach(id => {
        const w = level[id] || 0;
        if (!waveMap[w]) waveMap[w] = [];
        waveMap[w].push(id);
      });
      const waves = Object.keys(waveMap).map(Number).sort((a, b) => a - b).map(k => waveMap[k]);
      const roots = nodeIds.filter(id => inDeg[id] === 0);
      const sinks = nodeIds.filter(id => outDeg[id] === 0);

      const trigIds = (nodes || []).filter(n => n.kind === 'trigger' && nodeSet.has(n.id)).map(n => n.id);
      const starts = trigIds.length ? trigIds : roots.slice(0, 1);
      const reach = new Set();
      const bfs = starts.slice();
      while (bfs.length) {
        const cur = bfs.shift();
        if (reach.has(cur)) continue;
        reach.add(cur);
        (adj[cur] || []).forEach(nxt => { if (!reach.has(nxt)) bfs.push(nxt); });
      }
      const orphans = nodeIds.filter(id => !reach.has(id) && !starts.includes(id));

      return {
        is_acyclic: isAcyclic,
        cycles,
        topo_order: topo,
        waves,
        node_wave: level,
        orphans,
        dangling_edges: dangling,
        fan_out_nodes: nodeIds.filter(id => outDeg[id] >= 2),
        fan_in_nodes: nodeIds.filter(id => inDeg[id] >= 2),
        roots,
        sinks,
        max_depth: waves.length,
        max_parallelism: waves.reduce((m, w) => Math.max(m, w.length), 0),
        edge_count: seen.size,
      };
    }

    function renderMermaidClient(nodes, edges, direction = 'TD') {
      const icons = {
        trigger: '⚡', tool: '🔧', subskill: '🧩', branch: '🔀',
        parallel: '⚡', merge: '🔗', hitl: '👤', guardrail: '🛡️', stop: '🛑', step: '•',
      };
      const lines = [`flowchart ${direction === 'LR' ? 'LR' : 'TD'}`];
      (nodes || []).forEach(n => {
        const id = n.id || 'N';
        const k = n.kind || 'step';
        const lbl = String(n.label || id).replace(/[`*"\[\]{}|]/g, '').replace(/</g, '#lt;').slice(0, 64);
        const ic = icons[k] || '•';
        if (k === 'trigger') lines.push(`    ${id}(["${ic} ${lbl}"]):::trigger`);
        else if (k === 'branch') lines.push(`    ${id}{"${ic} ${lbl}"}:::branch`);
        else if (k === 'parallel') lines.push(`    ${id}{{"${ic} ${lbl}"}}:::parallel`);
        else if (k === 'merge') lines.push(`    ${id}(("${ic} ${lbl}")):::merge`);
        else if (k === 'subskill') lines.push(`    ${id}[["${ic} ${lbl}"]]:::subskill`);
        else if (['hitl', 'stop', 'tool', 'guardrail'].includes(k)) lines.push(`    ${id}["${ic} ${lbl}"]:::${k}`);
        else lines.push(`    ${id}["${lbl}"]`);
      });
      (edges || []).forEach(e => {
        if (!e.from || !e.to) return;
        if (e.label) lines.push(`    ${e.from} -->|"${e.label}"| ${e.to}`);
        else lines.push(`    ${e.from} --> ${e.to}`);
      });
      lines.push(
        '    classDef trigger fill:#1a73e8,stroke:#1557b0,color:#ffffff,stroke-width:2px;',
        '    classDef tool fill:#e6f4ea,stroke:#1e8e3e,color:#0d652d,stroke-width:2px;',
        '    classDef subskill fill:#f3e8fd,stroke:#9334e6,color:#681da8,stroke-width:2px;',
        '    classDef branch fill:#fef7e0,stroke:#f9ab00,color:#b06000,stroke-width:2px;',
        '    classDef parallel fill:#e0f2fe,stroke:#0284c7,color:#075985,stroke-width:2px;',
        '    classDef merge fill:#eef2ff,stroke:#4f46e5,color:#3730a3,stroke-width:2px;',
        '    classDef hitl fill:#fef7e0,stroke:#e37400,color:#b06000,stroke-width:2px;',
        '    classDef guardrail fill:#f1f5f9,stroke:#475569,color:#1e293b,stroke-dasharray: 4 2;',
        '    classDef stop fill:#fce8e6,stroke:#d93025,color:#a50e0e,stroke-width:2px;'
      );
      return lines.join('\n');
    }

    /* ========= Zero-CDN Mermaid Graph Compiler (Flowchart TD/LR/TB/BT/RL -> SVG) ========= */
    function parseMermaidNodeToken(rawToken) {
      let tok = String(rawToken || '').trim();
      let cls = '';
      const clsMatch = tok.match(/:::([A-Za-z0-9_-]+)\s*$/);
      if (clsMatch) {
        cls = clsMatch[1];
        tok = tok.slice(0, clsMatch.index).trim();
      }
      const shapePatterns = [
        { shape: 'stadium',    re: /^([A-Za-z0-9_-]+)\(\[([\s\S]+?)\]\)$/ },
        { shape: 'circle',     re: /^([A-Za-z0-9_-]+)\(\(([\s\S]+?)\)\)$/ },
        { shape: 'subroutine', re: /^([A-Za-z0-9_-]+)\[\[([\s\S]+?)\]\]$/ },
        { shape: 'hexagon',    re: /^([A-Za-z0-9_-]+)\{\{([\s\S]+?)\}\}$/ },
        { shape: 'diamond',    re: /^([A-Za-z0-9_-]+)\{([\s\S]+?)\}$/ },
        { shape: 'round',      re: /^([A-Za-z0-9_-]+)\(([\s\S]+?)\)$/ },
        { shape: 'rect',       re: /^([A-Za-z0-9_-]+)\[([\s\S]+?)\]$/ },
      ];
      for (const sp of shapePatterns) {
        const m = tok.match(sp.re);
        if (m) {
          let label = m[2].trim();
          if ((label.startsWith('"') && label.endsWith('"')) || (label.startsWith("'") && label.endsWith("'"))) {
            label = label.slice(1, -1);
          }
          label = label.replace(/#lt;/g, '<').replace(/#gt;/g, '>').replace(/<br\s*\/?>/gi, ' ');
          return { id: m[1], label, shape: sp.shape, cls };
        }
      }
      const idOnly = tok.match(/^([A-Za-z0-9_-]+)$/);
      if (idOnly) return { id: idOnly[1], label: null, shape: null, cls };
      return null;
    }

    function compileMermaidSourceJS(sourceText, overrideDir = null) {
      const lines = String(sourceText || '').split(/\r?\n/);
      let direction = 'TD';
      const nodesById = {};
      const nodeOrder = [];
      const edges = [];
      const classDefs = {};
      const subgraphs = [];
      const subgraphStack = [];
      const errors = [];

      const ensureNode = (parsed, sgName) => {
        if (!parsed || !parsed.id) return null;
        let n = nodesById[parsed.id];
        if (!n) {
          n = {
            id: parsed.id,
            label: parsed.label || parsed.id,
            shape: parsed.shape || 'rect',
            cls: parsed.cls || '',
            subgraph: sgName || '',
          };
          nodesById[parsed.id] = n;
          nodeOrder.push(parsed.id);
        } else {
          if (parsed.label) n.label = parsed.label;
          if (parsed.shape) n.shape = parsed.shape;
          if (parsed.cls) n.cls = parsed.cls;
          if (sgName && !n.subgraph) n.subgraph = sgName;
        }
        return n;
      };

      const edgeRe = /\s*(?:--\|([^|]+)\|-->|-->\|([^|]+)\||-\.->\|([^|]+)\||==>\|([^|]+)\||--\s+([^->\n]+?)\s+-->|-->|-\.->|==>|---)\s*/g;

      lines.forEach((rawLine, lineIdx) => {
        const stripped = rawLine.replace(/%%.*$/, '').trim();
        if (!stripped) return;

        // Header line: flowchart TD / graph LR
        const mHdr = stripped.match(/^(?:flowchart|graph)\s+(TD|TB|LR|RL|BT)\b/i);
        if (mHdr) {
          direction = mHdr[1].toUpperCase();
          return;
        }

        // Subgraph open/close
        const mSg = stripped.match(/^subgraph\s+(?:([A-Za-z0-9_-]+)\s*\[([^\]]+)\]|(.+))$/i);
        if (mSg) {
          const sgTitle = (mSg[2] || mSg[3] || mSg[1] || 'Group').trim().replace(/^["']|["']$/g, '');
          subgraphStack.push(sgTitle);
          if (!subgraphs.includes(sgTitle)) subgraphs.push(sgTitle);
          return;
        }
        if (/^end$/i.test(stripped)) {
          subgraphStack.pop();
          return;
        }

        // classDef name prop:val,prop:val;
        const mCd = stripped.match(/^classDef\s+([A-Za-z0-9_-]+)\s+(.+?);?$/i);
        if (mCd) {
          const styleMap = {};
          mCd[2].split(',').forEach(part => {
            const kv = part.split(':');
            if (kv.length >= 2) styleMap[kv[0].trim().toLowerCase()] = kv.slice(1).join(':').trim();
          });
          classDefs[mCd[1]] = styleMap;
          return;
        }

        // class A,B className
        const mCl = stripped.match(/^class\s+([A-Za-z0-9_,\s-]+)\s+([A-Za-z0-9_-]+);?$/i);
        if (mCl) {
          const cname = mCl[2];
          mCl[1].split(',').map(x => x.trim()).filter(Boolean).forEach(id => {
            if (nodesById[id]) nodesById[id].cls = cname;
          });
          return;
        }
        if (/^(?:style|linkStyle|click)\s+/i.test(stripped)) return;

        const curSg = subgraphStack.length ? subgraphStack[subgraphStack.length - 1] : '';

        // Edge chain parsing: supports A --> B --> C, A & B -->|"lbl"| C, dashed -.->, thick ==>
        edgeRe.lastIndex = 0;
        const matches = [];
        let mm;
        while ((mm = edgeRe.exec(stripped)) !== null) {
          matches.push({
            index: mm.index,
            end: mm.index + mm[0].length,
            raw: mm[0].trim(),
            label: (mm[1] || mm[2] || mm[3] || mm[4] || mm[5] || '').trim().replace(/^["']|["']$/g, ''),
          });
        }

        if (matches.length) {
          const segments = [];
          let cursor = 0;
          matches.forEach(m => {
            segments.push(stripped.slice(cursor, m.index).trim());
            cursor = m.end;
          });
          segments.push(stripped.slice(cursor).trim());

          for (let i = 0; i < matches.length; i++) {
            const leftParts = segments[i].split('&').map(x => x.trim()).filter(Boolean);
            const rightParts = segments[i + 1].split('&').map(x => x.trim()).filter(Boolean);
            const isDashed = matches[i].raw.includes('-.');
            const isThick = matches[i].raw.includes('==');
            leftParts.forEach(lp => {
              const ln = ensureNode(parseMermaidNodeToken(lp), curSg);
              rightParts.forEach(rp => {
                const rn = ensureNode(parseMermaidNodeToken(rp), curSg);
                if (ln && rn) {
                  edges.push({
                    from: ln.id,
                    to: rn.id,
                    label: matches[i].label,
                    dashed: isDashed,
                    thick: isThick,
                  });
                }
              });
            });
          }
          return;
        }

        // Standalone node declaration
        const standalone = parseMermaidNodeToken(stripped.replace(/;$/, ''));
        if (standalone) {
          ensureNode(standalone, curSg);
        } else {
          errors.push(`Line ${lineIdx + 1}: unrecognized syntax "${stripped.slice(0, 60)}"`);
        }
      });

      const finalDir = overrideDir || (direction === 'LR' || direction === 'RL' ? 'LR' : 'TD');
      const nodes = nodeOrder.map(id => {
        const n = nodesById[id];
        const inferredKind =
          n.cls && NODE_TYPES[n.cls] ? n.cls :
          n.shape === 'stadium' ? 'trigger' :
          n.shape === 'diamond' ? 'branch' :
          n.shape === 'hexagon' ? 'parallel' :
          n.shape === 'circle' ? 'merge' :
          n.shape === 'subroutine' ? 'subskill' : 'step';
        return Object.assign({}, n, { kind: inferredKind, phase: n.subgraph || 'Mermaid Compiled' });
      });
      const dag = validateDagAcyclicJS(nodes, edges);
      return { direction: finalDir, nodes, edges, classDefs, subgraphs, dag, errors };
    }

    function renderCompiledMermaidSVG(compiled, zoom = 0.95) {
      const { direction, nodes, edges, classDefs, dag } = compiled;
      if (!nodes.length) {
        return `<svg viewBox="0 0 420 140" width="420" height="140"><text x="210" y="75" text-anchor="middle" fill="var(--text-dim)" font-size="13">No Mermaid nodes compiled. Check syntax on the right.</text></svg>`;
      }
      const isLR = direction === 'LR';
      const nodeW = isLR ? 196 : 216;
      const nodeH = isLR ? 64 : 62;
      const gapX = isLR ? 68 : 28;
      const gapY = isLR ? 26 : 52;
      const pad = 34;

      const waves = dag.waves && dag.waves.length ? dag.waves : [nodes.map(n => n.id)];
      const maxPerWave = Math.max(1, ...waves.map(w => w.length));
      const pos = {};
      const byId = {};
      nodes.forEach(n => { byId[n.id] = n; });

      if (isLR) {
        const totalH = maxPerWave * nodeH + (maxPerWave - 1) * gapY;
        waves.forEach((wIds, wIdx) => {
          const x = pad + wIdx * (nodeW + gapX);
          const colH = wIds.length * nodeH + (wIds.length - 1) * gapY;
          const startY = pad + (totalH - colH) / 2;
          wIds.forEach((id, rIdx) => {
            pos[id] = { x, y: startY + rIdx * (nodeH + gapY), w: nodeW, h: nodeH };
          });
        });
      } else {
        const totalW = maxPerWave * nodeW + (maxPerWave - 1) * gapX;
        waves.forEach((wIds, wIdx) => {
          const y = pad + wIdx * (nodeH + gapY);
          const rowW = wIds.length * nodeW + (wIds.length - 1) * gapX;
          const startX = pad + (totalW - rowW) / 2;
          wIds.forEach((id, cIdx) => {
            pos[id] = { x: startX + cIdx * (nodeW + gapX), y, w: nodeW, h: nodeH };
          });
        });
      }

      const svgW = Math.max(440, Math.round(Object.values(pos).reduce((m, p) => Math.max(m, p.x + p.w), 0) + pad));
      const svgH = Math.max(220, Math.round(Object.values(pos).reduce((m, p) => Math.max(m, p.y + p.h), 0) + pad));
      const renderW = Math.max(60, Math.round(svgW * zoom));
      const renderH = Math.max(40, Math.round(svgH * zoom));

      const cycleSet = new Set();
      (dag.cycles || []).forEach(c => c.forEach(id => cycleSet.add(id)));

      let svg = `<svg id="mermaid-compiled-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${svgW} ${svgH}" data-vb-w="${svgW}" data-vb-h="${svgH}" style="width:${renderW}px;height:${renderH}px;max-width:none;">`;
      svg += `<defs>
        <marker id="mmd-arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="var(--border-strong)"/>
        </marker>
        <marker id="mmd-arr-yes" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#10B981"/>
        </marker>
        <marker id="mmd-arr-err" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#EF4444"/>
        </marker>
      </defs>`;

      // Subgraph translucent containers
      const sgGroups = {};
      nodes.forEach(n => {
        if (!n.subgraph || !pos[n.id]) return;
        if (!sgGroups[n.subgraph]) sgGroups[n.subgraph] = [];
        sgGroups[n.subgraph].push(pos[n.id]);
      });
      Object.entries(sgGroups).forEach(([title, boxes]) => {
        const minX = Math.min(...boxes.map(b => b.x)) - 14;
        const minY = Math.min(...boxes.map(b => b.y)) - 24;
        const maxX = Math.max(...boxes.map(b => b.x + b.w)) + 14;
        const maxY = Math.max(...boxes.map(b => b.y + b.h)) + 12;
        svg += `<rect class="dep-cluster-box" x="${minX}" y="${minY}" width="${maxX - minX}" height="${maxY - minY}" rx="12"/>`;
        svg += `<text x="${minX + 10}" y="${minY + 15}" font-size="10.5" font-weight="700" fill="var(--text-dim)">${esc(title)}</text>`;
      });

      // Edges
      edges.forEach(e => {
        const a = pos[e.from], b = pos[e.to];
        if (!a || !b) return;
        const x1 = isLR ? a.x + a.w : a.x + a.w / 2;
        const y1 = isLR ? a.y + a.h / 2 : a.y + a.h;
        const x2 = isLR ? b.x : b.x + b.w / 2;
        const y2 = isLR ? b.y + b.h / 2 : b.y;

        let d;
        if (isLR) {
          const dx = Math.max(28, Math.abs(x2 - x1) * 0.45);
          d = x2 >= x1
            ? `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
            : `M ${x1} ${y1} C ${x1 + 40} ${y1 - 65}, ${x2 - 40} ${y2 - 65}, ${x2} ${y2}`;
        } else {
          const dy = Math.max(24, Math.abs(y2 - y1) * 0.48);
          d = y2 >= y1
            ? `M ${x1} ${y1} C ${x1} ${y1 + dy}, ${x2} ${y2 - dy}, ${x2} ${y2}`
            : `M ${x1} ${a.y + a.h / 2} C ${x1 + 110} ${a.y - 30}, ${x2 + 110} ${b.y - 30}, ${x2} ${b.y}`;
        }

        const up = String(e.label || '').toUpperCase();
        const isCyc = cycleSet.has(e.from) && cycleSet.has(e.to) && (isLR ? x2 <= x1 : y2 <= y1);
        const stroke = isCyc ? '#EF4444' : (up === 'YES' || up === 'OUI') ? '#10B981' : 'var(--border-strong)';
        const marker = isCyc ? 'url(#mmd-arr-err)' : (up === 'YES' || up === 'OUI') ? 'url(#mmd-arr-yes)' : 'url(#mmd-arr)';
        const dash = isCyc || e.dashed ? 'stroke-dasharray="5 4"' : '';
        svg += `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${e.thick ? 3 : 1.9}" ${dash} marker-end="${marker}"/>`;

        if (e.label) {
          const mx = (x1 + x2) / 2;
          const my = (y1 + y2) / 2;
          const bw = Math.max(38, e.label.length * 6.8 + 14);
          svg += `<rect x="${mx - bw / 2}" y="${my - 9.5}" width="${bw}" height="19" rx="9.5" fill="var(--bg-card)" stroke="${stroke}" stroke-width="1.2"/>`;
          svg += `<text x="${mx}" y="${my + 3.5}" text-anchor="middle" font-size="9.5" font-weight="700" fill="${stroke}">${esc(e.label)}</text>`;
        }
      });

      // Mermaid Shapes
      nodes.forEach(n => {
        const p = pos[n.id];
        if (!p) return;
        const cd = (n.cls && classDefs[n.cls]) ? classDefs[n.cls] : null;
        const meta = NODE_TYPES[n.kind] || NODE_TYPES.step;
        const fill = cd && cd.fill ? cd.fill : 'var(--bg-card)';
        const stroke = cycleSet.has(n.id) ? '#EF4444' : (cd && cd.stroke ? cd.stroke : meta.accent);
        const txtColor = cd && cd.color ? cd.color : 'var(--text-main)';
        const dash = cd && cd['stroke-dasharray'] ? `stroke-dasharray="${esc(cd['stroke-dasharray'])}"` : '';
        const sw = cd && cd['stroke-width'] ? parseFloat(cd['stroke-width']) || 1.8 : 1.8;

        svg += `<g transform="translate(${p.x},${p.y})">`;
        if (n.shape === 'stadium') {
          svg += `<rect width="${p.w}" height="${p.h}" rx="${p.h / 2}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
        } else if (n.shape === 'diamond') {
          svg += `<polygon points="${p.w / 2},0 ${p.w},${p.h / 2} ${p.w / 2},${p.h} 0,${p.h / 2}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
        } else if (n.shape === 'hexagon') {
          svg += `<polygon points="16,0 ${p.w - 16},0 ${p.w},${p.h / 2} ${p.w - 16},${p.h} 16,${p.h} 0,${p.h / 2}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
        } else if (n.shape === 'circle') {
          svg += `<rect width="${p.w}" height="${p.h}" rx="28" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
          svg += `<rect x="4" y="4" width="${p.w - 8}" height="${p.h - 8}" rx="24" fill="none" stroke="${stroke}" stroke-opacity="0.35" stroke-width="1"/>`;
        } else if (n.shape === 'subroutine') {
          svg += `<rect width="${p.w}" height="${p.h}" rx="8" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
          svg += `<line x1="10" y1="0" x2="10" y2="${p.h}" stroke="${stroke}" stroke-width="1.4"/>`;
          svg += `<line x1="${p.w - 10}" y1="0" x2="${p.w - 10}" y2="${p.h}" stroke="${stroke}" stroke-width="1.4"/>`;
        } else {
          svg += `<rect width="${p.w}" height="${p.h}" rx="${n.shape === 'round' ? 14 : 9}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
        }

        const lines = wrapSvgLines(n.label || n.id, n.shape === 'diamond' ? 20 : 25, 2);
        const startY = lines.length === 1 ? p.h / 2 + 4 : p.h / 2 - 4;
        lines.forEach((ln, li) => {
          svg += `<text x="${p.w / 2}" y="${startY + li * 14}" text-anchor="middle" font-size="11" font-weight="600" fill="${txtColor}">${esc(ln)}</text>`;
        });
        svg += `<text x="${p.w - 10}" y="13" text-anchor="end" font-size="8.5" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" fill="${txtColor}" opacity="0.65">${esc(n.id)}</text>`;
        svg += `</g>`;
      });

      svg += '</svg>';
      return svg;
    }

    function yamlQuoteJS(v) {
      return '"' + String(v || '').replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\r?\n/g, ' ').trim() + '"';
    }

    function serializeSkillToMarkdownJS(s) {
      const nodes = s.workflow.nodes || [];
      const edges = s.workflow.edges || [];
      const dag = validateDagAcyclicJS(nodes, edges);
      if (!dag.is_acyclic) {
        const cyc = dag.cycles.length ? dag.cycles[0].join(' → ') : 'cycle';
        throw new Error(`Cycle detected (${cyc}). Resolve cycle before serializing.`);
      }
      const slug = String(s.name || s.id || 'new-dag-skill').trim().toLowerCase();
      const allowed = [];
      (s.allowed_tools || []).forEach(t => { if (t && !allowed.includes(t)) allowed.push(t); });
      nodes.forEach(n => (n.tools || []).forEach(t => { if (t && !t.includes(' ') && !allowed.includes(t)) allowed.push(t); }));

      const fm = [
        '---',
        `name: ${slug}`,
        `description: ${yamlQuoteJS(s.description || 'Acyclic DAG workflow skill.')}`,
        `license: ${s.license || 'Apache-2.0'}`,
      ];
      if (allowed.length) {
        fm.push('allowed-tools:');
        allowed.forEach(t => fm.push(`  - ${t}`));
      }
      const md = s.metadata || {};
      fm.push('metadata:');
      fm.push(`  owner: ${yamlQuoteJS(md.owner || 'enterprise-workflow')}`);
      fm.push(`  version: ${yamlQuoteJS(md.version || '1.0.0')}`);
      ['team', 'maintainer', 'contact', 'domain', 'lifecycle', 'last_reviewed', 'superseded_by'].forEach(gk => {
        if (md[gk]) fm.push(`  ${gk}: ${yamlQuoteJS(md[gk])}`);
      });
      fm.push('  workflow_mode: "dag"');
      fm.push(`  trigger_type: ${yamlQuoteJS(s.trigger_type || 'manual')}`);
      if (s.trigger_schedule) fm.push(`  trigger_schedule: ${yamlQuoteJS(s.trigger_schedule)}`);
      if (s.trigger_event) fm.push(`  trigger_event: ${yamlQuoteJS(s.trigger_event)}`);
      if (Array.isArray(s.input_variables) && s.input_variables.length) {
        fm.push('  input_variables:');
        s.input_variables.forEach(v => fm.push(`    - ${yamlQuoteJS(v)}`));
      }
      if (allowed.length) {
        fm.push('  adk_additional_tools:');
        allowed.forEach(t => fm.push(`    - ${t}`));
      }
      fm.push('---');

      const incoming = {};
      edges.forEach(e => {
        if (!e.from || !e.to) return;
        if (!incoming[e.to]) incoming[e.to] = [];
        incoming[e.to].push([e.from, (e.label || '').trim()]);
      });

      const byId = {};
      nodes.forEach(n => { byId[n.id] = n; });
      const ordered = dag.topo_order.filter(id => byId[id] && byId[id].kind !== 'trigger');
      nodes.forEach(n => { if (n.kind !== 'trigger' && !ordered.includes(n.id)) ordered.push(n.id); });

      const title = slug.split('-').map(w => w ? w[0].toUpperCase() + w.slice(1) : '').join(' ');
      const body = [`# ${title}`, ''];
      const phaseOrder = [];
      const phaseMap = {};
      ordered.forEach(id => {
        const n = byId[id];
        const ph = (n.phase || '1. Workflow').trim();
        if (!phaseMap[ph]) { phaseMap[ph] = []; phaseOrder.push(ph); }
        phaseMap[ph].push(n);
      });

      phaseOrder.forEach(ph => {
        body.push(`## ${ph}`);
        phaseMap[ph].forEach(n => {
          const deps = incoming[n.id] || [];
          const depStr = deps.length ? deps.map(([p, l]) => (l ? `${p} [${l}]` : p)).join(', ') : 'none';
          const parts = [`type: ${n.kind || 'step'}`, `after: ${depStr}`];
          if (n.output_var) parts.push(`output: ${n.output_var}`);
          if (n.kind === 'merge' && (n.join_policy === 'all' || n.join_policy === 'any')) {
            parts.push(`join: ${n.join_policy}`);
          }
          const detailText = String(n.detail || n.label || 'Step').trim();
          const lines = detailText.split(/\r?\n/);
          body.push(`- **[${n.id}]** \`(${parts.join(' | ')})\` ${lines[0]}`);
          lines.slice(1).forEach(ln => { if (ln.trim()) body.push(`    ${ln}`); });
        });
        body.push('');
      });
      return fm.join('\n') + '\n\n' + body.join('\n').trim() + '\n';
    }

    function recomputeSkillDerived(s) {
      const wf = s.workflow;
      const dag = validateDagAcyclicJS(wf.nodes, wf.edges);
      wf.dag = dag;
      wf.mermaid = renderMermaidClient(wf.nodes, wf.edges, STATE.mermaidDir);
      delete STATE.mermaidDraftBySkill[s.id];
      const toolSet = new Set(s.allowed_tools || []);
      const subSet = new Set();
      let toolsCnt = 0, brCnt = 0, hitlCnt = 0, guardCnt = 0, parCnt = 0, merCnt = 0;
      wf.nodes.forEach(n => {
        (n.tools || []).forEach(t => toolSet.add(t));
        (n.subskills || []).forEach(sb => subSet.add(sb));
        if (n.kind === 'tool') toolsCnt++;
        else if (n.kind === 'branch') brCnt++;
        else if (n.kind === 'hitl') hitlCnt++;
        else if (n.kind === 'guardrail') guardCnt++;
        else if (n.kind === 'parallel') parCnt++;
        else if (n.kind === 'merge') merCnt++;
      });
      wf.tools = Array.from(toolSet).sort();
      wf.subskills = Array.from(subSet).sort();
      wf.stats = {
        phases: new Set(wf.nodes.filter(n => n.kind !== 'trigger').map(n => n.phase || 'Workflow')).size,
        steps: wf.nodes.filter(n => n.kind !== 'trigger').length,
        tools: toolsCnt,
        branches: brCnt,
        hitl_gates: hitlCnt,
        guardrails: guardCnt,
        parallel_nodes: parCnt,
        merge_nodes: merCnt,
        waves: dag.max_depth,
        max_parallelism: dag.max_parallelism,
        edges: dag.edge_count,
        is_acyclic: dag.is_acyclic,
      };
      if (dag.is_acyclic) {
        try {
          s.full_skill_md = serializeSkillToMarkdownJS(s);
          delete s.content_sha256;
        } catch (_) {}
      }
      const slugOk = /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(s.name || '') && (s.name || '').length <= 64;
      const descLen = (s.description || '').length;
      const checks = [
        { status: 'PASS', rule: 'Root file named `SKILL.md` (exact case)' },
        { status: slugOk ? 'PASS' : 'FAIL', rule: slugOk ? `Valid \`name\` identifier (\`${s.name}\`, kebab-case <= 64)` : `Invalid \`name\` identifier (\`${s.name}\`)` },
        { status: descLen >= 1 && descLen <= 1024 ? 'PASS' : 'FAIL', rule: `Compliant \`description\` field (${descLen} / 1024 chars)` },
      ];
      if (!dag.is_acyclic) {
        const cyc = dag.cycles.length ? dag.cycles[0].join(' → ') : 'cycle detected';
        checks.push({ status: 'FAIL', rule: `Cyclic DAG graph prohibited: ${cyc}` });
      } else if (dag.orphans.length) {
        checks.push({ status: 'WARN', rule: `Acyclic DAG (${dag.max_depth} waves) with ${dag.orphans.length} unreachable node(s): ${dag.orphans.join(', ')}` });
      } else {
        checks.push({ status: 'PASS', rule: `Valid Acyclic DAG (${dag.max_depth} wave(s), max parallelism ×${dag.max_parallelism}, ${dag.fan_in_nodes.length} fan-in merge(s))` });
      }
      const mdBytes = new TextEncoder().encode(s.full_skill_md || '').length;
      checks.push({ status: mdBytes <= 500000 ? 'PASS' : 'FAIL', rule: `Agent Registry quotas met (${mdBytes} bytes <= 10 MB)` });
      s.compliance = checks;
      invalidateSprawlCache();
    }

    function pushUndoSnapshot(s) {
      if (!STATE.undoStacks[s.id]) STATE.undoStacks[s.id] = [];
      STATE.undoStacks[s.id].push(JSON.stringify({ name: s.name, description: s.description, workflow: s.workflow, extra_files: s.extra_files }));
      if (STATE.undoStacks[s.id].length > 35) STATE.undoStacks[s.id].shift();
      STATE.redoStacks[s.id] = [];
      STATE.dirtyIds.add(s.id);
    }

    function applySnapshot(s, snapJson) {
      const snap = JSON.parse(snapJson);
      s.name = snap.name;
      s.description = snap.description;
      s.workflow = snap.workflow;
      s.extra_files = snap.extra_files || [];
      recomputeSkillDerived(s);
    }

    function undoSkill(s) {
      const st = STATE.undoStacks[s.id];
      if (!st || !st.length) return;
      if (!STATE.redoStacks[s.id]) STATE.redoStacks[s.id] = [];
      STATE.redoStacks[s.id].push(JSON.stringify({ name: s.name, description: s.description, workflow: s.workflow, extra_files: s.extra_files }));
      applySnapshot(s, st.pop());
      showToast('info', 'Undid last DAG change');
      renderAll();
    }

    function redoSkill(s) {
      const st = STATE.redoStacks[s.id];
      if (!st || !st.length) return;
      if (!STATE.undoStacks[s.id]) STATE.undoStacks[s.id] = [];
      STATE.undoStacks[s.id].push(JSON.stringify({ name: s.name, description: s.description, workflow: s.workflow, extra_files: s.extra_files }));
      applySnapshot(s, st.pop());
      showToast('info', 'Redid DAG change');
      renderAll();
    }

    /* ========= Accessible Toast Notifications ========= */
    function showToast(kind, text) {
      const stack = document.getElementById('toast-stack');
      if (!stack) return;
      const el = document.createElement('div');
      el.className = `toast ${kind || 'info'}`;
      el.setAttribute('role', 'status');
      el.setAttribute('aria-live', 'polite');
      el.textContent = text;
      stack.appendChild(el);
      setTimeout(() => { el.remove(); }, 4800);
    }

    /* ========= Pure-JS PKZIP Builder ========= */
    function crc32Bytes(u8) {
      let crc = 0xFFFFFFFF;
      for (let i = 0; i < u8.length; i++) {
        crc ^= u8[i];
        for (let b = 0; b < 8; b++) crc = (crc >>> 1) ^ (0xEDB88320 & -(crc & 1));
      }
      return (crc ^ 0xFFFFFFFF) >>> 0;
    }

    function buildZipBlob(entries) {
      const enc = new TextEncoder();
      const parts = [];
      const central = [];
      let offset = 0;
      entries.forEach(({ name, content }) => {
        const nameBytes = enc.encode(name);
        const dataBytes = content instanceof Uint8Array ? content : enc.encode(String(content || ''));
        const crc = crc32Bytes(dataBytes);
        const lh = new ArrayBuffer(30);
        const dv = new DataView(lh);
        dv.setUint32(0, 0x04034b50, true);
        dv.setUint16(4, 20, true);
        dv.setUint16(6, 0x0800, true);
        dv.setUint16(8, 0, true);
        dv.setUint32(14, crc, true);
        dv.setUint32(18, dataBytes.length, true);
        dv.setUint32(22, dataBytes.length, true);
        dv.setUint16(26, nameBytes.length, true);
        parts.push(new Uint8Array(lh), nameBytes, dataBytes);

        const ch = new ArrayBuffer(46);
        const cdv = new DataView(ch);
        cdv.setUint32(0, 0x02014b50, true);
        cdv.setUint16(4, 20, true);
        cdv.setUint16(6, 20, true);
        cdv.setUint16(8, 0x0800, true);
        cdv.setUint16(10, 0, true);
        cdv.setUint32(16, crc, true);
        cdv.setUint32(20, dataBytes.length, true);
        cdv.setUint32(24, dataBytes.length, true);
        cdv.setUint16(28, nameBytes.length, true);
        cdv.setUint32(42, offset, true);
        central.push(new Uint8Array(ch), nameBytes);
        offset += 30 + nameBytes.length + dataBytes.length;
      });
      const cdSize = central.reduce((a, b) => a + b.length, 0);
      const eocd = new ArrayBuffer(22);
      const edv = new DataView(eocd);
      edv.setUint32(0, 0x06054b50, true);
      edv.setUint16(8, entries.length, true);
      edv.setUint16(10, entries.length, true);
      edv.setUint32(12, cdSize, true);
      edv.setUint32(16, offset, true);
      return new Blob([...parts, ...central, new Uint8Array(eocd)], { type: 'application/zip' });
    }

    function triggerDownloadBlob(blob, filename) {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1200);
    }

    /* ========= Floating Zoom HUD (10% - 200% + Fit + Slider) ========= */
    function renderZoomHudHtml(zoomKey) {
      const pct = Math.round(getZoom(zoomKey) * 100);
      return `<div class="zoom-hud" data-zoom-hud="${esc(zoomKey)}" role="group" aria-label="Canvas zoom controls">
        <button type="button" class="btn-ghost btn-xs" data-z-step="${esc(zoomKey)}" data-dir="-1" title="Zoom out (down to 10%)">−</button>
        <input type="range" class="zoom-slider" data-z-slider="${esc(zoomKey)}" min="10" max="200" step="5" value="${pct}" aria-label="Zoom percentage" aria-valuetext="${pct}%">
        <button type="button" class="btn-ghost btn-xs" data-z-step="${esc(zoomKey)}" data-dir="1" title="Zoom in (up to 200%)">+</button>
        <span class="zoom-hud-pct" data-z-pct="${esc(zoomKey)}">${pct}%</span>
        <span style="width:1px;height:14px;background:var(--border);"></span>
        <button type="button" class="zoom-preset-btn ${pct === 10 ? 'active' : ''}" data-z-set="${esc(zoomKey)}" data-val="0.10">10%</button>
        <button type="button" class="zoom-preset-btn ${pct === 25 ? 'active' : ''}" data-z-set="${esc(zoomKey)}" data-val="0.25">25%</button>
        <button type="button" class="zoom-preset-btn ${pct === 50 ? 'active' : ''}" data-z-set="${esc(zoomKey)}" data-val="0.50">50%</button>
        <button type="button" class="zoom-preset-btn ${pct === 100 ? 'active' : ''}" data-z-set="${esc(zoomKey)}" data-val="1.00">100%</button>
        <button type="button" class="zoom-preset-btn" data-z-fit="${esc(zoomKey)}" title="Fit diagram to viewport">Fit</button>
      </div>`;
    }

    function syncZoomSliderUI(slider, pct) {
      if (!slider) return;
      slider.value = String(pct);
      slider.style.setProperty('--attr-min', slider.min || '10');
      slider.style.setProperty('--attr-max', slider.max || '200');
      slider.style.setProperty('--control-value', String(pct));
      slider.setAttribute('aria-valuetext', `${pct}%`);
    }

    function applyZoomLive(root, zoomKey, nextZoom) {
      const z = clampZoom(nextZoom);
      STATE.zooms[zoomKey] = z;
      const pct = Math.round(z * 100);
      const shell = root.querySelector(`[data-canvas-shell="${zoomKey}"]`);
      const svg = shell ? shell.querySelector('svg[data-vb-w]') : null;
      if (svg) {
        const vbW = Number(svg.dataset.vbW) || 700;
        const vbH = Number(svg.dataset.vbH) || 400;
        svg.style.width = `${Math.max(60, Math.round(vbW * z))}px`;
        svg.style.height = `${Math.max(40, Math.round(vbH * z))}px`;
      }
      const hud = root.querySelector(`[data-zoom-hud="${zoomKey}"]`);
      if (hud) {
        const pctEl = hud.querySelector(`[data-z-pct="${zoomKey}"]`);
        if (pctEl) pctEl.textContent = `${pct}%`;
        syncZoomSliderUI(hud.querySelector(`[data-z-slider="${zoomKey}"]`), pct);
        hud.querySelectorAll('[data-z-set]').forEach(b => {
          b.classList.toggle('active', Math.round(Number(b.dataset.val) * 100) === pct);
        });
      }
    }

    function wireZoomControls(root) {
      root.querySelectorAll('[data-z-slider]').forEach(sl => {
        const key = sl.dataset.zSlider;
        syncZoomSliderUI(sl, Math.round(getZoom(key) * 100));
        sl.addEventListener('input', () => {
          applyZoomLive(root, key, Number(sl.value) / 100);
        });
      });
      root.querySelectorAll('[data-z-step]').forEach(btn => {
        btn.addEventListener('click', () => {
          const key = btn.dataset.zStep;
          const dir = Number(btn.dataset.dir);
          const cur = getZoom(key);
          const step = (cur < 0.50 || (cur === 0.50 && dir < 0)) ? 0.05 : 0.15;
          applyZoomLive(root, key, cur + dir * step);
        });
      });
      root.querySelectorAll('[data-z-set]').forEach(btn => {
        btn.addEventListener('click', () => {
          applyZoomLive(root, btn.dataset.zSet, Number(btn.dataset.val));
        });
      });
      root.querySelectorAll('[data-z-fit]').forEach(btn => {
        btn.addEventListener('click', () => {
          const key = btn.dataset.zFit;
          const shell = root.querySelector(`[data-canvas-shell="${key}"]`);
          const box = shell ? shell.querySelector('.svg-canvas-box') : null;
          const svg = shell ? shell.querySelector('svg[data-vb-w]') : null;
          if (!box || !svg) return;
          const vbW = Number(svg.dataset.vbW) || 700;
          const vbH = Number(svg.dataset.vbH) || 400;
          const availW = Math.max(180, box.clientWidth - 40);
          const availH = Math.max(180, box.clientHeight - 84);
          const fit = Math.min(availW / vbW, availH / vbH, 1.25);
          applyZoomLive(root, key, clampZoom(fit));
        });
      });
      // Ctrl / Cmd + Wheel smooth zoom on every canvas shell
      root.querySelectorAll('[data-canvas-shell]').forEach(shell => {
        const key = shell.dataset.canvasShell;
        const box = shell.querySelector('.svg-canvas-box');
        if (!box) return;
        box.addEventListener('wheel', (ev) => {
          if (!ev.ctrlKey && !ev.metaKey) return;
          ev.preventDefault();
          const cur = getZoom(key);
          const delta = ev.deltaY > 0 ? -0.08 : 0.08;
          applyZoomLive(root, key, cur + delta);
        }, { passive: false });
      });
    }

    /* ========= Zero-CDN Inline SVG Acyclic DAG Renderer ========= */
    function nodeIconMarkup(kind, tx, ty, color) {
      const icons = {
        trigger:   `<path d="M9 1L2 10h6l-1 7 8-9H9l1-7z" fill="${color}"/>`,
        tool:      `<path d="M13.7 4.3a4 4 0 0 0-5.4 5.4l-5.6 5.6a1 1 0 0 0 1.4 1.4l5.6-5.6a4 4 0 0 0 5.4-5.4l-2.1 2.1-2-2 2.7-1.5z" fill="${color}"/>`,
        parallel:  `<path d="M3 3h4v4H3V3zm8 0h4v4h-4V3zM7 11h4v4H7v-4zM5 7v2h8V7m-4 2v2" stroke="${color}" stroke-width="1.8" fill="none" stroke-linecap="round"/>`,
        merge:     `<path d="M3 4l6 5 6-5M9 9v7" stroke="${color}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`,
        branch:    `<path d="M9 2l7 7-7 7-7-7 7-7z" stroke="${color}" stroke-width="1.8" fill="none"/>`,
        subskill:  `<rect x="2" y="2" width="6" height="6" rx="1.5" fill="${color}"/><rect x="10" y="10" width="6" height="6" rx="1.5" fill="${color}"/><path d="M8 5h4v5" stroke="${color}" stroke-width="1.7" fill="none"/>`,
        hitl:      `<circle cx="9" cy="5.5" r="3" fill="${color}"/><path d="M3 15c0-3 2.7-4.5 6-4.5s6 1.5 6 4.5" stroke="${color}" stroke-width="1.8" fill="none" stroke-linecap="round"/>`,
        guardrail: `<path d="M9 2l6 2.5v4.5c0 3.7-2.6 6.4-6 7.5-3.4-1.1-6-3.8-6-7.5V4.5L9 2z" stroke="${color}" stroke-width="1.8" fill="none"/>`,
        stop:      `<rect x="3.5" y="3.5" width="11" height="11" rx="2.5" fill="${color}"/>`,
        step:      `<circle cx="9" cy="9" r="5" stroke="${color}" stroke-width="2" fill="none"/><circle cx="9" cy="9" r="2" fill="${color}"/>`,
      };
      return `<g transform="translate(${tx},${ty})">${icons[kind] || icons.step}</g>`;
    }

    function wrapSvgLines(text, maxChars, maxLines = 3) {
      const words = String(text || '').trim().split(/\s+/).filter(Boolean);
      const lines = [];
      let cur = '';
      for (const w of words) {
        if (!cur) { cur = w.slice(0, maxChars); continue; }
        if ((cur + ' ' + w).length <= maxChars) cur += ' ' + w;
        else {
          lines.push(cur);
          cur = w.slice(0, maxChars);
          if (lines.length >= maxLines - 1) break;
        }
      }
      if (cur && lines.length < maxLines) lines.push(cur);
      if (lines.length === maxLines && words.join(' ').length > lines.join(' ').length + 2) {
        lines[maxLines - 1] = lines[maxLines - 1].slice(0, Math.max(4, maxChars - 1)) + '…';
      }
      return lines.length ? lines : ['Step'];
    }

    function renderFlowchartSVG(wf, opts = {}) {
      const nodes = wf.nodes || [];
      const edges = wf.edges || [];
      const dag = wf.dag || validateDagAcyclicJS(nodes, edges);
      const skillId = opts.skillId || '';
      const zoomKey = opts.zoomKey || 'flow';
      const zoom = getZoom(zoomKey);
      const custom = (STATE.customPos[skillId] || {});
      const sim = STATE.sim;

      const nodeW = 226;
      const nodeH = 84;
      const colGap = 22;
      const rowGap = 44;
      const leftGutter = 96;
      const rightPad = 24;
      const padY = 24;

      const waves = dag.waves && dag.waves.length ? dag.waves : [nodes.map(n => n.id)];
      const maxCols = Math.max(1, ...waves.map(w => w.length));
      const contentW = maxCols * nodeW + (maxCols - 1) * colGap;
      const totalW = Math.max(660, leftGutter + contentW + rightPad);
      const pos = {};
      const byId = {};
      nodes.forEach(n => { byId[n.id] = n; });

      const waveBands = [];
      waves.forEach((wIds, wIdx) => {
        const y = padY + wIdx * (nodeH + rowGap);
        const rowW = wIds.length * nodeW + (wIds.length - 1) * colGap;
        const availW = totalW - leftGutter - rightPad;
        const startX = leftGutter + Math.max(0, (availW - rowW) / 2);
        wIds.forEach((id, cIdx) => {
          if (custom[id]) pos[id] = { x: custom[id].x, y: custom[id].y, w: nodeW, h: nodeH };
          else pos[id] = { x: startX + cIdx * (nodeW + colGap), y, w: nodeW, h: nodeH };
        });
        waveBands.push({ wIdx, y: y - 11, h: nodeH + 22, count: wIds.length });
      });

      const maxY = Object.values(pos).reduce((m, p) => Math.max(m, p.y + p.h), 260);
      const maxX = Object.values(pos).reduce((m, p) => Math.max(m, p.x + p.w), totalW - rightPad);
      const svgW = Math.round(Math.max(totalW, maxX + rightPad));
      const svgH = Math.round(maxY + 32);
      const renderW = Math.max(66, Math.round(svgW * zoom));
      const renderH = Math.max(40, Math.round(svgH * zoom));

      const cycleSet = new Set();
      (dag.cycles || []).forEach(c => c.forEach(id => cycleSet.add(id)));

      let out = `<svg id="dag-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${svgW} ${svgH}" data-vb-w="${svgW}" data-vb-h="${svgH}" style="width:${renderW}px;height:${renderH}px;max-width:none;">`;
      out += `<defs>
        <marker id="arr-def" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="var(--border-strong)"/>
        </marker>
        <marker id="arr-yes" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#10B981"/>
        </marker>
        <marker id="arr-else" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#64748B"/>
        </marker>
        <marker id="arr-err" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#EF4444"/>
        </marker>
      </defs>`;

      waveBands.forEach(wb => {
        const isParallel = wb.count >= 2;
        out += `<rect class="phase-band" x="10" y="${wb.y}" width="${svgW - 20}" height="${wb.h}" rx="11"/>`;
        out += `<text x="20" y="${wb.y + 20}" font-size="9.5" font-weight="700" fill="var(--text-dim)" letter-spacing="0.06em">WAVE ${wb.wIdx}</text>`;
        if (isParallel) {
          out += `<rect x="18" y="${wb.y + 27}" width="70" height="17" rx="8.5" fill="var(--tint-cyan-bg)" stroke="var(--tint-cyan-bd)"/>`;
          out += `<text x="53" y="${wb.y + 39}" text-anchor="middle" font-size="8.8" font-weight="700" fill="var(--gcp-cyan)">×${wb.count} PARALLEL</text>`;
        } else if (wb.wIdx === 0) {
          out += `<text x="20" y="${wb.y + 34}" font-size="8.8" font-weight="600" fill="var(--text-dim)">ENTRY</text>`;
        }
      });

      edges.forEach((e, idx) => {
        const a = pos[e.from], b = pos[e.to];
        if (!a || !b) return;
        const x1 = a.x + a.w / 2, y1 = a.y + a.h;
        const x2 = b.x + b.w / 2, y2 = b.y;
        const dy = Math.max(22, Math.abs(y2 - y1) * 0.48);
        const d = y2 >= y1
          ? `M ${x1} ${y1} C ${x1} ${y1 + dy}, ${x2} ${y2 - dy}, ${x2} ${y2}`
          : `M ${x1} ${a.y + a.h / 2} C ${x1 + 120} ${a.y - 36}, ${x2 + 120} ${b.y - 36}, ${x2} ${b.y}`;

        const lbl = (e.label || '').trim();
        const upper = lbl.toUpperCase();
        const isCycleEdge = cycleSet.has(e.from) && cycleSet.has(e.to) && y2 <= y1;
        const stroke = isCycleEdge ? '#EF4444'
          : (upper === 'YES' || upper === 'OUI') ? '#10B981'
          : (upper === 'ELSE' || upper === 'SINON') ? '#64748B'
          : 'var(--border-strong)';
        const marker = isCycleEdge ? 'url(#arr-err)'
          : (upper === 'YES' || upper === 'OUI') ? 'url(#arr-yes)'
          : (upper === 'ELSE' || upper === 'SINON') ? 'url(#arr-else)'
          : 'url(#arr-def)';

        out += `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${isCycleEdge ? 2.6 : 1.9}" ${isCycleEdge ? 'stroke-dasharray="6 4"' : ''} marker-end="${marker}" data-edge-idx="${idx}"/>`;
        if (lbl) {
          const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
          const bw = Math.max(38, lbl.length * 7 + 14);
          const bgFill = (upper === 'YES' || upper === 'OUI') ? 'var(--tint-green-bg)' : 'var(--bg-card)';
          out += `<rect x="${mx - bw / 2}" y="${my - 9.5}" width="${bw}" height="19" rx="9.5" fill="${bgFill}" stroke="${stroke}" stroke-width="1.2"/>`;
          out += `<text x="${mx}" y="${my + 3}" text-anchor="middle" font-size="9.5" font-weight="700" fill="${stroke}">${esc(lbl)}</text>`;
        }
      });

      nodes.forEach(n => {
        const p = pos[n.id];
        if (!p) return;
        const meta = NODE_TYPES[n.kind] || NODE_TYPES.step;
        const classes = ['flow-node'];
        if (STATE.selectedNodeId === n.id) classes.push('selected');
        if (cycleSet.has(n.id)) classes.push('cycle-err');
        if (sim && sim.running) {
          if (sim.blocked && sim.pausedNodeId === n.id) classes.push('sim-blocked');
          else if (sim.activeIds.has(n.id)) classes.push('sim-active');
          else if (sim.doneIds.has(n.id)) classes.push('sim-done');
        }
        const lines = wrapSvgLines(n.label || n.id, 27, 2);
        const outChip = n.output_var ? `→ ${n.output_var}` : (n.kind === 'merge' && n.join_policy ? `JOIN ${n.join_policy.toUpperCase()}` : (n.tools && n.tools.length ? n.tools[0] : (n.subskills && n.subskills.length ? '@' + n.subskills[0] : '')));

        out += `<g class="${classes.join(' ')}" data-node-id="${esc(n.id)}" transform="translate(${p.x},${p.y})">`;
        out += `<rect class="node-card" width="${p.w}" height="${p.h}" rx="11" fill="var(--bg-card)" stroke="var(--border-strong)" stroke-width="1.35"/>`;
        out += `<rect x="0" y="0" width="5" height="${p.h}" rx="2.5" fill="${meta.accent}"/>`;
        out += nodeIconMarkup(n.kind, 12, 9, meta.accent);
        out += `<text x="34" y="21" font-size="9.8" font-weight="700" fill="${meta.accent}" letter-spacing="0.04em">${esc(meta.badge)}</text>`;
        out += `<text x="${p.w - 10}" y="21" text-anchor="end" font-size="9.8" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-weight="700" fill="var(--text-dim)">${esc(n.id)}</text>`;
        lines.forEach((ln, li) => {
          out += `<text x="13" y="${41 + li * 15}" font-size="11.4" font-weight="600" fill="var(--text-main)"><tspan>${esc(ln)}</tspan></text>`;
        });
        if (outChip) {
          const shortChip = outChip.length > 29 ? outChip.slice(0, 28) + '…' : outChip;
          out += `<text x="13" y="${p.h - 9}" font-size="9.3" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" fill="var(--text-dim)">${esc(shortChip)}</text>`;
        }
        out += `</g>`;
      });

      out += '</svg>';
      return out;
    }

    /* ========= Enterprise Layered & Clustered Dependency Graph ========= */
    function computeComponentLayers(compIds, outMap, inMap) {
      const compSet = new Set(compIds);
      const inDeg = {};
      compIds.forEach(id => { inDeg[id] = 0; });
      compIds.forEach(u => {
        (outMap[u] || []).forEach(v => {
          if (compSet.has(v)) inDeg[v] = (inDeg[v] || 0) + 1;
        });
      });

      const layerOf = {};
      const remIn = Object.assign({}, inDeg);
      const queue = compIds.filter(id => remIn[id] === 0);
      compIds.forEach(id => { layerOf[id] = 0; });
      const visited = new Set();
      while (queue.length) {
        const u = queue.shift();
        visited.add(u);
        (outMap[u] || []).forEach(v => {
          if (!compSet.has(v)) return;
          layerOf[v] = Math.max(layerOf[v] || 0, (layerOf[u] || 0) + 1);
          remIn[v] -= 1;
          if (remIn[v] === 0) queue.push(v);
        });
      }
      compIds.forEach(id => { if (!visited.has(id)) layerOf[id] = 1; });

      const layerMap = {};
      compIds.forEach(id => {
        const l = layerOf[id] || 0;
        if (!layerMap[l]) layerMap[l] = [];
        layerMap[l].push(id);
      });
      const layerKeys = Object.keys(layerMap).map(Number).sort((a, b) => a - b);
      const layers = layerKeys.map(k => layerMap[k].sort());

      for (let li = 1; li < layers.length; li++) {
        const prevIdx = {};
        layers[li - 1].forEach((id, idx) => { prevIdx[id] = idx; });
        layers[li].sort((a, b) => {
          const avg = (nid) => {
            const parents = (inMap[nid] || []).filter(p => prevIdx[p] !== undefined);
            if (!parents.length) return 999;
            return parents.reduce((s, p) => s + prevIdx[p], 0) / parents.length;
          };
          return avg(a) - avg(b) || a.localeCompare(b);
        });
      }
      return layers;
    }

    function buildFilteredDependencyModel() {
      const q = (STATE.depSearch || '').trim().toLowerCase();
      const filteredCatalog = CATALOG.filter(s => {
        if (STATE.depSourceFilter !== 'all' && (s.source_type || 'local') !== STATE.depSourceFilter) return false;
        if (STATE.depCategoryFilter !== 'all' && (s.category || 'general') !== STATE.depCategoryFilter) return false;
        if (!q) return true;
        return (s.id || '').toLowerCase().includes(q)
          || (s.name || '').toLowerCase().includes(q)
          || (s.description || '').toLowerCase().includes(q);
      });

      const known = {};
      CATALOG.forEach(s => { known[s.id.toLowerCase()] = s.id; known[(s.name || '').toLowerCase()] = s.id; });
      const visibleSet = new Set(filteredCatalog.map(s => s.id));

      const allEdges = [];
      const seen = new Set();
      filteredCatalog.forEach(s => {
        (s.workflow.subskills || []).forEach(sub => {
          const target = known[sub.toLowerCase()] || sub;
          const k = `${s.id}->${target}`;
          if (s.id !== target && !seen.has(k)) {
            seen.add(k);
            const inCatalog = CATALOG.some(c => c.id === target);
            allEdges.push({ source: s.id, target, external: !inCatalog });
          }
        });
      });

      const externalEdgeCount = allEdges.filter(e => e.external).length;
      const edges = STATE.depShowExternal ? allEdges : allEdges.filter(e => !e.external);

      const connectedSet = new Set();
      edges.forEach(e => { connectedSet.add(e.source); connectedSet.add(e.target); });

      const connectedIds = Array.from(connectedSet);
      const standaloneSkills = filteredCatalog.filter(s => !connectedSet.has(s.id));

      const outMap = {};
      const inMap = {};
      const undirMap = {};
      connectedIds.forEach(id => { outMap[id] = []; inMap[id] = []; undirMap[id] = []; });
      edges.forEach(e => {
        if (outMap[e.source] && !outMap[e.source].includes(e.target)) {
          outMap[e.source].push(e.target);
          inMap[e.target].push(e.source);
          undirMap[e.source].push(e.target);
          undirMap[e.target].push(e.source);
        }
      });

      // Partition connected skills into independent weakly connected chains
      const seenComp = new Set();
      const components = [];
      connectedIds.forEach(startId => {
        if (seenComp.has(startId)) return;
        const compIds = [];
        const qComp = [startId];
        seenComp.add(startId);
        while (qComp.length) {
          const cur = qComp.shift();
          compIds.push(cur);
          (undirMap[cur] || []).forEach(nb => {
            if (!seenComp.has(nb)) {
              seenComp.add(nb);
              qComp.push(nb);
            }
          });
        }
        const compSet = new Set(compIds);
        const compEdgeCount = edges.filter(e => compSet.has(e.source) && compSet.has(e.target)).length;
        const layers = computeComponentLayers(compIds, outMap, inMap);
        components.push({ ids: compIds, layers, edgeCount: compEdgeCount });
      });

      components.sort((a, b) => b.ids.length - a.ids.length || b.edgeCount - a.edgeCount || a.ids[0].localeCompare(b.ids[0]));

      return { filteredCatalog, visibleSet, edges, externalEdgeCount, connectedIds, standaloneSkills, components, outMap, inMap };
    }

    function renderDependencySVG(model) {
      const { edges, connectedIds, standaloneSkills, components, outMap, inMap } = model;
      const zoom = getZoom('deps');
      const cardW = 244;
      const cardH = 74;
      const layerGapX = 88;
      const rowGapY = 20;
      const padX = 32;
      const padY = 28;
      const shelfGapX = 26;
      const shelfGapY = 24;
      const shelfMaxW = 1180;

      const pos = {};
      let curY = padY;
      let maxRight = 820;
      const sectionHeaders = [];
      const clusterBoxes = [];

      // Section 1: Connected Delegation Chains Packed in Multi-Column Horizontal Shelves
      if (components.length) {
        sectionHeaders.push({
          x: padX,
          y: curY + 12,
          text: `CONNECTED DELEGATION ARCHITECTURE (${connectedIds.length} skills · ${edges.length} links · ${components.length} chain${components.length === 1 ? '' : 's'})`,
        });
        curY += 28;

        let shelfX = padX;
        let shelfY = curY;
        let shelfRowH = 0;

        components.forEach((comp, ci) => {
          const maxRows = Math.max(1, ...comp.layers.map(l => l.length));
          const innerW = comp.layers.length * cardW + Math.max(0, comp.layers.length - 1) * layerGapX;
          const innerH = maxRows * cardH + Math.max(0, maxRows - 1) * rowGapY;
          const boxW = Math.max(320, innerW + 32);
          const boxH = innerH + 46;

          if (shelfX > padX && shelfX + boxW > shelfMaxW) {
            shelfX = padX;
            shelfY += shelfRowH + shelfGapY;
            shelfRowH = 0;
          }

          const innerStartX = shelfX + 16;
          const innerStartY = shelfY + 32;

          comp.layers.forEach((layerIds, li) => {
            const x = innerStartX + li * (cardW + layerGapX);
            const colH = layerIds.length * cardH + Math.max(0, layerIds.length - 1) * rowGapY;
            const startY = innerStartY + (innerH - colH) / 2;
            layerIds.forEach((id, ri) => {
              pos[id] = { x, y: startY + ri * (cardH + rowGapY), w: cardW, h: cardH };
            });
          });

          const chainTitle = components.length > 1
            ? `Delegation Chain ${ci + 1} (${comp.ids.length} skills · ${comp.edgeCount} link${comp.edgeCount === 1 ? '' : 's'})`
            : `Primary Delegation Chain (${comp.ids.length} skills · ${comp.edgeCount} link${comp.edgeCount === 1 ? '' : 's'})`;
          clusterBoxes.push({ x: shelfX, y: shelfY, w: boxW, h: boxH, title: chainTitle });

          maxRight = Math.max(maxRight, shelfX + boxW + padX);
          shelfX += boxW + shelfGapX;
          shelfRowH = Math.max(shelfRowH, boxH);
        });

        curY = shelfY + shelfRowH + 34;
      }

      // Section 2: Standalone / Independent Skills Grouped by Domain Category
      if (STATE.depViewMode === 'clustered' && standaloneSkills.length) {
        sectionHeaders.push({ x: padX, y: curY + 12, text: `INDEPENDENT SKILLS GROUPED BY DOMAIN (${standaloneSkills.length})` });
        curY += 28;

        const byCat = {};
        standaloneSkills.forEach(s => {
          const lbl = s.category_label || 'General & Ops';
          if (!byCat[lbl]) byCat[lbl] = [];
          byCat[lbl].push(s);
        });
        const catNames = Object.keys(byCat).sort((a, b) => byCat[b].length - byCat[a].length || a.localeCompare(b));
        const cols = Math.min(4, Math.max(2, Math.floor((Math.max(maxRight, 1080) - padX * 2) / (cardW + 18))));

        catNames.forEach(cname => {
          const list = byCat[cname];
          const boxTop = curY;
          const innerTop = boxTop + 32;
          const gapX = 18;
          const gapY = 16;
          list.forEach((s, i) => {
            const c = i % cols;
            const r = Math.floor(i / cols);
            pos[s.id] = { x: padX + c * (cardW + gapX), y: innerTop + r * (cardH + gapY), w: cardW, h: cardH };
            maxRight = Math.max(maxRight, pos[s.id].x + cardW + padX + 12);
          });
          const rows = Math.ceil(list.length / cols);
          const boxH = 32 + rows * cardH + (rows - 1) * gapY + 16;
          const boxW = Math.min(cols, list.length) * cardW + Math.max(0, Math.min(cols, list.length) - 1) * gapX + 28;
          clusterBoxes.push({ x: padX - 14, y: boxTop, w: Math.max(320, boxW), h: boxH, title: `${cname} (${list.length})` });
          curY += boxH + 22;
        });
      }

      const renderedIds = Object.keys(pos);
      if (!renderedIds.length) {
        return `<svg viewBox="0 0 600 180" data-vb-w="600" data-vb-h="180" style="width:600px;height:180px;">
          <text x="300" y="92" text-anchor="middle" fill="var(--text-dim)" font-size="13">
            No inter-skill delegations match the current filter. Switch to "All Skills (Clustered)" to view standalone skills.
          </text>
        </svg>`;
      }

      const svgW = Math.round(Math.max(760, maxRight + 16));
      const svgH = Math.round(Math.max(260, curY + 20));
      const renderW = Math.max(80, Math.round(svgW * zoom));
      const renderH = Math.max(50, Math.round(svgH * zoom));

      // Focus neighborhood calculation
      const focusId = STATE.depFocusId && pos[STATE.depFocusId] ? STATE.depFocusId : null;
      const focusHits = new Set();
      if (focusId) {
        focusHits.add(focusId);
        (inMap[focusId] || []).forEach(id => focusHits.add(id));
        (outMap[focusId] || []).forEach(id => focusHits.add(id));
      }

      let svg = `<svg class="dep-svg ${focusId ? 'has-focus' : ''}" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${svgW} ${svgH}" data-vb-w="${svgW}" data-vb-h="${svgH}" style="width:${renderW}px;height:${renderH}px;max-width:none;">
        <defs>
          <marker id="dep-arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#7C3AED"/>
          </marker>
          <marker id="dep-arr-in" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
            <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#1A73E8"/>
          </marker>
        </defs>`;

      sectionHeaders.forEach(sh => {
        svg += `<text x="${sh.x}" y="${sh.y}" font-size="10.5" font-weight="700" letter-spacing="0.06em" fill="var(--text-dim)">${esc(sh.text)}</text>`;
      });

      clusterBoxes.forEach(cb => {
        svg += `<rect class="dep-cluster-box" x="${cb.x}" y="${cb.y}" width="${cb.w}" height="${cb.h}" rx="14"/>`;
        if (cb.title) {
          svg += `<text x="${cb.x + 14}" y="${cb.y + 21}" font-size="11.5" font-weight="700" fill="var(--text-main)">${esc(cb.title)}</text>`;
        }
      });

      // Smooth Horizontal Port-to-Port Cubic Bézier Edges (zero crisscrossing over card text!)
      edges.forEach(e => {
        const a = pos[e.source], b = pos[e.target];
        if (!a || !b) return;
        const x1 = a.x + a.w;
        const y1 = a.y + a.h / 2;
        const x2 = b.x;
        const y2 = b.y + b.h / 2;
        const dx = Math.max(36, Math.abs(x2 - x1) * 0.48);
        const d = x2 >= x1
          ? `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
          : `M ${x1} ${y1} C ${x1 + 52} ${y1 - 56}, ${x2 - 52} ${y2 - 56}, ${x2} ${y2}`;

        const isFocusHit = focusId && (e.source === focusId || e.target === focusId);
        const isIncoming = focusId && e.target === focusId;
        const stroke = isIncoming ? '#1A73E8' : '#7C3AED';
        const marker = isIncoming ? 'url(#dep-arr-in)' : 'url(#dep-arr)';
        const cls = `dep-edge${isFocusHit ? ' focus-hit' : ''}`;
        svg += `<path class="${cls}" d="${d}" fill="none" stroke="${stroke}" stroke-width="2" ${e.external ? 'stroke-dasharray="5 4"' : ''} marker-end="${marker}"/>`;
      });

      // Clean Source-Color-Coded Cards with Connection Port Dots
      renderedIds.forEach(id => {
        const p = pos[id];
        const sk = CATALOG.find(c => c.id === id);
        const isExt = !sk;
        const srcType = isExt ? 'external' : (sk.source_type || 'local');
        const accent = SOURCE_ACCENTS[srcType] || '#64748B';
        const inCnt = (inMap[id] || []).length;
        const outCnt = (outMap[id] || []).length;
        const isCenter = focusId === id;
        const isHit = !focusId || focusHits.has(id);
        const isActive = id === STATE.activeId;
        const classes = ['dep-node'];
        if (isHit) classes.push('focus-hit');
        if (isCenter) classes.push('focus-center');

        const titleTxt = id.length > 26 ? id.slice(0, 25) + '…' : id;
        const subTxt = isExt
          ? 'External Sub-Skill Reference'
          : `${sk.workflow.stats.steps} steps · ${sk.workflow.tools.length} tools · ${(sk.category_label || 'General')}`;

        svg += `<g class="${classes.join(' ')}" data-dep-id="${esc(id)}" transform="translate(${p.x},${p.y})">`;
        svg += `<rect class="dep-card" width="${p.w}" height="${p.h}" rx="11" fill="var(--bg-card)" stroke="${isActive ? '#1A73E8' : (isExt ? '#7C3AED' : 'var(--border-strong)')}" stroke-width="${isActive ? 2.2 : 1.35}" ${isExt ? 'stroke-dasharray="4 3"' : ''}/>`;
        svg += `<rect x="0" y="0" width="5" height="${p.h}" rx="2.5" fill="${accent}"/>`;
        if (inCnt > 0) svg += `<circle cx="0" cy="${p.h / 2}" r="4" fill="#1A73E8" stroke="var(--bg-card)" stroke-width="1.5"/>`;
        if (outCnt > 0) svg += `<circle cx="${p.w}" cy="${p.h / 2}" r="4" fill="#7C3AED" stroke="var(--bg-card)" stroke-width="1.5"/>`;
        svg += `<text x="14" y="25" font-size="11.8" font-weight="700" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" fill="var(--text-main)">${esc(titleTxt)}</text>`;
        svg += `<text x="14" y="43" font-size="10.2" fill="var(--text-dim)">${esc(subTxt.slice(0, 38))}</text>`;
        const pillText = isExt ? 'EXTERNAL' : `${(sk.sub_source || sk.source_label || 'Local').slice(0, 22)}${(inCnt || outCnt) ? ` · ${inCnt}↓ ${outCnt}→` : ''}`;
        svg += `<text x="14" y="61" font-size="9.5" font-weight="600" fill="${accent}">${esc(pillText)}</text>`;
        svg += `</g>`;
      });

      svg += '</svg>';
      return svg;
    }

    function renderDependencyInspector(model) {
      const targetId = STATE.depFocusId || STATE.activeId;
      const sk = CATALOG.find(c => c.id === targetId);
      const callers = model.inMap[targetId] || [];
      const callees = model.outMap[targetId] || [];

      if (!targetId) {
        return `<div class="inspector-card">
          <h3>Dependency Inspector</h3>
          <p style="font-size:12px;color:var(--text-dim);margin:0;line-height:1.5;">
            Click any skill card to spotlight its exact upstream callers and downstream sub-skill delegations while dimming unrelated nodes.
          </p>
        </div>`;
      }
      return `<div class="inspector-card">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:8px;">
          <span class="badge ${sk ? 'info' : 'purple'}">${sk ? 'WORKSPACE SKILL' : 'EXTERNAL REF'}</span>
          ${STATE.depFocusId ? `<button type="button" class="btn-ghost btn-xs" id="btn-dep-clear-focus">Clear Focus</button>` : ''}
        </div>
        <h3 style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;word-break:break-word;">/${esc(targetId)}</h3>
        ${sk ? `<p style="font-size:11.5px;color:var(--text-muted);margin:0 0 10px;line-height:1.45;">${esc((sk.description || '').slice(0, 180))}</p>
        <div style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:11px;">
          ${sourceMetaBadge(sk)}
          <span class="cat-pill">${esc(sk.category_label || 'General')}</span>
        </div>` : `<p style="font-size:11.5px;color:var(--text-dim);margin:0 0 10px;">Referenced by another skill but not yet loaded into this workspace.</p>`}
        <div style="margin-bottom:9px;">
          <div style="font-size:10.5px;font-weight:700;color:var(--text-dim);margin-bottom:4px;">UPSTREAM CALLERS (${callers.length})</div>
          ${callers.length ? callers.map(c => `<button type="button" class="preset-btn" data-dep-jump="${esc(c)}" style="margin:0 4px 4px 0;">← ${esc(c)}</button>`).join('') : '<span style="font-size:11.5px;color:var(--text-dim);">None (Top-level entry skill)</span>'}
        </div>
        <div style="margin-bottom:12px;">
          <div style="font-size:10.5px;font-weight:700;color:var(--text-dim);margin-bottom:4px;">DOWNSTREAM DELEGATIONS (${callees.length})</div>
          ${callees.length ? callees.map(c => `<button type="button" class="preset-btn" data-dep-jump="${esc(c)}" style="margin:0 4px 4px 0;">→ ${esc(c)}</button>`).join('') : '<span style="font-size:11.5px;color:var(--text-dim);">None (Leaf skill)</span>'}
        </div>
        ${sk ? `<button type="button" class="btn-action btn-sm" id="btn-dep-open-skill" data-open-id="${esc(sk.id)}" style="width:100%;">Open Skill Acyclic DAG →</button>` : ''}
      </div>`;
    }

    /* ========= Wave-by-Wave Dry-Run Simulator ========= */
    function startSimulation(s) {
      const dag = s.workflow.dag || validateDagAcyclicJS(s.workflow.nodes, s.workflow.edges);
      if (!dag.is_acyclic) {
        showToast('err', 'Cannot simulate a cyclic DAG. Break the cycle first.');
        return;
      }
      STATE.sim = {
        running: true,
        waveIdx: 0,
        doneIds: new Set(),
        activeIds: new Set(dag.waves[0] || []),
        skippedIds: new Set(),
        pausedKind: null,
        pausedNodeId: null,
        blocked: false,
        completed: false,
        log: [`Started dry-run on /${s.name} (${dag.waves.length} waves, max parallelism ×${dag.max_parallelism})`],
      };
      renderMain();
    }

    function stopSimulation() {
      STATE.sim = null;
      renderMain();
    }

    function advanceSimulation(s, decisionChoice = null) {
      const sim = STATE.sim;
      if (!sim || !sim.running || sim.completed || sim.blocked) return;
      const dag = s.workflow.dag || validateDagAcyclicJS(s.workflow.nodes, s.workflow.edges);
      const byId = {};
      s.workflow.nodes.forEach(n => { byId[n.id] = n; });

      if (sim.pausedKind === 'hitl') {
        if (decisionChoice === 'reject') {
          sim.blocked = true;
          sim.log.push(`Human Gate ${sim.pausedNodeId} REJECTED — execution safely halted.`);
          renderMain();
          return;
        }
        sim.doneIds.add(sim.pausedNodeId);
        sim.activeIds.delete(sim.pausedNodeId);
        sim.log.push(`Human Gate ${sim.pausedNodeId} APPROVED — proceeding.`);
        sim.pausedKind = null;
        sim.pausedNodeId = null;
      } else if (sim.pausedKind === 'branch') {
        const condId = sim.pausedNodeId;
        const outgoing = s.workflow.edges.filter(e => e.from === condId);
        outgoing.forEach(e => {
          const lbl = (e.label || '').toUpperCase();
          if (decisionChoice && lbl && lbl !== decisionChoice.toUpperCase()) sim.skippedIds.add(e.to);
        });
        sim.doneIds.add(condId);
        sim.activeIds.delete(condId);
        sim.log.push(`Branch ${condId} evaluated → ${decisionChoice || 'DEFAULT'}.`);
        sim.pausedKind = null;
        sim.pausedNodeId = null;
      } else {
        const activeArr = Array.from(sim.activeIds);
        const hitlNode = activeArr.map(id => byId[id]).find(n => n && n.kind === 'hitl');
        if (hitlNode) {
          sim.pausedKind = 'hitl';
          sim.pausedNodeId = hitlNode.id;
          sim.log.push(`Paused at transparent Human Validation Gate [${hitlNode.id}].`);
          renderMain();
          return;
        }
        const branchNode = activeArr.map(id => byId[id]).find(n => n && n.kind === 'branch');
        if (branchNode) {
          sim.pausedKind = 'branch';
          sim.pausedNodeId = branchNode.id;
          sim.log.push(`Evaluating conditional router [${branchNode.id}]: ${branchNode.label}`);
          renderMain();
          return;
        }
        activeArr.forEach(id => { sim.doneIds.add(id); });
        sim.log.push(`Wave ${sim.waveIdx} completed (${activeArr.join(', ')}).`);
      }

      sim.waveIdx += 1;
      if (sim.waveIdx >= dag.waves.length) {
        sim.activeIds = new Set();
        sim.completed = true;
        sim.log.push('Acyclic DAG dry-run completed cleanly (0 cycles, 100% deterministic).');
      } else {
        const nextWave = (dag.waves[sim.waveIdx] || []).filter(id => !sim.skippedIds.has(id));
        sim.activeIds = new Set(nextWave);
      }
      renderMain();
    }

    function renderSimBannerHtml(s) {
      const sim = STATE.sim;
      if (!sim || !sim.running) return '';
      const cls = sim.blocked ? 'rejected' : sim.completed ? 'complete' : sim.pausedKind === 'hitl' ? 'hitl-pause' : '';
      const lastMsg = sim.log[sim.log.length - 1] || '';
      let actions = '';
      if (sim.pausedKind === 'hitl') {
        actions = `
          <button type="button" class="btn-action btn-sm" id="btn-sim-approve">✓ Approve &amp; Continue</button>
          <button type="button" class="btn-danger btn-sm" id="btn-sim-reject">✕ Reject &amp; Halt</button>
        `;
      } else if (sim.pausedKind === 'branch') {
        const condOut = s.workflow.edges.filter(e => e.from === sim.pausedNodeId).map(e => e.label).filter(Boolean);
        const optA = condOut[0] || 'YES';
        const optB = condOut[1] || 'ELSE';
        actions = `
          <button type="button" class="btn-action btn-sm" data-sim-branch="${esc(optA)}">Take ${esc(optA)} Branch</button>
          <button type="button" class="btn-secondary btn-sm" data-sim-branch="${esc(optB)}">Take ${esc(optB)} Branch</button>
        `;
      } else if (!sim.completed && !sim.blocked) {
        actions = `<button type="button" class="btn-action btn-sm" id="btn-sim-next">Step Next Wave →</button>`;
      }
      return `<div class="sim-banner ${cls}">
        <div class="sim-banner-text">
          <strong>Dry-Run Simulator · Wave ${sim.waveIdx}</strong> — ${esc(lastMsg)}
        </div>
        <div class="sim-actions">
          ${actions}
          <button type="button" class="btn-secondary btn-sm" id="btn-sim-stop">Stop</button>
        </div>
      </div>`;
    }

    /* ========= Studio Mutation Helpers ========= */
    function generateNodeId(s, kind) {
      const pfx = { trigger: 'TRIG', parallel: 'SPLIT', merge: 'JOIN', branch: 'COND', hitl: 'HITL', guardrail: 'GUARD', subskill: 'SUB', tool: 'TOOL', stop: 'END', step: 'S' }[kind] || 'S';
      const used = new Set(s.workflow.nodes.map(n => n.id));
      let i = 1;
      while (used.has(pfx + i)) i++;
      return pfx + i;
    }

    function addNodeToSkill(s, kind) {
      pushUndoSnapshot(s);
      const id = generateNodeId(s, kind);
      const defaults = {
        step: { phase: '1. Execution', label: 'New LLM reasoning step' },
        tool: { phase: '1. Execution', label: 'Call MCP tool or local script' },
        parallel: { phase: '1. Parallel Fan-Out', label: 'Split into concurrent parallel branches' },
        merge: { phase: '2. Fan-In Merge', label: 'Consolidate parallel branch outputs', join_policy: 'all' },
        branch: { phase: '2. Decision', label: 'IF threshold exceeded ?' },
        subskill: { phase: '1. Delegation', label: 'Delegate to @sub-skill' },
        hitl: { phase: '3. Governance', label: 'Pause for explicit Human Approval' },
        guardrail: { phase: '3. Governance', label: 'Never expose internal tokens or secrets' },
        stop: { phase: '3. Deliverable', label: 'Finalize output and archive' },
      }[kind] || { phase: '1. Execution', label: 'New step' };

      const node = Object.assign({ id, kind, detail: defaults.label, tools: [], subskills: [] }, defaults);
      s.workflow.nodes.push(node);

      const anchor = STATE.selectedNodeId && s.workflow.nodes.some(n => n.id === STATE.selectedNodeId)
        ? STATE.selectedNodeId
        : (s.workflow.nodes.length >= 2 ? s.workflow.nodes[s.workflow.nodes.length - 2].id : 'TRIG');
      if (anchor && anchor !== id) s.workflow.edges.push({ from: anchor, to: id, label: '' });
      STATE.selectedNodeId = id;
      recomputeSkillDerived(s);
      showToast('ok', `Added ${NODE_TYPES[kind].label} [${id}]`);
      renderAll();
    }

    function addEdgeWithCycleGuard(s, fromId, toId, label = '') {
      if (!fromId || !toId) {
        showToast('err', 'Select both source and target nodes.');
        return false;
      }
      const candidateEdges = s.workflow.edges.concat([{ from: fromId, to: toId, label: label.trim() }]);
      const check = validateDagAcyclicJS(s.workflow.nodes, candidateEdges);
      if (!check.is_acyclic) {
        const cyc = check.cycles.length ? check.cycles[0].join(' → ') : `${fromId} → ${toId}`;
        showToast('err', `Cycle Guard Blocked Edge! Cycle detected: ${cyc}`);
        const alertEl = document.getElementById('cycle-guard-alert');
        if (alertEl) {
          alertEl.style.display = 'block';
          alertEl.textContent = `Blocked cyclic back-edge (${fromId} → ${toId}): forms loop ${cyc}. Strict Acyclic DAG enforced.`;
        }
        return false;
      }
      pushUndoSnapshot(s);
      s.workflow.edges = candidateEdges;
      recomputeSkillDerived(s);
      showToast('ok', `Connected ${fromId} → ${toId}${label ? ` [${label}]` : ''}`);
      renderAll();
      return true;
    }

    function removeEdgeFromSkill(s, idx) {
      pushUndoSnapshot(s);
      s.workflow.edges.splice(idx, 1);
      recomputeSkillDerived(s);
      renderAll();
    }

    function removeNodeFromSkill(s, nodeId) {
      if (nodeId === 'TRIG') {
        showToast('warn', 'The root Trigger node cannot be removed.');
        return;
      }
      pushUndoSnapshot(s);
      s.workflow.nodes = s.workflow.nodes.filter(n => n.id !== nodeId);
      s.workflow.edges = s.workflow.edges.filter(e => e.from !== nodeId && e.to !== nodeId);
      if (STATE.selectedNodeId === nodeId) STATE.selectedNodeId = 'TRIG';
      recomputeSkillDerived(s);
      showToast('info', `Removed node [${nodeId}]`);
      renderAll();
    }

    function duplicateActiveSkill(s) {
      let baseSlug = `${s.name || s.id}-copy`;
      let idx = 2;
      while (CATALOG.some(c => c.id === baseSlug)) { baseSlug = `${s.name || s.id}-copy-${idx++}`; }
      const clone = JSON.parse(JSON.stringify(s));
      clone.id = baseSlug;
      clone.name = baseSlug;
      clone.urn = `urn:skill:studio:draft:${baseSlug}`;
      clone.source_type = 'local';
      clone.source_label = 'Studio Draft';
      clone.sub_source = 'Studio Draft';
      delete clone.registry_resource;
      const trig = clone.workflow.nodes.find(n => n.kind === 'trigger');
      if (trig) trig.label = '/' + baseSlug;
      recomputeSkillDerived(clone);
      CATALOG.unshift(clone);
      STATE.activeId = clone.id;
      STATE.dirtyIds.add(clone.id);
      showToast('ok', `Duplicated as /${baseSlug}`);
      renderAll();
    }

    function downloadSkillMarkdown(s) {
      recomputeSkillDerived(s);
      triggerDownloadBlob(new Blob([s.full_skill_md || ''], { type: 'text/markdown;charset=utf-8' }), `${s.name || s.id}-SKILL.md`);
      showToast('ok', `Downloaded ${s.name || s.id}-SKILL.md`);
    }

    function downloadSkillZip(s) {
      recomputeSkillDerived(s);
      if (!s.workflow.dag.is_acyclic) {
        showToast('err', 'Cannot export .zip while DAG contains a cycle.');
        return;
      }
      const slug = s.name || s.id;
      const entries = [{ name: `${slug}/SKILL.md`, content: s.full_skill_md || '' }];
      (s.extra_files || []).forEach(ef => {
        if (ef.path && ef.content != null) entries.push({ name: `${slug}/${ef.path}`, content: ef.content });
      });
      triggerDownloadBlob(buildZipBlob(entries), `${slug}.zip`);
      showToast('ok', `Exported Agent Registry bundle ${slug}.zip (${entries.length} file(s))`);
    }

    async function saveActiveSkill(s) {
      if (!CAPS.writable) {
        downloadSkillZip(s);
        return;
      }
      recomputeSkillDerived(s);
      const existsOnDisk = s.scan_state === 'PAIRED_ZIP' || s.scan_state === 'LOCAL_DIR';
      const url = existsOnDisk ? `/api/skill/${encodeURIComponent(s.id)}` : '/api/skills';
      const method = existsOnDisk ? 'PUT' : 'POST';
      try {
        const res = await fetch(url, {
          method,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: s.name,
            description: s.description,
            license: s.license,
            metadata: s.metadata,
            trigger_type: s.trigger_type,
            trigger_schedule: s.trigger_schedule,
            trigger_event: s.trigger_event,
            input_variables: s.input_variables,
            allowed_tools: s.allowed_tools,
            nodes: s.workflow.nodes,
            edges: s.workflow.edges,
            extra_files: s.extra_files || [],
            deleted_files: s._deleted_files || [],
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        const idx = CATALOG.findIndex(c => c.id === s.id);
        if (idx >= 0 && data.skill) {
          CATALOG[idx] = data.skill;
          STATE.activeId = data.skill.id;
          STATE.dirtyIds.delete(s.id);
          STATE.dirtyIds.delete(data.skill.id);
        }
        showToast('ok', `Saved /${data.skill.name} and rebuilt dist/${data.skill.name}.zip`);
        renderAll();
      } catch (err) {
        showToast('err', `Save failed: ${err.message}`);
      }
    }

    /* ========= Live GCP Locations & Engines Discovery ========= */
    function populateDiscoverySelects(info) {
      if (!info) return;
      const arLocSel = document.getElementById('conn-ar-location');
      const stLocSel = document.getElementById('conn-store-location');
      const stEngSel = document.getElementById('conn-store-engine');
      const pubLocSel = document.getElementById('pub-location');
      const pubEngSel = document.getElementById('pub-engine');

      const arLocs = (info.agent_registry_locations || []).length
        ? info.agent_registry_locations
        : [{ id: 'global', display_name: 'global' }, { id: 'eu', display_name: 'eu' }, { id: 'us', display_name: 'us' }];
      const locHtml = arLocs.map(l => `<option value="${esc(l.id)}">${esc(l.id)}${l.display_name && l.display_name !== l.id ? ` (${esc(l.display_name)})` : ''}</option>`).join('');

      [arLocSel, pubLocSel].forEach(sel => {
        if (!sel) return;
        const prev = sel.value || 'global';
        safeSetHTML(sel, locHtml);
        if (arLocs.some(l => l.id === prev)) sel.value = prev;
      });

      if (stLocSel) {
        const deLocs = (info.discovery_engine_locations || ['global', 'eu', 'us']);
        const merged = Array.from(new Set([...deLocs, ...arLocs.slice(0, 10).map(l => l.id)]));
        const prev = stLocSel.value || 'global';
        safeSetHTML(stLocSel, merged.map(l => `<option value="${esc(l)}">${esc(l)}</option>`).join(''));
        if (merged.includes(prev)) stLocSel.value = prev;
      }

      const engines = info.engines || [];
      const engOpts = engines.length
        ? engines.map(e => `<option value="${esc(e.engine_id)}" data-loc="${esc(e.location)}">${esc(e.display_name || e.engine_id)} (${esc(e.engine_id)} · ${esc(e.location)})</option>`).join('')
        : `<option value="${esc(CAPS.defaults.engine_id || 'global-gemini-enterprise')}" data-loc="global">${esc(CAPS.defaults.engine_id || 'global-gemini-enterprise')} (default)</option>`;

      [stEngSel, pubEngSel].forEach(sel => {
        if (!sel) return;
        const prev = sel.value;
        safeSetHTML(sel, engOpts);
        if (prev && Array.from(sel.options).some(o => o.value === prev)) sel.value = prev;
      });

      const cc = info.catalog_counts || {};
      const summaryHtml = `
        <span class="badge info">${arLocs.length} AR locations</span>
        <span class="badge purple">${engines.length} GE engine(s)</span>
        <span class="badge neutral">Private: ${cc.private || 0}</span>
        <span class="badge neutral">GE Store: ${cc.gemini_enterprise || 0}</span>
        <span class="badge neutral">GCP Official: ${cc.google_cloud || 0}</span>
      `;
      safeSetHTML(document.getElementById('discover-summary-ar'), summaryHtml);
      safeSetHTML(document.getElementById('discover-summary-store'), summaryHtml);
    }

    async function discoverGcpSources(project, force = false) {
      const proj = (project || CAPS.defaults.project || '').trim();
      if (!proj) return null;
      if (!force && STATE.discoveredByProject[proj]) {
        populateDiscoverySelects(STATE.discoveredByProject[proj]);
        return STATE.discoveredByProject[proj];
      }
      const statusEl = document.getElementById('conn-status-msg');
      if (statusEl) statusEl.textContent = `Discovering available locations & Gemini Enterprise engines in ${proj}…`;
      try {
        const res = await fetch(`/api/sources/discover?project=${encodeURIComponent(proj)}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        STATE.discoveredByProject[proj] = data;
        populateDiscoverySelects(data);
        if (statusEl) {
          statusEl.textContent = `Discovered ${(data.agent_registry_locations || []).length} locations and ${(data.engines || []).length} Gemini Enterprise engine(s) in ${proj}.`;
        }
        return data;
      } catch (err) {
        if (statusEl) statusEl.textContent = `Discovery note: ${err.message}`;
        return null;
      }
    }

    /* ========= Multi-Source Workspace Merging ========= */
    function mergeSkillsIntoWorkspace(newSkills, mode = 'merge', opts = {}) {
      if (!Array.isArray(newSkills) || !newSkills.length) return;
      let crossSourceCount = 0;
      if (mode === 'replace') {
        CATALOG = newSkills.slice();
      } else {
        newSkills.forEach(rawSk => {
          const sk = Object.assign({}, rawSk);
          const existingIdx = CATALOG.findIndex(c => c.id === sk.id);
          if (existingIdx >= 0) {
            const ex = CATALOG[existingIdx];
            const sameSource = (ex.source_type || 'local') === (sk.source_type || 'local')
              && (ex.sub_source || ex.source_label || '') === (sk.sub_source || sk.source_label || '');
            if (sameSource) {
              CATALOG[existingIdx] = sk;
            } else {
              // Preserve both copies with disambiguated workspace ID so cross-source drift is visible!
              const tag = String(sk.source_type || 'remote').replace(/[^a-z0-9_]+/gi, '_').toLowerCase();
              let altId = `${sk.id}__${tag}`;
              let n = 2;
              while (CATALOG.some(c => c.id === altId)) { altId = `${sk.id}__${tag}_${n++}`; }
              sk.id = altId;
              CATALOG.unshift(sk);
              crossSourceCount++;
            }
          } else {
            CATALOG.unshift(sk);
          }
        });
      }
      if (!opts.keepActiveTab && newSkills.length) {
        const firstId = CATALOG.some(c => c.id === newSkills[0].id) ? newSkills[0].id : CATALOG[0].id;
        STATE.activeId = firstId;
      }
      STATE.selectedNodeId = null;
      STATE.sim = null;
      invalidateSprawlCache();
      if (crossSourceCount > 0) {
        showToast('warn', `Preserved ${crossSourceCount} cross-source duplicate(s) for Drift comparison in Governance`);
      }
      renderAll();
    }

    async function handleDroppedOrSelectedFiles(fileList) {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const hasRelPaths = files.some(f => f.webkitRelativePath && f.webkitRelativePath.includes('/'));
      if (hasRelPaths && !files.every(f => f.name.toLowerCase().endsWith('.zip'))) {
        const textFiles = [];
        for (const f of files) {
          if (f.size > 500000) continue;
          try {
            const content = await f.text();
            textFiles.push({ path: f.webkitRelativePath || f.name, content });
          } catch (_) {}
        }
        try {
          const res = await fetch('/api/import/upload', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ filename: 'local-folder', files: textFiles }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          mergeSkillsIntoWorkspace(data.skills, 'merge');
          showToast('ok', `Imported ${data.count} skill(s) from local folder`);
          document.getElementById('dlg-sources')?.close();
        } catch (err) {
          showToast('err', `Folder import failed: ${err.message}`);
        }
        return;
      }

      let importedTotal = 0;
      for (const f of files) {
        const lower = f.name.toLowerCase();
        try {
          if (lower.endsWith('.zip')) {
            const buf = await f.arrayBuffer();
            const u8 = new Uint8Array(buf);
            let bin = '';
            for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
            const res = await fetch('/api/import/upload', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ filename: f.name, zip_base64: btoa(bin) }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
            mergeSkillsIntoWorkspace(data.skills, 'merge');
            importedTotal += data.count;
          } else {
            const txt = await f.text();
            await compileAndApplyRawMarkdown(txt, null, f.name);
            importedTotal += 1;
          }
        } catch (err) {
          showToast('err', `Failed to import ${f.name}: ${err.message}`);
        }
      }
      if (importedTotal > 0) {
        showToast('ok', `Imported ${importedTotal} skill(s) into workspace`);
        document.getElementById('dlg-sources')?.close();
      }
    }

    async function compileAndApplyRawMarkdown(rawText, targetSkill = null, filenameHint = 'SKILL.md') {
      const cleaned = String(rawText || '').trim();
      if (!cleaned) {
        showToast('err', 'SKILL.md content is empty.');
        return;
      }
      try {
        const res = await fetch('/api/compile-markdown', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            raw_markdown: cleaned,
            slug: targetSkill ? targetSkill.id : undefined,
            source_type: targetSkill ? (targetSkill.source_type || 'local') : 'upload',
            source_label: targetSkill ? (targetSkill.source_label || 'Local Workspace') : `Upload · ${filenameHint}`,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        const compiled = data.skill;
        if (targetSkill) {
          pushUndoSnapshot(targetSkill);
          const preserveReg = targetSkill.registry_resource;
          Object.assign(targetSkill, compiled);
          if (preserveReg) targetSkill.registry_resource = preserveReg;
          delete STATE.mermaidDraftBySkill[targetSkill.id];
          showToast('ok', `Recompiled /${compiled.name} into Acyclic DAG`);
          renderAll();
        } else {
          mergeSkillsIntoWorkspace([compiled], 'merge');
          showToast('ok', `Imported & compiled /${compiled.name}`);
        }
      } catch (err) {
        showToast('err', `Markdown compilation failed: ${err.message}`);
      }
    }

    /* ========= Topbar, Sidebar & Collapsible Filters ========= */
    function updateTopbarSummary() {
      const badgeEl = document.getElementById('connected-summary-text');
      if (badgeEl) {
        const counts = {};
        CATALOG.forEach(s => { const k = s.source_type || 'local'; counts[k] = (counts[k] || 0) + 1; });
        const entries = Object.entries(counts);
        if (!entries.length) {
          badgeEl.textContent = 'No sources';
        } else if (entries.length === 1) {
          const [k, v] = entries[0];
          const name = k === 'agent_registry' ? 'Agent Registry' : k === 'skills_store' ? 'Skills Store' : k === 'upload' ? 'Uploaded' : k === 'github' ? 'GitHub' : 'Local';
          badgeEl.textContent = `${v} ${name}`;
        } else {
          badgeEl.textContent = `${CATALOG.length} skills · ${entries.length} sources`;
        }
      }
      const spBtn = document.getElementById('btn-topbar-sprawl');
      const spTxt = document.getElementById('topbar-sprawl-text');
      if (spBtn && spTxt) {
        const rep = getCachedSprawlReport();
        spTxt.textContent = rep.total_findings
          ? `Health ${rep.health_score} · ${rep.total_findings}`
          : `Health ${rep.health_score}`;
        spBtn.className = 'sprawl-health-btn ' + (rep.health_score >= 80 ? 'healthy' : (rep.health_score >= 55 ? 'warn' : 'critical'));
      }
      const iapEl = document.getElementById('iap-user-pill');
      if (iapEl) {
        if (CAPS.iap_user) {
          iapEl.className = 'iap-pill';
          iapEl.textContent = CAPS.iap_user;
          iapEl.title = `Authenticated via Google Cloud IAP as ${CAPS.iap_user}`;
        } else {
          iapEl.className = 'iap-pill local';
          iapEl.textContent = CAPS.writable ? 'Local' : 'Cloud';
        }
      }
    }

    function renderSourceFilterChips() {
      const box = document.getElementById('source-chips');
      if (!box) return;
      const types = [
        { key: 'all', label: 'All' },
        { key: 'agent_registry', label: 'Registry' },
        { key: 'skills_store', label: 'Store' },
        { key: 'github', label: 'GitHub' },
        { key: 'local', label: 'Local' },
        { key: 'upload', label: 'Uploaded' },
      ];
      const activeTypes = types.filter(t => t.key !== 'all' && CATALOG.some(s => (s.source_type || 'local') === t.key));
      if (activeTypes.length <= 1 && STATE.sourceFilter === 'all') {
        safeSetHTML(box, '');
        box.style.display = 'none';
        return;
      }
      box.style.display = 'flex';
      const markup = types.map(t => {
        const cnt = t.key === 'all' ? CATALOG.length : CATALOG.filter(s => (s.source_type || 'local') === t.key).length;
        if (t.key !== 'all' && cnt === 0 && STATE.sourceFilter !== t.key) return '';
        return `<button type="button" class="source-chip ${STATE.sourceFilter === t.key ? 'active' : ''}" data-src-filter="${t.key}">${t.label} ${cnt}</button>`;
      }).join('');
      safeSetHTML(box, markup);
      box.querySelectorAll('[data-src-filter]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.sourceFilter = btn.dataset.srcFilter;
          STATE.subSourceFilter = 'all';
          renderSidebar();
        });
      });
    }

    function renderSidebarSubFilters() {
      const box = document.getElementById('sidebar-subfilters');
      const toggleBtn = document.getElementById('btn-toggle-filters');
      const badgeDot = document.getElementById('filter-active-badge');
      if (!box) return;
      const basePool = STATE.sourceFilter === 'all'
        ? CATALOG
        : CATALOG.filter(s => (s.source_type || 'local') === STATE.sourceFilter);

      const subMap = {};
      const catMap = {};
      basePool.forEach(s => {
        const ss = s.sub_source || s.source_label || 'Local Workspace';
        subMap[ss] = (subMap[ss] || 0) + 1;
        const ck = s.category || 'general';
        const cl = s.category_label || 'General & Ops';
        if (!catMap[ck]) catMap[ck] = { label: cl, count: 0 };
        catMap[ck].count += 1;
      });

      const subOpts = `<option value="all">All sources (${basePool.length})</option>` +
        Object.entries(subMap).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
          `<option value="${esc(k)}" ${STATE.subSourceFilter === k ? 'selected' : ''}>${esc(k)} (${v})</option>`
        ).join('');

      const catOpts = `<option value="all">All domains</option>` +
        Object.entries(catMap).sort((a, b) => b[1].count - a[1].count).map(([k, obj]) =>
          `<option value="${esc(k)}" ${STATE.categoryFilter === k ? 'selected' : ''}>${esc(obj.label)} (${obj.count})</option>`
        ).join('');

      const traits = [
        { k: 'all', lbl: 'Any' },
        { k: 'pass', lbl: 'PASS' },
        { k: 'parallel', lbl: 'Parallel ×2+' },
        { k: 'hitl', lbl: 'Human gate' },
        { k: 'subskills', lbl: 'Sub-skills' },
        { k: 'sprawl_risk', lbl: 'Sprawl risk' },
        { k: 'unowned', lbl: 'Unowned' },
        { k: 'no_tools', lbl: 'No tools' },
        { k: 'drifting', lbl: 'Drifting' },
      ];
      const activeCount = (STATE.subSourceFilter !== 'all' ? 1 : 0)
        + (STATE.categoryFilter !== 'all' ? 1 : 0)
        + (STATE.traitFilter !== 'all' ? 1 : 0);
      const hasSubActive = activeCount > 0 || STATE.searchQuery.trim() !== '';

      box.classList.toggle('collapsed', !STATE.filtersOpen);
      if (toggleBtn) {
        toggleBtn.classList.toggle('active', STATE.filtersOpen || activeCount > 0);
        toggleBtn.setAttribute('aria-expanded', String(STATE.filtersOpen));
      }
      if (badgeDot) {
        badgeDot.style.display = activeCount > 0 ? 'inline-flex' : 'none';
        badgeDot.textContent = String(activeCount);
      }

      safeSetHTML(box, `
        <div class="subfilter-row">
          <select class="subfilter-select" id="sel-subsource" aria-label="Filter by catalog or sub-source">${subOpts}</select>
          <select class="subfilter-select" id="sel-category" aria-label="Filter by domain category">${catOpts}</select>
        </div>
        <div class="trait-pills">
          ${traits.map(t => `<button type="button" class="trait-pill ${STATE.traitFilter === t.k ? 'active' : ''}" data-trait="${t.k}">${t.lbl}</button>`).join('')}
          ${hasSubActive ? `<button type="button" class="trait-pill" id="btn-clear-subfilters" style="color:var(--g-red);border-color:var(--tint-red-bd);">Reset</button>` : ''}
        </div>
      `);

      document.getElementById('sel-subsource')?.addEventListener('change', (ev) => {
        STATE.subSourceFilter = ev.target.value;
        renderSidebar();
      });
      document.getElementById('sel-category')?.addEventListener('change', (ev) => {
        STATE.categoryFilter = ev.target.value;
        renderSidebar();
      });
      box.querySelectorAll('[data-trait]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.traitFilter = btn.dataset.trait;
          renderSidebar();
        });
      });
      document.getElementById('btn-clear-subfilters')?.addEventListener('click', () => {
        STATE.sourceFilter = 'all';
        STATE.subSourceFilter = 'all';
        STATE.categoryFilter = 'all';
        STATE.traitFilter = 'all';
        STATE.searchQuery = '';
        const inp = document.getElementById('search-input');
        if (inp) inp.value = '';
        renderSidebar();
      });
    }

    function renderSidebar() {
      renderSourceFilterChips();
      renderSidebarSubFilters();
      const list = document.getElementById('skill-list');
      const countEl = document.getElementById('sidebar-count');
      if (!list) return;
      const spRep = getCachedSprawlReport();
      const perSp = spRep.per_skill || {};
      const q = (STATE.searchQuery || '').trim().toLowerCase();
      const filtered = CATALOG.filter(s => {
        if (STATE.sourceFilter !== 'all' && (s.source_type || 'local') !== STATE.sourceFilter) return false;
        const ss = s.sub_source || s.source_label || 'Local Workspace';
        if (STATE.subSourceFilter !== 'all' && ss !== STATE.subSourceFilter) return false;
        if (STATE.categoryFilter !== 'all' && (s.category || 'general') !== STATE.categoryFilter) return false;
        if (STATE.traitFilter === 'pass' && overallStatus(s.compliance) !== 'PASS') return false;
        if (STATE.traitFilter === 'parallel' && ((s.workflow.dag || {}).max_parallelism || 1) < 2) return false;
        if (STATE.traitFilter === 'hitl' && ((s.workflow.stats || {}).hitl_gates || 0) < 1) return false;
        if (STATE.traitFilter === 'subskills' && !(s.workflow.subskills || []).length) return false;
        const ps = perSp[s.id] || {};
        if (STATE.traitFilter === 'sprawl_risk' && (!ps.sprawl_severity || ps.sprawl_severity === 'CLEAN')) return false;
        if (STATE.traitFilter === 'unowned' && ps.ownership_status !== 'UNOWNED' && ps.ownership_status !== 'PLACEHOLDER') return false;
        if (STATE.traitFilter === 'no_tools' && !ps.is_tool_disconnected) return false;
        if (STATE.traitFilter === 'drifting' && !(ps.drift_count > 0 || ps.overlap_count > 0)) return false;
        if (!q) return true;
        return (s.id || '').toLowerCase().includes(q)
          || (s.name || '').toLowerCase().includes(q)
          || (s.description || '').toLowerCase().includes(q)
          || (s.sub_source || s.source_label || '').toLowerCase().includes(q)
          || (s.category_label || '').toLowerCase().includes(q)
          || (s.workflow.tools || []).some(t => t.toLowerCase().includes(q));
      });

      if (countEl) {
        safeSetHTML(countEl, `<span>${filtered.length} of ${CATALOG.length} skills</span>`);
      }

      if (!filtered.length) {
        safeSetHTML(list, `<div class="empty-state" style="padding:28px 14px;">
          <p style="font-size:12.5px;margin:0 0 12px;">No skills match these filters.</p>
          <button type="button" class="btn-secondary btn-sm" id="btn-sidebar-connect">Connect source</button>
        </div>`);
        document.getElementById('btn-sidebar-connect')?.addEventListener('click', () => openSourcesDialog('agent_registry'));
        return;
      }

      const html = filtered.map(s => {
        const st = overallStatus(s.compliance);
        const dag = s.workflow.dag || {};
        const isAcyclic = dag.is_acyclic !== false;
        const dirty = STATE.dirtyIds.has(s.id);
        const ps = perSp[s.id] || {};
        const issuePill = !isAcyclic
          ? '<span class="badge fail" style="font-size:10px;padding:1px 6px;">Cycle</span>'
          : ps.lifecycle === 'deprecated'
            ? '<span class="badge deprecated" style="font-size:10px;padding:1px 6px;">Deprecated</span>'
            : (ps.sprawl_severity && ps.sprawl_severity !== 'CLEAN' && ps.sprawl_severity !== 'LOW')
              ? `<span class="badge ${ps.sprawl_severity.toLowerCase()}" style="font-size:10px;padding:1px 6px;" title="${esc((ps.flags || []).map(f => f.label).join(' · '))}">${esc(ps.sprawl_severity)}</span>`
              : '';
        return `<div class="skill-card ${s.id === STATE.activeId ? 'active' : ''}" data-skill-id="${esc(s.id)}">
          <div class="skill-card-head">
            <div class="skill-card-title">
              <span>/${esc(s.name || s.id)}</span>
              ${dirty ? '<span class="dirty-dot">Edited</span>' : ''}
            </div>
            <span class="skill-status-dot ${st.toLowerCase()}" title="Compliance: ${st}"></span>
          </div>
          <div class="skill-card-desc">${esc(s.description || 'No description provided.')}</div>
          <div class="skill-card-foot">
            <span>${esc(s.sub_source || s.source_label || 'Local')}</span>
            <span>·</span>
            <span>${dag.max_depth || 1}W · ×${dag.max_parallelism || 1}</span>
            ${issuePill}
          </div>
        </div>`;
      }).join('');
      safeSetHTML(list, html);
      list.querySelectorAll('.skill-card').forEach(card => {
        card.addEventListener('click', () => {
          STATE.activeId = card.dataset.skillId;
          STATE.selectedNodeId = null;
          STATE.sim = null;
          renderAll();
        });
      });
    }

    function renderInspectorHtml(node) {
      if (!node) {
        return `<div class="inspector-card">
          <h3>Node inspector</h3>
          <p style="font-size:12.5px;color:var(--text-dim);margin:0;line-height:1.5;">
            Select any node on the canvas to inspect its phase, instructions, bound tools, sub-skill delegations, and output variables.
          </p>
        </div>`;
      }
      const meta = NODE_TYPES[node.kind] || NODE_TYPES.step;
      const toolsHtml = (node.tools || []).length
        ? node.tools.map(t => `<span class="badge pass" style="font-family:monospace;">${esc(t)}</span>`).join(' ')
        : '<span style="color:var(--text-dim);font-size:12px;">None</span>';
      const subsHtml = (node.subskills || []).length
        ? node.subskills.map(sb => `<span class="badge purple">@${esc(sb)}</span>`).join(' ')
        : '<span style="color:var(--text-dim);font-size:12px;">None</span>';

      return `<div class="inspector-card">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;">
          <span class="badge info" style="color:${meta.accent};background:${meta.tint};">${esc(meta.badge)}</span>
          <code style="font-size:11.5px;color:var(--text-dim);">${esc(node.id)}</code>
        </div>
        <h3 style="margin-bottom:4px;">${esc(node.label)}</h3>
        <div style="font-size:11.5px;color:var(--text-dim);margin-bottom:10px;">Phase: <strong>${esc(node.phase || 'Workflow')}</strong></div>
        <div style="font-size:12px;line-height:1.5;color:var(--text-muted);background:var(--bg-app);padding:10px;border-radius:10px;border:1px solid var(--border);margin-bottom:12px;white-space:pre-wrap;">${esc(node.detail || node.label)}</div>
        ${node.output_var ? `<div style="margin-bottom:8px;font-size:12px;">Output: <code>${esc(node.output_var)}</code></div>` : ''}
        ${node.join_policy ? `<div style="margin-bottom:8px;font-size:12px;">Join policy: <span class="badge indigo">${esc(node.join_policy.toUpperCase())}</span></div>` : ''}
        <div style="margin-bottom:10px;"><div style="font-size:10.5px;font-weight:600;color:var(--text-dim);margin-bottom:5px;text-transform:uppercase;letter-spacing:0.04em;">Bound tools &amp; scripts</div>${toolsHtml}</div>
        <div><div style="font-size:10.5px;font-weight:600;color:var(--text-dim);margin-bottom:5px;text-transform:uppercase;letter-spacing:0.04em;">Delegated sub-skills</div>${subsHtml}</div>
      </div>`;
    }

    function renderStudioLeftPane(s) {
      const nodeOpts = s.workflow.nodes.map(n => `<option value="${esc(n.id)}">${esc(n.id)} · ${esc((n.label || '').slice(0, 22))}</option>`).join('');
      const blocks = [
        ['parallel', 'Parallel Fan-Out'],
        ['merge', 'Fan-In Merge (ALL/ANY)'],
        ['tool', 'MCP Tool / Script'],
        ['subskill', 'Sub-Skill (@skill)'],
        ['branch', 'IF / ELSE Router'],
        ['hitl', 'Human Validation Gate'],
        ['guardrail', 'Guardrail Rule'],
        ['step', 'LLM Step'],
        ['stop', 'Stop / Deliverable'],
      ];
      return `<div class="studio-pane">
        <h3>Add block</h3>
        <div class="palette-grid">
          ${blocks.map(([kind, label]) => `<button type="button" class="palette-btn" data-add-kind="${kind}"><span class="palette-dot" style="background:${NODE_TYPES[kind].accent};"></span><span>${label}</span></button>`).join('')}
        </div>

        <hr style="border:none;border-top:1px solid var(--border);margin:14px 0;">
        <h3>Wire edge</h3>
        <div id="cycle-guard-alert" style="display:none;background:var(--tint-red-bg);border:1px solid var(--tint-red-bd);color:var(--g-red);border-radius:10px;padding:8px 10px;font-size:11.5px;font-weight:500;margin-bottom:10px;line-height:1.4;"></div>
        <div class="field">
          <label for="edge-from">From</label>
          <select id="edge-from">${nodeOpts}</select>
        </div>
        <div class="field">
          <label for="edge-to">To</label>
          <select id="edge-to">${nodeOpts}</select>
        </div>
        <div class="field">
          <label for="edge-label">Branch label</label>
          <input type="text" id="edge-label" placeholder="YES, ELSE, or blank">
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="btn-action btn-sm" id="btn-wire-edge" style="flex:1;">Connect</button>
          <button type="button" class="btn-danger btn-sm" id="btn-test-cycle" title="Attempt a back-edge to demonstrate Kahn's Acyclic Cycle Guard">Test cycle</button>
        </div>
      </div>`;
    }

    function renderStudioRightInspector(s) {
      const node = s.workflow.nodes.find(n => n.id === STATE.selectedNodeId) || s.workflow.nodes[0];
      if (!node) return '<div class="studio-pane"><h3>Inspector</h3><p>No nodes.</p></div>';
      const kindOpts = Object.keys(NODE_TYPES).filter(k => k !== 'trigger' || node.kind === 'trigger')
        .map(k => `<option value="${k}" ${node.kind === k ? 'selected' : ''}>${NODE_TYPES[k].label}</option>`).join('');
      const relatedEdges = s.workflow.edges
        .map((e, i) => ({ e, i }))
        .filter(({ e }) => e.from === node.id || e.to === node.id);

      return `<div class="studio-pane">
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
          <h3 style="margin:0;">Edit Node [${esc(node.id)}]</h3>
          ${node.kind !== 'trigger' ? `<button type="button" class="btn-danger btn-xs" id="btn-del-node">Delete</button>` : ''}
        </div>
        <div class="field">
          <label for="ed-node-kind">Block Type</label>
          <select id="ed-node-kind" ${node.kind === 'trigger' ? 'disabled' : ''}>${kindOpts}</select>
        </div>
        <div class="field">
          <label for="ed-node-phase">Workflow Phase</label>
          <input type="text" id="ed-node-phase" value="${esc(node.phase || '')}">
        </div>
        <div class="field">
          <label for="ed-node-label">Display Label</label>
          <input type="text" id="ed-node-label" value="${esc(node.label || '')}">
        </div>
        <div class="field">
          <label for="ed-node-detail">Execution Instructions</label>
          <textarea id="ed-node-detail">${esc(node.detail || '')}</textarea>
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="ed-node-out">Output Var</label>
            <input type="text" id="ed-node-out" value="${esc(node.output_var || '')}" placeholder="ledger_df">
          </div>
          ${node.kind === 'merge' ? `<div class="field">
            <label for="ed-node-join">Join Policy</label>
            <select id="ed-node-join">
              <option value="all" ${node.join_policy !== 'any' ? 'selected' : ''}>ALL</option>
              <option value="any" ${node.join_policy === 'any' ? 'selected' : ''}>ANY</option>
            </select>
          </div>` : `<div class="field">
            <label for="ed-node-tools">Tools</label>
            <input type="text" id="ed-node-tools" value="${esc((node.tools || []).join(', '))}" placeholder="bigquery_...">
          </div>`}
        </div>
        <button type="button" class="btn-action btn-sm" id="btn-apply-node" style="width:100%;">Apply Node Changes</button>

        <hr style="border:none;border-top:1px solid var(--border);margin:12px 0;">
        <h3>Connected Edges (${relatedEdges.length})</h3>
        ${relatedEdges.length ? relatedEdges.map(({ e, i }) => `<div class="edge-item">
          <span>${esc(e.from)} → ${esc(e.to)}${e.label ? ` [${esc(e.label)}]` : ''}</span>
          <button type="button" class="btn-ghost btn-xs" data-del-edge="${i}" aria-label="Remove edge">✕</button>
        </div>`).join('') : '<p style="font-size:11.5px;color:var(--text-dim);">No edges connected.</p>'}

        <hr style="border:none;border-top:1px solid var(--border);margin:12px 0;">
        <h3>Skill Metadata</h3>
        <div class="field">
          <label for="ed-skill-name">Slug (kebab-case)</label>
          <input type="text" id="ed-skill-name" value="${esc(s.name || s.id)}">
        </div>
        <div class="field">
          <label for="ed-skill-desc">Description</label>
          <textarea id="ed-skill-desc" style="min-height:58px;">${esc(s.description || '')}</textarea>
        </div>
        <button type="button" class="btn-secondary btn-sm" id="btn-apply-meta" style="width:100%;">Update Metadata</button>
      </div>`;
    }

    /* ========= Main Workspace Renderer ========= */
    function renderMain() {
      const main = document.getElementById('main-view');
      if (!main) return;
      document.body.classList.toggle('studio-active', STATE.activeTab === 'studio');

      const s = getActiveSkill();
      if (!s) {
        safeSetHTML(main, `<div class="panel empty-state">
          <h2>Welcome to Skill Studio</h2>
          <p style="max-width:520px;margin:0 auto 20px;line-height:1.55;">
            Connect skills from Google Cloud Agent Registry, Gemini Enterprise Skills Store, GitHub, local folders, or <code>.zip</code> bundles — or create a new Acyclic DAG skill.
          </p>
          <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">
            <button type="button" class="btn-action" id="btn-empty-connect">Connect sources</button>
            <button type="button" class="btn-secondary" id="btn-empty-github">Import from GitHub</button>
            <button type="button" class="btn-secondary" id="btn-empty-new">New skill</button>
          </div>
        </div>`);
        document.getElementById('btn-empty-connect')?.addEventListener('click', () => openSourcesDialog('agent_registry'));
        document.getElementById('btn-empty-github')?.addEventListener('click', () => openSourcesDialog('github'));
        document.getElementById('btn-empty-new')?.addEventListener('click', () => openNewSkillDialog());
        return;
      }

      const dag = s.workflow.dag || validateDagAcyclicJS(s.workflow.nodes, s.workflow.edges);
      const st = overallStatus(s.compliance);
      const selNode = s.workflow.nodes.find(n => n.id === STATE.selectedNodeId) || null;
      const depModel = buildFilteredDependencyModel();

      let tabBody = '';
      if (STATE.activeTab === 'flow') {
        tabBody = `
          ${renderSimBannerHtml(s)}
          <div class="canvas-toolbar">
            <div style="display:flex;gap:8px;align-items:center;">
              <button type="button" class="btn-action btn-sm" id="btn-start-sim">${UI_ICO.play}<span>Simulate dry-run</span></button>
              <button type="button" class="btn-ghost btn-sm" id="btn-flow-legend" popovertarget="pop-flow-legend">${UI_ICO.info}<span>Legend</span></button>
              <div id="pop-flow-legend" popover="auto" class="g-popover-card" role="dialog" aria-label="Node legend">
                <div style="font-size:11.5px;font-weight:600;margin-bottom:8px;color:var(--text-main);">DAG Node Types</div>
                <div class="legend-list">
                  <span class="legend-item"><span class="legend-swatch" style="background:#1A73E8"></span>Trigger</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#0284C7"></span>Parallel Fan-Out</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#4F46E5"></span>Fan-In Merge</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#137333"></span>MCP Tool / Script</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#7C3AED"></span>Sub-Skill (@skill)</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#D97706"></span>IF / ELSE Condition</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#E37400"></span>Human Validation Gate</span>
                </div>
              </div>
            </div>
            <span style="font-size:12px;color:var(--text-dim);">${dag.max_depth || 1} waves · max parallelism ×${dag.max_parallelism || 1} · ${s.workflow.nodes.length} nodes</span>
          </div>
          <div class="svg-stage-wrap">
            <div class="canvas-shell" data-canvas-shell="flow">
              <div class="svg-canvas-box">${renderFlowchartSVG(s.workflow, { skillId: s.id, zoomKey: 'flow' })}</div>
              ${renderZoomHudHtml('flow')}
            </div>
            ${renderInspectorHtml(selNode)}
          </div>`;
      } else if (STATE.activeTab === 'studio') {
        tabBody = `
          ${renderSimBannerHtml(s)}
          <div class="canvas-toolbar">
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
              <span class="badge ${dag.is_acyclic ? 'pass' : 'fail'}">${dag.is_acyclic ? `Acyclic · ${dag.max_depth}W · ×${dag.max_parallelism}` : 'Cycle detected'}</span>
              <button type="button" class="btn-ghost btn-sm" id="btn-undo" ${(STATE.undoStacks[s.id] || []).length ? '' : 'disabled'}>${UI_ICO.undo}<span>Undo</span></button>
              <button type="button" class="btn-ghost btn-sm" id="btn-redo" ${(STATE.redoStacks[s.id] || []).length ? '' : 'disabled'}>${UI_ICO.redo}<span>Redo</span></button>
              <button type="button" class="btn-ghost btn-sm" id="btn-auto-layout">${UI_ICO.layout}<span>Auto-layout</span></button>
            </div>
            <div style="display:flex;gap:6px;align-items:center;">
              <button type="button" class="btn-secondary btn-sm" id="btn-start-sim">${UI_ICO.play}<span>Dry-run</span></button>
              <button type="button" class="btn-cloud btn-sm" id="btn-studio-publish">${UI_ICO.cloud}<span>Publish</span></button>
            </div>
          </div>
          <div class="studio-layout">
            ${renderStudioLeftPane(s)}
            <div class="canvas-shell" data-canvas-shell="studio">
              <div class="svg-canvas-box" style="max-height:74vh;">${renderFlowchartSVG(s.workflow, { skillId: s.id, zoomKey: 'studio' })}</div>
              ${renderZoomHudHtml('studio')}
            </div>
            ${renderStudioRightInspector(s)}
          </div>`;
      } else if (STATE.activeTab === 'audit') {
        const wavesHtml = (dag.waves || []).map((wIds, i) => `
          <div class="wave-card">
            <div class="wave-card-title">Wave ${i} ${wIds.length >= 2 ? `· ×${wIds.length} Parallel` : ''}</div>
            <div style="display:flex;flex-wrap:wrap;gap:5px;">
              ${wIds.map(id => `<span class="badge neutral" style="font-family:monospace;">${esc(id)}</span>`).join('')}
            </div>
          </div>`).join('');
        tabBody = `
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Agent Registry &amp; Acyclic DAG compliance</h3>
          <div class="compliance-list" style="margin-bottom:20px;">
            ${(s.compliance || []).map(c => `<div class="compliance-row">
              <span class="badge ${c.status.toLowerCase()}">${esc(c.status)}</span>
              <span>${esc(c.rule)}</span>
            </div>`).join('')}
          </div>
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Topological execution waves (${(dag.waves || []).length})</h3>
          <div class="wave-grid" style="margin-bottom:20px;">${wavesHtml}</div>
          <div class="form-grid-2">
            <div>
              <h3 style="margin:0 0 8px;font-size:13.5px;font-weight:500;">Bound MCP tools &amp; scripts (${s.workflow.tools.length})</h3>
              <div style="display:flex;flex-wrap:wrap;gap:5px;">
                ${s.workflow.tools.length ? s.workflow.tools.map(t => `<span class="badge pass" style="font-family:monospace;">${esc(t)}</span>`).join('') : '<span style="color:var(--text-dim);font-size:12px;">No external tools declared.</span>'}
              </div>
            </div>
            <div>
              <h3 style="margin:0 0 8px;font-size:13.5px;font-weight:500;">Bundle files (${(s.files || []).length})</h3>
              <div style="display:flex;flex-direction:column;gap:5px;">
                ${(s.files || []).map(f => `<div class="edge-item"><span>${esc(f.path)}</span><span style="color:var(--text-dim);">${f.size_bytes} B</span></div>`).join('')}
              </div>
            </div>
          </div>`;
      } else if (STATE.activeTab === 'deps') {
        const allCats = Array.from(new Set(CATALOG.map(c => `${c.category || 'general'}|${c.category_label || 'General & Ops'}`)));
        tabBody = `
          <div class="canvas-toolbar">
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <div class="seg-switch" role="tablist" aria-label="Dependency view mode">
                <button type="button" class="${STATE.depViewMode === 'clustered' ? 'active' : ''}" data-dep-mode="clustered">Clustered</button>
                <button type="button" class="${STATE.depViewMode === 'connected' ? 'active' : ''}" data-dep-mode="connected">Chains (${depModel.connectedIds.length})</button>
              </div>
              <select class="subfilter-select" id="dep-src-filter" style="width:auto;" aria-label="Filter dependency graph by source">
                <option value="all" ${STATE.depSourceFilter === 'all' ? 'selected' : ''}>All sources</option>
                <option value="agent_registry" ${STATE.depSourceFilter === 'agent_registry' ? 'selected' : ''}>Agent Registry</option>
                <option value="skills_store" ${STATE.depSourceFilter === 'skills_store' ? 'selected' : ''}>Skills Store</option>
                <option value="github" ${STATE.depSourceFilter === 'github' ? 'selected' : ''}>GitHub</option>
                <option value="local" ${STATE.depSourceFilter === 'local' ? 'selected' : ''}>Local</option>
                <option value="upload" ${STATE.depSourceFilter === 'upload' ? 'selected' : ''}>Uploaded</option>
              </select>
              <select class="subfilter-select" id="dep-cat-filter" style="width:auto;" aria-label="Filter dependency graph by category">
                <option value="all">All domains</option>
                ${allCats.map(entry => {
                  const [ck, cl] = entry.split('|');
                  return `<option value="${esc(ck)}" ${STATE.depCategoryFilter === ck ? 'selected' : ''}>${esc(cl)}</option>`;
                }).join('')}
              </select>
              <input type="search" id="dep-search-input" class="subfilter-select" style="width:154px;" value="${esc(STATE.depSearch)}" placeholder="Highlight skill…">
              <button type="button" class="trait-pill ${STATE.depShowExternal ? 'active' : ''}" id="btn-dep-toggle-ext" title="Toggle external sub-skill references">External (${depModel.externalEdgeCount})</button>
            </div>
            <div>
              <button type="button" class="btn-ghost btn-sm" id="btn-deps-legend" popovertarget="pop-deps-legend">${UI_ICO.info}<span>Legend</span></button>
              <div id="pop-deps-legend" popover="auto" class="g-popover-card" role="dialog" aria-label="Source legend">
                <div style="font-size:11.5px;font-weight:600;margin-bottom:8px;color:var(--text-main);">Source Origins</div>
                <div class="legend-list">
                  <span class="legend-item"><span class="legend-swatch" style="background:#1A73E8"></span>Agent Registry</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#7C3AED"></span>Skills Store</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#0284C7"></span>GitHub</span>
                  <span class="legend-item"><span class="legend-swatch" style="background:#137333"></span>Local</span>
                </div>
              </div>
            </div>
          </div>
          <div class="svg-stage-wrap">
            <div class="canvas-shell" data-canvas-shell="deps">
              <div class="svg-canvas-box">${renderDependencySVG(depModel)}</div>
              ${renderZoomHudHtml('deps')}
            </div>
            ${renderDependencyInspector(depModel)}
          </div>`;
      } else if (STATE.activeTab === 'code') {
        const curMermaid = STATE.mermaidDraftBySkill[s.id] !== undefined
          ? STATE.mermaidDraftBySkill[s.id]
          : (s.workflow.mermaid || renderMermaidClient(s.workflow.nodes, s.workflow.edges, STATE.mermaidDir));
        const compiledMmd = compileMermaidSourceJS(curMermaid, STATE.mermaidDir);
        const mmdSvg = renderCompiledMermaidSVG(compiledMmd, getZoom('mermaid'));

        const visualPanel = `
          <div>
            <div class="canvas-toolbar" style="margin-bottom:10px;">
              <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                <span class="badge ${compiledMmd.dag.is_acyclic ? 'pass' : 'fail'}">
                  ${compiledMmd.dag.is_acyclic ? `${compiledMmd.nodes.length} nodes · ${compiledMmd.edges.length} edges` : 'Cycle in Mermaid'}
                </span>
                <div class="seg-switch">
                  <button type="button" class="${STATE.mermaidDir === 'TD' ? 'active' : ''}" data-mmd-dir="TD">Top-down</button>
                  <button type="button" class="${STATE.mermaidDir === 'LR' ? 'active' : ''}" data-mmd-dir="LR">Left-right</button>
                </div>
              </div>
              <button type="button" class="btn-secondary btn-xs" id="btn-export-mmd-svg">Export .svg</button>
            </div>
            ${compiledMmd.errors.length ? `<div class="mermaid-error-box">${esc(compiledMmd.errors.slice(0, 3).join(' · '))}</div>` : ''}
            <div class="canvas-shell" data-canvas-shell="mermaid">
              <div class="svg-canvas-box" style="min-height:460px;">${mmdSvg}</div>
              ${renderZoomHudHtml('mermaid')}
            </div>
          </div>`;

        const editorPanel = `
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:10px;flex-wrap:wrap;">
              <h3 style="margin:0;font-size:13px;font-weight:500;">Mermaid source</h3>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button type="button" class="btn-ghost btn-xs" id="btn-copy-mermaid">Copy</button>
                <button type="button" class="btn-secondary btn-xs" id="btn-compile-mermaid">Compile SVG</button>
                <button type="button" class="btn-cloud btn-xs" id="btn-sync-mmd-dag" title="Sync compiled Mermaid nodes & edges into DAG Studio">Sync to DAG</button>
              </div>
            </div>
            <textarea id="mermaid-editor" class="code-box" style="width:100%;height:460px;resize:vertical;">${esc(curMermaid)}</textarea>
          </div>`;

        const skillMdPanel = `
          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
              <h3 style="margin:0;font-size:13.5px;font-weight:500;">SKILL.md bidirectional editor</h3>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn-secondary btn-sm" id="btn-copy-md">Copy SKILL.md</button>
                <button type="button" class="btn-action btn-sm" id="btn-recompile-md">Compile to DAG</button>
              </div>
            </div>
            <textarea id="pro-code-md" class="code-box" style="width:100%;height:480px;resize:vertical;">${esc(s.full_skill_md || '')}</textarea>
          </div>`;

        tabBody = `
          <div class="canvas-toolbar" style="margin-bottom:14px;">
            <div class="seg-switch" role="tablist" aria-label="Mermaid and SKILL.md layout">
              <button type="button" class="${STATE.codeSubView === 'split' ? 'active' : ''}" data-code-view="split">Mermaid split</button>
              <button type="button" class="${STATE.codeSubView === 'visual' ? 'active' : ''}" data-code-view="visual">Diagram only</button>
              <button type="button" class="${STATE.codeSubView === 'skillmd' ? 'active' : ''}" data-code-view="skillmd">SKILL.md</button>
            </div>
            <span style="font-size:12px;color:var(--text-dim);">Zero-CDN live Mermaid &amp; Markdown compiler</span>
          </div>
          ${STATE.codeSubView === 'split' ? `<div class="mermaid-split">${visualPanel}${editorPanel}</div>` : STATE.codeSubView === 'visual' ? visualPanel : skillMdPanel}`;
      } else if (STATE.activeTab === 'sprawl') {
        tabBody = renderSprawlTab(getCachedSprawlReport());
      } else if (STATE.activeTab === 'files') {
        tabBody = renderFilesSecurityTab(s);
      } else if (STATE.activeTab === 'skillops') {
        tabBody = renderSkillOpsTab(s);
      }

      const sprawlReport = getCachedSprawlReport();
      const activeSprawl = (sprawlReport.per_skill || {})[s.id] || {};
      const activeSprawlBadge = activeSprawl.lifecycle === 'deprecated'
        ? '<span class="badge deprecated">Deprecated</span>'
        : (activeSprawl.sprawl_severity && activeSprawl.sprawl_severity !== 'CLEAN' && activeSprawl.sprawl_severity !== 'LOW')
          ? `<span class="badge ${activeSprawl.sprawl_severity.toLowerCase()}" title="${esc((activeSprawl.flags || []).map(f => f.label).join(' · '))}">${esc(activeSprawl.sprawl_severity)} sprawl</span>`
          : '';
      const isDirty = STATE.dirtyIds.has(s.id);
      const bundleFileCount = 1 + (s.extra_files || []).length;

      const markup = `
        <div class="skill-header">
          <div class="skill-header-top">
            <div style="min-width:0;flex:1;">
              <h2 class="skill-heading">
                <code>/${esc(s.name || s.id)}</code>
                <span class="badge ${st.toLowerCase()}">${st}</span>
                ${dag.is_acyclic ? '' : '<span class="badge fail">Cycle detected</span>'}
                ${activeSprawlBadge}
              </h2>
              <p class="skill-desc">${esc(s.description || 'No description provided.')}</p>
              <details class="meta-disclosure">
                <summary>
                  <span class="chev" aria-hidden="true">▸</span>
                  <span>${esc(s.sub_source || s.source_label || 'Local')} · ${esc(s.category_label || 'General')} · ${s.workflow.tools.length} tool(s) · ${s.workflow.stats.hitl_gates || 0} human gate(s) · ${activeSprawl.owner ? `Owner: ${esc(activeSprawl.owner)}` : 'Unowned'}</span>
                </summary>
                <div class="meta-disclosure-body">
                  <div class="header-meta-row">
                    ${sourceMetaBadge(s)}
                    <span class="cat-pill">${esc(s.category_label || 'General')}</span>
                    <span class="urn-chip" title="${esc(s.urn || '')}">${esc(s.urn || '')}</span>
                    <span class="badge neutral">Trigger: ${esc(s.trigger_type || 'manual')}${s.trigger_schedule ? ` (${esc(s.trigger_schedule)})` : ''}</span>
                    <span class="badge neutral">Scan: ${esc(s.scan_state || 'OK')}</span>
                  </div>
                  <div class="metrics-strip">
                    <div class="metric-cell"><span class="metric-lbl">DAG</span><span class="metric-val ${dag.is_acyclic ? 'ok' : 'bad'}">${dag.is_acyclic ? 'Acyclic' : 'Cyclic'}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Waves</span><span class="metric-val">${dag.max_depth || 0}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Max Parallel</span><span class="metric-val">×${dag.max_parallelism || 0}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Fan-In</span><span class="metric-val">${(dag.fan_in_nodes || []).length}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Human Gates</span><span class="metric-val">${s.workflow.stats.hitl_gates || 0}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Tools · Sub-Skills</span><span class="metric-val">${s.workflow.tools.length} · ${s.workflow.subskills.length}</span></div>
                    <div class="metric-cell"><span class="metric-lbl">Governance</span><span class="metric-val ${sprawlReport.health_score >= 80 ? 'ok' : sprawlReport.health_score >= 55 ? '' : 'bad'}">${sprawlReport.health_score}/100</span></div>
                  </div>
                </div>
              </details>
            </div>
            <div class="header-actions">
              ${CAPS.writable && isDirty ? `<button type="button" class="btn-action btn-sm" id="btn-save-skill">${UI_ICO.save}<span>Save</span></button>` : ''}
              <button type="button" class="btn-cloud btn-sm" id="btn-publish-cloud" title="Publish or update in Google Cloud Agent Registry or Gemini Enterprise Skills Store">${UI_ICO.cloud}<span>Publish</span></button>
              <button type="button" class="btn-secondary btn-sm" id="btn-dl-zip">${UI_ICO.download}<span>Export .zip</span></button>
              <button type="button" class="icon-btn" id="btn-skill-more" popovertarget="menu-skill-actions" aria-label="More skill actions" title="More actions">
                ${UI_ICO.more}
              </button>
              <div id="menu-skill-actions" popover="auto" class="g-menu" role="menu" aria-label="Skill actions">
                <button type="button" class="g-menu-item" id="btn-open-git-pr" role="menuitem">${UI_ICO.cloud}<span>Open Git PR / MR</span></button>
                <button type="button" class="g-menu-item" id="btn-dl-md" role="menuitem">${UI_ICO.file}<span>Download SKILL.md</span></button>
                <button type="button" class="g-menu-item" id="btn-dup-skill" role="menuitem">${UI_ICO.copy}<span>Duplicate skill</span></button>
                ${CAPS.writable && !isDirty ? `<button type="button" class="g-menu-item" id="btn-save-skill" role="menuitem">${UI_ICO.save}<span>Save to local disk</span></button>` : ''}
                ${CAPS.writable ? `<div class="g-menu-sep" role="separator"></div><button type="button" class="g-menu-item danger" id="btn-del-skill" role="menuitem">${UI_ICO.trash}<span>Delete skill</span></button>` : ''}
              </div>
            </div>
          </div>

          <div class="tabs" focusgroup="tablist nomemory" role="tablist" aria-label="Skill workspace views">
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'flow' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'flow' ? 'true' : 'false'}" ${STATE.activeTab === 'flow' ? 'focusgroupstart' : ''} data-tab="flow">Flow <span class="tab-count">${s.workflow.nodes.length}</span></button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'studio' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'studio' ? 'true' : 'false'}" ${STATE.activeTab === 'studio' ? 'focusgroupstart' : ''} data-tab="studio">Studio</button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'deps' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'deps' ? 'true' : 'false'}" ${STATE.activeTab === 'deps' ? 'focusgroupstart' : ''} data-tab="deps">Dependencies <span class="tab-count">${depModel.edges.length}</span></button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'code' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'code' ? 'true' : 'false'}" ${STATE.activeTab === 'code' ? 'focusgroupstart' : ''} data-tab="code">Code &amp; Mermaid</button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'files' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'files' ? 'true' : 'false'}" ${STATE.activeTab === 'files' ? 'focusgroupstart' : ''} data-tab="files">Files &amp; Security <span class="tab-count">${bundleFileCount}</span></button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'audit' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'audit' ? 'true' : 'false'}" ${STATE.activeTab === 'audit' ? 'focusgroupstart' : ''} data-tab="audit">Compliance <span class="tab-count">${st}</span></button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'sprawl' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'sprawl' ? 'true' : 'false'}" ${STATE.activeTab === 'sprawl' ? 'focusgroupstart' : ''} data-tab="sprawl">Governance <span class="tab-count">${sprawlReport.total_findings ? sprawlReport.total_findings : '✓'}</span></button>
            <button type="button" role="tab" class="tab-btn ${STATE.activeTab === 'skillops' ? 'active' : ''}" aria-selected="${STATE.activeTab === 'skillops' ? 'true' : 'false'}" ${STATE.activeTab === 'skillops' ? 'focusgroupstart' : ''} data-tab="skillops">SkillOps</button>
          </div>
        </div>

        <div class="panel" role="tabpanel">
          ${tabBody}
        </div>`;

      safeSetHTML(main, markup);
      wireMainEvents(main, s);
    }

    function wireMainEvents(main, s) {
      wirePopovers(main);
      wireZoomControls(main);
      wireAccessibleTablists(main);
      if (STATE.activeTab === 'sprawl') {
        wireSprawlTabEvents(main, getCachedSprawlReport());
      } else if (STATE.activeTab === 'files') {
        wireFilesSecurityEvents(main, s);
      } else if (STATE.activeTab === 'skillops') {
        wireSkillOpsEvents(main, s);
      }

      main.querySelectorAll('[data-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.activeTab = btn.dataset.tab;
          renderMain();
        });
      });
      document.getElementById('btn-publish-cloud')?.addEventListener('click', () => { closePopover('menu-skill-actions'); openPublishDialog(s); });
      document.getElementById('btn-open-git-pr')?.addEventListener('click', () => { closePopover('menu-skill-actions'); openGitPrDialog(s); });
      document.getElementById('btn-studio-publish')?.addEventListener('click', () => openPublishDialog(s));
      document.getElementById('btn-dl-md')?.addEventListener('click', () => { closePopover('menu-skill-actions'); downloadSkillMarkdown(s); });
      document.getElementById('btn-dl-zip')?.addEventListener('click', () => downloadSkillZip(s));
      document.getElementById('btn-dup-skill')?.addEventListener('click', () => { closePopover('menu-skill-actions'); duplicateActiveSkill(s); });
      document.getElementById('btn-save-skill')?.addEventListener('click', () => { closePopover('menu-skill-actions'); saveActiveSkill(s); });
      document.getElementById('btn-del-skill')?.addEventListener('click', () => { closePopover('menu-skill-actions'); openDeleteDialog(s); });

      // Simulator
      document.getElementById('btn-start-sim')?.addEventListener('click', () => startSimulation(s));
      document.getElementById('btn-sim-stop')?.addEventListener('click', () => stopSimulation());
      document.getElementById('btn-sim-next')?.addEventListener('click', () => advanceSimulation(s));
      document.getElementById('btn-sim-approve')?.addEventListener('click', () => advanceSimulation(s, 'approve'));
      document.getElementById('btn-sim-reject')?.addEventListener('click', () => advanceSimulation(s, 'reject'));
      main.querySelectorAll('[data-sim-branch]').forEach(b => {
        b.addEventListener('click', () => advanceSimulation(s, b.dataset.simBranch));
      });

      // SVG Node selection
      main.querySelectorAll('.flow-node').forEach(g => {
        g.addEventListener('click', () => {
          STATE.selectedNodeId = g.dataset.nodeId;
          renderMain();
        });
      });

      // Dependency Graph interactive focus, filters & navigation
      main.querySelectorAll('[data-dep-mode]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.depViewMode = btn.dataset.depMode;
          renderMain();
        });
      });
      document.getElementById('dep-src-filter')?.addEventListener('change', (ev) => {
        STATE.depSourceFilter = ev.target.value;
        renderMain();
      });
      document.getElementById('dep-cat-filter')?.addEventListener('change', (ev) => {
        STATE.depCategoryFilter = ev.target.value;
        renderMain();
      });
      document.getElementById('dep-search-input')?.addEventListener('input', (ev) => {
        STATE.depSearch = ev.target.value;
        renderMain();
      });
      document.getElementById('btn-dep-toggle-ext')?.addEventListener('click', () => {
        STATE.depShowExternal = !STATE.depShowExternal;
        renderMain();
      });
      function scrollFocusedDepIntoView() {
        requestAnimationFrame(() => {
          const box = document.querySelector('[data-canvas-shell="deps"] .svg-canvas-box');
          const el = box?.querySelector('.dep-node.focus-center');
          if (!box || !el) return;
          const bRect = box.getBoundingClientRect();
          const eRect = el.getBoundingClientRect();
          const targetLeft = box.scrollLeft + (eRect.left - bRect.left) - (bRect.width - eRect.width) / 2;
          const targetTop = box.scrollTop + (eRect.top - bRect.top) - (bRect.height - eRect.height) / 2;
          box.scrollTo({ left: Math.max(0, targetLeft), top: Math.max(0, targetTop), behavior: 'smooth' });
        });
      }
      main.querySelectorAll('.dep-node').forEach(g => {
        g.addEventListener('click', () => {
          const tid = g.dataset.depId;
          STATE.depFocusId = STATE.depFocusId === tid ? null : tid;
          renderMain();
          if (STATE.depFocusId) scrollFocusedDepIntoView();
        });
      });
      document.getElementById('btn-dep-clear-focus')?.addEventListener('click', () => {
        STATE.depFocusId = null;
        renderMain();
      });
      main.querySelectorAll('[data-dep-jump]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.depFocusId = btn.dataset.depJump;
          renderMain();
          scrollFocusedDepIntoView();
        });
      });
      document.getElementById('btn-dep-open-skill')?.addEventListener('click', (ev) => {
        const oid = ev.currentTarget.dataset.openId;
        if (CATALOG.some(c => c.id === oid)) {
          STATE.activeId = oid;
          STATE.activeTab = 'flow';
          STATE.selectedNodeId = null;
          renderAll();
        }
      });

      // Studio Palette & Edge Wiring
      main.querySelectorAll('[data-add-kind]').forEach(btn => {
        btn.addEventListener('click', () => addNodeToSkill(s, btn.dataset.addKind));
      });
      document.getElementById('btn-undo')?.addEventListener('click', () => undoSkill(s));
      document.getElementById('btn-redo')?.addEventListener('click', () => redoSkill(s));
      document.getElementById('btn-auto-layout')?.addEventListener('click', () => {
        delete STATE.customPos[s.id];
        showToast('info', 'Recomputed topological wave layout');
        renderMain();
      });
      document.getElementById('btn-wire-edge')?.addEventListener('click', () => {
        const fromId = document.getElementById('edge-from')?.value;
        const toId = document.getElementById('edge-to')?.value;
        const lbl = document.getElementById('edge-label')?.value || '';
        addEdgeWithCycleGuard(s, fromId, toId, lbl);
      });
      document.getElementById('btn-test-cycle')?.addEventListener('click', () => {
        const dag = s.workflow.dag || validateDagAcyclicJS(s.workflow.nodes, s.workflow.edges);
        const last = dag.sinks && dag.sinks.length ? dag.sinks[0] : (s.workflow.nodes[s.workflow.nodes.length - 1]?.id);
        const firstNonTrig = (dag.topo_order || []).find(id => id !== 'TRIG') || 'TRIG';
        if (last && firstNonTrig) addEdgeWithCycleGuard(s, last, firstNonTrig, 'CYCLE_TEST');
      });

      // Node & Metadata Editor
      document.getElementById('btn-apply-node')?.addEventListener('click', () => {
        const node = s.workflow.nodes.find(n => n.id === STATE.selectedNodeId) || s.workflow.nodes[0];
        if (!node) return;
        pushUndoSnapshot(s);
        const kindSel = document.getElementById('ed-node-kind');
        if (kindSel && node.kind !== 'trigger') node.kind = kindSel.value;
        node.phase = document.getElementById('ed-node-phase')?.value.trim() || node.phase;
        node.label = document.getElementById('ed-node-label')?.value.trim() || node.label;
        node.detail = document.getElementById('ed-node-detail')?.value.trim() || node.label;
        node.output_var = document.getElementById('ed-node-out')?.value.trim() || '';
        const joinSel = document.getElementById('ed-node-join');
        if (joinSel) node.join_policy = joinSel.value;
        const toolsInp = document.getElementById('ed-node-tools');
        if (toolsInp) node.tools = toolsInp.value.split(',').map(x => x.trim()).filter(Boolean);
        recomputeSkillDerived(s);
        showToast('ok', `Updated node [${node.id}]`);
        renderAll();
      });
      document.getElementById('btn-del-node')?.addEventListener('click', () => {
        const node = s.workflow.nodes.find(n => n.id === STATE.selectedNodeId);
        if (node) removeNodeFromSkill(s, node.id);
      });
      main.querySelectorAll('[data-del-edge]').forEach(btn => {
        btn.addEventListener('click', () => removeEdgeFromSkill(s, Number(btn.dataset.delEdge)));
      });
      document.getElementById('btn-apply-meta')?.addEventListener('click', () => {
        const newName = (document.getElementById('ed-skill-name')?.value || '').trim().toLowerCase();
        const newDesc = (document.getElementById('ed-skill-desc')?.value || '').trim();
        if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(newName)) {
          showToast('err', 'Skill slug must be kebab-case (a-z, 0-9, hyphens).');
          return;
        }
        pushUndoSnapshot(s);
        s.name = newName;
        s.description = newDesc;
        const trig = s.workflow.nodes.find(n => n.kind === 'trigger');
        if (trig) trig.label = '/' + newName;
        recomputeSkillDerived(s);
        showToast('ok', `Updated metadata for /${newName}`);
        renderAll();
      });

      // Mermaid Compiler & Pro-Code SKILL.md controls
      main.querySelectorAll('[data-code-view]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.codeSubView = btn.dataset.codeView;
          renderMain();
        });
      });
      main.querySelectorAll('[data-mmd-dir]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.mermaidDir = btn.dataset.mmdDir;
          const ed = document.getElementById('mermaid-editor');
          if (ed) {
            const updated = ed.value.replace(/^(flowchart|graph)\s+(TD|TB|LR|RL|BT)/im, `flowchart ${STATE.mermaidDir}`);
            STATE.mermaidDraftBySkill[s.id] = updated;
          }
          renderMain();
        });
      });
      document.getElementById('btn-compile-mermaid')?.addEventListener('click', () => {
        const ed = document.getElementById('mermaid-editor');
        if (ed) STATE.mermaidDraftBySkill[s.id] = ed.value;
        showToast('ok', 'Compiled Mermaid diagram to interactive SVG');
        renderMain();
      });
      document.getElementById('btn-sync-mmd-dag')?.addEventListener('click', () => {
        const ed = document.getElementById('mermaid-editor');
        const src = ed ? ed.value : (STATE.mermaidDraftBySkill[s.id] || s.workflow.mermaid || '');
        const compiled = compileMermaidSourceJS(src, STATE.mermaidDir);
        if (!compiled.nodes.length) {
          showToast('err', 'Mermaid source has no valid nodes to sync.');
          return;
        }
        if (!compiled.dag.is_acyclic) {
          const cyc = compiled.dag.cycles.length ? compiled.dag.cycles[0].join(' → ') : 'cycle';
          showToast('err', `Cannot sync cyclic Mermaid graph into Acyclic DAG: ${cyc}`);
          return;
        }
        pushUndoSnapshot(s);
        const oldById = {};
        (s.workflow.nodes || []).forEach(n => { oldById[n.id] = n; });
        s.workflow.nodes = compiled.nodes.map(cn => {
          const prev = oldById[cn.id] || {};
          return {
            id: cn.id,
            kind: cn.kind || prev.kind || 'step',
            phase: cn.subgraph || prev.phase || '1. Workflow',
            label: cn.label || prev.label || cn.id,
            detail: prev.detail || cn.label || cn.id,
            tools: prev.tools || [],
            subskills: prev.subskills || [],
            output_var: prev.output_var || '',
            join_policy: prev.join_policy || (cn.kind === 'merge' ? 'all' : ''),
          };
        });
        s.workflow.edges = compiled.edges.map(ce => ({ from: ce.from, to: ce.to, label: ce.label || '' }));
        recomputeSkillDerived(s);
        showToast('ok', `Synced ${compiled.nodes.length} Mermaid nodes into Acyclic DAG Studio`);
        renderAll();
      });
      document.getElementById('btn-export-mmd-svg')?.addEventListener('click', () => {
        const svgEl = document.getElementById('mermaid-compiled-svg');
        if (!svgEl) return;
        const clone = svgEl.cloneNode(true);
        clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
        triggerDownloadBlob(new Blob([clone.outerHTML], { type: 'image/svg+xml;charset=utf-8' }), `${s.name || s.id}-mermaid.svg`);
        showToast('ok', `Exported ${s.name || s.id}-mermaid.svg`);
      });
      document.getElementById('btn-copy-mermaid')?.addEventListener('click', () => {
        const btn = document.getElementById('btn-copy-mermaid');
        const txt = document.getElementById('mermaid-editor')?.value || s.workflow.mermaid || '';
        navigator.clipboard.writeText(txt).then(
          () => { if (btn) btn.textContent = 'Copied!'; showToast('ok', 'Mermaid diagram copied to clipboard'); setTimeout(() => { if (btn) btn.textContent = 'Copy Mermaid'; }, 1800); },
          () => { showToast('err', 'Clipboard copy denied by browser'); }
        );
      });
      document.getElementById('btn-copy-md')?.addEventListener('click', () => {
        const raw = document.getElementById('pro-code-md')?.value || s.full_skill_md || '';
        navigator.clipboard.writeText(raw).then(
          () => showToast('ok', 'SKILL.md copied to clipboard'),
          () => showToast('err', 'Clipboard copy denied by browser')
        );
      });
      document.getElementById('btn-recompile-md')?.addEventListener('click', () => {
        const raw = document.getElementById('pro-code-md')?.value || '';
        compileAndApplyRawMarkdown(raw, s);
      });
    }

    /* ========= Dialogs (Connect Hub, Publish to Cloud, New DAG, Delete) ========= */
    function renderTemplateCards() {
      const box = document.getElementById('template-grid');
      if (!box) return;
      safeSetHTML(box, TEMPLATES.map(t => `
        <div class="template-card ${STATE.newTemplateKey === t.key ? 'selected' : ''}" data-tpl="${t.key}">
          <strong>${esc(t.title)}</strong>
          <p>${esc(t.desc)}</p>
        </div>`).join(''));
      box.querySelectorAll('[data-tpl]').forEach(el => {
        el.addEventListener('click', () => {
          STATE.newTemplateKey = el.dataset.tpl;
          renderTemplateCards();
        });
      });
    }

    function openNewSkillDialog() {
      renderTemplateCards();
      document.getElementById('form-new-skill')?.reset();
      document.getElementById('dlg-new-skill')?.showModal();
    }

    function selectConnTab(tabKey) {
      STATE.activeConnTab = tabKey;
      document.querySelectorAll('.conn-tab').forEach(b => b.classList.toggle('active', b.dataset.connTab === tabKey));
      document.querySelectorAll('.conn-panel').forEach(p => p.classList.toggle('active', p.dataset.connPanel === tabKey));
    }

    function openSourcesDialog(initialTab = 'agent_registry') {
      const defs = CAPS.defaults || {};
      const arProj = document.getElementById('conn-ar-project');
      const stProj = document.getElementById('conn-store-project');
      const locDir = document.getElementById('conn-local-dir');
      if (arProj && !arProj.value && defs.project) arProj.value = defs.project;
      if (stProj && !stProj.value && defs.project) stProj.value = defs.project;
      if (locDir && !locDir.value) locDir.value = defs.skills_dir || '';
      selectConnTab(initialTab);
      document.getElementById('dlg-sources')?.showModal();
      const projVal = (arProj?.value || defs.project || '').trim();
      if (projVal && (initialTab === 'agent_registry' || initialTab === 'skills_store')) {
        discoverGcpSources(projVal, false);
      }
    }

    function updatePublishTargetVisibility() {
      const showEngine = STATE.publishTargetKey === 'skills_store' || STATE.publishTargetKey === 'both';
      const engW = document.getElementById('pub-engine-wrap');
      const scW = document.getElementById('pub-scope-wrap');
      if (engW) engW.style.display = showEngine ? 'block' : 'none';
      if (scW) scW.style.display = showEngine ? 'block' : 'none';
    }

    function openPublishDialog(s) {
      if (!s) return;
      recomputeSkillDerived(s);
      const defs = CAPS.defaults || {};
      const projEl = document.getElementById('pub-project');
      if (projEl && !projEl.value && defs.project) projEl.value = defs.project;

      const dag = s.workflow.dag || {};
      const st = overallStatus(s.compliance);
      const isUpdate = Boolean(s.registry_resource && s.registry_resource.includes('/skills/private-'));
      const pf = document.getElementById('pub-preflight-bar');
      safeSetHTML(pf, `
        <div class="discover-counts">
          <strong>/${esc(s.name || s.id)}</strong>
          <span class="badge ${dag.is_acyclic ? 'pass' : 'fail'}">${dag.is_acyclic ? 'Acyclic DAG' : 'Cyclic (Blocked)'}</span>
          <span class="badge ${st.toLowerCase()}">${st}</span>
          <span class="badge ${isUpdate ? 'info' : 'purple'}">${isUpdate ? 'Update Revision' : 'Create / Upsert'}</span>
        </div>
      `);
      const resBox = document.getElementById('pub-result-box');
      if (resBox) { resBox.style.display = 'none'; resBox.textContent = ''; }
      const submitBtn = document.getElementById('btn-submit-publish');
      if (submitBtn) submitBtn.disabled = !dag.is_acyclic;

      document.querySelectorAll('[data-pub-target]').forEach(c => c.classList.toggle('selected', c.dataset.pubTarget === STATE.publishTargetKey));
      updatePublishTargetVisibility();
      document.getElementById('dlg-publish')?.showModal();
      const projVal = (projEl?.value || defs.project || '').trim();
      if (projVal) discoverGcpSources(projVal, false);
    }

    function openDeleteDialog(s) {
      STATE.pendingDeleteId = s.id;
      const txt = document.getElementById('delete-confirm-text');
      if (txt) txt.textContent = `Permanently delete skill /${s.name || s.id} and its paired .zip archive from local disk?`;
      document.getElementById('dlg-delete-skill')?.showModal();
    }

__SPRAWL_JS__
__SKILLOPS_JS__

    function wireDialogsAndGlobalDnD() {
      wirePopovers(document);
      wireGitPrDialog();
      if (!SUPPORTS_POPOVER) {
        document.addEventListener('click', () => {
          document.querySelectorAll('[popover].\\:popover-open').forEach(p => p.classList.remove(':popover-open'));
        });
        document.addEventListener('keydown', (ev) => {
          if (ev.key === 'Escape') {
            document.querySelectorAll('[popover].\\:popover-open').forEach(p => p.classList.remove(':popover-open'));
          }
        });
      }

      // Safari closedBy="any" fallback
      const supportsClosedBy = 'closedBy' in HTMLDialogElement.prototype;
      document.querySelectorAll('dialog').forEach(dlg => {
        if (!supportsClosedBy && dlg.getAttribute('closedby') === 'any') {
          dlg.addEventListener('click', (ev) => { if (ev.target === dlg) dlg.close(); });
        }
      });
      document.querySelectorAll('[data-close-dialog]').forEach(btn => {
        btn.addEventListener('click', () => document.getElementById(btn.dataset.closeDialog)?.close());
      });

      // Deferred validation fallback
      document.querySelectorAll('input[required], textarea[required]').forEach(el => {
        el.addEventListener('blur', () => {
          el.classList.toggle('user-invalid-fallback', !el.checkValidity());
        });
      });

      // Sidebar & Filter drawer toggles
      document.getElementById('btn-toggle-sidebar')?.addEventListener('click', () => {
        STATE.sidebarCollapsed = !STATE.sidebarCollapsed;
        document.body.classList.toggle('sidebar-collapsed', STATE.sidebarCollapsed);
      });
      document.getElementById('btn-toggle-filters')?.addEventListener('click', () => {
        STATE.filtersOpen = !STATE.filtersOpen;
        renderSidebarSubFilters();
      });

      // Topbar & Connect popover menu buttons
      const openSourceFromMenu = (tab) => { closePopover('menu-add-sources'); openSourcesDialog(tab); };
      document.getElementById('btn-connect-sources')?.addEventListener('click', () => openSourceFromMenu('agent_registry'));
      document.getElementById('btn-quick-store')?.addEventListener('click', () => openSourceFromMenu('skills_store'));
      document.getElementById('btn-quick-github')?.addEventListener('click', () => openSourceFromMenu('github'));
      document.getElementById('btn-quick-local')?.addEventListener('click', () => openSourceFromMenu('local'));
      document.getElementById('btn-quick-upload')?.addEventListener('click', () => openSourceFromMenu('upload'));
      document.getElementById('btn-source-status')?.addEventListener('click', () => openSourcesDialog('agent_registry'));
      document.getElementById('btn-topbar-sprawl')?.addEventListener('click', () => {
        STATE.activeTab = 'sprawl';
        if (!STATE.activeId && CATALOG.length) STATE.activeId = CATALOG[0].id;
        renderAll();
      });
      document.getElementById('btn-new-skill')?.addEventListener('click', () => openNewSkillDialog());

      // Governance Remediation Dialog: Assign Owner & Metadata
      document.getElementById('form-assign-owner')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const owner = document.getElementById('gov-owner-input')?.value.trim() || '';
        const team = document.getElementById('gov-team-input')?.value.trim() || '';
        const version = document.getElementById('gov-version-input')?.value.trim() || '1.0.0';
        const lifecycle = document.getElementById('gov-lifecycle-select')?.value || 'active';
        const lastReviewed = document.getElementById('gov-review-date')?.value || new Date().toISOString().slice(0, 10);
        const ids = (STATE.pendingOwnerSkillIds || []).slice();
        if (!owner || !ids.length) return;
        const btn = document.getElementById('btn-submit-owner');
        if (btn) btn.disabled = true;
        try {
          for (const sid of ids) {
            await executeSprawlRemediation(sid, 'assign_owner', { owner, team, version, lifecycle, last_reviewed: lastReviewed });
          }
          document.getElementById('dlg-assign-owner')?.close();
        } finally {
          if (btn) btn.disabled = false;
        }
      });

      // Governance Remediation Dialog: Bind MCP Tool to Tool-Disconnected Skill
      document.querySelectorAll('[data-tool-preset]').forEach(btn => {
        btn.addEventListener('click', () => {
          const inp = document.getElementById('bind-tool-input');
          if (inp) inp.value = btn.dataset.toolPreset || '';
        });
      });
      document.getElementById('form-bind-tool')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const toolName = document.getElementById('bind-tool-input')?.value.trim() || '';
        const sid = STATE.pendingBindToolSkillId;
        if (!toolName || !sid) return;
        await executeSprawlRemediation(sid, 'bind_tool_stub', { tool_name: toolName });
        document.getElementById('dlg-bind-tool')?.close();
      });

      // Sidebar search
      document.getElementById('search-input')?.addEventListener('input', (ev) => {
        STATE.searchQuery = ev.target.value;
        renderSidebar();
      });

      // Discovery triggers
      document.getElementById('btn-discover-ar')?.addEventListener('click', () => {
        discoverGcpSources(document.getElementById('conn-ar-project')?.value, true);
      });
      document.getElementById('btn-discover-store')?.addEventListener('click', () => {
        discoverGcpSources(document.getElementById('conn-store-project')?.value, true);
      });
      document.getElementById('btn-discover-pub')?.addEventListener('click', () => {
        discoverGcpSources(document.getElementById('pub-project')?.value, true);
      });

      // Sync location automatically when selecting a discovered Gemini Enterprise Engine
      document.getElementById('conn-store-engine')?.addEventListener('change', (ev) => {
        const opt = ev.target.selectedOptions?.[0];
        const loc = opt?.dataset?.loc;
        const locSel = document.getElementById('conn-store-location');
        if (loc && locSel && Array.from(locSel.options).some(o => o.value === loc)) locSel.value = loc;
      });
      document.getElementById('pub-engine')?.addEventListener('change', (ev) => {
        const opt = ev.target.selectedOptions?.[0];
        const loc = opt?.dataset?.loc;
        const locSel = document.getElementById('pub-location');
        if (loc && locSel && Array.from(locSel.options).some(o => o.value === loc)) locSel.value = loc;
      });

      // Connector Hub tabs & Store cards
      document.querySelectorAll('.conn-tab').forEach(btn => {
        btn.addEventListener('click', () => selectConnTab(btn.dataset.connTab));
      });
      document.querySelectorAll('[data-store-cat]').forEach(card => {
        card.addEventListener('click', () => {
          STATE.storeCatalogKey = card.dataset.storeCat;
          document.querySelectorAll('[data-store-cat]').forEach(c => c.classList.toggle('selected', c.dataset.storeCat === STATE.storeCatalogKey));
          const isEng = STATE.storeCatalogKey === 'gemini_engine';
          const engWrap = document.getElementById('conn-store-engine-wrap');
          const custWrap = document.getElementById('conn-store-custom-engine-wrap');
          if (engWrap) engWrap.style.display = isEng ? 'block' : 'none';
          if (custWrap) custWrap.style.display = isEng ? 'block' : 'none';
        });
      });

      // Publish Target Cards
      document.querySelectorAll('[data-pub-target]').forEach(card => {
        card.addEventListener('click', () => {
          STATE.publishTargetKey = card.dataset.pubTarget;
          document.querySelectorAll('[data-pub-target]').forEach(c => c.classList.toggle('selected', c.dataset.pubTarget === STATE.publishTargetKey));
          updatePublishTargetVisibility();
        });
      });

      // GitHub URL Presets
      document.querySelectorAll('[data-url-preset]').forEach(btn => {
        btn.addEventListener('click', () => {
          const inp = document.getElementById('conn-url-input');
          if (inp) inp.value = btn.dataset.urlPreset;
        });
      });

      // Connect: Agent Registry
      document.getElementById('form-conn-ar')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const btn = document.getElementById('btn-submit-ar');
        const statusEl = document.getElementById('conn-status-msg');
        if (btn) btn.disabled = true;
        if (statusEl) statusEl.textContent = 'Connecting to Google Cloud Agent Registry…';
        try {
          const payload = {
            source: 'agent_registry',
            project: document.getElementById('conn-ar-project').value.trim(),
            location: document.getElementById('conn-ar-location').value.trim() || 'global',
            scope: document.getElementById('conn-ar-scope').value,
            category: document.getElementById('conn-ar-category').value,
            query: document.getElementById('conn-ar-query').value.trim(),
            limit: Number(document.getElementById('conn-ar-limit').value || 24),
          };
          const mode = document.getElementById('conn-ar-mode').value;
          const res = await fetch('/api/sources/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          mergeSkillsIntoWorkspace(data.skills, mode);
          const cc = data.catalog_counts || {};
          showToast('ok', `Loaded ${data.skills.length} skill(s) from Agent Registry (${cc.private || 0} private · ${cc.gemini_enterprise || 0} GE Store · ${cc.google_cloud || 0} GCP)`);
          document.getElementById('dlg-sources')?.close();
        } catch (err) {
          showToast('err', `Agent Registry connection failed: ${err.message}`);
          if (statusEl) statusEl.textContent = err.message;
        } finally {
          if (btn) btn.disabled = false;
        }
      });

      // Connect: Skills Store & Gemini Enterprise Engine
      document.getElementById('form-conn-store')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const btn = document.getElementById('btn-submit-store');
        const statusEl = document.getElementById('conn-status-msg');
        if (btn) btn.disabled = true;
        if (statusEl) statusEl.textContent = 'Fetching curated catalog from Skills Store…';
        try {
          const customEng = document.getElementById('conn-store-engine-custom')?.value.trim();
          const selEng = document.getElementById('conn-store-engine')?.value.trim();
          const payload = {
            source: 'skills_store',
            catalog: STATE.storeCatalogKey,
            project: document.getElementById('conn-store-project').value.trim(),
            location: document.getElementById('conn-store-location').value.trim() || 'global',
            engine_id: customEng || selEng || 'global-gemini-enterprise',
            publisher_filter: document.getElementById('conn-store-pub')?.value || 'all',
            category: document.getElementById('conn-store-category')?.value || 'all',
            query: document.getElementById('conn-store-query').value.trim(),
            limit: Number(document.getElementById('conn-store-limit').value || 24),
          };
          const mode = document.getElementById('conn-store-mode').value;
          const res = await fetch('/api/sources/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          mergeSkillsIntoWorkspace(data.skills, mode);
          showToast('ok', `Connected to ${data.source_label}: loaded ${data.skills.length} of ${data.matched_total} matching skill(s)`);
          document.getElementById('dlg-sources')?.close();
        } catch (err) {
          showToast('err', `Skills Store connection failed: ${err.message}`);
          if (statusEl) statusEl.textContent = err.message;
        } finally {
          if (btn) btn.disabled = false;
        }
      });

      // Publish / Update Skill in Agent Registry or Gemini Enterprise Skills Store
      document.getElementById('form-publish-skill')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const s = getActiveSkill();
        if (!s) return;
        recomputeSkillDerived(s);
        const btn = document.getElementById('btn-submit-publish');
        const resBox = document.getElementById('pub-result-box');
        if (btn) { btn.disabled = true; btn.textContent = 'Publishing…'; }
        if (resBox) {
          resBox.style.display = 'block';
          resBox.style.background = 'var(--tint-blue-bg)';
          resBox.style.border = '1px solid var(--tint-blue-bd)';
          resBox.style.color = 'var(--gcp-blue)';
          resBox.textContent = 'Validating Acyclic DAG, packaging .zip archive, and pushing to Google Cloud…';
        }
        try {
          const payload = {
            target: STATE.publishTargetKey,
            project: document.getElementById('pub-project').value.trim(),
            location: document.getElementById('pub-location').value.trim() || 'global',
            engine_id: document.getElementById('pub-engine')?.value.trim() || 'global-gemini-enterprise',
            sharing_scope: document.getElementById('pub-scope')?.value || 'ALL_USERS',
            name: s.name || s.id,
            description: s.description || '',
            full_skill_md: s.full_skill_md || '',
            nodes: s.workflow.nodes,
            edges: s.workflow.edges,
            extra_files: s.extra_files || [],
            registry_resource: s.registry_resource || '',
          };
          const res = await fetch('/api/sources/publish', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          const r = data.result || {};
          const lines = [];
          if (r.agent_registry) {
            s.registry_resource = r.agent_registry.resource || s.registry_resource;
            lines.push(`✓ Agent Registry (${r.agent_registry.action}): ${r.agent_registry.resource}${r.agent_registry.revision_id ? ` · rev ${r.agent_registry.revision_id}` : ''}`);
          }
          if (r.skills_store) {
            lines.push(`✓ Gemini Enterprise Store (${r.skills_store.action}): ${r.skills_store.engine_id} (${r.skills_store.location}) · ${r.skills_store.sharing_scope}`);
          }
          if (r.warnings && r.warnings.length) lines.push(`⚠ ${r.warnings.join(' | ')}`);
          STATE.dirtyIds.delete(s.id);
          if (resBox) {
            resBox.style.background = 'var(--tint-green-bg)';
            resBox.style.border = '1px solid var(--tint-green-bd)';
            resBox.style.color = 'var(--gcp-green)';
            resBox.textContent = lines.join('\n');
          }
          showToast('ok', `Published /${s.name || s.id} to Google Cloud`);
          renderAll();
        } catch (err) {
          if (resBox) {
            resBox.style.background = 'var(--tint-red-bg)';
            resBox.style.border = '1px solid var(--tint-red-bd)';
            resBox.style.color = 'var(--gcp-red)';
            resBox.textContent = `Publish failed: ${err.message}`;
          }
          showToast('err', `Cloud publish failed: ${err.message}`);
        } finally {
          if (btn) { btn.disabled = false; btn.textContent = 'Publish now'; }
        }
      });

      // Connect: GitHub Repo / Subfolder / URL
      document.getElementById('form-conn-url')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const btn = document.getElementById('btn-submit-url');
        const statusEl = document.getElementById('conn-status-msg');
        if (btn) btn.disabled = true;
        if (statusEl) statusEl.textContent = 'Scanning repository tree & hydrating all SKILL.md bundles…';
        try {
          const url = document.getElementById('conn-url-input').value.trim();
          const limit = Number(document.getElementById('conn-url-limit')?.value || 100);
          const mode = document.getElementById('conn-url-mode')?.value || 'merge';
          const res = await fetch('/api/import/url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url, limit }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          mergeSkillsIntoWorkspace(data.skills, mode);
          showToast('ok', `Imported ${data.count} skill(s) from GitHub / URL`);
          document.getElementById('dlg-sources')?.close();
        } catch (err) {
          showToast('err', `URL import failed: ${err.message}`);
          if (statusEl) statusEl.textContent = err.message;
        } finally {
          if (btn) btn.disabled = false;
        }
      });

      // Connect: Local Server Path + Browser Folder Picker
      document.getElementById('form-conn-local')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        try {
          const dir = document.getElementById('conn-local-dir').value.trim();
          const mode = document.getElementById('conn-local-mode').value;
          const res = await fetch('/api/sources/connect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ source: 'local', skills_dir: dir, limit: 100 }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          mergeSkillsIntoWorkspace(data.skills, mode);
          showToast('ok', `Loaded ${data.skills.length} skill(s) from ${data.source_label}`);
          document.getElementById('dlg-sources')?.close();
        } catch (err) {
          showToast('err', `Local folder load failed: ${err.message}`);
        }
      });
      document.getElementById('browser-folder-input')?.addEventListener('change', (ev) => {
        handleDroppedOrSelectedFiles(ev.target.files);
      });

      // Upload Dropzone + Raw SKILL.md paste
      const dz = document.getElementById('upload-dropzone');
      const fileInp = document.getElementById('upload-file-input');
      dz?.addEventListener('click', () => fileInp?.click());
      dz?.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
      dz?.addEventListener('dragleave', () => dz.classList.remove('dragover'));
      dz?.addEventListener('drop', (e) => {
        e.preventDefault();
        dz.classList.remove('dragover');
        handleDroppedOrSelectedFiles(e.dataTransfer.files);
      });
      fileInp?.addEventListener('change', (e) => handleDroppedOrSelectedFiles(e.target.files));
      document.getElementById('form-upload-md')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const raw = document.getElementById('upload-raw-md').value;
        await compileAndApplyRawMarkdown(raw, null, 'pasted-SKILL.md');
        document.getElementById('dlg-sources')?.close();
      });

      // Create New Skill Form
      document.getElementById('form-new-skill')?.addEventListener('submit', (ev) => {
        ev.preventDefault();
        const slug = document.getElementById('new-skill-slug').value.trim().toLowerCase();
        const desc = document.getElementById('new-skill-desc').value.trim();
        const tpl = TEMPLATES.find(t => t.key === STATE.newTemplateKey) || TEMPLATES[0];
        const built = tpl.build(slug, desc);
        const newSkill = {
          id: slug,
          urn: `urn:skill:studio:draft:${slug}`,
          name: slug,
          description: desc,
          license: 'Apache-2.0',
          state: 'STATE_ACTIVE',
          scan_state: 'STUDIO_DRAFT',
          source_type: 'local',
          source_label: 'Studio Draft',
          sub_source: 'Studio Draft',
          category: 'general',
          category_label: 'General & Ops',
          metadata: { owner: 'enterprise-workflow', version: '1.0.0', workflow_mode: 'dag' },
          allowed_tools: [],
          trigger_type: built.trigger_type || 'manual',
          trigger_schedule: built.trigger_schedule || '',
          trigger_event: '',
          input_variables: built.input_variables || [],
          files: [{ path: 'SKILL.md', size_bytes: 0 }],
          extra_files: [],
          workflow: { nodes: built.nodes, edges: built.edges, tools: [], subskills: [], stats: {} },
          compliance: [],
          raw_markdown: '',
          full_skill_md: '',
        };
        recomputeSkillDerived(newSkill);
        CATALOG.unshift(newSkill);
        STATE.activeId = slug;
        STATE.activeTab = 'studio';
        STATE.selectedNodeId = built.nodes[1]?.id || 'TRIG';
        STATE.dirtyIds.add(slug);
        document.getElementById('dlg-new-skill')?.close();
        showToast('ok', `Created Acyclic DAG /${slug} in Studio`);
        renderAll();
      });

      // Delete Dialog
      document.getElementById('dlg-delete-skill')?.addEventListener('close', async (ev) => {
        if (ev.target.returnValue !== 'confirm' || !STATE.pendingDeleteId) return;
        const slug = STATE.pendingDeleteId;
        STATE.pendingDeleteId = null;
        try {
          const res = await fetch(`/api/skill/${encodeURIComponent(slug)}`, { method: 'DELETE' });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          CATALOG = CATALOG.filter(c => c.id !== slug);
          STATE.activeId = CATALOG.length ? CATALOG[0].id : null;
          showToast('info', `Deleted /${slug}`);
          renderAll();
        } catch (err) {
          showToast('err', `Delete failed: ${err.message}`);
        }
      });

      // Global Drag & Drop Overlay
      const overlay = document.getElementById('global-drop-overlay');
      let dragDepth = 0;
      window.addEventListener('dragenter', (e) => {
        if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
          dragDepth++;
          overlay?.classList.add('visible');
        }
      });
      window.addEventListener('dragleave', () => {
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) overlay?.classList.remove('visible');
      });
      window.addEventListener('dragover', (e) => e.preventDefault());
      window.addEventListener('drop', (e) => {
        e.preventDefault();
        dragDepth = 0;
        overlay?.classList.remove('visible');
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
          handleDroppedOrSelectedFiles(e.dataTransfer.files);
        }
      });

      // Keyboard Undo/Redo
      window.addEventListener('keydown', (e) => {
        if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z' && STATE.activeTab === 'studio') {
          const tag = (document.activeElement?.tagName || '').toLowerCase();
          if (tag === 'input' || tag === 'textarea') return;
          const s = getActiveSkill();
          if (!s) return;
          e.preventDefault();
          if (e.shiftKey) redoSkill(s);
          else undoSkill(s);
        }
      });
    }

    function renderAll() {
      updateTopbarSummary();
      renderSidebar();
      renderMain();
    }

    initThemeToggle();
    wireDialogsAndGlobalDnD();
    renderAll();
  })();
"""
