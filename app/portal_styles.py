"""Zero-CDN CSS design system for Agent Skill Studio.

Provides native light/dark theming (`light-dark()`), collapsible sidebar and
`<details>` disclosures, native `popover="auto"` menus, and accessible modal dialogs.
"""

PORTAL_CSS = r"""
:root {
  color-scheme: light dark;
}
html:has(meta[name="color-scheme"][content="dark"]) {
  color-scheme: dark;
}
html:has(meta[name="color-scheme"][content="light"]) {
  color-scheme: light;
}
:root {

  /* Brand & Semantic Palette */
  --g-blue: light-dark(#1A73E8, #8AB4F8);
  --g-blue-hover: light-dark(#1557B0, #AECBFA);
  --g-blue-on-fill: light-dark(#FFFFFF, #062E6F);
  --g-blue-tonal: light-dark(#E8F0FE, rgba(138, 180, 248, 0.16));
  --g-blue-tonal-bd: light-dark(#D2E3FC, rgba(138, 180, 248, 0.30));

  --g-green: light-dark(#137333, #81C995);
  --g-amber: light-dark(#B06000, #FDD663);
  --g-red: light-dark(#C5221F, #F28B82);
  --g-purple: light-dark(#7627BB, #C58AF9);
  --g-cyan: light-dark(#007B83, #78D9EC);
  --g-indigo: light-dark(#3949AB, #9FA8DA);

  /* Backward-compatible aliases used by inline SVG renderers */
  --gcp-blue: var(--g-blue);
  --gcp-blue-hover: var(--g-blue-hover);
  --gcp-green: var(--g-green);
  --gcp-amber: var(--g-amber);
  --gcp-red: var(--g-red);
  --gcp-purple: var(--g-purple);
  --gcp-cyan: var(--g-cyan);
  --gcp-indigo: var(--g-indigo);

  /* Surfaces */
  --bg-app: light-dark(#F8F9FA, #131314);
  --bg-card: light-dark(#FFFFFF, #1E1F20);
  --bg-elevated: light-dark(rgba(255, 255, 255, 0.94), rgba(30, 31, 32, 0.94));
  --bg-subtle: light-dark(#F1F3F4, #28292A);
  --bg-hover: light-dark(#F1F3F4, #2D2E30);
  --bg-canvas: light-dark(#F8F9FA, #161719);

  /* Hairline Borders */
  --border: light-dark(#E0E3E7, #333537);
  --border-strong: light-dark(#DADCE0, #444746);

  /* Typography Ink */
  --text-main: light-dark(#1F1F1F, #E3E3E3);
  --text-muted: light-dark(#5F6368, #C4C7C5);
  --text-dim: light-dark(#747775, #8E918F);

  /* Semantic Tints */
  --tint-blue-bg: light-dark(#E8F0FE, rgba(138, 180, 248, 0.14));
  --tint-blue-bd: light-dark(#D2E3FC, rgba(138, 180, 248, 0.30));
  --tint-green-bg: light-dark(#E6F4EA, rgba(129, 201, 149, 0.14));
  --tint-green-bd: light-dark(#CEEAD6, rgba(129, 201, 149, 0.28));
  --tint-amber-bg: light-dark(#FEF7E0, rgba(253, 214, 99, 0.14));
  --tint-amber-bd: light-dark(#FEEFC3, rgba(253, 214, 99, 0.28));
  --tint-red-bg: light-dark(#FCE8E6, rgba(242, 139, 130, 0.14));
  --tint-red-bd: light-dark(#FAD2CF, rgba(242, 139, 130, 0.28));
  --tint-purple-bg: light-dark(#F3E8FD, rgba(197, 138, 249, 0.14));
  --tint-purple-bd: light-dark(#E9D2FD, rgba(197, 138, 249, 0.28));
  --tint-cyan-bg: light-dark(#E4F7FB, rgba(120, 217, 236, 0.14));
  --tint-cyan-bd: light-dark(#CBF0F8, rgba(120, 217, 236, 0.28));
  --tint-indigo-bg: light-dark(#E8EAF6, rgba(159, 168, 218, 0.14));
  --tint-indigo-bd: light-dark(#C5CAE9, rgba(159, 168, 218, 0.28));

  --grid-dot: light-dark(#DADCE0, #2D2F31);
  --shadow-xs: light-dark(0 1px 2px rgba(60, 64, 67, 0.08), 0 1px 2px rgba(0, 0, 0, 0.32));
  --shadow-md: light-dark(0 2px 6px 2px rgba(60, 64, 67, 0.12), 0 4px 14px rgba(0, 0, 0, 0.48));
  --shadow-lg: light-dark(0 8px 28px rgba(60, 64, 67, 0.18), 0 12px 36px rgba(0, 0, 0, 0.65));

  --topbar-h: 56px;
  --sidebar-w: 280px;
}

* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  height: 100%;
  background: var(--bg-app);
  color: var(--text-main);
  font-family: 'Google Sans', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  font-size: 13.5px;
  -webkit-font-smoothing: antialiased;
}
body {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}

.ico {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  display: inline-block;
  vertical-align: middle;
}
.ico-sm {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  display: inline-block;
  vertical-align: middle;
}

/* Light/Dark Theme Toggle Icon Visibility */
.theme-icon-dark { display: inline-flex; align-items: center; }
.theme-icon-light { display: none; align-items: center; }
@media (prefers-color-scheme: dark) {
  .theme-icon-dark { display: none; }
  .theme-icon-light { display: inline-flex; }
}
html:has(meta[name="color-scheme"][content="dark"]) .theme-icon-dark { display: none; }
html:has(meta[name="color-scheme"][content="dark"]) .theme-icon-light { display: inline-flex; }
html:has(meta[name="color-scheme"][content="light"]) .theme-icon-dark { display: inline-flex; }
html:has(meta[name="color-scheme"][content="light"]) .theme-icon-light { display: none; }

/* ========= Top Navigation Bar ========= */
header.topbar {
  height: var(--topbar-h);
  flex-shrink: 0;
  background: var(--bg-card);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
  gap: 12px;
  z-index: 30;
}
.topbar-left, .topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background 0.14s ease, color 0.14s ease;
  flex-shrink: 0;
}
.icon-btn:hover { background: var(--bg-subtle); color: var(--text-main); }
.icon-btn.active { background: var(--g-blue-tonal); color: var(--g-blue); }

.brand-group {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  margin-right: 4px;
  min-width: 0;
}
.brand-mark {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.brand-name {
  margin: 0;
  font-size: 16px;
  font-weight: 500;
  letter-spacing: -0.015em;
  color: var(--text-main);
  white-space: nowrap;
}
.topbar-sep {
  width: 1px;
  height: 20px;
  background: var(--border);
  margin: 0 2px;
  flex-shrink: 0;
}

/* Status Chips in Top Bar */
.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: background 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.status-chip:hover {
  background: var(--bg-subtle);
  border-color: var(--border-strong);
  color: var(--text-main);
}
.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--g-green);
  flex-shrink: 0;
}
.sprawl-health-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  transition: background 0.14s ease, border-color 0.14s ease;
}
.sprawl-health-btn:hover { background: var(--bg-subtle); color: var(--text-main); }
.sprawl-health-btn .sprawl-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.sprawl-health-btn.healthy .sprawl-dot { background: var(--g-green); }
.sprawl-health-btn.warn {
  background: var(--tint-amber-bg);
  border-color: var(--tint-amber-bd);
  color: var(--g-amber);
}
.sprawl-health-btn.warn .sprawl-dot { background: var(--g-amber); }
.sprawl-health-btn.critical {
  background: var(--tint-red-bg);
  border-color: var(--tint-red-bd);
  color: var(--g-red);
}
.sprawl-health-btn.critical .sprawl-dot { background: var(--g-red); }

.iap-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 500;
  background: var(--tint-green-bg);
  border: 1px solid var(--tint-green-bd);
  color: var(--g-green);
  white-space: nowrap;
  max-width: 190px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.iap-pill.local {
  background: var(--bg-subtle);
  border-color: transparent;
  color: var(--text-muted);
}

/* ========= Pill Buttons ========= */
.btn, button.btn-action, button.btn-secondary, button.btn-danger, button.btn-ghost, button.btn-cloud {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: 999px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
  transition: background 0.14s ease, border-color 0.14s ease, color 0.14s ease, box-shadow 0.14s ease;
}
button:disabled { opacity: 0.42; cursor: not-allowed; }
button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible, summary:focus-visible {
  outline: 2px solid var(--g-blue);
  outline-offset: 2px;
}

.btn-action {
  background: var(--g-blue);
  color: var(--g-blue-on-fill);
  border: 1px solid transparent;
}
.btn-action:hover:not(:disabled) {
  background: var(--g-blue-hover);
  box-shadow: var(--shadow-xs);
}
.btn-cloud {
  background: var(--g-blue-tonal);
  color: var(--g-blue);
  border: 1px solid var(--g-blue-tonal-bd);
}
.btn-cloud:hover:not(:disabled) {
  background: light-dark(#D2E3FC, rgba(138, 180, 248, 0.24));
}
.btn-secondary {
  background: var(--bg-card);
  color: var(--text-main);
  border: 1px solid var(--border-strong);
}
.btn-secondary:hover:not(:disabled) {
  background: var(--bg-subtle);
  border-color: var(--border-strong);
}
.btn-ghost {
  background: transparent;
  color: var(--text-muted);
  border: 1px solid transparent;
}
.btn-ghost:hover:not(:disabled) {
  background: var(--bg-subtle);
  color: var(--text-main);
}
.btn-danger {
  background: var(--tint-red-bg);
  color: var(--g-red);
  border: 1px solid var(--tint-red-bd);
}
.btn-danger:hover:not(:disabled) {
  filter: brightness(0.95);
}
.btn-sm { padding: 5px 12px; font-size: 12px; }
.btn-xs { padding: 3.5px 9px; font-size: 11px; }

/* ========= Native Popover Menus ========= */
[popover].g-menu {
  margin: 0;
  padding: 6px;
  min-width: 224px;
  max-width: 300px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-card);
  color: var(--text-main);
  box-shadow: var(--shadow-md);
  inset: auto;
}
[popover].g-menu:not(:popover-open):not(.\:popover-open) {
  display: none;
}
[popover].g-menu:is(:popover-open, .\:popover-open) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
@supports not selector(:popover-open) {
  [popover].g-menu {
    position: fixed;
    z-index: 200;
  }
}
.g-menu-section {
  font-size: 10.5px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-dim);
  padding: 6px 10px 4px;
}
.g-menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  text-align: left;
  padding: 8px 10px;
  border-radius: 8px;
  border: none;
  background: transparent;
  color: var(--text-main);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.12s ease;
}
.g-menu-item:hover { background: var(--bg-subtle); }
.g-menu-item.danger { color: var(--g-red); }
.g-menu-item.danger:hover { background: var(--tint-red-bg); }
.g-menu-sub {
  display: block;
  font-size: 11px;
  font-weight: 400;
  color: var(--text-dim);
  margin-top: 1px;
}
.g-menu-sep {
  height: 1px;
  background: var(--border);
  margin: 4px 6px;
}
[popover].g-popover-card {
  margin: 0;
  padding: 12px 14px;
  min-width: 220px;
  max-width: 320px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-card);
  color: var(--text-main);
  box-shadow: var(--shadow-md);
  inset: auto;
}
[popover].g-popover-card:not(:popover-open):not(.\:popover-open) {
  display: none;
}

/* ========= Main Workspace Shell ========= */
.shell {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

/* ========= Collapsible Sidebar ========= */
aside {
  width: var(--sidebar-w);
  flex-shrink: 0;
  background: var(--bg-card);
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  min-height: 0;
  transition: width 0.18s ease, opacity 0.16s ease, border-color 0.16s ease;
}
body.sidebar-collapsed aside {
  width: 0;
  opacity: 0;
  border-right-color: transparent;
  overflow: hidden;
  pointer-events: none;
}
body.studio-active aside {
  width: 244px;
}
body.studio-active.sidebar-collapsed aside {
  width: 0;
}

.sidebar-search-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 12px 12px 8px;
}
.search-wrap {
  position: relative;
  flex: 1;
  min-width: 0;
}
.search-wrap .search-ico {
  position: absolute;
  left: 11px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--text-dim);
  pointer-events: none;
}
.search-wrap input {
  width: 100%;
  height: 36px;
  padding: 0 12px 0 33px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  color: var(--text-main);
  font-family: inherit;
  font-size: 12.5px;
  outline: none;
  transition: background 0.14s ease, border-color 0.14s ease, box-shadow 0.14s ease;
}
.search-wrap input:focus {
  background: var(--bg-card);
  border-color: var(--g-blue);
  box-shadow: 0 0 0 2px var(--g-blue-tonal);
}
.filter-toggle-btn {
  position: relative;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.filter-toggle-btn:hover { background: var(--bg-subtle); color: var(--text-main); }
.filter-toggle-btn.active {
  background: var(--g-blue-tonal);
  border-color: var(--g-blue-tonal-bd);
  color: var(--g-blue);
}
.filter-badge-dot {
  position: absolute;
  top: -2px;
  right: -2px;
  min-width: 15px;
  height: 15px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--g-blue);
  color: var(--g-blue-on-fill);
  font-size: 9.5px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.source-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 0 12px 8px;
}
.source-chip {
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.12s ease, border-color 0.12s ease, color 0.12s ease;
}
.source-chip:hover { background: var(--bg-subtle); color: var(--text-main); }
.source-chip.active {
  background: var(--g-blue-tonal);
  border-color: transparent;
  color: var(--g-blue);
  font-weight: 600;
}

/* Collapsible Filter Drawer */
.subfilter-bar {
  padding: 8px 12px 10px;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
  background: var(--bg-app);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.subfilter-bar.collapsed {
  display: none;
}
.subfilter-row {
  display: flex;
  gap: 6px;
}
.subfilter-select {
  flex: 1;
  min-width: 0;
  padding: 5px 8px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-main);
  font-family: inherit;
  font-size: 11.5px;
  outline: none;
  cursor: pointer;
}
.subfilter-select:focus { border-color: var(--g-blue); }

.trait-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.trait-pill {
  padding: 3px 8px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-muted);
  font-family: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.12s ease, border-color 0.12s ease, color 0.12s ease;
}
.trait-pill:hover { border-color: var(--border-strong); color: var(--text-main); background: var(--bg-subtle); }
.trait-pill.active {
  background: var(--g-blue-tonal);
  border-color: var(--g-blue-tonal-bd);
  color: var(--g-blue);
  font-weight: 600;
}

.filter-count-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 14px;
  font-size: 11px;
  color: var(--text-dim);
  border-bottom: 1px solid var(--border);
}

/* Skill Catalog List */
.skill-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.skill-card {
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  transition: background 0.12s ease, border-color 0.12s ease;
}
.skill-card:hover {
  background: var(--bg-hover);
}
.skill-card.active {
  background: var(--g-blue-tonal);
}
.skill-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.skill-card-title {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, monospace;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: flex;
  align-items: center;
  gap: 6px;
}
.skill-card.active .skill-card-title { color: var(--g-blue); }
.skill-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.skill-status-dot.pass { background: var(--g-green); }
.skill-status-dot.warn { background: var(--g-amber); }
.skill-status-dot.fail { background: var(--g-red); }
.dirty-dot {
  font-family: inherit;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--tint-amber-bg);
  color: var(--g-amber);
}
.skill-card-desc {
  font-size: 11.5px;
  color: var(--text-muted);
  line-height: 1.4;
  margin-top: 3px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.skill-card-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 10.5px;
  color: var(--text-dim);
  flex-wrap: wrap;
}

/* Source & Category Pills */
.src-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10.5px;
  font-weight: 500;
  padding: 1.5px 8px;
  border-radius: 999px;
  white-space: nowrap;
  max-width: 170px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.src-pill.agent_registry { background: var(--tint-blue-bg); color: var(--g-blue); }
.src-pill.skills_store { background: var(--tint-purple-bg); color: var(--g-purple); }
.src-pill.local { background: var(--bg-subtle); color: var(--text-muted); }
.src-pill.upload { background: var(--tint-amber-bg); color: var(--g-amber); }
.src-pill.github { background: var(--tint-cyan-bg); color: var(--g-cyan); }

.cat-pill {
  display: inline-flex;
  align-items: center;
  font-size: 10.5px;
  font-weight: 500;
  padding: 1.5px 7px;
  border-radius: 999px;
  background: var(--bg-subtle);
  color: var(--text-muted);
  white-space: nowrap;
}

/* Badges */
.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.badge.pass { background: var(--tint-green-bg); color: var(--g-green); }
.badge.warn { background: var(--tint-amber-bg); color: var(--g-amber); }
.badge.fail { background: var(--tint-red-bg); color: var(--g-red); }
.badge.info { background: var(--tint-blue-bg); color: var(--g-blue); }
.badge.purple { background: var(--tint-purple-bg); color: var(--g-purple); }
.badge.cyan { background: var(--tint-cyan-bg); color: var(--g-cyan); }
.badge.indigo { background: var(--tint-indigo-bg); color: var(--g-indigo); }
.badge.neutral { background: var(--bg-subtle); color: var(--text-muted); }
.badge.critical { background: var(--tint-red-bg); color: var(--g-red); }
.badge.high { background: var(--tint-amber-bg); color: var(--g-amber); }
.badge.medium { background: var(--tint-blue-bg); color: var(--g-blue); }
.badge.deprecated {
  background: var(--bg-subtle);
  color: var(--text-dim);
  text-decoration: line-through;
}

/* ========= Main Content Area ========= */
main {
  flex: 1;
  overflow-y: auto;
  padding: 16px 24px 28px;
  min-width: 0;
  background: var(--bg-app);
}
.panel {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 18px 20px;
  margin-bottom: 14px;
}

/* Skill Header */
.skill-header {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 14px 20px 0;
  margin-bottom: 14px;
}
.skill-header-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}
.skill-heading {
  margin: 0;
  font-size: 18px;
  font-weight: 500;
  letter-spacing: -0.015em;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.skill-heading code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, monospace;
  font-size: 17px;
  font-weight: 600;
}
.skill-desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-muted);
  line-height: 1.48;
  max-width: 820px;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

/* Metadata & Metrics Disclosure */
details.meta-disclosure {
  margin-top: 8px;
}
details.meta-disclosure > summary {
  list-style: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--text-dim);
  cursor: pointer;
  padding: 3px 0;
  user-select: none;
}
details.meta-disclosure > summary::-webkit-details-marker { display: none; }
details.meta-disclosure > summary:hover { color: var(--text-main); }
details.meta-disclosure > summary .chev {
  display: inline-block;
  transition: transform 0.16s ease;
}
details.meta-disclosure[open] > summary .chev {
  transform: rotate(90deg);
}
.meta-disclosure-body {
  padding: 10px 0 4px;
}
.header-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
}
.urn-chip {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10.5px;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--bg-subtle);
  color: var(--text-muted);
  max-width: 380px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.metrics-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--bg-app);
  border: 1px solid var(--border);
}
.metric-cell {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 2px 14px 2px 0;
  margin-right: 14px;
  border-right: 1px solid var(--border);
}
.metric-cell:last-child {
  border-right: none;
  margin-right: 0;
  padding-right: 0;
}
.metric-lbl {
  font-size: 10.5px;
  font-weight: 500;
  color: var(--text-dim);
}
.metric-val {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-main);
  font-variant-numeric: tabular-nums;
}
.metric-val.ok { color: var(--g-green); }
.metric-val.bad { color: var(--g-red); }

/* Underlined Accessible Single-Row Scrolling Tabs */
@property --fade-start {
  syntax: "<length>";
  inherits: false;
  initial-value: 0px;
}
@property --fade-end {
  syntax: "<length>";
  inherits: false;
  initial-value: 0px;
}
@keyframes reveal-fade-start {
  to { --fade-start: var(--fade-size); }
}
@keyframes hide-fade-end {
  from { --fade-end: var(--fade-size); }
}

.tabs, .skillops-subtabs {
  display: flex;
  gap: 4px;
  margin-top: 10px;
  border-top: 1px solid var(--border);
  padding-top: 2px;
  overflow-x: auto;
  scrollbar-width: none;
  scroll-snap-type: inline proximity;
  --fade-size: 2.25rem;
  --fade-dir: right;
  --fade-start-pos: 0;
  --fade-end-pos: 100%;
  scroll-padding-inline: var(--fade-size);
  mask:
    linear-gradient(black, black) no-clip subtract,
    linear-gradient(to var(--fade-dir), black, transparent) var(--fade-start-pos) 0 / var(--fade-start) 100% no-repeat no-clip,
    linear-gradient(to var(--fade-dir), transparent, black) var(--fade-end-pos) 0 / var(--fade-end) 100% no-repeat no-clip;
  animation: reveal-fade-start linear both, hide-fade-end linear both;
  animation-timeline: scroll(self inline);
  animation-range: 0 var(--fade-size), calc(100% - var(--fade-size)) 100%;
  transition: --fade-start 0.2s, --fade-end 0.2s;
}
.tabs::-webkit-scrollbar, .skillops-subtabs::-webkit-scrollbar { display: none; }
.tabs.more-start, .skillops-subtabs.more-start { --fade-start: var(--fade-size); }
.tabs.more-end, .skillops-subtabs.more-end { --fade-end: var(--fade-size); }
.skillops-subtabs {
  margin-top: 0;
  margin-bottom: 14px;
  border-top: none;
  border-bottom: 1px solid var(--border);
}

.tab-btn {
  flex: none;
  scroll-snap-align: start;
  position: relative;
  padding: 10px 14px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: color 0.14s ease, background 0.14s ease;
}
.tab-btn:hover { color: var(--text-main); background: var(--bg-hover); border-radius: 8px 8px 0 0; }
.tab-btn.active,
.tab-btn[aria-selected="true"] {
  color: var(--g-blue);
}
.tab-btn.active::after,
.tab-btn[aria-selected="true"]::after {
  content: "";
  position: absolute;
  inset: auto 0 0;
  border-block-end: 2.5px solid var(--g-blue);
}
.tab-count {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.tab-btn.active .tab-count,
.tab-btn[aria-selected="true"] .tab-count {
  background: var(--g-blue-tonal);
  color: var(--g-blue);
}

/* Segmented Pill Switch */
.seg-switch {
  display: inline-flex;
  background: var(--bg-subtle);
  padding: 3px;
  border-radius: 999px;
}
.seg-switch button {
  padding: 4.5px 12px;
  border-radius: 999px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.12s ease, color 0.12s ease;
}
.seg-switch button.active {
  background: var(--bg-card);
  color: var(--text-main);
  font-weight: 600;
  box-shadow: var(--shadow-xs);
}

/* ========= Flowchart, Studio & Dependency Canvases ========= */
.canvas-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.legend-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  font-size: 12px;
  color: var(--text-muted);
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.legend-swatch {
  width: 10px;
  height: 10px;
  border-radius: 3px;
  flex-shrink: 0;
}
.svg-stage-wrap {
  display: grid;
  grid-template-columns: 1fr 300px;
  gap: 14px;
  align-items: start;
}
@media (max-width: 1040px) {
  .svg-stage-wrap { grid-template-columns: 1fr; }
}
.canvas-shell {
  position: relative;
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
  background-color: var(--bg-canvas);
  background-image: radial-gradient(var(--grid-dot) 1px, transparent 1px);
  background-size: 20px 20px;
}
.svg-canvas-box {
  overflow: auto;
  min-height: 500px;
  max-height: 72vh;
  padding: 52px 18px 28px;
  position: relative;
}
.svg-canvas-box svg {
  display: block;
  margin: 0 auto;
  transform-origin: top left;
}

/* Floating Frosted Zoom HUD (10% - 200%) */
.zoom-hud {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 12;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  background: var(--bg-elevated);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-xs);
}
.zoom-hud-pct {
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  min-width: 36px;
  text-align: center;
  color: var(--text-main);
}
.zoom-preset-btn {
  padding: 3px 7px;
  border-radius: 999px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
}
.zoom-preset-btn:hover { background: var(--bg-subtle); color: var(--text-main); }
.zoom-preset-btn.active { background: var(--g-blue-tonal); color: var(--g-blue); font-weight: 600; }

/* Native Range Slider */
input[type="range"].zoom-slider {
  --slider-track-size: 4px;
  --slider-thumb-size: 14px;
  --slider-track-radius: 999px;
  --slider-thumb-radius: 50%;
  --slider-track-color: light-dark(#DADCE0, #444746);
  --slider-fill-color: var(--g-blue);
  --slider-thumb-color: var(--g-blue);
  --slider-direction: to right;
  --attr-min: 10;
  --attr-max: 200;
  --control-value: 100;
  --slider-progress: calc(progress(var(--control-value), var(--attr-min), var(--attr-max)) * 100%);
  appearance: none;
  inline-size: 88px;
  block-size: 24px;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
@supports not (opacity: progress(1, 0, 100)) {
  input[type="range"].zoom-slider {
    --slider-progress: calc((var(--control-value) - var(--attr-min)) / (var(--attr-max) - var(--attr-min)) * 100%);
  }
}
input[type="range"].zoom-slider::-webkit-slider-runnable-track {
  block-size: var(--slider-track-size);
  border-radius: var(--slider-track-radius);
  background: linear-gradient(
    var(--slider-direction),
    var(--slider-fill-color) var(--slider-progress),
    var(--slider-track-color) var(--slider-progress)
  );
}
input[type="range"].zoom-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  inline-size: var(--slider-thumb-size);
  block-size: var(--slider-thumb-size);
  margin-block-start: calc((var(--slider-track-size) - var(--slider-thumb-size)) / 2);
  border: 2px solid var(--bg-card);
  border-radius: var(--slider-thumb-radius);
  background: var(--slider-thumb-color);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.25);
}
input[type="range"].zoom-slider::-moz-range-track {
  block-size: var(--slider-track-size);
  border-radius: var(--slider-track-radius);
  background: var(--slider-track-color);
}
input[type="range"].zoom-slider::-moz-range-progress {
  block-size: var(--slider-track-size);
  border-radius: var(--slider-track-radius);
  background: var(--slider-fill-color);
}
input[type="range"].zoom-slider::-moz-range-thumb {
  inline-size: var(--slider-thumb-size);
  block-size: var(--slider-thumb-size);
  border: 2px solid var(--bg-card);
  border-radius: var(--slider-thumb-radius);
  background: var(--slider-thumb-color);
}

/* SVG Node & Edge Interactive States */
.flow-node { cursor: pointer; }
.flow-node rect.node-card { transition: stroke-width 0.12s ease, filter 0.12s ease; }
.flow-node:hover rect.node-card { filter: drop-shadow(0 3px 8px rgba(26, 115, 232, 0.18)); }
.flow-node.selected rect.node-card {
  stroke: var(--g-blue) !important;
  stroke-width: 2.5px !important;
  filter: drop-shadow(0 0 0 3px rgba(26, 115, 232, 0.22));
}
.flow-node.sim-active rect.node-card { stroke: var(--g-blue) !important; stroke-width: 2.8px !important; filter: drop-shadow(0 0 8px rgba(26, 115, 232, 0.36)); }
.flow-node.sim-done rect.node-card { stroke: var(--g-green) !important; stroke-width: 2.2px !important; }
.flow-node.sim-blocked rect.node-card { stroke: var(--g-red) !important; stroke-width: 2.8px !important; }
.flow-node.cycle-err rect.node-card { stroke: var(--g-red) !important; stroke-width: 2.8px !important; stroke-dasharray: 5 3; }
.phase-band {
  fill: light-dark(rgba(232, 234, 237, 0.45), rgba(40, 41, 42, 0.48));
  stroke: var(--border);
  stroke-dasharray: 4 4;
}

/* Dependency Graph Focus */
.dep-node { cursor: pointer; transition: opacity 0.16s ease; }
.dep-edge { transition: opacity 0.16s ease, stroke-width 0.16s ease; }
.dep-svg.has-focus .dep-node:not(.focus-hit) { opacity: 0.2; }
.dep-svg.has-focus .dep-edge:not(.focus-hit) { opacity: 0.08; }
.dep-svg.has-focus .dep-edge.focus-hit { stroke-width: 2.5px; }
.dep-node.focus-center rect.dep-card {
  stroke: var(--g-blue) !important;
  stroke-width: 2.5px !important;
  filter: drop-shadow(0 3px 10px rgba(26, 115, 232, 0.24));
}
.dep-cluster-box {
  fill: light-dark(rgba(241, 243, 244, 0.65), rgba(30, 31, 32, 0.55));
  stroke: var(--border);
  stroke-dasharray: 5 4;
}

/* Mermaid Split */
.mermaid-split {
  display: grid;
  grid-template-columns: 1.08fr 0.92fr;
  gap: 14px;
  align-items: start;
}
@media (max-width: 1120px) { .mermaid-split { grid-template-columns: 1fr; } }
.mermaid-error-box {
  background: var(--tint-red-bg);
  border: 1px solid var(--tint-red-bd);
  color: var(--g-red);
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 12px;
  font-weight: 500;
  margin-bottom: 10px;
}

/* Inspector Card */
.inspector-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px 16px;
  position: sticky;
  top: 0;
}
.inspector-card h3 {
  margin: 0 0 8px;
  font-size: 13.5px;
  font-weight: 600;
}

/* Simulation Banner */
.sim-banner {
  background: var(--tint-blue-bg);
  border: 1px solid var(--tint-blue-bd);
  border-radius: 12px;
  padding: 10px 14px;
  margin-bottom: 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.sim-banner.hitl-pause { background: var(--tint-amber-bg); border-color: var(--tint-amber-bd); }
.sim-banner.complete { background: var(--tint-green-bg); border-color: var(--tint-green-bd); }
.sim-banner.rejected { background: var(--tint-red-bg); border-color: var(--tint-red-bd); }
.sim-banner-text { font-size: 12.5px; line-height: 1.45; flex: 1; min-width: 220px; }
.sim-actions { display: flex; gap: 7px; flex-wrap: wrap; }

/* Studio 3-Pane Editor */
.studio-layout {
  display: grid;
  grid-template-columns: 228px 1fr 304px;
  gap: 14px;
  align-items: start;
}
@media (max-width: 1240px) { .studio-layout { grid-template-columns: 210px 1fr; } }
.studio-pane {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
  max-height: 74vh;
  overflow-y: auto;
}
.studio-pane h3 {
  margin: 0 0 10px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-dim);
}
.palette-grid { display: grid; grid-template-columns: 1fr; gap: 5px; }
.palette-btn {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  text-align: left;
  padding: 7px 10px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-main);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.12s ease, background 0.12s ease;
}
.palette-btn:hover { border-color: var(--g-blue); background: var(--g-blue-tonal); color: var(--g-blue); }
.palette-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

/* Forms & Validation */
.field { margin-bottom: 12px; }
.field label {
  display: block;
  font-size: 12px;
  font-weight: 500;
  margin-bottom: 5px;
  color: var(--text-main);
}
.field .hint {
  display: block;
  font-size: 11px;
  color: var(--text-dim);
  margin-bottom: 5px;
  line-height: 1.4;
}
.field input[type="text"],
.field input[type="url"],
.field input[type="number"],
.field input[type="search"],
.field input[type="date"],
.field select,
.field textarea {
  width: 100%;
  padding: 8px 11px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-main);
  font-size: 12.5px;
  font-family: inherit;
  outline: none;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}
.field textarea { resize: vertical; min-height: 72px; }
.field input:focus, .field select:focus, .field textarea:focus {
  border-color: var(--g-blue);
  box-shadow: 0 0 0 2px var(--g-blue-tonal);
}
.field input:not(input[type="range"]):is(:user-invalid, .user-invalid-fallback),
.field textarea:is(:user-invalid, .user-invalid-fallback) {
  border-color: var(--g-red);
  background: var(--tint-red-bg);
}
.error-msg {
  display: none;
  margin-top: 4px;
  font-size: 11px;
  color: var(--g-red);
  font-weight: 500;
}
.field:has(:is(:user-invalid, .user-invalid-fallback)) .error-msg { display: block; }
input[type="file"]::file-selector-button {
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-main);
  font-family: inherit;
  font-weight: 500;
  font-size: 12px;
  margin-right: 10px;
  cursor: pointer;
}
input[type="file"]::file-selector-button:hover {
  background: var(--bg-subtle);
}

/* Edge List & Preset Chips */
.edge-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 9px;
  border-radius: 8px;
  background: var(--bg-app);
  border: 1px solid var(--border);
  margin-bottom: 5px;
  font-size: 11px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.preset-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.preset-btn {
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-muted);
  cursor: pointer;
}
.preset-btn:hover { border-color: var(--g-blue); color: var(--g-blue); background: var(--g-blue-tonal); }

/* Code Blocks, Compliance & Waves */
.code-box {
  background: light-dark(#F8F9FA, #131314);
  color: var(--text-main);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, monospace;
  font-size: 12px;
  line-height: 1.55;
  overflow: auto;
  max-height: 520px;
  white-space: pre;
}
.compliance-list { display: flex; flex-direction: column; gap: 6px; }
.compliance-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 13px;
  border-radius: 10px;
  background: var(--bg-app);
  border: 1px solid var(--border);
  font-size: 12.5px;
}
.wave-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(195px, 1fr));
  gap: 10px;
}
.wave-card {
  background: var(--bg-app);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 11px 13px;
}
.wave-card-title {
  font-size: 11px;
  font-weight: 600;
  color: var(--g-blue);
  text-transform: uppercase;
  margin-bottom: 7px;
  letter-spacing: 0.04em;
}

/* Native Modal Dialogs */
dialog {
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 0;
  max-width: 720px;
  width: calc(100vw - 32px);
  box-shadow: var(--shadow-lg);
  background: var(--bg-card);
  color: var(--text-main);
}
dialog:modal { overscroll-behavior: contain; }
dialog::backdrop {
  background-color: rgba(32, 33, 36, 0.45);
  backdrop-filter: blur(3px);
  overflow: hidden;
  overscroll-behavior: contain;
}
.dlg-head {
  padding: 18px 22px 14px;
  border-bottom: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.dlg-head h1 { margin: 0; font-size: 17px; font-weight: 500; letter-spacing: -0.01em; }
.dlg-close {
  border: none;
  background: transparent;
  border-radius: 50%;
  width: 32px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: var(--text-muted);
}
.dlg-close:hover { background: var(--bg-subtle); color: var(--text-main); }
.dlg-body { padding: 18px 22px; max-height: 76vh; overflow-y: auto; }
.dlg-foot {
  padding: 12px 22px;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
}

.discover-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--bg-app);
  border: 1px solid var(--border);
  margin-bottom: 14px;
  font-size: 12px;
  color: var(--text-muted);
}
.discover-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

/* Connector Hub Tabs & Store Cards */
.conn-tabs {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--border);
}
.conn-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 12px;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}
.conn-tab:hover { color: var(--text-main); }
.conn-tab.active {
  border-bottom-color: var(--g-blue);
  color: var(--g-blue);
  font-weight: 600;
}
.conn-panel { display: none; }
.conn-panel.active { display: block; }
.form-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.form-grid-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; }
@media (max-width: 640px) { .form-grid-2, .form-grid-3 { grid-template-columns: 1fr; } }

.store-card-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-bottom: 14px;
}
@media (max-width: 640px) { .store-card-grid { grid-template-columns: 1fr; } }
.store-card, .template-card {
  padding: 12px 14px;
  border: 1.5px solid var(--border);
  border-radius: 12px;
  cursor: pointer;
  background: var(--bg-card);
  transition: border-color 0.14s ease, background 0.14s ease;
}
.store-card:hover, .template-card:hover { border-color: var(--g-blue); background: var(--bg-app); }
.store-card.selected, .template-card.selected {
  border-color: var(--g-blue);
  background: var(--g-blue-tonal);
}
.store-card strong, .template-card strong { display: block; font-size: 12.5px; font-weight: 600; color: var(--text-main); }
.store-card p, .template-card p { margin: 4px 0 0; font-size: 11.5px; color: var(--text-muted); line-height: 1.4; }
.template-grid { display: grid; grid-template-columns: 1fr; gap: 8px; margin-top: 7px; }

.dropzone {
  border: 1.5px dashed var(--border-strong);
  border-radius: 14px;
  padding: 24px 16px;
  text-align: center;
  background: var(--bg-app);
  transition: border-color 0.15s ease, background 0.15s ease;
  cursor: pointer;
  margin-bottom: 14px;
}
.dropzone.dragover { border-color: var(--g-blue); background: var(--g-blue-tonal); }
.dropzone-title { font-size: 13.5px; font-weight: 500; color: var(--text-main); margin-top: 8px; }
.dropzone-sub { font-size: 12px; color: var(--text-dim); margin-top: 4px; }

/* Global Window Drag-and-Drop Overlay */
.global-drop-overlay {
  position: fixed;
  inset: 0;
  z-index: 999;
  background: rgba(32, 33, 36, 0.56);
  backdrop-filter: blur(4px);
  display: none;
  align-items: center;
  justify-content: center;
}
.global-drop-overlay.visible { display: flex; }
.global-drop-box {
  background: var(--bg-card);
  border: 2px dashed var(--g-blue);
  border-radius: 24px;
  padding: 36px 52px;
  text-align: center;
  box-shadow: var(--shadow-lg);
}
.global-drop-box h2 { margin: 12px 0 6px; font-size: 18px; font-weight: 500; }
.global-drop-box p { margin: 0; font-size: 13px; color: var(--text-muted); }

/* Toast Notifications */
.toast-stack {
  position: fixed;
  bottom: 20px;
  right: 22px;
  z-index: 1200;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 420px;
}
.toast {
  padding: 11px 16px;
  border-radius: 12px;
  font-size: 12.5px;
  font-weight: 500;
  box-shadow: var(--shadow-md);
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-main);
  line-height: 1.4;
}
.toast.ok { border-color: var(--tint-green-bd); background: var(--tint-green-bg); color: var(--g-green); }
.toast.err { border-color: var(--tint-red-bd); background: var(--tint-red-bg); color: var(--g-red); }
.toast.warn { border-color: var(--tint-amber-bd); background: var(--tint-amber-bg); color: var(--g-amber); }
.toast.info { border-color: var(--tint-blue-bd); background: var(--tint-blue-bg); color: var(--g-blue); }

.empty-state { text-align: center; padding: 56px 24px; color: var(--text-muted); }
.empty-state h2 { color: var(--text-main); font-weight: 500; margin: 0 0 8px; }

/* ========= Governance & Skill Sprawl Center ========= */
.sprawl-hero {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  padding: 16px 20px;
  border-radius: 14px;
  background: var(--bg-app);
  border: 1px solid var(--border);
  margin-bottom: 14px;
}
.sprawl-gauge-wrap { display: flex; align-items: center; gap: 16px; }
.sprawl-gauge-meta h3 { margin: 0 0 4px; font-size: 15px; font-weight: 500; color: var(--text-main); }
.sprawl-gauge-meta p { margin: 0; font-size: 12.5px; color: var(--text-muted); line-height: 1.45; max-width: 420px; }
.sprawl-actions-bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }

.sprawl-kpi-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
@media (max-width: 1120px) { .sprawl-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 640px) { .sprawl-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.sprawl-kpi {
  text-align: left;
  padding: 12px 14px;
  border-radius: 14px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  cursor: pointer;
  font-family: inherit;
  transition: border-color 0.14s ease, background 0.14s ease;
}
.sprawl-kpi:hover { border-color: var(--g-blue); background: var(--bg-app); }
.sprawl-kpi.active { border-color: var(--g-blue); background: var(--g-blue-tonal); }
.sprawl-kpi-lbl {
  display: block;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
  margin-bottom: 4px;
}
.sprawl-kpi-val {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 22px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--text-main);
}
.sprawl-kpi-val.ok { color: var(--g-green); }
.sprawl-kpi-val.warn { color: var(--g-amber); }
.sprawl-kpi-val.bad { color: var(--g-red); }
.sprawl-kpi-sub { display: block; margin-top: 3px; font-size: 11px; color: var(--text-dim); }

details.policy-disclosure {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-app);
  margin-bottom: 14px;
}
details.policy-disclosure > summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 14px;
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}
details.policy-disclosure > summary::-webkit-details-marker { display: none; }
.sprawl-policy-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 10px 14px 12px;
  border-top: 1px solid var(--border);
  font-size: 12px;
}
.sprawl-policy-bar label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-muted);
  font-weight: 500;
}
.sprawl-policy-bar input[type="text"],
.sprawl-policy-bar input[type="number"],
.sprawl-policy-bar select {
  padding: 5px 9px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-main);
  font-family: inherit;
  font-size: 12px;
}

/* Prompt Routing Simulator */
.routing-sim-box {
  padding: 16px 18px;
  border-radius: 14px;
  border: 1px solid var(--border);
  background: var(--bg-app);
  margin-bottom: 16px;
}
.routing-sim-form { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.routing-sim-form input[type="search"] {
  flex: 1 1 280px;
  padding: 8px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--bg-card);
  color: var(--text-main);
  font-family: inherit;
  font-size: 13px;
}
.routing-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.routing-status-banner {
  margin-top: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 12.5px;
  font-weight: 500;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.routing-status-banner.clear { background: var(--tint-green-bg); border: 1px solid var(--tint-green-bd); color: var(--g-green); }
.routing-status-banner.collision { background: var(--tint-red-bg); border: 1px solid var(--tint-red-bd); color: var(--g-red); }
.routing-status-banner.weak { background: var(--tint-amber-bg); border: 1px solid var(--tint-amber-bd); color: var(--g-amber); }
.routing-bars { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
.routing-bar-row {
  display: grid;
  grid-template-columns: minmax(150px, 230px) 1fr auto;
  gap: 10px;
  align-items: center;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--bg-card);
  border: 1px solid var(--border);
  font-size: 12px;
}
@media (max-width: 640px) { .routing-bar-row { grid-template-columns: 1fr; gap: 5px; } }
.routing-bar-track { height: 8px; border-radius: 999px; background: var(--bg-subtle); overflow: hidden; }
.routing-bar-fill { height: 100%; border-radius: 999px; background: var(--g-blue); transition: width 0.2s ease; }
.routing-bar-fill.collision { background: var(--g-red); }
.routing-bar-fill.winner { background: var(--g-green); }

/* Accordion Cards */
.sprawl-accordion { display: flex; flex-direction: column; gap: 10px; }
details.sprawl-details {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-card);
}
details.sprawl-details > summary {
  list-style: none;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 12px 14px;
  cursor: pointer;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-main);
  border-radius: 12px;
}
details.sprawl-details > summary::-webkit-details-marker { display: none; }
details.sprawl-details > summary:hover { background: var(--bg-hover); }
details.sprawl-details > summary::before {
  content: "";
  inline-size: 1em;
  block-size: 1em;
  flex-shrink: 0;
  background-color: var(--text-dim);
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath fill='black' d='M3.2 5.2a.75.75 0 0 1 1.06 0L8 8.94l3.74-3.74a.75.75 0 1 1 1.06 1.06l-4.27 4.27a.75.75 0 0 1-1.06 0L3.2 6.26a.75.75 0 0 1 0-1.06Z'/%3E%3C/svg%3E") no-repeat center / contain;
  rotate: -90deg;
}
details.sprawl-details[open] > summary::before { rotate: 0deg; }
@media (prefers-reduced-motion: no-preference) {
  details.sprawl-details > summary::before { transition: rotate 0.2s ease; }
}
details.sprawl-details::details-content {
  interpolate-size: allow-keywords;
  overflow: clip;
  contain: layout;
}
details.sprawl-details:not([open])::details-content { block-size: 0; }
@media (prefers-reduced-motion: no-preference) {
  details.sprawl-details::details-content {
    transition: block-size, content-visibility, display;
    transition-duration: 0.22s;
    transition-timing-function: ease-in-out;
    transition-behavior: allow-discrete;
  }
}
.sprawl-details-body {
  padding: 12px 14px 14px;
  border-top: 1px solid var(--border);
}
.sprawl-card-actions { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 10px; }
.sprawl-chip-row { display: flex; flex-wrap: wrap; gap: 6px; }

.diff-preview {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--bg-app);
  border: 1px solid var(--border);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
  line-height: 1.48;
  overflow-x: auto;
  max-height: 220px;
}
.diff-line-add { color: var(--g-green); display: block; }
.diff-line-del { color: var(--g-red); display: block; }
.diff-line-hdr { color: var(--g-blue); font-weight: 600; display: block; }
.diff-line-ctx { color: var(--text-muted); display: block; }

/* Responsive Governance Tables */
.sprawl-table-wrap {
  overflow: auto;
  max-inline-size: 100%;
  max-block-size: min(480px, 68vh);
  container-type: inline-size;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-card);
}
.sprawl-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12.5px;
  text-align: left;
}
.sprawl-table caption {
  text-align: left;
  padding: 10px 14px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  background: var(--bg-app);
  border-bottom: 1px solid var(--border);
}
.sprawl-table thead { position: sticky; inset-block-start: 0; z-index: 2; }
.sprawl-table thead th {
  padding: 10px 12px;
  background: var(--bg-app);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
.sprawl-table tbody th, .sprawl-table tbody td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  vertical-align: middle;
}
.sprawl-table tbody th {
  position: sticky;
  inset-inline-start: 0;
  z-index: 1;
  background: var(--bg-card);
  font-weight: 600;
  color: var(--text-main);
  white-space: nowrap;
}
.sprawl-table tbody tr:hover th, .sprawl-table tbody tr:hover td { background: var(--bg-hover); }
@container (width < 640px) {
  .sprawl-table, .sprawl-table thead, .sprawl-table tbody, .sprawl-table tr, .sprawl-table th, .sprawl-table td { display: block; }
  .sprawl-table thead { display: none; }
  .sprawl-table tbody tr { margin: 10px; border: 1px solid var(--border-strong); border-radius: 12px; overflow: hidden; }
  .sprawl-table tbody th { position: sticky; inset-block-start: 0; z-index: 2; background: var(--bg-subtle); border-bottom: 1px solid var(--border); }
  .sprawl-table tbody td { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
  .sprawl-table tbody td:nth-child(2)::before { content: var(--col-2, "Detail") ": "; font-weight: 600; color: var(--text-dim); }
  .sprawl-table tbody td:nth-child(3)::before { content: var(--col-3, "Info") ": "; font-weight: 600; color: var(--text-dim); }
  .sprawl-table tbody td:nth-child(4)::before { content: var(--col-4, "Status") ": "; font-weight: 600; color: var(--text-dim); }
  .sprawl-table tbody td:nth-child(5)::before { content: var(--col-5, "Safety") ": "; font-weight: 600; color: var(--text-dim); }
  .sprawl-table tbody td:nth-child(6)::before { content: var(--col-6, "Action") ": "; font-weight: 600; color: var(--text-dim); }
}

/* ========= SkillOps Workbench & Multi-File Bundle Editor ========= */
.skillops-section { display: flex; flex-direction: column; gap: 12px; }
.skillops-panel-inner { display: flex; flex-direction: column; gap: 12px; }
.skillops-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}
.skillops-h3 { margin: 0 0 4px; font-size: 14.5px; font-weight: 600; color: var(--text-main); }
.skillops-sub { margin: 0; font-size: 12.5px; color: var(--text-muted); line-height: 1.45; }
.skillops-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
}
.skillops-kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}
.skillops-kpi {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.skillops-kpi-lbl {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-dim);
}
.skillops-kpi-val {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-main);
  font-variant-numeric: tabular-nums;
}

.bundle-editor-grid {
  display: grid;
  grid-template-columns: minmax(210px, 260px) minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
.bundle-sidebar {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.bundle-sidebar-head {
  padding: 10px 12px;
  font-size: 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-app);
}
.bundle-file-list {
  display: flex;
  flex-direction: column;
  max-height: 240px;
  overflow-y: auto;
}
.bundle-file-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border: none;
  border-bottom: 1px solid var(--border);
  background: transparent;
  color: var(--text-main);
  font-family: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.bundle-file-item:hover { background: var(--bg-hover); }
.bundle-file-item.active {
  background: var(--g-blue-tonal);
  color: var(--g-blue);
  font-weight: 600;
}
.bundle-file-name { display: inline-flex; align-items: center; gap: 6px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bundle-file-sz { font-size: 10.5px; color: var(--text-dim); flex-shrink: 0; font-variant-numeric: tabular-nums; }
.bundle-add-box { padding: 10px 12px; background: var(--bg-app); }
.bundle-add-lbl { display: block; font-size: 11px; font-weight: 600; color: var(--text-muted); margin-bottom: 6px; }
.bundle-editor-pane {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
}
.bundle-editor-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.budget-bar {
  margin-top: 5px;
  height: 6px;
  border-radius: 999px;
  background: var(--bg-subtle);
  overflow: hidden;
  min-width: 110px;
}
.budget-bar > span { display: block; height: 100%; border-radius: 999px; }

.pack-check-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.pack-check-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 12px;
  background: var(--bg-app);
  cursor: pointer;
}

/* Responsive Accessible Tables (Sticky Headers + Container Query Stacked Cards) */
.skillops-table-wrap {
  overflow: auto;
  max-inline-size: 100%;
  max-block-size: min(500px, 75vh);
  container-type: inline-size;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
}
.skillops-table-wrap:focus-visible {
  outline: 2px solid var(--g-blue);
  outline-offset: 2px;
}
.skillops-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12.5px;
  text-align: left;
}
.skillops-table caption {
  text-align: left;
  padding: 10px 14px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  background: var(--bg-app);
  border-bottom: 1px solid var(--border);
}
.skillops-table thead {
  position: sticky;
  inset-block-start: 0;
  z-index: 2;
}
.skillops-table thead th {
  padding: 10px 12px;
  background: var(--bg-app);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
.skillops-table tbody th,
.skillops-table tbody td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  vertical-align: middle;
}
.skillops-table tbody th {
  position: sticky;
  inset-inline-start: 0;
  z-index: 1;
  background: var(--bg-card);
  font-weight: 600;
  color: var(--text-main);
  white-space: nowrap;
}
.skillops-table tbody tr:hover th,
.skillops-table tbody tr:hover td {
  background: var(--bg-hover);
}
@container (width < 600px) {
  .skillops-table,
  .skillops-table thead,
  .skillops-table tbody,
  .skillops-table tr,
  .skillops-table th,
  .skillops-table td {
    display: block;
  }
  .skillops-table thead {
    display: none;
  }
  .skillops-table tbody tr {
    margin: 10px;
    border: 1px solid var(--border-strong);
    border-radius: 12px;
    overflow: hidden;
  }
  .skillops-table tbody th {
    position: sticky;
    inset-block-start: 0;
    z-index: 2;
    background: var(--bg-subtle);
    border-bottom: 1px solid var(--border);
    white-space: normal;
  }
  .skillops-table tbody td {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .skillops-table tbody td[data-label]::before {
    content: attr(data-label) ": ";
    font-weight: 600;
    color: var(--text-dim);
  }
}

@media (max-width: 820px) {
  header.topbar { padding: 0 10px; }
  .status-chip, .iap-pill { display: none; }
  main { padding: 12px; }
  .bundle-editor-grid { grid-template-columns: 1fr; }
}
"""
