"""Zero-CDN client-side SkillOps UI module for Agent Skill Studio.

Provides:
  - Accessible horizontal scrolling tablists (`focusgroup="tablist nomemory"` with
    roving-tabindex fallback and `IntersectionObserver` scroll-fade fallback)
  - Multi-file companion editor (`SKILL.md` + `scripts/` + `references/` + `assets/`),
    static security scanner, SARIF v2.1.0 export, and `.zip` SHA-256/in-toto signing (`Files & Security` tab)
  - GitOps Pull Request / Merge Request dialog (GitHub & GitLab, with dry-run preview)
  - Enterprise `SkillOps` workbench with 6 sub-tabs:
      1. Agent Skill Packs & Context Token Budget
      2. Golden Eval Suite (Deterministic CI, Promptfoo YAML, OTLP Trace Promotion & Vertex AI Gemini)
      3. Git Versions & Change Management (Commits, SemVer tags, semantic impact diff, HITL regression guard, Rollback, CRs)
      4. Agent Registry Revisions, Unified Diff, Rollback, Lifecycle State & Promotion
      5. Runtime Telemetry, OpenTelemetry (OTLP / OpenInference) Bridge & Zombie-Skill Analytics
      6. IAP RBAC Policy, 4-Eyes Approval Queue, Storage Backend, Air-Gap/CSP Audit, Custom Taxonomy & Audit Trail
"""

PORTAL_SKILLOPS_JS = r"""
    /* ========= Accessible Tablists (`focusgroup` + edge-fade scroll fallback) ========= */
    function wireAccessibleTablists(root = document) {
      const hasNativeFocusGroup = Object.hasOwn(HTMLElement.prototype, 'focusGroup');
      const hasScrollTimeline = typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('animation-timeline', 'scroll()');

      root.querySelectorAll('[focusgroup*="tablist"]').forEach(tablist => {
        const tabs = Array.from(tablist.querySelectorAll('button[role="tab"], button[data-tab], button[data-skillops-tab]'));
        if (!tabs.length) return;

        // Sync aria-selected, focusgroupstart, and fallback roving tabindex
        let selectedIdx = tabs.findIndex(t => t.getAttribute('aria-selected') === 'true' || t.classList.contains('active'));
        if (selectedIdx < 0) selectedIdx = 0;

        tabs.forEach((tab, idx) => {
          const isSel = idx === selectedIdx;
          tab.setAttribute('role', 'tab');
          tab.setAttribute('aria-selected', isSel ? 'true' : 'false');
          tab.toggleAttribute('focusgroupstart', isSel);
          if (!hasNativeFocusGroup) {
            tab.setAttribute('tabindex', isSel ? '0' : '-1');
          }
        });

        if (!tablist.dataset.fgWired && !hasNativeFocusGroup) {
          tablist.dataset.fgWired = '1';
          tablist.addEventListener('keydown', (ev) => {
            const cur = tabs.indexOf(document.activeElement);
            if (cur < 0) return;
            let next = -1;
            if (ev.key === 'ArrowRight') next = (cur + 1) % tabs.length;
            else if (ev.key === 'ArrowLeft') next = (cur - 1 + tabs.length) % tabs.length;
            else if (ev.key === 'Home') next = 0;
            else if (ev.key === 'End') next = tabs.length - 1;
            if (next >= 0) {
              ev.preventDefault();
              tabs.forEach((t, i) => t.setAttribute('tabindex', i === next ? '0' : '-1'));
              tabs[next].focus();
              try {
                tabs[next].scrollIntoView({ block: 'nearest', inline: 'nearest', container: 'nearest' });
              } catch (_) {
                tabs[next].scrollIntoView({ block: 'nearest', inline: 'nearest' });
              }
            }
          });
        }

        // Scroll selected tab into view cleanly inside the tablist only
        const activeTabEl = tabs[selectedIdx];
        if (activeTabEl) {
          try {
            activeTabEl.scrollIntoView({ block: 'nearest', inline: 'nearest', container: 'nearest' });
          } catch (_) {
            // Older engines without `container: 'nearest'`
          }
        }

        // IntersectionObserver fallback when scroll-driven animations are unsupported
        if (!hasScrollTimeline && !tablist.dataset.fadeObs && typeof IntersectionObserver !== 'undefined') {
          tablist.dataset.fadeObs = '1';
          const first = tabs[0];
          const last = tabs[tabs.length - 1];
          const obs = new IntersectionObserver(entries => {
            for (const entry of entries) {
              if (entry.target === first) tablist.classList.toggle('more-start', entry.intersectionRatio < 1);
              if (entry.target === last) tablist.classList.toggle('more-end', entry.intersectionRatio < 1);
            }
          }, { root: tablist, threshold: 1, rootMargin: '1px' });
          obs.observe(first);
          obs.observe(last);
        }
      });
    }

    /* ========= Client-Side Offline Security Pre-Check Fallback ========= */
    function runOfflineSecurityCheckJS(s) {
      const files = [{ path: 'SKILL.md', content: s.full_skill_md || '' }];
      (s.extra_files || []).forEach(ef => {
        if (ef && ef.path && ef.path.toLowerCase() !== 'skill.md') {
          files.push({ path: ef.path, content: String(ef.content || '') });
        }
      });
      const rules = [
        { rule: 'SEC_GCP_API_KEY', sev: 'CRITICAL', cat: 'secrets', re: /\bAIza[0-9A-Za-z_-]{35,40}\b/g, msg: 'Hardcoded Google Cloud API key detected.' },
        { rule: 'SEC_GITHUB_TOKEN', sev: 'CRITICAL', cat: 'secrets', re: /\b(?:ghp_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{22,82})\b/g, msg: 'Hardcoded GitHub token detected.' },
        { rule: 'SEC_PRIVATE_KEY', sev: 'CRITICAL', cat: 'secrets', re: /-----BEGIN\s+(?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----/g, msg: 'Embedded PEM private key material detected.' },
        { rule: 'PI_OVERRIDE_SYSTEM', sev: 'CRITICAL', cat: 'prompt_injection', re: /ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|override\s+(?:the\s+)?system\s+prompt/gi, msg: 'Prompt-injection override directive detected.' },
        { rule: 'SAST_PIPE_TO_SHELL', sev: 'CRITICAL', cat: 'sast', re: /\b(?:curl|wget)\b[^\n|]{0,160}\|\s*(?:ba)?sh\b/gi, msg: 'Remote script piped into shell.' },
        { rule: 'SAST_PY_EVAL', sev: 'CRITICAL', cat: 'sast', re: /\b(?:eval|exec|os\.system|pickle\.loads)\s*\(/g, msg: 'Dangerous dynamic execution or unsafe deserialization call.' },
      ];
      const findings = [];
      files.forEach(f => {
        rules.forEach(r => {
          r.re.lastIndex = 0;
          let m;
          while ((m = r.re.exec(f.content)) !== null) {
            const ln = f.content.slice(0, m.index).split('\n').length;
            findings.push({
              id: `SEC-${String(findings.length + 1).padStart(3, '0')}`,
              severity: r.sev,
              category: r.cat,
              file: f.path,
              line: ln,
              rule: r.rule,
              message: r.msg,
              recommendation: 'Remediate before publishing or opening a Pull Request.',
            });
          }
        });
      });
      const crit = findings.filter(f => f.severity === 'CRITICAL').length;
      const high = findings.filter(f => f.severity === 'HIGH').length;
      const score = Math.max(0, 100 - crit * 30 - high * 15);
      return {
        skill_id: s.id,
        skill_name: s.name || s.id,
        status: (crit > 0 || high > 0) ? 'FAIL' : 'PASS',
        score,
        grade: score >= 90 ? 'A' : score >= 75 ? 'B' : score >= 60 ? 'C' : 'F',
        files_scanned: files.length,
        python_files_checked: files.filter(f => f.path.endsWith('.py')).length,
        total_findings: findings.length,
        critical_count: crit,
        high_count: high,
        medium_count: 0,
        low_count: 0,
        findings,
      };
    }

    function sevBadgeHtml(sev) {
      const u = String(sev || 'PASS').toUpperCase();
      if (u === 'CRITICAL' || u === 'FAIL' || u === 'OVER_BUDGET' || u === 'HIGH_ERROR' || u === 'REJECTED' || u === 'MAJOR') {
        return `<span class="badge fail">${esc(u)}</span>`;
      }
      if (u === 'HIGH' || u === 'WARN' || u === 'ZOMBIE' || u === 'HIGH_FRICTION' || u === 'PENDING' || u === 'PENDING_APPROVAL' || u === 'ROLLBACK' || u === 'ROLLED_BACK') {
        return `<span class="badge warn">${esc(u)}</span>`;
      }
      if (u === 'PASS' || u === 'OK' || u === 'HEALTHY' || u === 'APPROVED' || u === 'ACTIVE' || u === 'RELEASED') {
        return `<span class="badge pass">${esc(u)}</span>`;
      }
      if (u === 'MINOR' || u === 'PATCH' || u === 'OPEN') {
        return `<span class="badge info">${esc(u)}</span>`;
      }
      return `<span class="badge neutral">${esc(u)}</span>`;
    }

    function downloadTextArtifact(filename, text, mime = 'application/json') {
      const blob = new Blob([text], { type: mime });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    /* ========= Tab 7: Multi-File Companion Editor & Security Gate ========= */
    function getSkillFileEntries(s) {
      const list = [{ path: 'SKILL.md', content: s.full_skill_md || '', isPrimary: true }];
      (s.extra_files || []).forEach(ef => {
        if (ef && ef.path && ef.path.toLowerCase() !== 'skill.md') {
          list.push({ path: ef.path, content: String(ef.content || ''), isPrimary: false });
        }
      });
      return list;
    }

    function renderFilesSecurityTab(s) {
      const entries = getSkillFileEntries(s);
      let selPath = STATE.activeFileBySkill[s.id] || 'SKILL.md';
      if (!entries.some(e => e.path === selPath)) {
        selPath = 'SKILL.md';
        STATE.activeFileBySkill[s.id] = selPath;
      }
      const activeEntry = entries.find(e => e.path === selPath) || entries[0];
      const sec = STATE.securityCacheBySkill[s.id] || runOfflineSecurityCheckJS(s);
      const att = STATE.attestationBySkill[s.id] || null;
      const byteCount = new TextEncoder().encode(activeEntry.content || '').length;
      const lineCount = (activeEntry.content || '').split('\n').length;

      const fileListHtml = entries.map(e => {
        const sz = new TextEncoder().encode(e.content || '').length;
        const isSel = e.path === selPath;
        const icon = e.isPrimary ? '📄' : e.path.endsWith('.py') ? '🐍' : e.path.endsWith('.sh') ? '⚙️' : e.path.endsWith('.json') || e.path.endsWith('.yaml') || e.path.endsWith('.yml') ? '🧾' : '📎';
        return `
          <button type="button" class="bundle-file-item ${isSel ? 'active' : ''}" data-select-file="${esc(e.path)}">
            <span class="bundle-file-name"><span>${icon}</span> <code>${esc(e.path)}</code></span>
            <span class="bundle-file-sz">${sz} B</span>
          </button>`;
      }).join('');

      const findingsRows = (sec.findings || []).length
        ? sec.findings.map(f => `
            <tr>
              <th scope="row">${sevBadgeHtml(f.severity)} <code>${esc(f.rule)}</code></th>
              <td data-label="Location"><code>${esc(f.file)}:${f.line || 1}</code></td>
              <td data-label="Category">${esc(f.category || 'sast')}</td>
              <td data-label="Finding">${esc(f.message)}</td>
              <td data-label="Recommendation">${esc(f.recommendation || '')}</td>
            </tr>`).join('')
        : `<tr><th scope="row">${sevBadgeHtml('PASS')}</th><td data-label="Location" colspan="4">Zero AST, SAST, secret, or prompt-injection findings across ${sec.files_scanned} file(s).</td></tr>`;

      return `
        <div class="skillops-section">
          <div class="skillops-toolbar">
            <div>
              <h3 class="skillops-h3">Multi-File Bundle Editor, Static Security Gate, SARIF &amp; Signing</h3>
              <p class="skillops-sub">Edit <code>SKILL.md</code> alongside companion <code>scripts/</code>, <code>references/</code>, and <code>assets/</code>, export SARIF v2.1.0 for GitHub Security / GitLab SAST, and sign <code>.zip</code> provenance attestations.</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn-secondary btn-sm" id="btn-run-sec-scan">Run Security Scan</button>
              <button type="button" class="btn-secondary btn-sm" id="btn-export-sarif">Export SARIF 2.1.0</button>
              <button type="button" class="btn-secondary btn-sm" id="btn-sign-zip">Sign &amp; Attest .zip</button>
              <button type="button" class="btn-cloud btn-sm" id="btn-files-open-pr">Open Git PR</button>
            </div>
          </div>

          <div class="bundle-editor-grid">
            <div class="bundle-sidebar">
              <div class="bundle-sidebar-head">
                <strong>Bundle Files (${entries.length})</strong>
              </div>
              <div class="bundle-file-list">
                ${fileListHtml}
              </div>
              <div class="bundle-add-box">
                <label for="new-bundle-file-path" class="bundle-add-lbl">Add companion file</label>
                <div style="display:flex;gap:6px;">
                  <input type="text" id="new-bundle-file-path" placeholder="scripts/helper.py" style="flex:1;min-width:0;">
                  <button type="button" class="btn-secondary btn-xs" id="btn-add-bundle-file">Add</button>
                </div>
                <div class="preset-row" style="margin-top:6px;">
                  <button type="button" class="preset-btn" data-file-preset="scripts/validate.py">+ scripts/validate.py</button>
                  <button type="button" class="preset-btn" data-file-preset="references/policy.md">+ references/policy.md</button>
                </div>
              </div>
            </div>

            <div class="bundle-editor-pane">
              <div class="bundle-editor-head">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  <strong><code>${esc(activeEntry.path)}</code></strong>
                  <span class="badge neutral">${lineCount} line(s) · ${byteCount} bytes</span>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button type="button" class="btn-action btn-xs" id="btn-apply-bundle-file">Apply &amp; Scan</button>
                  ${!activeEntry.isPrimary ? `<button type="button" class="btn-danger btn-xs" id="btn-del-bundle-file">Delete file</button>` : ''}
                </div>
              </div>
              <textarea id="bundle-file-editor" class="code-box" style="width:100%;height:340px;resize:vertical;">${esc(activeEntry.content)}</textarea>
            </div>
          </div>

          <div class="skillops-kpi-row" style="margin-top:16px;">
            <div class="skillops-kpi">
              <span class="skillops-kpi-lbl">Security Status</span>
              <span class="skillops-kpi-val">${sevBadgeHtml(sec.status)}</span>
            </div>
            <div class="skillops-kpi">
              <span class="skillops-kpi-lbl">Security Score</span>
              <span class="skillops-kpi-val">${sec.score}/100 (Grade ${esc(sec.grade)})</span>
            </div>
            <div class="skillops-kpi">
              <span class="skillops-kpi-lbl">Files / Python AST</span>
              <span class="skillops-kpi-val">${sec.files_scanned} files · ${sec.python_files_checked} .py</span>
            </div>
            <div class="skillops-kpi">
              <span class="skillops-kpi-lbl">Critical / High</span>
              <span class="skillops-kpi-val" style="color:${(sec.critical_count + sec.high_count) > 0 ? 'var(--g-red)' : 'var(--g-green)'};">${sec.critical_count} crit · ${sec.high_count} high</span>
            </div>
          </div>

          ${att ? `
            <div class="skillops-card" style="margin-top:12px;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                <div>
                  <strong>Supply-Chain Bundle Attestation (in-toto / SHA-256)</strong>
                  <div style="font-size:12px;color:var(--text-dim);margin-top:4px;">
                    ZIP SHA-256: <code>${esc(att.sha256)}</code> · ${att.bytes} B · ${att.files_count} file(s) attested
                    ${att.hmac_signed ? ' · <span class="badge pass">HMAC-SHA256 Signed</span>' : ''}
                  </div>
                </div>
                <button type="button" class="btn-secondary btn-xs" id="btn-dl-attestation">Download .attestation.json</button>
              </div>
            </div>` : ''}

          <div tabindex="0" role="region" aria-labelledby="sec-findings-cap" class="skillops-table-wrap" style="margin-top:12px;">
            <table class="skillops-table">
              <caption id="sec-findings-cap">Static Security Audit Findings — /${esc(s.name || s.id)} (Python AST, SAST, Secrets, Prompt-Injection)</caption>
              <thead>
                <tr>
                  <th scope="col">Severity &amp; Rule</th>
                  <th scope="col">Location</th>
                  <th scope="col">Category</th>
                  <th scope="col">Finding</th>
                  <th scope="col">Recommendation</th>
                </tr>
              </thead>
              <tbody>${findingsRows}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    async function runServerSecurityScan(s, silent = false) {
      try {
        const res = await fetch('/api/security/scan', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            skill: {
              id: s.id,
              name: s.name,
              full_skill_md: s.full_skill_md || '',
              extra_files: s.extra_files || [],
            },
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        STATE.securityCacheBySkill[s.id] = data;
        if (!silent) {
          showToast(data.status === 'FAIL' ? 'err' : 'ok', `Security scan: ${data.status} (${data.score}/100, ${data.total_findings} finding(s))`);
        }
        renderMain();
      } catch (err) {
        STATE.securityCacheBySkill[s.id] = runOfflineSecurityCheckJS(s);
        if (!silent) showToast('info', `Offline security check complete (server unreachable: ${err.message})`);
        renderMain();
      }
    }

    function wireFilesSecurityEvents(main, s) {
      main.querySelectorAll('[data-select-file]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.activeFileBySkill[s.id] = btn.dataset.selectFile;
          renderMain();
        });
      });

      main.querySelectorAll('[data-file-preset]').forEach(btn => {
        btn.addEventListener('click', () => {
          const inp = document.getElementById('new-bundle-file-path');
          if (inp) inp.value = btn.dataset.filePreset;
        });
      });

      document.getElementById('btn-add-bundle-file')?.addEventListener('click', () => {
        const inp = document.getElementById('new-bundle-file-path');
        const rawPath = (inp?.value || '').trim().replace(/^\/+/, '');
        if (!rawPath || rawPath.includes('..') || rawPath.toLowerCase() === 'skill.md') {
          showToast('err', 'Provide a valid relative path (e.g. scripts/helper.py or references/guide.md).');
          return;
        }
        s.extra_files = s.extra_files || [];
        if (s.extra_files.some(ef => ef.path === rawPath)) {
          STATE.activeFileBySkill[s.id] = rawPath;
          renderMain();
          return;
        }
        let starter = '# Reference Notes\n\nAdd domain guidelines here.\n';
        if (rawPath.endsWith('.py')) {
          starter = '#!/usr/bin/env python3\n# Helper script for skill bundle.\n\nimport json\n\n\ndef main() -> None:\n    print(json.dumps({"status": "ok"}))\n\n\nif __name__ == "__main__":\n    main()\n';
        } else if (rawPath.endsWith('.json')) {
          starter = '{\n  "version": "1.0"\n}\n';
        }
        s.extra_files.push({ path: rawPath, content: starter });
        STATE.activeFileBySkill[s.id] = rawPath;
        STATE.dirtyIds.add(s.id);
        showToast('ok', `Added companion file ${rawPath}`);
        renderAll();
      });

      document.getElementById('btn-apply-bundle-file')?.addEventListener('click', () => {
        const selPath = STATE.activeFileBySkill[s.id] || 'SKILL.md';
        const content = document.getElementById('bundle-file-editor')?.value || '';
        if (selPath === 'SKILL.md') {
          compileAndApplyRawMarkdown(content, s);
          runServerSecurityScan(s, false);
        } else {
          s.extra_files = s.extra_files || [];
          const existing = s.extra_files.find(ef => ef.path === selPath);
          if (existing) existing.content = content;
          else s.extra_files.push({ path: selPath, content });
          STATE.dirtyIds.add(s.id);
          showToast('ok', `Updated ${selPath}`);
          runServerSecurityScan(s, false);
        }
      });

      document.getElementById('btn-del-bundle-file')?.addEventListener('click', () => {
        const selPath = STATE.activeFileBySkill[s.id] || 'SKILL.md';
        if (selPath === 'SKILL.md') return;
        s.extra_files = (s.extra_files || []).filter(ef => ef.path !== selPath);
        s._deleted_files = s._deleted_files || [];
        if (!s._deleted_files.includes(selPath)) s._deleted_files.push(selPath);
        STATE.activeFileBySkill[s.id] = 'SKILL.md';
        STATE.dirtyIds.add(s.id);
        showToast('info', `Removed ${selPath} from bundle`);
        renderAll();
      });

      document.getElementById('btn-run-sec-scan')?.addEventListener('click', () => runServerSecurityScan(s, false));
      document.getElementById('btn-export-sarif')?.addEventListener('click', async () => {
        try {
          const r = await fetch(`/api/skill/${encodeURIComponent(s.id)}/security?format=sarif`);
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const text = await r.text();
          downloadTextArtifact(`${s.name || s.id}-security.sarif`, text, 'application/sarif+json');
          showToast('ok', `Exported SARIF v2.1.0 for /${s.name || s.id}`);
        } catch (err) {
          showToast('err', `SARIF export failed: ${err.message}`);
        }
      });
      document.getElementById('btn-sign-zip')?.addEventListener('click', async () => {
        try {
          const r = await fetch(`/api/skill/${encodeURIComponent(s.id)}/sign`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              full_skill_md: s.full_skill_md || '',
              extra_files: s.extra_files || [],
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.attestationBySkill[s.id] = d;
          showToast('ok', `Signed ${d.slug}.zip (SHA-256: ${d.sha256.slice(0, 14)}…)`);
          renderMain();
        } catch (err) {
          showToast('err', `Bundle signing failed: ${err.message}`);
        }
      });
      document.getElementById('btn-dl-attestation')?.addEventListener('click', () => {
        const att = STATE.attestationBySkill[s.id];
        if (!att) return;
        downloadTextArtifact(`${att.slug}.attestation.json`, JSON.stringify(att.attestation, null, 2));
      });
      document.getElementById('btn-files-open-pr')?.addEventListener('click', () => openGitPrDialog(s));
    }

    /* ========= GitOps Pull Request / Merge Request Dialog ========= */
    function openGitPrDialog(s) {
      if (!s) return;
      recomputeSkillDerived(s);
      const slug = s.name || s.id;
      const titleEl = document.getElementById('git-pr-title');
      const branchEl = document.getElementById('git-pr-branch');
      const resBox = document.getElementById('git-pr-result');
      const pf = document.getElementById('git-pr-preflight');
      const sec = STATE.securityCacheBySkill[s.id] || runOfflineSecurityCheckJS(s);
      const filesCount = 1 + (s.extra_files || []).length;

      if (titleEl && !titleEl.value) titleEl.value = `feat(skill): update /${slug}`;
      if (branchEl && !branchEl.value) branchEl.value = `skillops/${slug}`;
      if (resBox) { resBox.style.display = 'none'; resBox.textContent = ''; }
      if (pf) {
        safeSetHTML(pf, `
          <div class="discover-counts">
            <strong>/${esc(slug)}</strong>
            <span class="badge neutral">${filesCount} file(s)</span>
            ${sevBadgeHtml(sec.status)}
          </div>
        `);
      }
      document.getElementById('dlg-git-pr')?.showModal();
    }

    function wireGitPrDialog() {
      const form = document.getElementById('form-git-pr');
      if (!form || form.dataset.wired) return;
      form.dataset.wired = '1';
      form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const s = CATALOG.find(c => c.id === STATE.activeId);
        if (!s) return;
        const btn = document.getElementById('btn-submit-git-pr');
        const resBox = document.getElementById('git-pr-result');
        const dryRun = Boolean(document.getElementById('git-pr-dry-run')?.checked);
        if (btn) btn.disabled = true;
        try {
          const res = await fetch('/api/git/pr', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              provider: document.getElementById('git-pr-provider')?.value || 'github',
              repo_url: document.getElementById('git-pr-repo')?.value.trim() || '',
              base_branch: document.getElementById('git-pr-base')?.value.trim() || 'main',
              branch_name: document.getElementById('git-pr-branch')?.value.trim() || '',
              target_dir: document.getElementById('git-pr-dir')?.value.trim() || 'skills',
              pr_title: document.getElementById('git-pr-title')?.value.trim() || '',
              token: document.getElementById('git-pr-token')?.value.trim() || '',
              dry_run: dryRun,
              skill_slug: s.name || s.id,
              full_skill_md: s.full_skill_md || '',
              extra_files: s.extra_files || [],
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
          if (resBox) {
            resBox.style.display = 'block';
            resBox.style.background = 'var(--tint-green-bg)';
            resBox.style.color = 'var(--g-green)';
            if (data.status === 'dry_run') {
              resBox.textContent = `Dry-Run Preview Ready (${data.provider} · ${data.repo})\nBranch: ${data.branch} -> ${data.base_branch}\nFiles (${data.files_count}): ${(data.files || []).map(f => `${f.path} (${f.bytes}B)`).join(', ')}`;
            } else {
              resBox.textContent = `Opened ${data.provider.toUpperCase()} #${data.pr_number || ''}: ${data.pr_url || data.branch}\nCommitted ${data.files_count} file(s) to branch ${data.branch}.`;
            }
          }
          showToast('ok', data.status === 'dry_run' ? 'GitOps PR dry-run validated' : `Opened GitOps PR #${data.pr_number || ''}`);
        } catch (err) {
          if (resBox) {
            resBox.style.display = 'block';
            resBox.style.background = 'var(--tint-red-bg)';
            resBox.style.color = 'var(--g-red)';
            resBox.textContent = `GitOps error: ${err.message}`;
          }
          showToast('err', `GitOps failed: ${err.message}`);
        } finally {
          if (btn) btn.disabled = false;
        }
      });
    }

    /* ========= Tab 8: Enterprise SkillOps Workbench ========= */
    async function loadSkillOpsData(subTab, activeSkillId = '') {
      const targetSkill = activeSkillId || STATE.activeId || (CATALOG[0] ? CATALOG[0].id : '');
      try {
        if (subTab === 'packs') {
          const r = await fetch('/api/packs');
          if (r.ok) STATE.skillops.packs = await r.json();
        } else if (subTab === 'eval') {
          if (!STATE.skillops.evalCasesText) {
            const r = await fetch('/api/eval/defaults');
            if (r.ok) {
              const d = await r.json();
              STATE.skillops.evalCasesText = JSON.stringify(d.cases || [], null, 2);
            }
          }
        } else if (subTab === 'git') {
          if (targetSkill) {
            const [rHist, rChg] = await Promise.all([
              fetch(`/api/git/history?skill=${encodeURIComponent(targetSkill)}`),
              fetch(`/api/changes?skill=${encodeURIComponent(targetSkill)}`),
            ]);
            if (rHist.ok) STATE.skillops.gitHistory = await rHist.json();
            if (rChg.ok) STATE.skillops.changes = (await rChg.json()).change_requests || [];
            STATE.skillops.gitSkillId = targetSkill;
          }
        } else if (subTab === 'telemetry') {
          const r = await fetch('/api/telemetry');
          if (r.ok) STATE.skillops.telemetry = await r.json();
        } else if (subTab === 'admin') {
          const [rRbac, rApp, rAud, rTax] = await Promise.all([
            fetch('/api/rbac'),
            fetch('/api/approvals'),
            fetch('/api/audit?limit=50'),
            fetch('/api/taxonomy'),
          ]);
          if (rRbac.ok) STATE.skillops.rbac = await rRbac.json();
          if (rApp.ok) STATE.skillops.approvals = (await rApp.json()).approvals || [];
          if (rAud.ok) STATE.skillops.audit = (await rAud.json()).events || [];
          if (rTax.ok) STATE.skillops.taxonomy = await rTax.json();
        }
        renderMain();
      } catch (err) {
        showToast('info', `SkillOps data load note: ${err.message}`);
      }
    }

    function renderSkillOpsPacksPanel() {
      const rep = STATE.skillops.packs;
      const packs = (rep && rep.packs) || [];
      const rows = packs.length
        ? packs.map(p => {
            const pct = Math.min(100, Math.round(p.budget_utilization_pct || 0));
            const barColor = p.budget_status === 'OVER_BUDGET' ? 'var(--g-red)' : p.budget_status === 'WARN' ? 'var(--g-amber)' : 'var(--g-green)';
            return `
              <tr>
                <th scope="row">
                  <div>${esc(p.name)}</div>
                  <div style="font-size:11px;font-weight:400;color:var(--text-dim);">${esc(p.kind)} · ${esc(p.target_agent)}</div>
                </th>
                <td data-label="Skills">${p.skill_count} skill(s)<div style="font-size:11px;color:var(--text-dim);">${esc((p.skill_ids || []).slice(0, 4).join(', '))}${p.skill_count > 4 ? '…' : ''}</div></td>
                <td data-label="Token Budget">
                  <div style="font-variant-numeric:tabular-nums;">${p.projected_active_tokens.toLocaleString()} / ${p.token_budget.toLocaleString()} tok (${p.budget_utilization_pct}%)</div>
                  <div class="budget-bar"><span style="width:${pct}%;background:${barColor};"></span></div>
                </td>
                <td data-label="Intra-Pack Collisions">${p.intra_pack_overlaps > 0 ? `<span class="badge warn">${p.intra_pack_overlaps} overlap(s)</span>` : '<span class="badge pass">0 collisions</span>'}</td>
                <td data-label="Health &amp; Action">
                  ${sevBadgeHtml(p.budget_status)}
                  ${p.kind === 'custom' ? `<button type="button" class="btn-ghost btn-xs" data-del-pack="${esc(p.id)}" style="margin-left:6px;">Delete</button>` : ''}
                </td>
              </tr>`;
          }).join('')
        : `<tr><th scope="row">Loading…</th><td data-label="Info" colspan="4">Click <strong>Refresh Packs</strong> to compute Agent Skill Pack budgets and intra-pack collisions.</td></tr>`;

      const skillChecks = CATALOG.slice(0, 30).map(sk => `
        <label class="pack-check-pill">
          <input type="checkbox" name="pack-skill-id" value="${esc(sk.id)}" checked>
          <span>/${esc(sk.name || sk.id)}</span>
        </label>`).join('');

      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">Agent Skill Packs &amp; Context Token Budget</h3>
            <p class="skillops-sub">Group skills by target agent/engine, monitor system-prompt context token load, and isolate routing collisions strictly inside each agent pack.</p>
          </div>
          <button type="button" class="btn-secondary btn-sm" id="btn-refresh-packs">Refresh Packs</button>
        </div>

        <div class="skillops-kpi-row">
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Total Packs</span><span class="skillops-kpi-val">${rep ? rep.total_packs : '—'}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Custom Agent Packs</span><span class="skillops-kpi-val">${rep ? rep.custom_packs_count : '—'}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Over Token Budget</span><span class="skillops-kpi-val" style="color:${rep && rep.over_budget_packs ? 'var(--g-red)' : 'var(--g-green)'};">${rep ? rep.over_budget_packs : 0}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Packs w/ Collisions</span><span class="skillops-kpi-val" style="color:${rep && rep.packs_with_collisions ? 'var(--g-amber)' : 'var(--g-green)'};">${rep ? rep.packs_with_collisions : 0}</span></div>
        </div>

        <div tabindex="0" role="region" aria-labelledby="packs-table-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="packs-table-cap">Agent Skill Packs — Context Token Budget &amp; Intra-Pack Collision Analysis</caption>
            <thead>
              <tr>
                <th scope="col">Pack &amp; Target Agent</th>
                <th scope="col">Attached Skills</th>
                <th scope="col">Context Token Budget</th>
                <th scope="col">Intra-Pack Routing</th>
                <th scope="col">Status &amp; Action</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>

        <form id="form-create-pack" class="skillops-card" style="margin-top:16px;">
          <h4 style="margin:0 0 10px;font-size:13px;">Create Custom Agent Skill Pack</h4>
          <div class="form-grid-3">
            <div class="field"><label for="pack-name">Pack Name</label><input type="text" id="pack-name" required placeholder="CFO Closing Copilot"></div>
            <div class="field"><label for="pack-agent">Target Agent / Engine</label><input type="text" id="pack-agent" placeholder="finance-adk-agent"></div>
            <div class="field"><label for="pack-budget">Context Token Budget</label><input type="number" id="pack-budget" value="16000" min="1000" max="500000"></div>
          </div>
          <div class="field">
            <label>Included Skills</label>
            <div class="pack-check-grid">${skillChecks}</div>
          </div>
          <div style="display:flex;justify-content:flex-end;">
            <button type="submit" class="btn-action btn-sm">Save Agent Pack</button>
          </div>
        </form>
      `;
    }

    function renderSkillOpsEvalPanel() {
      const res = STATE.skillops.evalResult;
      const defs = CAPS.defaults || {};
      const rows = (res && res.results && res.results.length)
        ? res.results.map(r => `
            <tr>
              <th scope="row"><code>${esc(r.id)}</code> ${sevBadgeHtml(r.status)}</th>
              <td data-label="Prompt">${esc(r.prompt.slice(0, 110))}${r.prompt.length > 110 ? '…' : ''}</td>
              <td data-label="Expected"><code>/${esc(r.expected_skill || '—')}</code></td>
              <td data-label="Actual"><code>${r.actual_skill ? '/' + esc(r.actual_skill) : 'NONE'}</code> (${r.score_pct}%)</td>
              <td data-label="Diagnostics">${r.failures && r.failures.length ? esc(r.failures.join(' · ')) : esc(r.rationale)}</td>
            </tr>`).join('')
        : `<tr><th scope="row">Ready</th><td data-label="Info" colspan="4">Click <strong>Run Golden Eval Suite</strong> to verify prompt routing, tool contracts, HITL gates, and DAG acyclicity.</td></tr>`;

      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">Golden Eval Suite (Promptfoo, OTLP &amp; Vertex AI Gemini)</h3>
            <p class="skillops-sub">Non-regression benchmark validating trigger selection, collision margins, required MCP tools, HITL gates, plus bidirectional Promptfoo YAML &amp; OpenTelemetry trace promotion.</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn-secondary btn-sm" id="btn-eval-load-defaults">Auto-Generate Cases</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-eval-export-pf">Export Promptfoo YAML</button>
            <button type="button" class="btn-action btn-sm" id="btn-eval-run">Run Golden Eval Suite</button>
          </div>
        </div>

        <div class="skillops-card">
          <div class="form-grid-3">
            <div class="field">
              <label for="eval-mode">Evaluation Engine</label>
              <select id="eval-mode">
                <option value="deterministic" ${STATE.skillops.evalMode === 'deterministic' ? 'selected' : ''}>Deterministic Router (Offline / CI)</option>
                <option value="vertex_llm" ${STATE.skillops.evalMode === 'vertex_llm' ? 'selected' : ''}>Vertex AI Gemini Semantic Benchmark</option>
              </select>
            </div>
            <div class="field">
              <label for="eval-project">GCP Project (for Vertex mode)</label>
              <input type="text" id="eval-project" value="${esc(defs.project || '')}" placeholder="my-gcp-project">
            </div>
            <div class="field">
              <label for="eval-model">Gemini Model</label>
              <input type="text" id="eval-model" value="gemini-2.5-flash">
            </div>
          </div>
          <div class="field" style="margin-bottom:0;">
            <label for="eval-cases-json">Golden Test Cases (JSON)</label>
            <textarea id="eval-cases-json" class="code-box" style="width:100%;height:170px;resize:vertical;">${esc(STATE.skillops.evalCasesText || '[]')}</textarea>
          </div>
        </div>

        <details class="skillops-card" style="margin-top:12px;">
          <summary style="cursor:pointer;font-weight:600;font-size:13px;">Import Dataset from Promptfoo YAML/JSON or OpenTelemetry (OTLP) Traces</summary>
          <div style="margin-top:10px;">
            <textarea id="eval-interop-input" class="code-box" style="width:100%;height:110px;resize:vertical;" placeholder="Paste Promptfoo YAML/JSON (tests: [...]) OR OTLP JSON (resourceSpans: [...]) from Langfuse / Phoenix / Cloud Trace..."></textarea>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
              <button type="button" class="btn-secondary btn-xs" id="btn-eval-import-pf">Import Promptfoo Dataset</button>
              <button type="button" class="btn-secondary btn-xs" id="btn-eval-import-otlp">Promote OTLP Traces → Eval Cases</button>
            </div>
          </div>
        </details>

        ${res ? `
          <div class="skillops-kpi-row" style="margin-top:14px;">
            <div class="skillops-kpi"><span class="skillops-kpi-lbl">Pass Rate</span><span class="skillops-kpi-val" style="color:${res.pass_rate_pct >= 90 ? 'var(--g-green)' : 'var(--g-red)'};">${res.pass_rate_pct}% (Grade ${esc(res.grade)})</span></div>
            <div class="skillops-kpi"><span class="skillops-kpi-lbl">Passed / Failed</span><span class="skillops-kpi-val">${res.passed} / ${res.failed}</span></div>
            <div class="skillops-kpi"><span class="skillops-kpi-lbl">Avg Collision Margin</span><span class="skillops-kpi-val">${res.avg_margin_pct}%</span></div>
            <div class="skillops-kpi"><span class="skillops-kpi-lbl">Engine</span><span class="skillops-kpi-val">${esc(res.model)}</span></div>
          </div>` : ''}

        <div tabindex="0" role="region" aria-labelledby="eval-results-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="eval-results-cap">Golden Eval Suite Results</caption>
            <thead>
              <tr>
                <th scope="col">Case &amp; Status</th>
                <th scope="col">Prompt</th>
                <th scope="col">Expected</th>
                <th scope="col">Actual</th>
                <th scope="col">Diagnostics</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      `;
    }

    function renderSkillOpsGitPanel(s) {
      const hist = STATE.skillops.gitHistory;
      const diff = STATE.skillops.gitDiff;
      const changes = STATE.skillops.changes || [];
      const changelog = STATE.skillops.gitChangelog || '';
      const slug = s.name || s.id;
      const commits = (hist && hist.commits) || [];
      const tags = (hist && hist.tags) || [];

      const commitRows = commits.length
        ? commits.map(c => `
            <tr>
              <th scope="row">
                <code>${esc(c.short_sha)}</code>
                ${(c.tags || []).map(t => `<span class="badge pass" style="margin-left:4px;">${esc(t)}</span>`).join('')}
              </th>
              <td data-label="Author">${esc(c.author || '—')}</td>
              <td data-label="Date">${esc(String(c.date || '').replace('T', ' ').slice(0, 16))}</td>
              <td data-label="Commit Message">${esc(c.subject || '')}</td>
              <td data-label="Actions">
                <button type="button" class="btn-secondary btn-xs" data-git-diff-ref="${esc(c.short_sha)}">Diff → Worktree</button>
                ${CAPS.writable ? `<button type="button" class="btn-ghost btn-xs" data-git-rollback-ref="${esc(c.short_sha)}" style="margin-left:4px;">Rollback</button>` : ''}
              </td>
            </tr>`).join('')
        : `<tr><th scope="row">No Git history</th><td data-label="Info" colspan="4">Click <strong>Refresh Git History</strong> or run inside a Git-tracked skills workspace to inspect commits and SemVer tags for <code>/${esc(slug)}</code>.</td></tr>`;

      const crRows = changes.length
        ? changes.map(cr => `
            <tr>
              <th scope="row"><code>${esc(cr.id)}</code> ${sevBadgeHtml(cr.status)}</th>
              <td data-label="Version &amp; Bump"><code>v${esc(cr.from_version || '—')}</code> → <code>v${esc(cr.to_version || '—')}</code> ${sevBadgeHtml(cr.bump_type || 'PATCH')}</td>
              <td data-label="Git &amp; Approval">
                ${cr.git_tag ? `<code>${esc(cr.git_tag)}</code>` : (cr.git_commit ? `<code>${esc(String(cr.git_commit).slice(0, 7))}</code>` : '—')}
                ${cr.approval_id ? ` · <span class="badge warn">${esc(cr.approval_id)}</span>` : ''}
                ${cr.hitl_regression ? ' <span class="badge fail">HITL REGRESSION</span>' : ''}
              </td>
              <td data-label="Summary">${esc(cr.summary || '')}<div style="font-size:11px;color:var(--text-dim);">by ${esc(cr.author || 'local')}</div></td>
              <td data-label="Transition">
                ${(cr.status === 'OPEN' || cr.status === 'PENDING_APPROVAL') ? `
                  <button type="button" class="btn-action btn-xs" data-cr-id="${esc(cr.id)}" data-cr-status="APPROVED">Approve</button>
                  <button type="button" class="btn-secondary btn-xs" data-cr-id="${esc(cr.id)}" data-cr-status="RELEASED" style="margin-left:4px;">Release</button>
                ` : '<span style="color:var(--text-dim);font-size:12px;">Recorded</span>'}
              </td>
            </tr>`).join('')
        : `<tr><th scope="row">No changes logged</th><td data-label="Info" colspan="4">Create a SemVer release or log a Change Request below to track governed versions for <code>/${esc(slug)}</code>.</td></tr>`;

      const imp = (diff && diff.impact) || null;
      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">Git Version Governance &amp; Change Management — /${esc(slug)}</h3>
            <p class="skillops-sub">Track per-skill Git commits, annotated SemVer tags (<code>skill/${esc(slug)}/vX.Y.Z</code>), semantic breaking-change &amp; HITL regression impact, approver-gated rollbacks, and governed Change Requests.</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn-secondary btn-sm" id="btn-git-refresh">Refresh History</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-git-diff-head">Semantic Diff (HEAD → Worktree)</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-git-changelog">Generate Changelog</button>
          </div>
        </div>

        <div class="skillops-kpi-row">
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Git Mode / Branch</span><span class="skillops-kpi-val">${hist ? `${esc(hist.mode)} · ${esc(hist.branch || 'n/a')}` : '—'}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Latest SemVer</span><span class="skillops-kpi-val"><code>v${esc((hist && hist.latest_version) || '1.0.0')}</code> ${hist && hist.is_dirty ? '<span class="badge warn">DIRTY</span>' : '<span class="badge pass">CLEAN</span>'}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Commits / SemVer Tags</span><span class="skillops-kpi-val">${commits.length} commit(s) · ${tags.length} tag(s)</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Change Requests</span><span class="skillops-kpi-val">${changes.length}</span></div>
        </div>

        ${imp ? `
          <div class="skillops-card" style="margin-top:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
              <strong>Semantic Governance Impact (${esc(diff.ref_a)} → ${esc(diff.ref_b)})</strong>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                ${sevBadgeHtml(imp.risk_level || 'LOW')}
                ${sevBadgeHtml(imp.recommended_bump || 'PATCH')}
                <span class="badge neutral">Suggested: v${esc(imp.recommended_next_version || '1.0.1')}</span>
                ${imp.hitl_regression ? '<span class="badge fail">HITL GATE REGRESSION DETECTED</span>' : ''}
                ${imp.requires_four_eyes ? '<span class="badge warn">4-Eyes Approval Required</span>' : ''}
              </div>
            </div>
            ${(imp.breaking_changes || []).length ? `<div style="color:var(--g-red);font-size:12.5px;margin-bottom:4px;"><strong>Breaking:</strong> ${esc(imp.breaking_changes.join(' · '))}</div>` : ''}
            ${(imp.feature_changes || []).length ? `<div style="color:var(--g-blue);font-size:12.5px;margin-bottom:4px;"><strong>Features:</strong> ${esc(imp.feature_changes.join(' · '))}</div>` : ''}
            ${(imp.patch_changes || []).length ? `<div style="color:var(--text-dim);font-size:12.5px;margin-bottom:4px;"><strong>Patch:</strong> ${esc(imp.patch_changes.join(' · '))}</div>` : ''}
            <pre class="code-box" style="margin-top:8px;max-height:200px;overflow:auto;">${esc((diff.diff && diff.diff.diff_text) || 'No textual differences.')}</pre>
          </div>` : ''}

        <div class="form-grid-2" style="margin-top:14px;">
          <form id="form-git-release" class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">1. Cut Governed SemVer Release &amp; Git Tag</h4>
            <div class="form-grid-2">
              <div class="field">
                <label for="git-rel-bump">SemVer Bump Strategy</label>
                <select id="git-rel-bump">
                  <option value="auto">Auto (from Semantic Impact)</option>
                  <option value="PATCH">PATCH (x.y.+1)</option>
                  <option value="MINOR">MINOR (x.+1.0)</option>
                  <option value="MAJOR">MAJOR (+1.0.0 Breaking)</option>
                </select>
              </div>
              <div class="field">
                <label for="git-rel-ver">Explicit SemVer (Optional)</label>
                <input type="text" id="git-rel-ver" placeholder="e.g. 2.1.0">
              </div>
            </div>
            <div class="field">
              <label for="git-rel-msg">Release Commit Message</label>
              <input type="text" id="git-rel-msg" placeholder="feat(skill/${esc(slug)}): add compliance guardrail">
            </div>
            <button type="submit" class="btn-action btn-sm" ${!CAPS.writable ? 'disabled title="Local writable mode required for Git commit/tag"' : ''}>Commit &amp; Tag Release</button>
          </form>

          <form id="form-create-cr" class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">2. Log Governed Change Request (CR)</h4>
            <div class="form-grid-2">
              <div class="field"><label for="cr-to-ver">Target Version</label><input type="text" id="cr-to-ver" placeholder="1.1.0"></div>
              <div class="field">
                <label for="cr-bump">Change Class</label>
                <select id="cr-bump">
                  <option value="PATCH">PATCH (Docs/Prompt)</option>
                  <option value="MINOR">MINOR (Tools/Steps)</option>
                  <option value="MAJOR">MAJOR (Breaking/HITL)</option>
                </select>
              </div>
            </div>
            <div class="field"><label for="cr-summary">Change Rationale &amp; Impact Summary</label><input type="text" id="cr-summary" required placeholder="Add human validation gate prior to ERP write"></div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <label style="display:flex;align-items:center;gap:6px;font-size:12.5px;"><input type="checkbox" id="cr-req-4eyes" checked> Auto-link 4-Eyes Approval</label>
              <button type="submit" class="btn-secondary btn-sm">Create Change Request</button>
            </div>
          </form>
        </div>

        <div tabindex="0" role="region" aria-labelledby="git-hist-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="git-hist-cap">Git Commit &amp; SemVer Tag History — /${esc(slug)}</caption>
            <thead>
              <tr>
                <th scope="col">Commit &amp; Tags</th>
                <th scope="col">Author</th>
                <th scope="col">Date</th>
                <th scope="col">Message</th>
                <th scope="col">Diff &amp; Rollback</th>
              </tr>
            </thead>
            <tbody>${commitRows}</tbody>
          </table>
        </div>

        <div tabindex="0" role="region" aria-labelledby="cr-table-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="cr-table-cap">Change Management Registry — /${esc(slug)} (${changes.length} record(s))</caption>
            <thead>
              <tr>
                <th scope="col">Change ID &amp; Status</th>
                <th scope="col">Version &amp; Bump</th>
                <th scope="col">Git Tag &amp; 4-Eyes</th>
                <th scope="col">Summary</th>
                <th scope="col">Action</th>
              </tr>
            </thead>
            <tbody>${crRows}</tbody>
          </table>
        </div>

        ${changelog ? `
          <div class="skillops-card" style="margin-top:14px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong>Generated Markdown Changelog</strong>
              <button type="button" class="btn-secondary btn-xs" id="btn-dl-changelog">Download CHANGELOG.md</button>
            </div>
            <pre class="code-box" style="max-height:200px;overflow:auto;">${esc(changelog)}</pre>
          </div>` : ''}
      `;
    }

    function renderSkillOpsRevisionsPanel(s) {
      const defs = CAPS.defaults || {};
      const revData = STATE.skillops.revisions;
      const diffData = STATE.skillops.diffResult;
      const revs = (revData && revData.revisions) || [];
      const revRows = revs.length
        ? revs.map(r => `
            <tr>
              <th scope="row"><code>${esc(r.revision_id)}</code> ${r.is_default ? '<span class="badge pass">DEFAULT</span>' : ''}</th>
              <td data-label="Created">${esc(r.create_time || '—')}</td>
              <td data-label="Scan">${esc(r.scan_state || '—')}</td>
              <td data-label="Action">
                ${!r.is_default ? `<button type="button" class="btn-secondary btn-xs" data-rollback-rev="${esc(r.name)}">Rollback to here</button>` : '<span style="color:var(--text-dim);font-size:12px;">Active</span>'}
              </td>
            </tr>`).join('')
        : `<tr><th scope="row">No revisions loaded</th><td data-label="Info" colspan="3">Enter GCP Project &amp; Resource for <code>/${esc(s.name || s.id)}</code> and click <strong>Load Revisions</strong>.</td></tr>`;

      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">Revisions, Unified Diff, Rollback &amp; Environment Promotion</h3>
            <p class="skillops-sub">Inspect immutable Agent Registry revisions, diff versions, roll back <code>defaultRevision</code>, change lifecycle state, or promote bundles across GCP projects (dev → staging → prod).</p>
          </div>
        </div>

        <div class="skillops-card">
          <h4 style="margin:0 0 10px;font-size:13px;">1. Agent Registry Revision History &amp; Lifecycle State</h4>
          <div class="form-grid-3">
            <div class="field"><label for="rev-project">GCP Project</label><input type="text" id="rev-project" value="${esc(defs.project || '')}" placeholder="my-gcp-project"></div>
            <div class="field"><label for="rev-location">Location</label><input type="text" id="rev-location" value="${esc(defs.location || 'global')}"></div>
            <div class="field"><label for="rev-resource">Skill Resource or Slug</label><input type="text" id="rev-resource" value="${esc(s.registry_resource || s.name || s.id)}"></div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <button type="button" class="btn-action btn-sm" id="btn-load-revisions">Load Revisions</button>
            <select id="rev-target-state" style="max-width:210px;">
              <option value="ACTIVE">TARGET_STATE_ACTIVE</option>
              <option value="DEPRECATED">TARGET_STATE_DEPRECATED</option>
              <option value="DISABLED">TARGET_STATE_DISABLED</option>
              <option value="DECOMMISSIONED">TARGET_STATE_DECOMMISSIONED</option>
            </select>
            <button type="button" class="btn-secondary btn-sm" id="btn-apply-rev-state">Update Lifecycle State</button>
            ${revData ? `<span class="badge neutral">State: ${esc(revData.state || 'ACTIVE')}</span>` : ''}
          </div>
        </div>

        <div tabindex="0" role="region" aria-labelledby="revs-table-cap" class="skillops-table-wrap" style="margin-top:12px;">
          <table class="skillops-table">
            <caption id="revs-table-cap">Immutable Agent Registry Revisions</caption>
            <thead>
              <tr>
                <th scope="col">Revision ID</th>
                <th scope="col">Created</th>
                <th scope="col">Scan State</th>
                <th scope="col">Rollback</th>
              </tr>
            </thead>
            <tbody>${revRows}</tbody>
          </table>
        </div>

        <div class="form-grid-2" style="margin-top:14px;">
          <div class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">2. Unified Revision Diff</h4>
            <div class="form-grid-2">
              <div class="field"><label for="diff-rev-a">Revision A ID</label><input type="text" id="diff-rev-a" placeholder="${esc(revs[1]?.revision_id || 'rev-001')}"></div>
              <div class="field"><label for="diff-rev-b">Revision B ID</label><input type="text" id="diff-rev-b" placeholder="${esc(revs[0]?.revision_id || 'rev-002')}"></div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn-secondary btn-sm" id="btn-diff-revisions">Diff Cloud Revisions</button>
              <button type="button" class="btn-ghost btn-sm" id="btn-diff-local-vs-initial">Diff Local Draft vs Loaded</button>
            </div>
            ${diffData ? `<pre class="code-box" style="margin-top:10px;max-height:200px;overflow:auto;">${esc(diffData.diff_text)}</pre>` : ''}
          </div>

          <form id="form-promote-env" class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">3. Cross-Environment Promotion (Dev → Prod)</h4>
            <div class="form-grid-2">
              <div class="field"><label for="promo-target-project">Target GCP Project</label><input type="text" id="promo-target-project" required placeholder="prod-ai-project"></div>
              <div class="field"><label for="promo-target-loc">Target Location</label><input type="text" id="promo-target-loc" value="global"></div>
            </div>
            <div class="field">
              <label for="promo-target-mode">Target Plane</label>
              <select id="promo-target-mode">
                <option value="agent_registry">Agent Registry</option>
                <option value="skills_store">Gemini Enterprise Skills Store</option>
                <option value="both">Dual-Plane (Registry + GE Store)</option>
              </select>
            </div>
            <button type="submit" class="btn-cloud btn-sm">Promote /${esc(s.name || s.id)} → Target Project</button>
          </form>
        </div>
      `;
    }

    function renderSkillOpsTelemetryPanel(s) {
      const rep = STATE.skillops.telemetry;
      const defs = CAPS.defaults || {};
      const rows = (rep && rep.skills && rep.skills.length)
        ? rep.skills.map(r => `
            <tr>
              <th scope="row"><code>/${esc(r.skill_name)}</code> ${sevBadgeHtml(r.status)}</th>
              <td data-label="Invocations">${r.invocations} (${r.recent_invocations} recent)</td>
              <td data-label="Success %">${r.invocations ? r.success_rate_pct + '%' : '—'}</td>
              <td data-label="HITL Reject %">${(r.hitl_approvals + r.hitl_rejections) ? r.hitl_rejection_rate_pct + '% (' + r.hitl_rejections + '/' + (r.hitl_approvals + r.hitl_rejections) + ')' : '—'}</td>
              <td data-label="Latency / Cost">${r.avg_latency_ms} ms (p95 ${r.p95_latency_ms} ms) · $${r.est_cost_usd}</td>
            </tr>`).join('')
        : `<tr><th scope="row">No events ingested</th><td data-label="Info" colspan="4">Click <strong>Load 30-Day Demo Telemetry</strong>, ingest <strong>OTLP traces</strong>, or query <strong>Cloud Logging</strong> to detect zombie skills.</td></tr>`;

      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">Runtime Telemetry, OpenTelemetry (OTLP) &amp; Zombie-Skill Analytics</h3>
            <p class="skillops-sub">Connect Langfuse, Arize Phoenix (OpenInference), or Google Cloud Trace OTLP spans directly to Runtime Telemetry and promote production traces into Golden Eval cases.</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn-action btn-sm" id="btn-tel-load-demo">Load 30-Day Demo Telemetry</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-tel-export-otlp">Export OTLP JSON</button>
            <button type="button" class="btn-cloud btn-sm" id="btn-tel-fetch-gcp">Fetch Cloud Logging</button>
          </div>
        </div>

        <div class="skillops-kpi-row">
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Total Invocations</span><span class="skillops-kpi-val">${rep ? rep.total_invocations : 0}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Success Rate</span><span class="skillops-kpi-val">${rep ? rep.overall_success_rate_pct : 0}%</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">Zombie Skills (0 runs)</span><span class="skillops-kpi-val" style="color:${rep && rep.zombie_skills ? 'var(--g-amber)' : 'var(--g-green)'};">${rep ? rep.zombie_skills : 0}</span></div>
          <div class="skillops-kpi"><span class="skillops-kpi-lbl">High Friction / Error</span><span class="skillops-kpi-val" style="color:${rep && rep.high_friction_skills ? 'var(--g-red)' : 'var(--g-green)'};">${rep ? rep.high_friction_skills : 0}</span></div>
        </div>

        <div class="skillops-card" style="margin-top:12px;">
          <div class="form-grid-3">
            <div class="field" style="margin-bottom:0;"><label for="tel-gcp-project">GCP Project (Cloud Logging)</label><input type="text" id="tel-gcp-project" value="${esc(defs.project || '')}" placeholder="my-gcp-project"></div>
            <div class="field" style="margin-bottom:0;"><label for="tel-days">Lookback Window (Days)</label><input type="number" id="tel-days" value="30" min="1" max="365"></div>
            <div class="field" style="margin-bottom:0;"><label for="tel-filter">Optional Log Filter</label><input type="text" id="tel-filter" placeholder="severity>=INFO"></div>
          </div>
        </div>

        <details class="skillops-card" style="margin-top:12px;">
          <summary style="cursor:pointer;font-weight:600;font-size:13px;">OpenTelemetry (OTLP / HTTP JSON) Bridge — Langfuse, Arize Phoenix, Cloud Trace</summary>
          <div style="margin-top:10px;">
            <textarea id="tel-otlp-json" class="code-box" style="width:100%;height:110px;resize:vertical;" placeholder='{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"langfuse-prod"}}]},"scopeSpans":[{"spans":[{"name":"/enterprise-dag-orchestrator","attributes":[{"key":"skill.id","value":{"stringValue":"enterprise-dag-orchestrator"}},{"key":"input.value","value":{"stringValue":"Run compliance audit"}}]}]}]}]}'></textarea>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
              <button type="button" class="btn-ghost btn-xs" id="btn-tel-sample-otlp">Fill Sample OTLP Span (/${esc((s && (s.name || s.id)) || 'skill')})</button>
              <button type="button" class="btn-secondary btn-xs" id="btn-tel-ingest-otlp">Ingest OTLP → Telemetry</button>
              <button type="button" class="btn-action btn-xs" id="btn-tel-otlp-to-eval">Promote OTLP → Eval Suite</button>
            </div>
          </div>
        </details>

        <div tabindex="0" role="region" aria-labelledby="tel-table-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="tel-table-cap">Runtime Skill Telemetry &amp; Zombie Detection (Last ${rep ? rep.zombie_days : 30} Days)</caption>
            <thead>
              <tr>
                <th scope="col">Skill &amp; Health</th>
                <th scope="col">Invocations</th>
                <th scope="col">Success Rate</th>
                <th scope="col">HITL Rejection</th>
                <th scope="col">Latency &amp; Est. Cost</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      `;
    }

    function renderSkillOpsAdminPanel(s) {
      const rbac = STATE.skillops.rbac || { actor: CAPS.iap_user || 'local-workspace', role: 'admin', storage_backend: CAPS.storage_backend, config: { enforce_rbac: false, require_four_eyes_approval: true, default_role: 'author', admins: [], approvers: [], authors: [], viewers: [] } };
      const cfg = rbac.config || {};
      const storeMeta = rbac.storage_backend || CAPS.storage_backend || { backend: 'sqlite', ha_multi_replica: false };
      const storageLabel = storeMeta.backend === 'firestore' ? 'Cloud Firestore HA' : 'SQLite WAL';
      const airgap = STATE.skillops.airgapAudit;
      const approvals = STATE.skillops.approvals || [];
      const audit = STATE.skillops.audit || [];
      const tax = STATE.skillops.taxonomy || { custom_domains: [], mcp_tools: [] };

      const appRows = approvals.length
        ? approvals.map(a => `
            <tr>
              <th scope="row"><code>${esc(a.id)}</code> ${sevBadgeHtml(a.status)}</th>
              <td data-label="Skill &amp; Action"><code>/${esc(a.skill_id)}</code> · ${esc(a.action)} → ${esc(a.target)}</td>
              <td data-label="Requester">${esc(a.requested_by)}</td>
              <td data-label="Decision">${a.decided_by ? `${esc(a.decided_by)} (${esc(a.decision_note || 'ok')})` : 'Awaiting 2nd reviewer'}</td>
              <td data-label="Action">
                ${a.status === 'PENDING' ? `
                  <button type="button" class="btn-action btn-xs" data-decide-apr="${esc(a.id)}" data-decision="APPROVED">Approve</button>
                  <button type="button" class="btn-danger btn-xs" data-decide-apr="${esc(a.id)}" data-decision="REJECTED" style="margin-left:4px;">Reject</button>
                ` : '<span style="color:var(--text-dim);font-size:12px;">Closed</span>'}
              </td>
            </tr>`).join('')
        : `<tr><th scope="row">Queue empty</th><td data-label="Info" colspan="4">No 4-eyes approval requests yet. Submit a release request for <code>/${esc(s.name || s.id)}</code>.</td></tr>`;

      const toolRows = (tax.mcp_tools || []).map(t => `
        <tr>
          <th scope="row"><code>${esc(t.name)}</code></th>
          <td data-label="Server">${esc(t.server || 'mcp')}</td>
          <td data-label="Risk">${sevBadgeHtml(t.risk === 'mutation' ? 'HIGH' : t.risk === 'write' ? 'WARN' : 'PASS')}</td>
          <td data-label="Description">${esc(t.description || '')}</td>
        </tr>`).join('') || `<tr><th scope="row">None</th><td data-label="Info" colspan="3">No MCP tools registered yet.</td></tr>`;

      const auditRows = audit.slice(0, 25).map(ev => `
        <tr>
          <th scope="row"><code>${esc(ev.action)}</code> ${sevBadgeHtml(ev.status)}</th>
          <td data-label="Actor">${esc(ev.actor)} <span class="badge neutral">${esc(ev.actor_role)}</span></td>
          <td data-label="Resource"><code>${esc(ev.resource)}</code></td>
          <td data-label="Timestamp">${esc(String(ev.timestamp || '').replace('T', ' ').slice(0, 19))}</td>
        </tr>`).join('') || `<tr><th scope="row">No events</th><td data-label="Info" colspan="3">Audit trail records all mutations, approvals, and RBAC checks.</td></tr>`;

      return `
        <div class="skillops-toolbar">
          <div>
            <h3 class="skillops-h3">RBAC (IAP), 4-Eyes Approvals, Storage, Air-Gap CSP &amp; Audit Trail</h3>
            <p class="skillops-sub">
              Identity: <strong>${esc(rbac.actor)}</strong> · Role: <span class="badge info">${esc(rbac.role)}</span>
              · Storage: <span class="badge ${storeMeta.ha_multi_replica ? 'pass' : 'neutral'}">${esc(storageLabel)}</span>
            </p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn-secondary btn-sm" id="btn-run-airgap-audit">Run Air-Gap / Strict-CSP Audit</button>
            <button type="button" class="btn-action btn-sm" id="btn-submit-approval">Submit /${esc(s.name || s.id)} for 4-Eyes Approval</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-refresh-admin">Refresh</button>
          </div>
        </div>

        ${airgap ? `
          <div class="skillops-card" style="margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
              <div>
                <strong>Zero-CDN &amp; Strict-CSP Air-Gap Self-Audit</strong> ${sevBadgeHtml(airgap.status)}
                <div style="font-size:12px;color:var(--text-dim);margin-top:4px;">
                  Zero-CDN: <strong>${airgap.zero_cdn ? 'YES' : 'NO'}</strong> · Standalone Meta CSP: <strong>${airgap.has_meta_csp ? 'ENFORCED' : 'MISSING'}</strong> · Bundle: ${(airgap.html_bytes / 1024).toFixed(1)} KB
                </div>
                <div style="font-size:11px;color:var(--text-dim);margin-top:4px;">HTTP CSP: <code>${esc(airgap.http_csp_header || '')}</code></div>
              </div>
            </div>
          </div>` : ''}

        <div class="form-grid-2">
          <form id="form-rbac-policy" class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">IAP RBAC Policy &amp; 4-Eyes Enforcement</h4>
            <div style="display:flex;gap:16px;flex-wrap:wrap;margin-bottom:10px;">
              <label style="display:flex;align-items:center;gap:6px;font-size:12.5px;"><input type="checkbox" id="rbac-enforce" ${cfg.enforce_rbac ? 'checked' : ''}> Enforce RBAC</label>
              <label style="display:flex;align-items:center;gap:6px;font-size:12.5px;"><input type="checkbox" id="rbac-4eyes" ${cfg.require_four_eyes_approval !== false ? 'checked' : ''}> Require 4-Eyes Approval</label>
            </div>
            <div class="form-grid-2">
              <div class="field"><label for="rbac-admins">Admins (comma-separated emails)</label><input type="text" id="rbac-admins" value="${esc((cfg.admins || []).join(', '))}" placeholder="lead@company.com"></div>
              <div class="field"><label for="rbac-approvers">Approvers</label><input type="text" id="rbac-approvers" value="${esc((cfg.approvers || []).join(', '))}" placeholder="secops@company.com"></div>
            </div>
            <div class="form-grid-2">
              <div class="field"><label for="rbac-authors">Authors</label><input type="text" id="rbac-authors" value="${esc((cfg.authors || []).join(', '))}" placeholder="dev@company.com"></div>
              <div class="field">
                <label for="rbac-default-role">Default IAP Role</label>
                <select id="rbac-default-role">
                  ${['viewer', 'author', 'approver', 'admin'].map(r => `<option value="${r}" ${cfg.default_role === r ? 'selected' : ''}>${r}</option>`).join('')}
                </select>
              </div>
            </div>
            <button type="submit" class="btn-secondary btn-sm">Save RBAC Policy</button>
          </form>

          <form id="form-taxonomy-mcp" class="skillops-card">
            <h4 style="margin:0 0 10px;font-size:13px;">Custom Domain Taxonomy &amp; MCP Tool Registry</h4>
            <div class="form-grid-2">
              <div class="field"><label for="tax-dom-key">Add Domain Key</label><input type="text" id="tax-dom-key" placeholder="supply-chain"></div>
              <div class="field"><label for="tax-dom-label">Domain Label</label><input type="text" id="tax-dom-label" placeholder="Supply Chain & Logistics"></div>
            </div>
            <div class="field"><label for="tax-dom-kw">Trigger Keywords (comma-separated)</label><input type="text" id="tax-dom-kw" placeholder="warehouse, freight, shipment, customs"></div>
            <div class="form-grid-2">
              <div class="field"><label for="mcp-tool-name">Register MCP Tool</label><input type="text" id="mcp-tool-name" placeholder="erp_get_inventory"></div>
              <div class="field"><label for="mcp-tool-server">MCP Server</label><input type="text" id="mcp-tool-server" placeholder="erp-mcp"></div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="submit" class="btn-secondary btn-sm">Add Domain / Tool</button>
              <button type="button" class="btn-cloud btn-sm" id="btn-discover-mcp">Discover GCP MCP Tools</button>
            </div>
          </form>
        </div>

        <div tabindex="0" role="region" aria-labelledby="approvals-table-cap" class="skillops-table-wrap" style="margin-top:14px;">
          <table class="skillops-table">
            <caption id="approvals-table-cap">4-Eyes Approval Queue (Self-Approval Blocked)</caption>
            <thead>
              <tr>
                <th scope="col">Request ID &amp; Status</th>
                <th scope="col">Skill &amp; Target</th>
                <th scope="col">Requester</th>
                <th scope="col">Reviewer</th>
                <th scope="col">Decision</th>
              </tr>
            </thead>
            <tbody>${appRows}</tbody>
          </table>
        </div>

        <div class="form-grid-2" style="margin-top:14px;">
          <div tabindex="0" role="region" aria-labelledby="mcp-table-cap" class="skillops-table-wrap">
            <table class="skillops-table">
              <caption id="mcp-table-cap">Dynamic MCP Tool Registry (${(tax.mcp_tools || []).length} tools · ${(tax.custom_domains || []).length} custom domains)</caption>
              <thead>
                <tr>
                  <th scope="col">Tool Identifier</th>
                  <th scope="col">MCP Server</th>
                  <th scope="col">Risk</th>
                  <th scope="col">Description</th>
                </tr>
              </thead>
              <tbody>${toolRows}</tbody>
            </table>
          </div>

          <div tabindex="0" role="region" aria-labelledby="audit-table-cap" class="skillops-table-wrap">
            <table class="skillops-table">
              <caption id="audit-table-cap">Persistent ${esc(storageLabel)} Audit Trail (Latest ${audit.length} events)</caption>
              <thead>
                <tr>
                  <th scope="col">Action &amp; Status</th>
                  <th scope="col">Actor &amp; Role</th>
                  <th scope="col">Resource</th>
                  <th scope="col">Timestamp (UTC)</th>
                </tr>
              </thead>
              <tbody>${auditRows}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderSkillOpsTab(s) {
      const sub = STATE.skillopsSubView || 'packs';
      const subTabs = [
        { key: 'packs', label: 'Agent Packs' },
        { key: 'eval', label: 'Eval Suite' },
        { key: 'git', label: 'Git Versions & Changes' },
        { key: 'revisions', label: 'Revisions & Promotion' },
        { key: 'telemetry', label: 'Runtime Telemetry' },
        { key: 'admin', label: 'RBAC, Audit & Registry' },
      ];
      let body = '';
      if (sub === 'packs') body = renderSkillOpsPacksPanel();
      else if (sub === 'eval') body = renderSkillOpsEvalPanel();
      else if (sub === 'git') body = renderSkillOpsGitPanel(s);
      else if (sub === 'revisions') body = renderSkillOpsRevisionsPanel(s);
      else if (sub === 'telemetry') body = renderSkillOpsTelemetryPanel(s);
      else body = renderSkillOpsAdminPanel(s);

      return `
        <div class="skillops-section">
          <div class="skillops-subtabs" focusgroup="tablist nomemory" aria-label="SkillOps lifecycle views">
            ${subTabs.map(t => `<button type="button" role="tab" class="tab-btn ${sub === t.key ? 'active' : ''}" aria-selected="${sub === t.key ? 'true' : 'false'}" ${sub === t.key ? 'focusgroupstart' : ''} data-skillops-tab="${t.key}">${t.label}</button>`).join('')}
          </div>
          <div role="tabpanel" class="skillops-panel-inner">
            ${body}
          </div>
        </div>
      `;
    }

    function wireSkillOpsEvents(main, s) {
      main.querySelectorAll('[data-skillops-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.skillopsSubView = btn.dataset.skillopsTab;
          renderMain();
          loadSkillOpsData(STATE.skillopsSubView, s.id);
        });
      });

      // Auto-hydrate first view when empty
      const sub = STATE.skillopsSubView || 'packs';
      if (sub === 'packs' && !STATE.skillops.packs && !STATE.skillops._loadingPacks) {
        STATE.skillops._loadingPacks = true;
        loadSkillOpsData('packs', s.id).finally(() => { STATE.skillops._loadingPacks = false; });
      } else if (sub === 'eval' && !STATE.skillops.evalCasesText && !STATE.skillops._loadingEval) {
        STATE.skillops._loadingEval = true;
        loadSkillOpsData('eval', s.id).finally(() => { STATE.skillops._loadingEval = false; });
      } else if (sub === 'git' && STATE.skillops.gitSkillId !== s.id && !STATE.skillops._loadingGit) {
        STATE.skillops._loadingGit = true;
        STATE.skillops.gitDiff = null;
        STATE.skillops.gitChangelog = '';
        loadSkillOpsData('git', s.id).finally(() => { STATE.skillops._loadingGit = false; });
      } else if (sub === 'telemetry' && !STATE.skillops.telemetry && !STATE.skillops._loadingTel) {
        STATE.skillops._loadingTel = true;
        loadSkillOpsData('telemetry', s.id).finally(() => { STATE.skillops._loadingTel = false; });
      } else if (sub === 'admin' && !STATE.skillops.rbac && !STATE.skillops._loadingAdmin) {
        STATE.skillops._loadingAdmin = true;
        loadSkillOpsData('admin', s.id).finally(() => { STATE.skillops._loadingAdmin = false; });
      }

      // Packs handlers
      document.getElementById('btn-refresh-packs')?.addEventListener('click', () => loadSkillOpsData('packs', s.id));
      document.getElementById('form-create-pack')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const skillIds = Array.from(main.querySelectorAll('input[name="pack-skill-id"]:checked')).map(el => el.value);
        try {
          const r = await fetch('/api/packs', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              name: document.getElementById('pack-name')?.value.trim(),
              target_agent: document.getElementById('pack-agent')?.value.trim() || 'custom-agent',
              token_budget: Number(document.getElementById('pack-budget')?.value || 16000),
              skill_ids: skillIds,
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.packs = d.packs_report;
          showToast('ok', `Saved Agent Skill Pack "${d.pack.name}"`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      main.querySelectorAll('[data-del-pack]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch(`/api/packs/${encodeURIComponent(btn.dataset.delPack)}`, { method: 'DELETE' });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            showToast('info', `Deleted custom pack ${btn.dataset.delPack}`);
            loadSkillOpsData('packs', s.id);
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });

      // Eval Suite & Promptfoo / OTLP handlers
      document.getElementById('eval-mode')?.addEventListener('change', (ev) => {
        STATE.skillops.evalMode = ev.target.value;
      });
      document.getElementById('btn-eval-load-defaults')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/eval/defaults');
          const d = await r.json();
          STATE.skillops.evalCasesText = JSON.stringify(d.cases || [], null, 2);
          showToast('ok', `Generated ${(d.cases || []).length} golden eval case(s)`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-eval-export-pf')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/eval/promptfoo');
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const text = await r.text();
          downloadTextArtifact('promptfooconfig.yaml', text, 'application/yaml');
          showToast('ok', 'Exported Promptfoo YAML configuration');
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-eval-import-pf')?.addEventListener('click', async () => {
        const content = document.getElementById('eval-interop-input')?.value || '';
        try {
          const r = await fetch('/api/eval/import-promptfoo', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.evalCasesText = JSON.stringify(d.cases || [], null, 2);
          showToast('ok', `Imported ${d.count} Promptfoo test case(s)`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-eval-import-otlp')?.addEventListener('click', async () => {
        const content = document.getElementById('eval-interop-input')?.value || '';
        try {
          const r = await fetch('/api/eval/import-otlp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.evalCasesText = JSON.stringify(d.cases || [], null, 2);
          showToast('ok', `Promoted ${d.count} OTLP trace(s) into Golden Eval cases`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-eval-run')?.addEventListener('click', async () => {
        const rawTxt = document.getElementById('eval-cases-json')?.value || '[]';
        STATE.skillops.evalCasesText = rawTxt;
        let parsedCases = [];
        try {
          parsedCases = JSON.parse(rawTxt);
        } catch (err) {
          showToast('err', `Invalid JSON in test cases: ${err.message}`);
          return;
        }
        try {
          const r = await fetch('/api/eval/run', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              skills: CATALOG,
              cases: parsedCases,
              mode: document.getElementById('eval-mode')?.value || 'deterministic',
              project: document.getElementById('eval-project')?.value.trim() || '',
              model: document.getElementById('eval-model')?.value.trim() || 'gemini-2.5-flash',
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.evalResult = d;
          showToast(d.pass_rate_pct >= 90 ? 'ok' : 'err', `Eval complete: ${d.passed}/${d.total} passed (${d.pass_rate_pct}%)`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });

      // Git Version Governance & Change Management handlers
      document.getElementById('btn-git-refresh')?.addEventListener('click', () => loadSkillOpsData('git', s.id));
      document.getElementById('btn-git-diff-head')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/git/diff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ skill: s.name || s.id, ref_a: 'HEAD', ref_b: 'WORKTREE' }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.gitDiff = d;
          showToast('ok', `Semantic impact: ${(d.impact && d.impact.recommended_bump) || 'PATCH'} (${(d.impact && d.impact.risk_level) || 'LOW'})`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-git-changelog')?.addEventListener('click', async () => {
        try {
          const r = await fetch(`/api/git/changelog?skill=${encodeURIComponent(s.name || s.id)}`);
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.gitChangelog = d.changelog_markdown || '';
          showToast('ok', `Generated CHANGELOG for /${s.name || s.id}`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-dl-changelog')?.addEventListener('click', () => {
        if (!STATE.skillops.gitChangelog) return;
        downloadTextArtifact(`CHANGELOG-${s.name || s.id}.md`, STATE.skillops.gitChangelog, 'text/markdown');
      });
      main.querySelectorAll('[data-git-diff-ref]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch('/api/git/diff', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ skill: s.name || s.id, ref_a: btn.dataset.gitDiffRef, ref_b: 'WORKTREE' }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            STATE.skillops.gitDiff = d;
            renderMain();
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });
      main.querySelectorAll('[data-git-rollback-ref]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch('/api/git/rollback', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ skill: s.name || s.id, target_ref: btn.dataset.gitRollbackRef }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            showToast('ok', `Rolled back /${s.name || s.id} to ${btn.dataset.gitRollbackRef}`);
            loadSkillOpsData('git', s.id);
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });
      document.getElementById('form-git-release')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        try {
          const r = await fetch('/api/git/release', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              skill: s.name || s.id,
              bump: document.getElementById('git-rel-bump')?.value || 'auto',
              explicit_version: document.getElementById('git-rel-ver')?.value.trim() || '',
              commit_message: document.getElementById('git-rel-msg')?.value.trim() || '',
              create_tag: true,
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Released v${d.release.version} (${d.release.tag || d.release.short_sha})`);
          loadSkillOpsData('git', s.id);
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('form-create-cr')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        try {
          const r = await fetch('/api/changes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              skill_id: s.name || s.id,
              from_version: (STATE.skillops.gitHistory && STATE.skillops.gitHistory.latest_version) || '1.0.0',
              to_version: document.getElementById('cr-to-ver')?.value.trim() || '1.0.1',
              bump_type: document.getElementById('cr-bump')?.value || 'PATCH',
              summary: document.getElementById('cr-summary')?.value.trim() || '',
              request_approval: Boolean(document.getElementById('cr-req-4eyes')?.checked),
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Logged Change Request ${d.change_request.id}`);
          loadSkillOpsData('git', s.id);
        } catch (err) {
          showToast('err', err.message);
        }
      });
      main.querySelectorAll('[data-cr-id]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch(`/api/changes/${encodeURIComponent(btn.dataset.crId)}/status`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ status: btn.dataset.crStatus }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            showToast('ok', `Change ${btn.dataset.crId} → ${d.change_request.status}`);
            loadSkillOpsData('git', s.id);
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });

      // Revisions & Promotion handlers
      document.getElementById('btn-load-revisions')?.addEventListener('click', async () => {
        const proj = document.getElementById('rev-project')?.value.trim() || '';
        const loc = document.getElementById('rev-location')?.value.trim() || 'global';
        const res = document.getElementById('rev-resource')?.value.trim() || '';
        try {
          const r = await fetch(`/api/revisions?project=${encodeURIComponent(proj)}&location=${encodeURIComponent(loc)}&resource=${encodeURIComponent(res)}`);
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.revisions = d;
          showToast('ok', `Loaded ${(d.revisions || []).length} revision(s)`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-apply-rev-state')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/revisions/state', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              project: document.getElementById('rev-project')?.value.trim() || '',
              location: document.getElementById('rev-location')?.value.trim() || 'global',
              resource: document.getElementById('rev-resource')?.value.trim() || '',
              target_state: document.getElementById('rev-target-state')?.value || 'ACTIVE',
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Lifecycle updated to ${d.target_state}`);
        } catch (err) {
          showToast('err', err.message);
        }
      });
      main.querySelectorAll('[data-rollback-rev]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch('/api/revisions/rollback', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                project: document.getElementById('rev-project')?.value.trim() || '',
                location: document.getElementById('rev-location')?.value.trim() || 'global',
                resource: document.getElementById('rev-resource')?.value.trim() || '',
                target_revision: btn.dataset.rollbackRev,
              }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            showToast('ok', `Rolled back defaultRevision to ${d.revision_id}`);
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });
      document.getElementById('btn-diff-revisions')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/revisions/diff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              project: document.getElementById('rev-project')?.value.trim() || '',
              location: document.getElementById('rev-location')?.value.trim() || 'global',
              resource: document.getElementById('rev-resource')?.value.trim() || '',
              rev_a: document.getElementById('diff-rev-a')?.value.trim() || '',
              rev_b: document.getElementById('diff-rev-b')?.value.trim() || '',
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.diffResult = d;
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-diff-local-vs-initial')?.addEventListener('click', async () => {
        const orig = INITIAL_CATALOG.find(x => x.id === s.id);
        try {
          const r = await fetch('/api/revisions/diff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              text_a: orig ? (orig.full_skill_md || '') : '',
              text_b: s.full_skill_md || '',
              label_a: `${s.id}@loaded`,
              label_b: `${s.id}@draft`,
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.diffResult = d;
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('form-promote-env')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        try {
          const r = await fetch('/api/revisions/promote', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              source_project: document.getElementById('rev-project')?.value.trim() || '',
              source_location: document.getElementById('rev-location')?.value.trim() || 'global',
              target_project: document.getElementById('promo-target-project')?.value.trim() || '',
              target_location: document.getElementById('promo-target-loc')?.value.trim() || 'global',
              target_mode: document.getElementById('promo-target-mode')?.value || 'agent_registry',
              slug: s.name || s.id,
              description: s.description || '',
              full_skill_md: s.full_skill_md || '',
              extra_files: s.extra_files || [],
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Promoted /${d.slug} to ${d.target_project} (${d.target_location})`);
        } catch (err) {
          showToast('err', err.message);
        }
      });

      // Telemetry & OTLP handlers
      document.getElementById('btn-tel-load-demo')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/telemetry/ingest', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ load_sample: true }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.telemetry = d.report;
          showToast('ok', `Loaded ${d.ingested_count} sample telemetry events`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-tel-export-otlp')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/telemetry/otlp');
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const text = await r.text();
          downloadTextArtifact('skill-telemetry-otlp.json', text, 'application/json');
          showToast('ok', 'Exported OTLP/HTTP JSON trace bundle');
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-tel-sample-otlp')?.addEventListener('click', () => {
        const box = document.getElementById('tel-otlp-json');
        if (!box) return;
        const nowNs = String(Date.now() * 1000000);
        const endNs = String((Date.now() + 850) * 1000000);
        const sample = {
          resourceSpans: [{
            resource: { attributes: [{ key: 'service.name', value: { stringValue: 'langfuse-prod-agent' } }] },
            scopeSpans: [{
              spans: [{
                name: `/${s.name || s.id}`,
                startTimeUnixNano: nowNs,
                endTimeUnixNano: endNs,
                attributes: [
                  { key: 'skill.id', value: { stringValue: s.id } },
                  { key: 'input.value', value: { stringValue: `Execute /${s.name || s.id}: ${(s.description || '').slice(0, 90)}` } },
                  { key: 'gen_ai.usage.total_tokens', value: { intValue: '1420' } },
                  { key: 'hitl.decision', value: { stringValue: 'approved' } },
                ],
                status: { code: 1 },
              }],
            }],
          }],
        };
        box.value = JSON.stringify(sample, null, 2);
      });
      document.getElementById('btn-tel-ingest-otlp')?.addEventListener('click', async () => {
        const content = document.getElementById('tel-otlp-json')?.value || '';
        try {
          const r = await fetch('/api/telemetry/otlp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.telemetry = d.report;
          showToast('ok', `Ingested ${d.ingested_count} OTLP span(s) into Runtime Telemetry`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-tel-otlp-to-eval')?.addEventListener('click', async () => {
        const content = document.getElementById('tel-otlp-json')?.value || '';
        try {
          const r = await fetch('/api/eval/import-otlp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.evalCasesText = JSON.stringify(d.cases || [], null, 2);
          STATE.skillopsSubView = 'eval';
          showToast('ok', `Promoted ${d.count} OTLP span(s) → Eval Suite`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-tel-fetch-gcp')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/telemetry/fetch-gcp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              project: document.getElementById('tel-gcp-project')?.value.trim() || '',
              days: Number(document.getElementById('tel-days')?.value || 30),
              filter: document.getElementById('tel-filter')?.value.trim() || '',
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.telemetry = d.report;
          showToast('ok', `Fetched ${d.ingested_count} Cloud Logging event(s)`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });

      // Admin: RBAC, 4-Eyes Approvals, Air-Gap Audit, Taxonomy & MCP Registry
      document.getElementById('btn-refresh-admin')?.addEventListener('click', () => loadSkillOpsData('admin', s.id));
      document.getElementById('btn-run-airgap-audit')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/airgap/audit');
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.airgapAudit = d;
          showToast(d.status === 'PASS' ? 'ok' : 'err', `Air-Gap / Strict-CSP Audit: ${d.status} (Zero-CDN=${d.zero_cdn})`);
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-submit-approval')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/approvals', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              skill_id: s.id,
              action: 'publish_production',
              target: (CAPS.defaults && CAPS.defaults.project) || 'production-registry',
              summary: `4-eyes release approval for /${s.name || s.id}`,
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Submitted approval request ${d.approval.id}`);
          loadSkillOpsData('admin', s.id);
        } catch (err) {
          showToast('err', err.message);
        }
      });
      main.querySelectorAll('[data-decide-apr]').forEach(btn => {
        btn.addEventListener('click', async () => {
          try {
            const r = await fetch(`/api/approvals/${encodeURIComponent(btn.dataset.decideApr)}/decide`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ decision: btn.dataset.decision }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
            showToast('ok', `Approval ${btn.dataset.decideApr} -> ${btn.dataset.decision}`);
            loadSkillOpsData('admin', s.id);
          } catch (err) {
            showToast('err', err.message);
          }
        });
      });
      document.getElementById('form-rbac-policy')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        try {
          const r = await fetch('/api/rbac', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              enforce_rbac: Boolean(document.getElementById('rbac-enforce')?.checked),
              require_four_eyes_approval: Boolean(document.getElementById('rbac-4eyes')?.checked),
              admins: document.getElementById('rbac-admins')?.value || '',
              approvers: document.getElementById('rbac-approvers')?.value || '',
              authors: document.getElementById('rbac-authors')?.value || '',
              default_role: document.getElementById('rbac-default-role')?.value || 'author',
            }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', 'Saved RBAC policy');
          loadSkillOpsData('admin', s.id);
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('form-taxonomy-mcp')?.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const cur = STATE.skillops.taxonomy || { custom_domains: [], mcp_tools: [] };
        const nextDoms = [...(cur.custom_domains || [])];
        const nextTools = [...(cur.mcp_tools || [])];
        const dk = document.getElementById('tax-dom-key')?.value.trim();
        const dl = document.getElementById('tax-dom-label')?.value.trim();
        const dkw = document.getElementById('tax-dom-kw')?.value.trim();
        if (dk && dkw) nextDoms.push({ key: dk, label: dl || dk, keywords: dkw });
        const tn = document.getElementById('mcp-tool-name')?.value.trim();
        const ts = document.getElementById('mcp-tool-server')?.value.trim() || 'registered-mcp';
        if (tn) nextTools.push({ name: tn, server: ts, risk: 'read', description: 'Registered via SkillOps' });
        try {
          const r = await fetch('/api/taxonomy', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ custom_domains: nextDoms, mcp_tools: nextTools }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          STATE.skillops.taxonomy = d;
          showToast('ok', 'Updated custom taxonomy & MCP tool registry');
          renderMain();
        } catch (err) {
          showToast('err', err.message);
        }
      });
      document.getElementById('btn-discover-mcp')?.addEventListener('click', async () => {
        try {
          const r = await fetch('/api/taxonomy/discover-mcp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ project: (CAPS.defaults && CAPS.defaults.project) || '', location: 'global', save: true }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
          showToast('ok', `Discovered ${d.discovered_count} MCP tool(s) from GCP Agent Registry`);
          loadSkillOpsData('admin', s.id);
        } catch (err) {
          showToast('err', err.message);
        }
      });
    }
"""
