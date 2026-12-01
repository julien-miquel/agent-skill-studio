"""Zero-CDN client-side Skill Sprawl Governance, Prompt Routing Simulator & Remediation Engine.

Embedded directly inside `PORTAL_JS` so both live Cloud Run / local server workspaces and
exported standalone `.html` files evaluate sprawl health in real time (<10 ms) across
Agent Registry, Gemini Enterprise Skills Store, GitHub, Local, and Uploaded catalogs.
"""

PORTAL_SPRAWL_JS = r"""
    /* ========= Skill Sprawl Governance & Prompt Routing Engine ========= */
    const SPRAWL_STOPWORDS = new Set([
      'a','an','the','and','or','but','if','then','else','when','where','while','for','from','with','without',
      'into','onto','upon','about','over','under','to','of','in','on','at','by','as','is','are','was','were',
      'be','been','being','have','has','had','do','does','did','will','would','shall','should','can','could',
      'may','might','must','this','that','these','those','it','its','they','them','their','we','our','you','your',
      'all','any','each','every','both','few','more','most','other','some','such','no','nor','not','only','own',
      'same','so','than','too','very','just','also','use','used','using','skill','skills','workflow','agent',
      'agents','step','steps','run','runs','via','before','after','during','across','based','data','system',
      'enterprise','help','helps','user','users','request','requests','task','tasks',
      'le','la','les','un','une','des','du','de','et','ou','mais','si','alors','sinon','quand','pour','par',
      'avec','sans','dans','sur','sous','vers','chez','entre','est','sont','etre','avoir','fait','faire','ce',
      'cet','cette','ces','son','sa','ses','leur','leurs','nous','notre','vous','votre','tout','tous','toute',
      'toutes','plus','moins','tres','aux','au','en','ne','pas','que','qui','quoi','dont','utiliser'
    ]);

    const SPRAWL_PLACEHOLDER_OWNERS = new Set([
      '','unknown','none','null','n/a','na','tbd','todo','default','admin','owner','unassigned','enterprise-workflow','team','user'
    ]);

    const SPRAWL_MUTATION_RE = /(?:^|[._-])(create|update|delete|remove|apply|execute|publish|dispatch|launch|trigger|send|post|patch|put|mutate|approve|refund|transfer|deploy|write|set|insert|drop|reallocate|markdown|order|cancel|provision|revoke|rotate)(?:[._-]|$)/i;
    const SPRAWL_SAFE_TOOL_RE = /(?:readonly|read_only|_draft|_preview|_dry_run|_check|_validate|_inspect|_list|_get|_search|sql_readonly)/i;
    const SPRAWL_SCRIPT_RE = /scripts\/[A-Za-z0-9_./-]+\.(?:py|sh|js|mjs|ts|rb|sql|ps1)/gi;
    const SPRAWL_STEM_SUFFIX_RE = /(?:[-_](?:v\d+(?:\.\d+)*|new|old|copy|legacy|draft|backup|bak|prod|dev|staging|test|final|alt|duplicate|dup|2))+$/i;
    const SPRAWL_NEG_TRIGGER_RE = /(?:do\s+not\s+use|don['’]t\s+use|never\s+use\s+(?:this|for)|not\s+for\s+|instead\s+use|use\s+\/[a-z0-9-]+\s+instead|ne\s+pas\s+utiliser|hors\s+p[ée]rim[èe]tre|routing\s+boundaries)/i;
    const SPRAWL_NEG_CLAUSE_RE = /(?:do\s+not\s+use(?:\s+(?:when|for|if))?|don['’]t\s+use(?:\s+(?:when|for|if))?|not\s+for|ne\s+pas\s+utiliser(?:\s+(?:pour|si|quand))?)\s+([^.\n;]+)/gi;

    let _sprawlCacheKey = '';
    let _sprawlCacheReport = null;

    function invalidateSprawlCache() {
      _sprawlCacheKey = '';
      _sprawlCacheReport = null;
    }

    function fastContentFingerprintJS(raw) {
      const s = String(raw || '').replace(/\r\n/g, '\n').trim();
      let h1 = 0xdeadbeef ^ s.length, h2 = 0x41c6ce57 ^ s.length;
      for (let i = 0; i < s.length; i++) {
        const ch = s.charCodeAt(i);
        h1 = Math.imul(h1 ^ ch, 2654435761);
        h2 = Math.imul(h2 ^ ch, 1597334677);
      }
      h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
      h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
      return ((h2 >>> 0).toString(16).padStart(8, '0') + (h1 >>> 0).toString(16).padStart(8, '0')).slice(0, 10);
    }

    function canonicalSlugStemJS(slug) {
      let s = String(slug || '').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^[-_]+|[-_]+$/g, '');
      s = s.replace(/__[a-z0-9_-]+$/, '');
      const stemmed = s.replace(SPRAWL_STEM_SUFFIX_RE, '').replace(/^[-_]+|[-_]+$/g, '');
      return stemmed || s;
    }

    function tokenizeSprawlJS(text) {
      const matches = String(text || '').toLowerCase().match(/[a-z0-9àâäéèêëïîôöùûüç]{2,}/g) || [];
      const out = [];
      for (let tok of matches) {
        if (SPRAWL_STOPWORDS.has(tok) || /^\d+$/.test(tok)) continue;
        if (tok.length > 5 && tok.endsWith('ies')) tok = tok.slice(0, -3) + 'y';
        else if (tok.length > 5 && tok.endsWith('ing')) tok = tok.slice(0, -3);
        else if (tok.length > 4 && tok.endsWith('s') && !tok.endsWith('ss')) tok = tok.slice(0, -1);
        if (!SPRAWL_STOPWORDS.has(tok) && tok.length >= 2) out.push(tok);
      }
      return out;
    }

    function isScriptToolJS(toolStr) {
      const tl = String(toolStr || '').trim().toLowerCase();
      return tl.includes(' ') || tl.startsWith('scripts/') || tl.startsWith('python') || tl.startsWith('bash ') || tl.startsWith('sh ');
    }

    function isMutatingToolJS(toolName) {
      const t = String(toolName || '').trim();
      if (!t || isScriptToolJS(t) || SPRAWL_SAFE_TOOL_RE.test(t)) return false;
      return SPRAWL_MUTATION_RE.test(t);
    }

    function parseIsoDateDaysAgoJS(raw) {
      const m = String(raw || '').trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
      if (!m) return null;
      const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
      if (Number.isNaN(dt.getTime())) return null;
      const now = new Date();
      const todayUtc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
      return Math.floor((todayUtc - dt.getTime()) / 86400000);
    }

    function simpleLineDiffJS(aText, bText, aLabel, bLabel) {
      const aLines = String(aText || '').replace(/\r\n/g, '\n').split('\n');
      const bLines = String(bText || '').replace(/\r\n/g, '\n').split('\n');
      const aSet = new Set(aLines.map(l => l.trim()).filter(Boolean));
      const bSet = new Set(bLines.map(l => l.trim()).filter(Boolean));
      const out = [`--- ${aLabel}`, `+++ ${bLabel}`];
      aLines.forEach(l => {
        const t = l.trim();
        if (t && !bSet.has(t) && out.length < 28) out.push(`- ${l}`);
      });
      bLines.forEach(l => {
        const t = l.trim();
        if (t && !aSet.has(t) && out.length < 28) out.push(`+ ${l}`);
      });
      return out;
    }

    function extractSkillSignalsJS(skill, catalogNames, knownToolsSet, staleDays) {
      const sid = String(skill.id || skill.name || 'unknown');
      const name = String(skill.name || sid).trim();
      const desc = String(skill.description || '').trim();
      const rawMd = String(skill.full_skill_md || '');
      const md = (skill.metadata && typeof skill.metadata === 'object') ? skill.metadata : {};
      const wf = skill.workflow || {};
      const nodes = Array.isArray(wf.nodes) ? wf.nodes : [];
      const stats = wf.stats || {};
      const dag = wf.dag || {};

      const shortSha = (skill.content_sha256 ? String(skill.content_sha256).slice(0, 10) : fastContentFingerprintJS(rawMd));
      const declaredSet = new Set((skill.allowed_tools || []).map(t => String(t).trim()).filter(t => t && !isScriptToolJS(t)));
      const invokedMcp = new Set();
      const invokedScripts = new Set();

      nodes.forEach(n => {
        (n.tools || []).forEach(t => {
          const ts = String(t || '').trim();
          if (!ts) return;
          if (isScriptToolJS(ts)) {
            const ms = ts.match(SPRAWL_SCRIPT_RE) || [];
            if (ms.length) ms.forEach(x => invokedScripts.add(x.replace(/^\.\//, '')));
            else invokedScripts.add(ts);
          } else {
            invokedMcp.add(ts);
          }
        });
        const dm = String(n.detail || '').match(SPRAWL_SCRIPT_RE) || [];
        dm.forEach(x => invokedScripts.add(x.replace(/^\.\//, '')));
      });
      const bodyScripts = String(skill.raw_markdown || rawMd).match(SPRAWL_SCRIPT_RE) || [];
      bodyScripts.forEach(x => invokedScripts.add(x.replace(/^\.\//, '')));

      const bundledPaths = new Set();
      (skill.files || []).forEach(f => {
        const p = String(f.path || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '');
        if (p) {
          bundledPaths.add(p);
          const sl = p.indexOf('/');
          if (sl > 0) bundledPaths.add(p.slice(sl + 1));
        }
      });
      (skill.extra_files || []).forEach(f => {
        const p = String(f.path || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '');
        if (p) bundledPaths.add(p);
      });
      const bundledScripts = Array.from(bundledPaths).filter(p => p.startsWith('scripts/')).sort();

      const declaredTools = Array.from(declaredSet).sort();
      const invokedTools = Array.from(invokedMcp).sort();
      const undeclaredInvoked = invokedTools.filter(t => !declaredSet.has(t));
      const unusedDeclared = declaredTools.filter(t => !invokedMcp.has(t));
      const allTools = Array.from(new Set([...declaredTools, ...invokedTools])).sort();
      const unregisteredTools = knownToolsSet.size ? allTools.filter(t => !knownToolsSet.has(t)) : [];

      const missingScripts = Array.from(invokedScripts).sort().filter(sref => {
        if (!sref.startsWith('scripts/')) return false;
        if (bundledPaths.has(sref)) return false;
        for (const bp of bundledPaths) { if (bp.endsWith('/' + sref)) return false; }
        return true;
      });

      const subskills = Array.from(new Set((wf.subskills || []).map(x => String(x).trim()).filter(Boolean))).sort();
      const brokenSubskills = subskills.filter(sb => !catalogNames.has(sb) && sb !== name && sb !== sid);

      const isToolDisconnected = (
        invokedTools.length === 0 && declaredTools.length === 0 &&
        invokedScripts.size === 0 && bundledScripts.length === 0 && subskills.length === 0
      );

      const owner = String(md.owner || md.maintainer || md.author || md.contact || '').trim();
      const team = String(md.team || md.domain || '').trim();
      const version = String(md.version || '').trim();
      let lifecycle = String(md.lifecycle || md.status || 'active').trim().toLowerCase();
      if (!['active', 'experimental', 'deprecated', 'archived'].includes(lifecycle)) lifecycle = 'active';
      const supersededBy = String(md.superseded_by || '').trim();
      const lastReviewed = String(md.last_reviewed || md.updated_at || md.reviewed_at || '').trim();
      const ageDays = parseIsoDateDaysAgoJS(lastReviewed);

      let ownershipStatus = 'OWNED';
      if (!owner && !team) ownershipStatus = 'UNOWNED';
      else if (SPRAWL_PLACEHOLDER_OWNERS.has(owner.toLowerCase()) && !team) ownershipStatus = 'PLACEHOLDER';

      let stalenessStatus = 'FRESH';
      if (lifecycle === 'deprecated' || lifecycle === 'archived') stalenessStatus = 'DEPRECATED';
      else if (ageDays !== null && ageDays > staleDays) stalenessStatus = 'STALE';
      else if (ageDays === null) stalenessStatus = 'UNREVIEWED';

      const hitlGates = Number(stats.hitl_gates || 0);
      const mutatingTools = allTools.filter(isMutatingToolJS);
      const unguardedMutations = (mutatingTools.length && hitlGates === 0 && lifecycle === 'active') ? mutatingTools : [];

      const baseId = sid.split('__')[0];
      const nameSlugDrift = Boolean(baseId && name && baseId !== name);
      const hasNegTriggers = SPRAWL_NEG_TRIGGER_RE.test(desc) || SPRAWL_NEG_TRIGGER_RE.test(rawMd);
      const negTokens = new Set();
      let nm;
      const negRe = new RegExp(SPRAWL_NEG_CLAUSE_RE.source, 'gi');
      const fullSearchText = desc + '\n' + rawMd;
      while ((nm = negRe.exec(fullSearchText)) !== null) {
        tokenizeSprawlJS(nm[1]).forEach(t => negTokens.add(t));
      }

      const posDesc = desc.replace(new RegExp(SPRAWL_NEG_CLAUSE_RE.source, 'gi'), '');
      const phaseTitles = Array.from(new Set(nodes.filter(n => n.kind !== 'trigger').map(n => String(n.phase || '').trim()).filter(Boolean)));
      const nameToks = tokenizeSprawlJS(name.replace(/-/g, ' '));
      const descToks = tokenizeSprawlJS(posDesc);
      const phaseToks = tokenizeSprawlJS(phaseTitles.join(' '));
      const routingTokens = [...nameToks, ...nameToks, ...descToks, ...descToks, ...phaseToks];

      const flags = [];
      if (ownershipStatus === 'UNOWNED') flags.push({ code: 'UNOWNED', pillar: 'ownership', severity: 'HIGH', label: 'Unowned' });
      else if (ownershipStatus === 'PLACEHOLDER') flags.push({ code: 'PLACEHOLDER_OWNER', pillar: 'ownership', severity: 'MEDIUM', label: `Placeholder owner (${owner})` });
      if (!version) flags.push({ code: 'UNVERSIONED', pillar: 'ownership', severity: 'LOW', label: 'No version' });
      if (stalenessStatus === 'STALE') flags.push({ code: 'STALE_REVIEW', pillar: 'ownership', severity: 'MEDIUM', label: `Stale (${ageDays}d)` });
      else if (stalenessStatus === 'UNREVIEWED') flags.push({ code: 'UNREVIEWED', pillar: 'ownership', severity: 'LOW', label: 'Unreviewed' });
      if (unguardedMutations.length) flags.push({ code: 'UNGUARDED_MUTATION', pillar: 'ownership', severity: 'HIGH', label: 'Unguarded mutation' });
      if (undeclaredInvoked.length) flags.push({ code: 'SHADOW_TOOLS', pillar: 'drift', severity: 'HIGH', label: `${undeclaredInvoked.length} shadow tool(s)` });
      if (unusedDeclared.length) flags.push({ code: 'UNUSED_DECLARED_TOOLS', pillar: 'drift', severity: 'MEDIUM', label: `${unusedDeclared.length} unused tool(s)` });
      if (nameSlugDrift) flags.push({ code: 'NAME_SLUG_DRIFT', pillar: 'drift', severity: 'MEDIUM', label: 'Name/slug mismatch' });
      if (isToolDisconnected) flags.push({ code: 'TOOL_DISCONNECTED', pillar: 'disconnected', severity: 'HIGH', label: 'No tools' });
      if (missingScripts.length) flags.push({ code: 'MISSING_SCRIPTS', pillar: 'disconnected', severity: 'HIGH', label: `${missingScripts.length} missing script(s)` });
      if (brokenSubskills.length) flags.push({ code: 'BROKEN_SUBSKILLS', pillar: 'disconnected', severity: 'MEDIUM', label: `${brokenSubskills.length} broken @subskill` });
      if (unregisteredTools.length) flags.push({ code: 'UNREGISTERED_TOOLS', pillar: 'disconnected', severity: 'HIGH', label: `${unregisteredTools.length} unregistered tool(s)` });

      return {
        id: sid,
        name,
        canonical_stem: canonicalSlugStemJS(name),
        description: desc,
        source_type: skill.source_type || 'local',
        source_label: skill.sub_source || skill.source_label || 'Local Workspace',
        short_sha: shortSha,
        owner,
        team,
        version,
        lifecycle,
        superseded_by: supersededBy,
        last_reviewed: lastReviewed,
        age_days: ageDays,
        ownership_status: ownershipStatus,
        staleness_status: stalenessStatus,
        declared_tools: declaredTools,
        invoked_tools: invokedTools,
        undeclared_invoked_tools: undeclaredInvoked,
        unused_declared_tools: unusedDeclared,
        unregistered_tools: unregisteredTools,
        missing_scripts: missingScripts,
        subskills,
        broken_subskills: brokenSubskills,
        all_tools: allTools,
        unguarded_mutations: unguardedMutations,
        is_tool_disconnected: isToolDisconnected,
        name_slug_drift: nameSlugDrift,
        has_negative_triggers: hasNegTriggers,
        steps_count: Number(stats.steps || 0),
        hitl_gates: hitlGates,
        flags,
        _routing_tokens: routingTokens,
        _desc_set: new Set(descToks),
        _name_set: new Set(nameToks),
        _neg_set: negTokens,
        _raw_md: rawMd,
      };
    }

    function buildTfIdfJS(signals) {
      const n = Math.max(1, signals.length);
      const df = {};
      const tfs = {};
      signals.forEach(sig => {
        const cnt = {};
        sig._routing_tokens.forEach(tok => { cnt[tok] = (cnt[tok] || 0) + 1; });
        tfs[sig.id] = cnt;
        Object.keys(cnt).forEach(tok => { df[tok] = (df[tok] || 0) + 1; });
      });
      const idf = {};
      Object.keys(df).forEach(tok => { idf[tok] = Math.log((n + 1) / (df[tok] + 1)) + 1; });
      const vecs = {};
      Object.keys(tfs).forEach(sid => {
        const cnt = tfs[sid];
        const raw = {};
        let sq = 0;
        Object.keys(cnt).forEach(tok => {
          const v = (1 + Math.log(cnt[tok])) * idf[tok];
          raw[tok] = v;
          sq += v * v;
        });
        const norm = Math.sqrt(sq) || 1;
        const unit = {};
        Object.keys(raw).forEach(tok => { unit[tok] = raw[tok] / norm; });
        vecs[sid] = unit;
      });
      return { idf, vecs };
    }

    function cosineJS(v1, v2) {
      if (!v1 || !v2) return 0;
      let sum = 0;
      Object.keys(v1).forEach(k => { if (v2[k]) sum += v1[k] * v2[k]; });
      return sum;
    }

    function jaccardJS(setA, setB) {
      if (!setA.size || !setB.size) return 0;
      let inter = 0;
      setA.forEach(x => { if (setB.has(x)) inter++; });
      if (!inter) return 0;
      return inter / (setA.size + setB.size - inter);
    }

    function setIntersectArr(setA, setB) {
      const out = [];
      setA.forEach(x => { if (setB.has(x)) out.push(x); });
      return out.sort();
    }

    function analyzeCatalogSprawlJS(catalog, opts = {}) {
      const staleDays = Math.max(1, Number(opts.staleDays || STATE.sprawlStaleDays || 90));
      const threshold = Number(opts.overlapThreshold || STATE.sprawlOverlapThreshold || 0.32);
      const ktRaw = String(opts.knownToolsStr !== undefined ? opts.knownToolsStr : (STATE.sprawlKnownTools || '')).trim();
      const knownSet = new Set(ktRaw ? ktRaw.split(/[,\s]+/).map(s => s.trim()).filter(Boolean) : []);

      const catalogNames = new Set();
      catalog.forEach(s => {
        if (s.name) catalogNames.add(String(s.name).trim());
        if (s.id) {
          const sid = String(s.id).trim();
          catalogNames.add(sid);
          catalogNames.add(sid.split('__')[0]);
        }
      });

      const signals = catalog.map(s => extractSkillSignalsJS(s, catalogNames, knownSet, staleDays));
      const sigById = {};
      signals.forEach(sig => { sigById[sig.id] = sig; });
      const { vecs } = buildTfIdfJS(signals);

      const activeSignals = signals.filter(s => s.lifecycle !== 'deprecated' && s.lifecycle !== 'archived');
      const overlaps = [];
      const overlapCount = {};

      for (let i = 0; i < activeSignals.length; i++) {
        const a = activeSignals[i];
        const toolsA = new Set([...a.all_tools, ...a.subskills]);
        const kwA = new Set([...a._desc_set, ...a._name_set]);
        for (let j = i + 1; j < activeSignals.length; j++) {
          const b = activeSignals[j];
          const toolsB = new Set([...b.all_tools, ...b.subskills]);
          const kwB = new Set([...b._desc_set, ...b._name_set]);

          const descCos = cosineJS(vecs[a.id], vecs[b.id]);
          const kwJacc = jaccardJS(kwA, kwB);
          const toolJacc = jaccardJS(toolsA, toolsB);
          const slugJacc = jaccardJS(a._name_set, b._name_set);

          const aExB = setIntersectArr(a._neg_set, kwB).length > 0;
          const bExA = setIntersectArr(b._neg_set, kwA).length > 0;
          const discount = (aExB && bExA) ? 0.14 : ((aExB || bExA) ? 0.06 : 0);

          let raw = (toolsA.size || toolsB.size)
            ? (0.48 * descCos + 0.22 * kwJacc + 0.20 * toolJacc + 0.10 * slugJacc)
            : (0.60 * descCos + 0.28 * kwJacc + 0.12 * slugJacc);
          const sameName = a.name === b.name;
          if (sameName) raw = Math.max(raw, 0.85);
          const comp = Math.max(0, Math.min(1, raw - discount));
          if (comp < threshold && !sameName) continue;

          const sev = (comp >= 0.70 || sameName) ? 'CRITICAL' : (comp >= 0.50 ? 'HIGH' : 'MEDIUM');
          const sharedKw = setIntersectArr(kwA, kwB);
          const sharedTools = setIntersectArr(toolsA, toolsB);
          const pTerms = sharedKw.filter(t => t.length >= 3).slice(0, 5);
          const samplePrompt = pTerms.length ? `Run ${pTerms.join(' ')} workflow` : `Execute ${a.name.replace(/-/g, ' ')} task`;

          const canonRank = (s) => [
            s.ownership_status === 'OWNED' ? 0 : 1,
            s.source_type === 'local' ? 0 : 1,
            -(s.hitl_gates * 3 + s.all_tools.length + s.steps_count),
            s.flags.length,
          ];
          const ra = canonRank(a), rb = canonRank(b);
          const aFirst = ra[0] !== rb[0] ? ra[0] < rb[0]
            : ra[1] !== rb[1] ? ra[1] < rb[1]
            : ra[2] !== rb[2] ? ra[2] < rb[2] : ra[3] <= rb[3];
          const pa = aFirst ? a : b;
          const pb = aFirst ? b : a;

          overlaps.push({
            pair_id: `${pa.id}::${pb.id}`,
            skill_a_id: pa.id,
            skill_a_name: pa.name,
            skill_a_source: pa.source_label,
            skill_b_id: pb.id,
            skill_b_name: pb.name,
            skill_b_source: pb.source_label,
            score: Math.round(comp * 1000) / 1000,
            score_pct: Math.round(comp * 100),
            desc_similarity_pct: Math.round(descCos * 100),
            keyword_overlap_pct: Math.round(kwJacc * 100),
            tool_overlap_pct: Math.round(toolJacc * 100),
            severity: sev,
            same_name: sameName,
            disambiguated: Boolean(aExB || bExA),
            shared_keywords: sharedKw.slice(0, 10),
            shared_tools: sharedTools.slice(0, 8),
            sample_prompt: samplePrompt,
            advice: sev === 'CRITICAL'
              ? 'Near-duplicate active skills — merge into one canonical SKILL.md and deprecate the redundant copy.'
              : 'High routing ambiguity — add explicit "Do NOT use when..." negative trigger boundaries to both descriptions.',
          });
          overlapCount[a.id] = (overlapCount[a.id] || 0) + 1;
          overlapCount[b.id] = (overlapCount[b.id] || 0) + 1;
          a.flags.push({ code: 'ROUTING_OVERLAP', pillar: 'overlap', severity: sev, label: `${Math.round(comp * 100)}% overlap` });
          b.flags.push({ code: 'ROUTING_OVERLAP', pillar: 'overlap', severity: sev, label: `${Math.round(comp * 100)}% overlap` });
        }
      }
      overlaps.sort((x, y) => y.score - x.score);

      // Pillar 2: Drift groups & structural drift
      const stemMap = {};
      signals.forEach(sig => {
        if (!stemMap[sig.canonical_stem]) stemMap[sig.canonical_stem] = [];
        stemMap[sig.canonical_stem].push(sig);
      });
      const driftGroups = [];
      const driftCount = {};
      Object.keys(stemMap).sort().forEach(stem => {
        const members = stemMap[stem];
        if (members.length < 2) return;
        members.sort((a, b) => {
          const la = a.lifecycle === 'active' ? 0 : 1;
          const lb = b.lifecycle === 'active' ? 0 : 1;
          if (la !== lb) return la - lb;
          const sa = a.source_type === 'local' ? 0 : 1;
          const sb = b.source_type === 'local' ? 0 : 1;
          if (sa !== sb) return sa - sb;
          return (b.all_tools.length + b.steps_count + b.hitl_gates * 2) - (a.all_tools.length + a.steps_count + a.hitl_gates * 2);
        });
        const primary = members[0];
        const pTools = new Set(primary.all_tools);
        let anyDiv = false;
        let hitlReg = false;
        const variants = members.map(m => {
          const mTools = new Set(m.all_tools);
          const hashDiff = m.short_sha !== primary.short_sha;
          const toolsAdded = m.all_tools.filter(t => !pTools.has(t));
          const toolsRemoved = primary.all_tools.filter(t => !mTools.has(t));
          const stepsDelta = m.steps_count - primary.steps_count;
          const hitlDelta = m.hitl_gates - primary.hitl_gates;
          let diffPreview = [];
          if (m.id !== primary.id && hashDiff) {
            anyDiv = true;
            if (hitlDelta < 0) hitlReg = true;
            diffPreview = simpleLineDiffJS(primary._raw_md, m._raw_md, `${primary.name} (${primary.source_label})`, `${m.name} (${m.source_label})`);
          }
          if (m.id !== primary.id) {
            driftCount[m.id] = (driftCount[m.id] || 0) + 1;
            driftCount[primary.id] = (driftCount[primary.id] || 0) + 1;
          }
          return {
            id: m.id,
            name: m.name,
            source_type: m.source_type,
            source_label: m.source_label,
            version: m.version || 'unversioned',
            owner: m.owner || 'unowned',
            lifecycle: m.lifecycle,
            short_sha: m.short_sha,
            is_primary: m.id === primary.id,
            hash_differs: hashDiff,
            tools_added: toolsAdded,
            tools_removed: toolsRemoved,
            steps_delta: stepsDelta,
            hitl_delta: hitlDelta,
            diff_preview: diffPreview,
          };
        });
        const sev = hitlReg ? 'CRITICAL' : (anyDiv ? 'HIGH' : 'MEDIUM');
        const sourcesSet = new Set(members.map(m => m.source_label));
        const dKind = sourcesSet.size > 1 ? 'cross_source_drift' : 'version_fork_drift';
        driftGroups.push({
          stem,
          drift_kind: dKind,
          severity: sev,
          divergent_hashes: anyDiv,
          hitl_regression: hitlReg,
          primary_id: primary.id,
          primary_name: primary.name,
          variant_count: members.length,
          variants,
        });
        members.forEach(m => {
          m.flags.push({ code: 'MULTI_SOURCE_DRIFT', pillar: 'drift', severity: sev, label: hitlReg ? 'Drift (HITL dropped!)' : 'Drifting copy' });
        });
      });

      const structuralDrifts = [];
      signals.forEach(sig => {
        if (sig.undeclared_invoked_tools.length || sig.unused_declared_tools.length || sig.name_slug_drift || sig.missing_scripts.length || sig.broken_subskills.length) {
          structuralDrifts.push({
            skill_id: sig.id,
            skill_name: sig.name,
            source_label: sig.source_label,
            undeclared_invoked_tools: sig.undeclared_invoked_tools,
            unused_declared_tools: sig.unused_declared_tools,
            name_slug_drift: sig.name_slug_drift,
            missing_scripts: sig.missing_scripts,
            broken_subskills: sig.broken_subskills,
            can_sync_tools: Boolean(sig.undeclared_invoked_tools.length || sig.unused_declared_tools.length),
          });
          driftCount[sig.id] = (driftCount[sig.id] || 0) + 1;
        }
      });

      const ownershipRoster = signals.map(sig => ({
        skill_id: sig.id,
        skill_name: sig.name,
        source_label: sig.source_label,
        owner: sig.owner,
        team: sig.team,
        version: sig.version,
        lifecycle: sig.lifecycle,
        superseded_by: sig.superseded_by,
        last_reviewed: sig.last_reviewed,
        age_days: sig.age_days,
        ownership_status: sig.ownership_status,
        staleness_status: sig.staleness_status,
        hitl_gates: sig.hitl_gates,
        unguarded_mutations: sig.unguarded_mutations,
        has_issue: (
          sig.ownership_status !== 'OWNED' ||
          sig.staleness_status === 'STALE' ||
          sig.staleness_status === 'UNREVIEWED' ||
          !sig.version ||
          sig.unguarded_mutations.length > 0
        ),
      }));

      const disconnectedSkills = signals.filter(sig =>
        sig.is_tool_disconnected || sig.missing_scripts.length || sig.broken_subskills.length || sig.unregistered_tools.length || sig.unguarded_mutations.length
      ).map(sig => ({
        skill_id: sig.id,
        skill_name: sig.name,
        source_label: sig.source_label,
        lifecycle: sig.lifecycle,
        is_tool_disconnected: sig.is_tool_disconnected,
        declared_tools_count: sig.declared_tools.length,
        invoked_tools_count: sig.invoked_tools.length,
        missing_scripts: sig.missing_scripts,
        broken_subskills: sig.broken_subskills,
        unregistered_tools: sig.unregistered_tools,
        unguarded_mutations: sig.unguarded_mutations,
      }));

      const sevOrder = { CLEAN: 0, LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4 };
      const sevDed = { CRITICAL: 35, HIGH: 22, MEDIUM: 12, LOW: 5 };
      const perSkill = {};
      signals.forEach(sig => {
        const ded = sig.flags.reduce((acc, f) => acc + (sevDed[f.severity] || 5), 0);
        let maxSev = 'CLEAN';
        sig.flags.forEach(f => { if ((sevOrder[f.severity] || 0) > (sevOrder[maxSev] || 0)) maxSev = f.severity; });
        perSkill[sig.id] = {
          id: sig.id,
          name: sig.name,
          sprawl_score: Math.max(0, 100 - Math.min(100, ded)),
          sprawl_severity: maxSev,
          flags: sig.flags,
          owner: sig.owner,
          team: sig.team,
          version: sig.version,
          lifecycle: sig.lifecycle,
          ownership_status: sig.ownership_status,
          staleness_status: sig.staleness_status,
          is_tool_disconnected: sig.is_tool_disconnected,
          overlap_count: overlapCount[sig.id] || 0,
          drift_count: driftCount[sig.id] || 0,
        };
      });

      const nSkills = Math.max(1, signals.length);
      const critOverlaps = overlaps.filter(o => o.severity === 'CRITICAL').length;
      const highOverlaps = overlaps.filter(o => o.severity === 'HIGH').length;
      const medOverlaps = overlaps.filter(o => o.severity === 'MEDIUM').length;
      const overlapPen = Math.min(30, critOverlaps * 14 + highOverlaps * 9 + medOverlaps * 4);
      const driftPen = Math.min(
        25,
        driftGroups.reduce((a, g) => a + (g.severity === 'CRITICAL' ? 12 : 8), 0) +
        structuralDrifts.reduce((a, d) => a + (d.undeclared_invoked_tools.length ? 5 : 3), 0)
      );
      const unownedCount = signals.filter(s => s.ownership_status === 'UNOWNED' || s.ownership_status === 'PLACEHOLDER').length;
      const staleCount = signals.filter(s => s.staleness_status === 'STALE').length;
      const unguardedCount = signals.filter(s => s.unguarded_mutations.length > 0).length;
      const ownershipPen = Math.min(
        25,
        Math.round((unownedCount / nSkills) * 16) + Math.round((staleCount / nSkills) * 8) + Math.min(10, unguardedCount * 5)
      );
      const toolDiscCount = signals.filter(s => s.is_tool_disconnected).length;
      const brokenRefCount = signals.filter(s => s.missing_scripts.length || s.broken_subskills.length || s.unregistered_tools.length).length;
      const disconnectedPen = Math.min(20, toolDiscCount * 7 + brokenRefCount * 6);

      const healthScore = Math.max(0, Math.min(100, 100 - overlapPen - driftPen - ownershipPen - disconnectedPen));
      const grade = healthScore >= 90 ? 'A' : healthScore >= 75 ? 'B' : healthScore >= 60 ? 'C' : healthScore >= 40 ? 'D' : 'F';

      const suggestedPrompts = [];
      const seenP = new Set();
      overlaps.slice(0, 4).forEach(ov => {
        if (!seenP.has(ov.sample_prompt)) {
          seenP.add(ov.sample_prompt);
          suggestedPrompts.push({ prompt: ov.sample_prompt, label: `Collision: /${ov.skill_a_name} vs /${ov.skill_b_name}`, kind: 'collision' });
        }
      });
      if (suggestedPrompts.length < 3) {
        activeSignals.slice(0, 3).forEach(sig => {
          const toks = Array.from(new Set([...sig._name_set, ...Array.from(sig._desc_set).slice(0, 3)])).slice(0, 5);
          const p = toks.length ? `Run ${toks.join(' ')} workflow` : `Run ${sig.name}`;
          if (!seenP.has(p)) {
            seenP.add(p);
            suggestedPrompts.push({ prompt: p, label: `Target: /${sig.name}`, kind: 'target' });
          }
        });
      }

      return {
        analyzed_at: new Date().toISOString().slice(0, 10),
        stale_days: staleDays,
        known_tools_count: knownSet.size,
        skills_total: signals.length,
        active_skills: activeSignals.length,
        deprecated_skills: signals.length - activeSignals.length,
        health_score: healthScore,
        grade,
        total_findings: overlaps.length + driftGroups.length + structuralDrifts.length + unownedCount + staleCount + toolDiscCount + unguardedCount,
        summary: {
          overlap_pairs: overlaps.length,
          critical_overlaps: critOverlaps,
          drift_groups: driftGroups.length,
          structural_drifts: structuralDrifts.length,
          unowned_skills: unownedCount,
          stale_skills: staleCount,
          tool_disconnected: toolDiscCount,
          broken_refs: brokenRefCount,
          unguarded_mutations: unguardedCount,
        },
        penalties: { overlap: overlapPen, drift: driftPen, ownership: ownershipPen, disconnected: disconnectedPen },
        overlaps,
        drift_groups: driftGroups,
        structural_drifts: structuralDrifts,
        ownership_roster: ownershipRoster,
        disconnected_skills: disconnectedSkills,
        per_skill: perSkill,
        suggested_prompts: suggestedPrompts,
      };
    }

    function getCachedSprawlReport() {
      const key = `${CATALOG.length}|${STATE.sprawlStaleDays}|${STATE.sprawlOverlapThreshold}|${STATE.sprawlKnownTools}|` +
        CATALOG.map(s => `${s.id}:${(s.full_skill_md || '').length}:${(s.metadata || {}).owner || ''}:${(s.metadata || {}).lifecycle || ''}:${(s.allowed_tools || []).length}`).join(';');
      if (_sprawlCacheReport && _sprawlCacheKey === key) return _sprawlCacheReport;
      _sprawlCacheKey = key;
      _sprawlCacheReport = analyzeCatalogSprawlJS(CATALOG);
      return _sprawlCacheReport;
    }

    function simulatePromptRoutingJS(catalog, prompt, topK = 5) {
      const q = String(prompt || '').trim();
      if (!q) {
        return { prompt: '', routing_status: 'NO_MATCH', margin_pct: 0, candidates: [], skipped_deprecated: [], explanation: 'Enter a prompt to stress-test skill routing across your workspace.' };
      }
      const qLower = q.toLowerCase();
      const qToks = tokenizeSprawlJS(q);
      const qSet = new Set(qToks);
      const catNames = new Set(catalog.map(s => String(s.name || s.id || '')));
      const signals = catalog.map(s => extractSkillSignalsJS(s, catNames, new Set(), 90));
      const active = signals.filter(s => s.lifecycle !== 'deprecated' && s.lifecycle !== 'archived');
      const skipped = signals.filter(s => s.lifecycle === 'deprecated' || s.lifecycle === 'archived').map(s => ({ id: s.id, name: s.name, superseded_by: s.superseded_by }));

      const { idf, vecs } = buildTfIdfJS(active);
      const qCnt = {};
      qToks.forEach(t => { qCnt[t] = (qCnt[t] || 0) + 1; });
      const qRaw = {};
      let sq = 0;
      Object.keys(qCnt).forEach(t => {
        const v = (1 + Math.log(qCnt[t])) * (idf[t] || Math.log(active.length + 2));
        qRaw[t] = v;
        sq += v * v;
      });
      const qNorm = Math.sqrt(sq) || 1;
      const qVec = {};
      Object.keys(qRaw).forEach(t => { qVec[t] = qRaw[t] / qNorm; });

      const scored = [];
      active.forEach(sig => {
        const cos = cosineJS(qVec, vecs[sig.id]);
        const skillToks = new Set([...sig._name_set, ...sig._desc_set]);
        sig.all_tools.forEach(t => tokenizeSprawlJS(t.replace(/_/g, ' ')).forEach(tk => skillToks.add(tk)));
        const matched = setIntersectArr(qSet, skillToks);
        const recall = qSet.size ? matched.length / qSet.size : 0;
        const slugBonus = (qLower.includes('/' + sig.name) || qLower.includes(sig.name.replace(/-/g, ' '))) ? 0.25 : 0;
        const negHits = setIntersectArr(qSet, sig._neg_set);
        const negPen = negHits.length ? Math.min(0.35, negHits.length * 0.14) : 0;
        const raw = Math.max(0, Math.min(1, 0.58 * cos + 0.34 * recall + slugBonus - negPen));
        if (raw > 0.01 || slugBonus > 0) {
          scored.push({
            skill_id: sig.id,
            name: sig.name,
            source_label: sig.source_label,
            owner: sig.owner || 'unowned',
            score: Math.round(raw * 10000) / 10000,
            confidence_pct: Math.round(raw * 100),
            matched_terms: matched.slice(0, 8),
            negative_trigger_hits: negHits.slice(0, 6),
            has_tools: !sig.is_tool_disconnected,
          });
        }
      });
      scored.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
      const top = scored.slice(0, topK);

      let status = 'NO_MATCH', marginPct = 0, explanation = 'No active skill matched this prompt strongly enough.';
      if (top.length && top[0].score >= 0.05) {
        const s0 = top[0].score;
        const s1 = top.length > 1 ? top[1].score : 0;
        marginPct = Math.round((s0 - s1) * 100);
        if (top.length >= 2 && s0 >= 0.10 && (s1 >= 0.72 * s0 || (s0 - s1) < 0.06)) {
          status = 'AMBIGUOUS_COLLISION';
          explanation = `Routing collision: /${top[0].name} (${top[0].confidence_pct}%) vs /${top[1].name} (${top[1].confidence_pct}%) — only ${marginPct} pts apart! Add negative trigger boundaries or consolidate.`;
        } else if (s0 < 0.14) {
          status = 'LOW_CONFIDENCE';
          explanation = `Weak match for /${top[0].name} (${top[0].confidence_pct}%). Enrich trigger keywords in description.`;
        } else {
          status = 'CLEAR_WINNER';
          explanation = `Deterministic route to /${top[0].name} (${top[0].confidence_pct}%, +${marginPct} pts ahead of #2).`;
        }
      }
      return { prompt: q, routing_status: status, margin_pct: marginPct, candidates: top, skipped_deprecated: skipped, explanation };
    }

    function applyLocalRemediationFallbackJS(skill, action, params = {}, peerSkill = null) {
      const todayIso = new Date().toISOString().slice(0, 10);
      if (!skill.metadata || typeof skill.metadata !== 'object') skill.metadata = {};
      if (action === 'assign_owner') {
        skill.metadata.owner = params.owner || skill.metadata.owner || 'platform-lead';
        if (params.team) skill.metadata.team = params.team;
        if (params.version) skill.metadata.version = params.version;
        skill.metadata.lifecycle = params.lifecycle || 'active';
        skill.metadata.last_reviewed = params.last_reviewed || todayIso;
        recomputeSkillDerived(skill);
        return { summary: `Stamped owner "${skill.metadata.owner}" on /${skill.name}` };
      }
      if (action === 'sync_allowed_tools') {
        const inv = new Set();
        (skill.workflow.nodes || []).forEach(n => (n.tools || []).forEach(t => { if (t && !isScriptToolJS(t)) inv.add(t); }));
        skill.allowed_tools = Array.from(inv).sort();
        recomputeSkillDerived(skill);
        return { summary: `Synced allowed-tools on /${skill.name} (${skill.allowed_tools.length} tool(s))` };
      }
      if (action === 'add_disambiguation' && peerSkill) {
        const mySet = new Set(tokenizeSprawlJS(`${skill.name.replace(/-/g, ' ')} ${skill.description || ''}`));
        const peerToks = tokenizeSprawlJS(`${peerSkill.name.replace(/-/g, ' ')} ${peerSkill.description || ''}`);
        const dist = Array.from(new Set(peerToks.filter(t => !mySet.has(t)))).slice(0, 5);
        const clause = dist.length
          ? `Do NOT use for ${dist.join(', ')} — use /${peerSkill.name} instead.`
          : `Do NOT use when /${peerSkill.name} is requested — route to /${peerSkill.name} instead.`;
        if (!(skill.description || '').includes(peerSkill.name)) {
          skill.description = (`${(skill.description || '').replace(/\.\s*$/, '')}. ${clause}`).slice(0, 1024);
        }
        recomputeSkillDerived(skill);
        return { summary: `Added negative-trigger boundary to /${skill.name}` };
      }
      if (action === 'deprecate') {
        const sup = params.superseded_by || (peerSkill ? peerSkill.name : '');
        skill.metadata.lifecycle = 'deprecated';
        if (sup) skill.metadata.superseded_by = sup;
        skill.metadata.last_reviewed = todayIso;
        const cleanDesc = String(skill.description || '').replace(/^\[DEPRECATED[^\]]*\]\s*/i, '');
        skill.description = ((sup ? `[DEPRECATED — use /${sup}] ` : '[DEPRECATED] ') + cleanDesc).slice(0, 1024);
        recomputeSkillDerived(skill);
        return { summary: `Deprecated /${skill.name}` };
      }
      if (action === 'bind_tool_stub') {
        const toolName = String(params.tool_name || '').trim();
        skill.allowed_tools = Array.from(new Set([...(skill.allowed_tools || []), toolName])).sort();
        const nodes = skill.workflow.nodes || [];
        const edges = skill.workflow.edges || [];
        const lastId = nodes.length ? nodes[nodes.length - 1].id : 'TRIG';
        const newId = 'T' + (nodes.length + 1);
        nodes.push({ id: newId, kind: 'tool', phase: 'Grounded Tool Execution', label: `Call ${toolName}`, detail: `Call \`${toolName}\` to ground output in live telemetry.`, tools: [toolName], subskills: [] });
        edges.push({ from: lastId, to: newId, label: '' });
        recomputeSkillDerived(skill);
        return { summary: `Bound MCP tool ${toolName} to /${skill.name}` };
      }
      return { summary: `Applied ${action} on /${skill.name}` };
    }

    async function executeSprawlRemediation(skillId, action, params = {}, peerId = null) {
      const idx = CATALOG.findIndex(c => c.id === skillId);
      if (idx < 0) return false;
      const skill = CATALOG[idx];
      const peerIdx = peerId ? CATALOG.findIndex(c => c.id === peerId) : -1;
      const peer = peerIdx >= 0 ? CATALOG[peerIdx] : null;
      pushUndoSnapshot(skill);
      try {
        const res = await fetch('/api/sprawl/remediate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ skill, peer_skill: peer, action, params }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        CATALOG[idx] = data.skill;
        STATE.dirtyIds.add(data.skill.id);
        if (data.deprecated_peer && peerIdx >= 0) {
          CATALOG[peerIdx] = data.deprecated_peer;
          STATE.dirtyIds.add(data.deprecated_peer.id);
        }
        invalidateSprawlCache();
        showToast('ok', data.summary || `Applied ${action}`);
        renderAll();
        return true;
      } catch (err) {
        // Graceful offline fallback for exported standalone HTML
        if (window.location.protocol === 'file:') {
          const fb = applyLocalRemediationFallbackJS(skill, action, params, peer);
          if (action === 'merge_skills' && peer) applyLocalRemediationFallbackJS(peer, 'deprecate', { superseded_by: skill.name });
          STATE.dirtyIds.add(skill.id);
          invalidateSprawlCache();
          showToast('ok', fb.summary);
          renderAll();
          return true;
        }
        showToast('err', `Remediation failed: ${err.message}`);
        return false;
      }
    }

    async function disambiguateSkillPair(idA, idB) {
      const okA = await executeSprawlRemediation(idA, 'add_disambiguation', {}, idB);
      if (!okA) return;
      await executeSprawlRemediation(idB, 'add_disambiguation', {}, idA);
      showToast('ok', 'Added mutual negative-trigger routing boundaries to both skills — re-test prompt routing!');
    }

    async function loadSprawlDemoPack() {
      try {
        const res = await fetch('/api/sprawl/demo-pack');
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        mergeSkillsIntoWorkspace(data.skills, 'merge', { keepActiveTab: true });
        STATE.activeTab = 'sprawl';
        STATE.sprawlSubView = 'overlaps';
        STATE.sprawlRoutePrompt = 'monthly flash sales ebit close bigquery ledger';
        invalidateSprawlCache();
        showToast('warn', `Loaded ${data.count} Sprawl Sandbox skills (Overlap, Cross-Source Drift, Unowned, No Tools, Broken Refs)`);
        renderAll();
      } catch (err) {
        showToast('err', `Could not load Sprawl Sandbox: ${err.message}`);
      }
    }

    function clearSprawlDemoPack() {
      const before = CATALOG.length;
      CATALOG = CATALOG.filter(s => !s.is_sprawl_sandbox);
      if (!CATALOG.some(s => s.id === STATE.activeId)) {
        STATE.activeId = CATALOG.length ? CATALOG[0].id : null;
      }
      invalidateSprawlCache();
      showToast('info', `Removed ${before - CATALOG.length} Sprawl Sandbox skill(s)`);
      renderAll();
    }

    function buildSprawlMarkdownReportJS(r) {
      const sm = r.summary;
      const lines = [
        '# Skill Sprawl Governance Audit Report',
        '',
        `- **Analyzed**: ${r.analyzed_at}`,
        `- **Sprawl Health Score**: **${r.health_score}/100 (Grade ${r.grade})**`,
        `- **Catalog**: ${r.skills_total} skill(s) (${r.active_skills} active, ${r.deprecated_skills} deprecated)`,
        `- **Total Findings**: ${r.total_findings}`,
        '',
        '## Pillar Summary',
        `- **Overlap & Routing Collisions**: ${sm.overlap_pairs} pair(s) (${sm.critical_overlaps} critical) (-${r.penalties.overlap})`,
        `- **Drift & Divergence**: ${sm.drift_groups} fork/source group(s), ${sm.structural_drifts} structural drift(s) (-${r.penalties.drift})`,
        `- **Ownership & Lifecycle**: ${sm.unowned_skills} unowned, ${sm.stale_skills} stale, ${sm.unguarded_mutations} unguarded mutation(s) (-${r.penalties.ownership})`,
        `- **Tool-Disconnected & Broken Refs**: ${sm.tool_disconnected} prompt-only, ${sm.broken_refs} broken ref(s) (-${r.penalties.disconnected})`,
        '',
      ];
      if (r.overlaps.length) {
        lines.push('## Overlapping Skill Pairs', '');
        r.overlaps.forEach(o => {
          lines.push(`- **[${o.severity}]** \`/${o.skill_a_name}\` ↔ \`/${o.skill_b_name}\` — ${o.score_pct}% overlap (${o.advice})`);
        });
        lines.push('');
      }
      if (r.drift_groups.length || r.structural_drifts.length) {
        lines.push('## Drift & Divergence', '');
        r.drift_groups.forEach(g => lines.push(`- **[${g.severity}]** \`${g.stem}\` (${g.variant_count} variants${g.hitl_regression ? ' — HITL GATE REGRESSION' : ''})`));
        r.structural_drifts.forEach(d => lines.push(`- \`/${d.skill_name}\`: shadow=[${d.undeclared_invoked_tools.join(', ')}] unused=[${d.unused_declared_tools.join(', ')}] missing_scripts=[${d.missing_scripts.join(', ')}]`));
        lines.push('');
      }
      if (r.disconnected_skills.length) {
        lines.push('## Tool-Disconnected & Broken References', '');
        r.disconnected_skills.forEach(d => lines.push(`- \`/${d.skill_name}\`: ${d.is_tool_disconnected ? '0 bound tools/scripts/sub-skills' : 'broken refs / unguarded mutations'}`));
        lines.push('');
      }
      return lines.join('\n');
    }

    function openAssignOwnerDialog(skillIds) {
      const ids = Array.isArray(skillIds) ? skillIds : [skillIds];
      STATE.pendingOwnerSkillIds = ids;
      const scopeEl = document.getElementById('assign-owner-scope');
      const ownerInp = document.getElementById('gov-owner-input');
      const teamInp = document.getElementById('gov-team-input');
      const verInp = document.getElementById('gov-version-input');
      const lcSel = document.getElementById('gov-lifecycle-select');
      const dtInp = document.getElementById('gov-review-date');

      const first = CATALOG.find(c => c.id === ids[0]);
      if (scopeEl) {
        scopeEl.textContent = ids.length === 1 && first
          ? `Stamp governance metadata directly into /${first.name} (${first.source_label || 'Local'}).`
          : `Bulk-stamp owner, team, and review date onto ${ids.length} unowned/unreviewed skill(s).`;
      }
      const existingOwner = (first && first.metadata && first.metadata.owner && !SPRAWL_PLACEHOLDER_OWNERS.has(String(first.metadata.owner).toLowerCase()))
        ? first.metadata.owner
        : (CAPS.iap_user || '');
      if (ownerInp) ownerInp.value = existingOwner;
      if (teamInp) teamInp.value = (first && first.metadata && first.metadata.team) ? first.metadata.team : '';
      if (verInp) verInp.value = (first && first.metadata && first.metadata.version) ? first.metadata.version : '1.0.0';
      if (lcSel) lcSel.value = (first && first.metadata && first.metadata.lifecycle) ? first.metadata.lifecycle : 'active';
      if (dtInp) dtInp.value = new Date().toISOString().slice(0, 10);
      document.getElementById('dlg-assign-owner')?.showModal();
    }

    function openBindToolDialog(skillId) {
      STATE.pendingBindToolSkillId = skillId;
      const sk = CATALOG.find(c => c.id === skillId);
      const scopeEl = document.getElementById('bind-tool-scope');
      const inp = document.getElementById('bind-tool-input');
      if (scopeEl) scopeEl.textContent = sk ? `Ground prompt-only skill /${sk.name} by binding an MCP / ADK tool.` : 'Bind MCP tool.';
      if (inp) inp.value = '';
      document.getElementById('dlg-bind-tool')?.showModal();
    }

    function renderSprawlGaugeSVG(score, grade) {
      const r = 34;
      const circ = 2 * Math.PI * r;
      const dash = (Math.max(0, Math.min(100, score)) / 100) * circ;
      const color = score >= 80 ? 'var(--gcp-green)' : (score >= 55 ? 'var(--gcp-amber)' : 'var(--gcp-red)');
      return `<svg width="86" height="86" viewBox="0 0 86 86" role="img" aria-label="Sprawl Health Score ${score} out of 100, Grade ${grade}">
        <circle cx="43" cy="43" r="${r}" fill="none" stroke="var(--border-strong)" stroke-width="8"/>
        <circle cx="43" cy="43" r="${r}" fill="none" stroke="${color}" stroke-width="8" stroke-linecap="round"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 43 43)"/>
        <text x="43" y="41" text-anchor="middle" font-size="18" font-weight="800" fill="var(--text-main)">${score}</text>
        <text x="43" y="56" text-anchor="middle" font-size="10.5" font-weight="700" fill="${color}">Grade ${esc(grade)}</text>
      </svg>`;
    }

    function renderSprawlTab(report) {
      const sm = report.summary;
      const hasDemoPack = CATALOG.some(s => s.is_sprawl_sandbox);
      const sub = STATE.sprawlSubView || 'overlaps';

      const heroNarrative = report.health_score >= 85
        ? 'Catalog routing is clean and well-governed across all 4 sprawl dimensions. Connect additional sources or load the demo pack to stress-test.'
        : report.health_score >= 60
          ? 'Moderate sprawl detected — resolve overlapping descriptions, tool declaration drift, or unowned skills before scaling.'
          : 'High Skill Sprawl risk — competing SKILL.md triggers, divergent copies, unowned specs, or prompt-only bloat are degrading agent routing.';

      let subViewHtml = '';
      if (sub === 'overlaps') {
        const routeRes = simulatePromptRoutingJS(CATALOG, STATE.sprawlRoutePrompt || '', 5);
        const statusCls = routeRes.routing_status === 'CLEAR_WINNER' ? 'clear'
          : (routeRes.routing_status === 'AMBIGUOUS_COLLISION' ? 'collision' : 'weak');
        const simResultsHtml = STATE.sprawlRoutePrompt.trim() ? `
          <div class="routing-status-banner ${statusCls}">
            <span><strong>${esc(routeRes.routing_status.replace(/_/g, ' '))}</strong> — ${esc(routeRes.explanation)}</span>
            ${routeRes.routing_status === 'AMBIGUOUS_COLLISION' && routeRes.candidates.length >= 2
              ? `<button type="button" class="btn-danger btn-xs" data-disambig-pair="${esc(routeRes.candidates[0].skill_id)}|${esc(routeRes.candidates[1].skill_id)}">Disambiguate Top-2</button>`
              : ''}
          </div>
          <div class="routing-bars">
            ${routeRes.candidates.length ? routeRes.candidates.map((c, idx) => {
              const barCls = (routeRes.routing_status === 'AMBIGUOUS_COLLISION' && idx < 2) ? 'collision' : (idx === 0 && routeRes.routing_status === 'CLEAR_WINNER' ? 'winner' : '');
              return `<div class="routing-bar-row">
                <div>
                  <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(c.skill_id)}" style="padding:2px 6px;font-weight:600;">/${esc(c.name)}</button>
                  <div style="font-size:11px;color:var(--text-dim);padding-left:6px;">${esc(c.source_label)} · ${esc(c.owner)}</div>
                </div>
                <div>
                  <div class="routing-bar-track"><div class="routing-bar-fill ${barCls}" style="width:${Math.max(4, c.confidence_pct)}%"></div></div>
                  <div style="font-size:11px;color:var(--text-muted);margin-top:4px;">
                    Matched: ${c.matched_terms.length ? c.matched_terms.map(t => `<code>${esc(t)}</code>`).join(' ') : '—'}
                    ${c.negative_trigger_hits.length ? ` · <span style="color:var(--g-amber);">Excluded by boundary (${esc(c.negative_trigger_hits.join(', '))})</span>` : ''}
                  </div>
                </div>
                <strong style="font-size:13px;font-variant-numeric:tabular-nums;color:${barCls === 'collision' ? 'var(--g-red)' : barCls === 'winner' ? 'var(--g-green)' : 'var(--text-main)'};">${c.confidence_pct}%</strong>
              </div>`;
            }).join('') : '<div style="font-size:12px;color:var(--text-dim);padding:6px 0;">No active skills matched.</div>'}
            ${routeRes.skipped_deprecated.length ? `<div style="font-size:11px;color:var(--text-dim);padding-top:4px;">Excluded (deprecated): ${routeRes.skipped_deprecated.map(d => `<code>/${esc(d.name)}</code>${d.superseded_by ? ` → <code>/${esc(d.superseded_by)}</code>` : ''}`).join(', ')}</div>` : ''}
          </div>` : '';

        const pairsHtml = report.overlaps.length ? `
          <section class="sprawl-accordion" aria-label="Overlapping skill pairs">
            ${report.overlaps.map((ov, idx) => `
              <details class="sprawl-details" ${idx === 0 ? 'open' : ''}>
                <summary>
                  <span class="badge ${ov.severity.toLowerCase()}">${esc(ov.severity)}</span>
                  <code>/${esc(ov.skill_a_name)}</code>
                  <span style="color:var(--text-dim);">↔</span>
                  <code>/${esc(ov.skill_b_name)}</code>
                  <span class="badge neutral">${ov.score_pct}% overlap</span>
                  ${ov.same_name ? '<span class="badge fail">IDENTICAL SLUG</span>' : ''}
                  ${ov.disambiguated ? '<span class="badge pass">Boundary Set</span>' : ''}
                </summary>
                <div class="sprawl-details-body">
                  <div class="sprawl-chip-row" style="margin-bottom:8px;">
                    <span class="badge info">Description Cosine ${ov.desc_similarity_pct}%</span>
                    <span class="badge neutral">Keyword Jaccard ${ov.keyword_overlap_pct}%</span>
                    <span class="badge purple">Tool / Sub-Skill ${ov.tool_overlap_pct}%</span>
                    <span class="badge neutral">${esc(ov.skill_a_source)} vs ${esc(ov.skill_b_source)}</span>
                  </div>
                  <p style="margin:0 0 8px;font-size:12.5px;color:var(--text-muted);">${esc(ov.advice)}</p>
                  <div style="font-size:12px;color:var(--text-muted);margin-bottom:8px;">
                    <strong>Shared triggers:</strong> ${ov.shared_keywords.length ? ov.shared_keywords.map(k => `<code>${esc(k)}</code>`).join(' ') : 'none'}
                    &nbsp;·&nbsp;
                    <strong>Shared tools:</strong> ${ov.shared_tools.length ? ov.shared_tools.map(t => `<code>${esc(t)}</code>`).join(' ') : 'none'}
                  </div>
                  <div class="sprawl-card-actions">
                    <button type="button" class="btn-action btn-xs" data-test-prompt="${esc(ov.sample_prompt)}">Test collision prompt</button>
                    <button type="button" class="btn-secondary btn-xs" data-disambig-pair="${esc(ov.skill_a_id)}|${esc(ov.skill_b_id)}">Add routing boundaries</button>
                    <button type="button" class="btn-cloud btn-xs" data-merge-pair="${esc(ov.skill_a_id)}|${esc(ov.skill_b_id)}">Merge into /${esc(ov.skill_a_name)}${ov.same_name ? ` (${esc(ov.skill_a_source)})` : ''} &amp; deprecate</button>
                    <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(ov.skill_a_id)}">Open /${esc(ov.skill_a_name)}</button>
                    <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(ov.skill_b_id)}">Open /${esc(ov.skill_b_name)}</button>
                  </div>
                </div>
              </details>`).join('')}
          </section>` : `<div class="panel empty-state" style="padding:28px;">
            <h3 style="margin:0 0 6px;font-weight:500;">No overlapping skill collisions above ${Math.round(STATE.sprawlOverlapThreshold * 100)}%</h3>
            <p style="margin:0;font-size:12.5px;">All active skills have distinct trigger descriptions. Test any natural-language query above or adjust sensitivity in Governance policy.</p>
          </div>`;

        subViewHtml = `
          <div class="routing-sim-box">
            <div>
              <strong style="font-size:13.5px;font-weight:500;">Prompt routing simulator</strong>
              <span style="font-size:12px;color:var(--text-muted);margin-left:8px;">Check whether a user prompt routes to a clear winner or triggers a multi-skill collision.</span>
            </div>
            <form class="routing-sim-form" id="form-routing-sim">
              <input type="search" id="inp-routing-prompt" value="${esc(STATE.sprawlRoutePrompt || '')}" placeholder="Type a user request, e.g. 'Run monthly flash sales ebit close bigquery ledger'…">
              <button type="submit" class="btn-action btn-sm">Simulate routing</button>
            </form>
            <div class="routing-chips">
              ${report.suggested_prompts.map(sp => `<button type="button" class="trait-pill" data-test-prompt="${esc(sp.prompt)}" title="${esc(sp.prompt)}">${esc(sp.label)}</button>`).join('')}
            </div>
            ${simResultsHtml}
          </div>
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Detected overlap &amp; routing collisions (${report.overlaps.length})</h3>
          ${pairsHtml}`;
      } else if (sub === 'drift') {
        const groupsHtml = report.drift_groups.length ? `
          <section class="sprawl-accordion" aria-label="Cross-source and version-fork drift groups" style="margin-bottom:18px;">
            ${report.drift_groups.map(dg => `
              <details class="sprawl-details" open>
                <summary>
                  <span class="badge ${dg.severity.toLowerCase()}">${esc(dg.severity)}</span>
                  <code>${esc(dg.stem)}</code>
                  <span class="badge info">${dg.variant_count} variants · ${dg.drift_kind === 'cross_source_drift' ? 'Cross-Source Drift' : 'Version Fork'}</span>
                  ${dg.hitl_regression ? '<span class="badge fail">HITL gate dropped</span>' : ''}
                </summary>
                <div class="sprawl-details-body">
                  ${dg.variants.map(v => `
                    <div style="padding:10px 12px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px;background:var(--bg-app);">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                          <strong>/${esc(v.name)}</strong>
                          <span class="badge ${v.is_primary ? 'pass' : 'warn'}">${v.is_primary ? 'Primary' : 'Variant'}</span>
                          <span class="badge neutral">${esc(v.source_label)}</span>
                          <span class="badge neutral" style="font-family:monospace;">sha:${esc(v.short_sha)}</span>
                          <span class="badge neutral">v${esc(v.version)}</span>
                          ${v.hitl_delta < 0 ? `<span class="badge fail">HITL ${v.hitl_delta}</span>` : ''}
                          ${v.tools_added.length ? `<span class="badge warn">+${v.tools_added.length} tool(s): ${esc(v.tools_added.join(', '))}</span>` : ''}
                          ${v.tools_removed.length ? `<span class="badge fail">-${v.tools_removed.length} tool(s): ${esc(v.tools_removed.join(', '))}</span>` : ''}
                        </div>
                        <div style="display:flex;gap:6px;">
                          <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(v.id)}">Inspect</button>
                          ${!v.is_primary && v.lifecycle !== 'deprecated' ? `<button type="button" class="btn-danger btn-xs" data-deprecate-skill="${esc(v.id)}|${esc(dg.primary_name)}">Deprecate</button>` : ''}
                        </div>
                      </div>
                      ${v.diff_preview && v.diff_preview.length ? `<div class="diff-preview">${v.diff_preview.map(ln => {
                        const cls = ln.startsWith('+++') || ln.startsWith('---') ? 'diff-line-hdr' : ln.startsWith('+') ? 'diff-line-add' : ln.startsWith('-') ? 'diff-line-del' : 'diff-line-ctx';
                        return `<span class="${cls}">${esc(ln)}</span>`;
                      }).join('')}</div>` : ''}
                    </div>`).join('')}
                </div>
              </details>`).join('')}
          </section>` : '<p style="font-size:12.5px;color:var(--text-muted);margin:0 0 16px;">No cross-source or version-fork duplicates detected. Connect a second source to compare drift.</p>';

        const structRows = report.structural_drifts.length ? report.structural_drifts.map(sd => `
          <tr>
            <th scope="row">
              <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(sd.skill_id)}" style="padding:2px 6px;font-weight:600;">/${esc(sd.skill_name)}</button>
              <div style="font-size:11px;font-weight:400;color:var(--text-dim);padding-left:6px;">${esc(sd.source_label)}</div>
            </th>
            <td>${sd.undeclared_invoked_tools.length ? sd.undeclared_invoked_tools.map(t => `<span class="badge fail" style="font-family:monospace;margin:2px;">${esc(t)}</span>`).join('') : '<span style="color:var(--text-dim);">None</span>'}</td>
            <td>${sd.unused_declared_tools.length ? sd.unused_declared_tools.map(t => `<span class="badge warn" style="font-family:monospace;margin:2px;">${esc(t)}</span>`).join('') : '<span style="color:var(--text-dim);">None</span>'}</td>
            <td>
              ${sd.missing_scripts.map(sc => `<span class="badge fail" style="margin:2px;">Missing: ${esc(sc)}</span>`).join('')}
              ${sd.broken_subskills.map(sb => `<span class="badge warn" style="margin:2px;">Broken: @${esc(sb)}</span>`).join('')}
              ${sd.name_slug_drift ? '<span class="badge medium" style="margin:2px;">Name != Folder</span>' : ''}
              ${(!sd.missing_scripts.length && !sd.broken_subskills.length && !sd.name_slug_drift) ? '<span style="color:var(--text-dim);">OK</span>' : ''}
            </td>
            <td>
              ${sd.can_sync_tools ? `<button type="button" class="btn-action btn-xs" data-sync-tools="${esc(sd.skill_id)}">Sync allowed-tools</button>` : `<button type="button" class="btn-secondary btn-xs" data-sprawl-open="${esc(sd.skill_id)}">Inspect</button>`}
            </td>
          </tr>`).join('') : `<tr><td colspan="5" style="text-align:center;color:var(--text-dim);padding:20px;">No tool-declaration or structural drifts detected.</td></tr>`;

        subViewHtml = `
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Cross-source &amp; version-fork drift (${report.drift_groups.length})</h3>
          ${groupsHtml}
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Frontmatter &amp; reference drift (${report.structural_drifts.length})</h3>
          <div tabindex="0" role="region" aria-labelledby="tbl-drift-cap" class="sprawl-table-wrap">
            <table class="sprawl-table" style="--col-2:'Shadow Tools';--col-3:'Unused Tools';--col-4:'Broken Refs';--col-5:'Action';">
              <caption id="tbl-drift-cap">YAML allowed-tools vs. invoked DAG tools &amp; script/sub-skill integrity</caption>
              <thead>
                <tr>
                  <th scope="col">Skill</th>
                  <th scope="col">Shadow Tools (Undeclared)</th>
                  <th scope="col">Unused Declared Tools</th>
                  <th scope="col">Broken Scripts / Sub-Skills</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>${structRows}</tbody>
            </table>
          </div>`;
      } else if (sub === 'ownership') {
        const unownedIds = report.ownership_roster.filter(r => r.ownership_status !== 'OWNED' || r.staleness_status === 'STALE' || r.staleness_status === 'UNREVIEWED').map(r => r.skill_id);
        const rows = report.ownership_roster.map(r => `
          <tr>
            <th scope="row">
              <button type="button" class="btn-ghost btn-xs" data-sprawl-open="${esc(r.skill_id)}" style="padding:2px 6px;font-weight:600;">/${esc(r.skill_name)}</button>
              <div style="font-size:11px;font-weight:400;color:var(--text-dim);padding-left:6px;">${esc(r.source_label)}</div>
            </th>
            <td>
              ${r.ownership_status === 'OWNED'
                ? `<strong>${esc(r.owner || r.team)}</strong>${r.team && r.owner ? `<div style="font-size:11px;color:var(--text-dim);">${esc(r.team)}</div>` : ''}`
                : `<span class="badge ${r.ownership_status === 'UNOWNED' ? 'fail' : 'warn'}">${esc(r.ownership_status)}${r.owner ? `: ${esc(r.owner)}` : ''}</span>`}
            </td>
            <td>${r.version ? `<code>v${esc(r.version)}</code>` : '<span class="badge warn">Unversioned</span>'}</td>
            <td>
              ${r.staleness_status === 'FRESH' ? `<span class="badge pass">${esc(r.last_reviewed)} (${r.age_days}d)</span>`
                : r.staleness_status === 'STALE' ? `<span class="badge fail">${esc(r.last_reviewed)} (${r.age_days}d stale)</span>`
                : r.staleness_status === 'DEPRECATED' ? `<span class="badge deprecated">deprecated${r.superseded_by ? ` → /${esc(r.superseded_by)}` : ''}</span>`
                : '<span class="badge neutral">Unreviewed</span>'}
            </td>
            <td>
              ${r.unguarded_mutations.length
                ? `<span class="badge fail" title="${esc(r.unguarded_mutations.join(', '))}">${r.unguarded_mutations.length} unguarded mutation</span>`
                : r.hitl_gates > 0 ? `<span class="badge pass">HITL ×${r.hitl_gates}</span>` : '<span class="badge neutral">Read-only</span>'}
            </td>
            <td>
              <div style="display:flex;gap:5px;flex-wrap:wrap;">
                <button type="button" class="btn-action btn-xs" data-assign-owner="${esc(r.skill_id)}">Assign owner</button>
                ${r.lifecycle !== 'deprecated' ? `<button type="button" class="btn-secondary btn-xs" data-deprecate-skill="${esc(r.skill_id)}|">Deprecate</button>` : ''}
              </div>
            </td>
          </tr>`).join('');

        subViewHtml = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;">
            <h3 style="margin:0;font-size:13.5px;font-weight:500;">Ownership, lifecycle &amp; HITL safety (${report.ownership_roster.length})</h3>
            ${unownedIds.length ? `<button type="button" class="btn-action btn-sm" id="btn-bulk-assign-owner">Assign owner to all unowned (${unownedIds.length})</button>` : '<span class="badge pass">All skills owned &amp; fresh</span>'}
          </div>
          <div tabindex="0" role="region" aria-labelledby="tbl-own-cap" class="sprawl-table-wrap">
            <table class="sprawl-table" style="--col-2:'Owner / Team';--col-3:'Version';--col-4:'Review / Lifecycle';--col-5:'HITL Safety';--col-6:'Actions';">
              <caption id="tbl-own-cap">Accountability, review freshness SLA (${report.stale_days}d), and Human-in-the-Loop mutation safety</caption>
              <thead>
                <tr>
                  <th scope="col">Skill</th>
                  <th scope="col">Owner / Team</th>
                  <th scope="col">Version</th>
                  <th scope="col">Last Reviewed / Lifecycle</th>
                  <th scope="col">HITL Safety</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>`;
      } else if (sub === 'disconnected') {
        const cards = report.disconnected_skills.length ? `
          <section class="sprawl-accordion" aria-label="Tool-disconnected and broken reference skills">
            ${report.disconnected_skills.map((d, idx) => `
              <details class="sprawl-details" ${idx < 3 ? 'open' : ''}>
                <summary>
                  <code>/${esc(d.skill_name)}</code>
                  <span class="badge neutral">${esc(d.source_label)}</span>
                  ${d.is_tool_disconnected ? '<span class="badge fail">No bound tools</span>' : ''}
                  ${d.missing_scripts.length ? `<span class="badge fail">${d.missing_scripts.length} missing script(s)</span>` : ''}
                  ${d.broken_subskills.length ? `<span class="badge warn">${d.broken_subskills.length} broken @sub-skill(s)</span>` : ''}
                  ${d.unregistered_tools.length ? `<span class="badge fail">${d.unregistered_tools.length} unregistered tool(s)</span>` : ''}
                  ${d.unguarded_mutations.length ? '<span class="badge fail">Unguarded mutation</span>' : ''}
                </summary>
                <div class="sprawl-details-body">
                  <div style="font-size:12.5px;color:var(--text-muted);line-height:1.5;">
                    ${d.is_tool_disconnected ? '<p style="margin:0 0 6px;">Declares <strong>0 MCP tools, 0 scripts, and 0 sub-skills</strong>. Pure prompt-only skills dilute routing precision and should either bind grounded tools or move to prompt templates.</p>' : ''}
                    ${d.missing_scripts.length ? `<p style="margin:0 0 6px;"><strong>Missing scripts in bundle:</strong> ${d.missing_scripts.map(s => `<code>${esc(s)}</code>`).join(', ')}</p>` : ''}
                    ${d.broken_subskills.length ? `<p style="margin:0 0 6px;"><strong>Dangling @subskill references:</strong> ${d.broken_subskills.map(s => `<code>@${esc(s)}</code>`).join(', ')}</p>` : ''}
                    ${d.unregistered_tools.length ? `<p style="margin:0 0 6px;"><strong>Tools missing from MCP allowlist:</strong> ${d.unregistered_tools.map(t => `<code>${esc(t)}</code>`).join(', ')}</p>` : ''}
                    ${d.unguarded_mutations.length ? `<p style="margin:0 0 6px;"><strong>Mutating tools lacking a Human Validation Gate:</strong> ${d.unguarded_mutations.map(t => `<code>${esc(t)}</code>`).join(', ')}</p>` : ''}
                  </div>
                  <div class="sprawl-card-actions">
                    ${d.is_tool_disconnected ? `<button type="button" class="btn-action btn-xs" data-bind-tool="${esc(d.skill_id)}">Bind MCP tool</button>` : ''}
                    <button type="button" class="btn-secondary btn-xs" data-sprawl-studio="${esc(d.skill_id)}">Open in Studio</button>
                    ${d.lifecycle !== 'deprecated' ? `<button type="button" class="btn-danger btn-xs" data-deprecate-skill="${esc(d.skill_id)}|">Deprecate</button>` : ''}
                  </div>
                </div>
              </details>`).join('')}
          </section>` : `<div class="panel empty-state" style="padding:28px;">
            <h3 style="margin:0 0 6px;font-weight:500;">All skills are tool-connected &amp; graph-healthy</h3>
            <p style="margin:0;font-size:12.5px;">Every loaded skill binds grounded MCP tools, bundled scripts, or verified sub-skills.</p>
          </div>`;

        subViewHtml = `
          <h3 style="margin:0 0 10px;font-size:13.5px;font-weight:500;">Tool-disconnected skills, broken references &amp; unguarded mutations (${report.disconnected_skills.length})</h3>
          ${cards}`;
      }

      return `
        <div class="sprawl-hero">
          <div class="sprawl-gauge-wrap">
            ${renderSprawlGaugeSVG(report.health_score, report.grade)}
            <div class="sprawl-gauge-meta">
              <h3>Catalog governance health (${report.skills_total} skills · ${report.total_findings} findings)</h3>
              <p>${esc(heroNarrative)}</p>
            </div>
          </div>
          <div class="sprawl-actions-bar">
            ${hasDemoPack
              ? '<button type="button" class="btn-danger btn-sm" id="btn-clear-sprawl-demo">Clear demo pack</button>'
              : '<button type="button" class="btn-cloud btn-sm" id="btn-load-sprawl-demo" title="Load 5 sample sprawling skills in memory to test governance remediations">Load sprawl demo pack</button>'}
            <button type="button" class="btn-secondary btn-sm" id="btn-export-sprawl-md">Export .md</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-export-sprawl-json">Export JSON</button>
          </div>
        </div>

        <div class="sprawl-kpi-grid" role="tablist" aria-label="Skill sprawl governance pillars">
          <button type="button" class="sprawl-kpi ${sub === 'overlaps' ? 'active' : ''}" data-sprawl-sub="overlaps">
            <span class="sprawl-kpi-lbl">Overlap &amp; Routing</span>
            <span class="sprawl-kpi-val ${sm.overlap_pairs === 0 ? 'ok' : sm.critical_overlaps > 0 ? 'bad' : 'warn'}">${sm.overlap_pairs}</span>
            <span class="sprawl-kpi-sub">${sm.critical_overlaps} critical · Routing sim</span>
          </button>
          <button type="button" class="sprawl-kpi ${sub === 'drift' ? 'active' : ''}" data-sprawl-sub="drift">
            <span class="sprawl-kpi-lbl">Drift &amp; Divergence</span>
            <span class="sprawl-kpi-val ${(sm.drift_groups + sm.structural_drifts) === 0 ? 'ok' : sm.drift_groups > 0 ? 'bad' : 'warn'}">${sm.drift_groups + sm.structural_drifts}</span>
            <span class="sprawl-kpi-sub">${sm.drift_groups} fork/source · ${sm.structural_drifts} tool drift</span>
          </button>
          <button type="button" class="sprawl-kpi ${sub === 'ownership' ? 'active' : ''}" data-sprawl-sub="ownership">
            <span class="sprawl-kpi-lbl">Unowned &amp; Stale</span>
            <span class="sprawl-kpi-val ${(sm.unowned_skills + sm.stale_skills) === 0 ? 'ok' : sm.unowned_skills > 0 ? 'bad' : 'warn'}">${sm.unowned_skills} / ${sm.stale_skills}</span>
            <span class="sprawl-kpi-sub">Unowned · Stale (&gt;${report.stale_days}d)</span>
          </button>
          <button type="button" class="sprawl-kpi ${sub === 'disconnected' ? 'active' : ''}" data-sprawl-sub="disconnected">
            <span class="sprawl-kpi-lbl">Tool-Disconnected</span>
            <span class="sprawl-kpi-val ${(sm.tool_disconnected + sm.broken_refs) === 0 ? 'ok' : 'bad'}">${sm.tool_disconnected}</span>
            <span class="sprawl-kpi-sub">${sm.broken_refs} broken ref(s)</span>
          </button>
          <button type="button" class="sprawl-kpi" data-sprawl-sub="ownership">
            <span class="sprawl-kpi-lbl">HITL Safety</span>
            <span class="sprawl-kpi-val ${sm.unguarded_mutations === 0 ? 'ok' : 'bad'}">${sm.unguarded_mutations}</span>
            <span class="sprawl-kpi-sub">Unguarded mutations</span>
          </button>
        </div>

        <details class="policy-disclosure">
          <summary>
            <span>Governance policy thresholds · Overlap ${Math.round(STATE.sprawlOverlapThreshold * 100)}% · Review SLA ${STATE.sprawlStaleDays}d${STATE.sprawlKnownTools ? ' · Tool allowlist active' : ''}</span>
            <span style="color:var(--g-blue);font-weight:500;">Configure</span>
          </summary>
          <div class="sprawl-policy-bar">
            <label>Overlap sensitivity:
              <select id="sel-sprawl-threshold">
                <option value="0.24" ${STATE.sprawlOverlapThreshold <= 0.25 ? 'selected' : ''}>Strict (24%)</option>
                <option value="0.32" ${STATE.sprawlOverlapThreshold > 0.25 && STATE.sprawlOverlapThreshold < 0.42 ? 'selected' : ''}>Balanced (32%)</option>
                <option value="0.48" ${STATE.sprawlOverlapThreshold >= 0.42 ? 'selected' : ''}>High risk only (48%)</option>
              </select>
            </label>
            <label>Review SLA (days):
              <input type="number" id="inp-sprawl-stale" min="7" max="730" value="${STATE.sprawlStaleDays}" style="width:72px;">
            </label>
            <label style="flex:1 1 240px;">MCP tool allowlist:
              <input type="text" id="inp-sprawl-known-tools" value="${esc(STATE.sprawlKnownTools || '')}" placeholder="bigquery_execute_sql_readonly, gmail_create_draft…" style="flex:1;min-width:160px;">
            </label>
            <button type="button" class="btn-secondary btn-xs" id="btn-apply-sprawl-policy">Apply</button>
          </div>
        </details>

        ${subViewHtml}`;
    }

    function wireSprawlTabEvents(main, report) {
      main.querySelectorAll('[data-sprawl-sub]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.sprawlSubView = btn.dataset.sprawlSub;
          renderMain();
        });
      });
      document.getElementById('btn-load-sprawl-demo')?.addEventListener('click', () => loadSprawlDemoPack());
      document.getElementById('btn-clear-sprawl-demo')?.addEventListener('click', () => clearSprawlDemoPack());
      document.getElementById('btn-export-sprawl-md')?.addEventListener('click', () => {
        const md = buildSprawlMarkdownReportJS(report);
        triggerDownloadBlob(new Blob([md], { type: 'text/markdown;charset=utf-8' }), 'skill-sprawl-audit.md');
        showToast('ok', 'Downloaded skill-sprawl-audit.md');
      });
      document.getElementById('btn-export-sprawl-json')?.addEventListener('click', () => {
        triggerDownloadBlob(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json;charset=utf-8' }), 'skill-sprawl-audit.json');
        showToast('ok', 'Downloaded skill-sprawl-audit.json');
      });
      document.getElementById('btn-apply-sprawl-policy')?.addEventListener('click', () => {
        STATE.sprawlOverlapThreshold = Number(document.getElementById('sel-sprawl-threshold')?.value || 0.32);
        STATE.sprawlStaleDays = Math.max(7, Number(document.getElementById('inp-sprawl-stale')?.value || 90));
        STATE.sprawlKnownTools = String(document.getElementById('inp-sprawl-known-tools')?.value || '').trim();
        invalidateSprawlCache();
        showToast('info', 'Updated Sprawl Governance policy thresholds');
        renderAll();
      });
      document.getElementById('sel-sprawl-threshold')?.addEventListener('change', (ev) => {
        STATE.sprawlOverlapThreshold = Number(ev.target.value || 0.32);
        invalidateSprawlCache();
        renderAll();
      });

      // Routing simulator
      document.getElementById('form-routing-sim')?.addEventListener('submit', (ev) => {
        ev.preventDefault();
        STATE.sprawlRoutePrompt = document.getElementById('inp-routing-prompt')?.value || '';
        renderMain();
      });
      main.querySelectorAll('[data-test-prompt]').forEach(btn => {
        btn.addEventListener('click', () => {
          STATE.sprawlSubView = 'overlaps';
          STATE.sprawlRoutePrompt = btn.dataset.testPrompt || '';
          renderMain();
          document.getElementById('inp-routing-prompt')?.focus();
        });
      });

      // Remediations
      main.querySelectorAll('[data-disambig-pair]').forEach(btn => {
        btn.addEventListener('click', () => {
          const [a, b] = String(btn.dataset.disambigPair || '').split('|');
          if (a && b) disambiguateSkillPair(a, b);
        });
      });
      main.querySelectorAll('[data-merge-pair]').forEach(btn => {
        btn.addEventListener('click', () => {
          const [a, b] = String(btn.dataset.mergePair || '').split('|');
          if (a && b) executeSprawlRemediation(a, 'merge_skills', {}, b);
        });
      });
      main.querySelectorAll('[data-sync-tools]').forEach(btn => {
        btn.addEventListener('click', () => executeSprawlRemediation(btn.dataset.syncTools, 'sync_allowed_tools'));
      });
      main.querySelectorAll('[data-assign-owner]').forEach(btn => {
        btn.addEventListener('click', () => openAssignOwnerDialog([btn.dataset.assignOwner]));
      });
      document.getElementById('btn-bulk-assign-owner')?.addEventListener('click', () => {
        const ids = report.ownership_roster.filter(r => r.ownership_status !== 'OWNED' || r.staleness_status === 'STALE' || r.staleness_status === 'UNREVIEWED').map(r => r.skill_id);
        if (ids.length) openAssignOwnerDialog(ids);
      });
      main.querySelectorAll('[data-deprecate-skill]').forEach(btn => {
        btn.addEventListener('click', () => {
          const [sid, sup] = String(btn.dataset.deprecateSkill || '').split('|');
          if (sid) executeSprawlRemediation(sid, 'deprecate', sup ? { superseded_by: sup } : {});
        });
      });
      main.querySelectorAll('[data-bind-tool]').forEach(btn => {
        btn.addEventListener('click', () => openBindToolDialog(btn.dataset.bindTool));
      });
      main.querySelectorAll('[data-sprawl-open]').forEach(btn => {
        btn.addEventListener('click', () => {
          const sid = btn.dataset.sprawlOpen;
          if (CATALOG.some(c => c.id === sid)) {
            STATE.activeId = sid;
            STATE.activeTab = 'flow';
            STATE.selectedNodeId = null;
            renderAll();
          }
        });
      });
      main.querySelectorAll('[data-sprawl-studio]').forEach(btn => {
        btn.addEventListener('click', () => {
          const sid = btn.dataset.sprawlStudio;
          if (CATALOG.some(c => c.id === sid)) {
            STATE.activeId = sid;
            STATE.activeTab = 'studio';
            STATE.selectedNodeId = null;
            renderAll();
          }
        });
      });
    }
"""
