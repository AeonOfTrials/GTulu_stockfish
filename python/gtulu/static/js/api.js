const CARDS = [];
for (const s of ['A', 'S', 'P']) for (let b = 1; b <= 5; b++) CARDS.push(s + b);
const RUNES = ['AL', 'GL', 'DI', 'HE', 'BE', 'EX', 'RE'];
const RUNE_NAMES = { AL: 'Alter', GL: 'Gleam', DI: 'Dim', HE: 'Herald', BE: 'Beckon', EX: 'Expand', RE: 'Recast' };

const DEFAULT_ICONS = {
  app_logo: '✦',
  menu_live: '▶',
  menu_train: '⚙',
  menu_ana: '📊',
  menu_db: '🗄',
  back: '←',
  reload: '↻',
  wallpaper: '🖼',
  changelog: '📜',
  antares: '🔴',
  scutum: '🔵',
  pleiades: '🟡',
  rune_alter: '🔀',
  rune_gleam: '☀',
  rune_dim: '🌙',
  rune_herald: '📯',
  rune_beckon: '🧲',
  rune_expand: '✧',
  rune_recast: '♻',
  stat_turn: '⏳',
  stat_em: '💠',
  stat_e2: '⚡',
  stat_dmg: '⚔',
  stat_buff: '📈',
  stat_tentacle: '🐙',
  stat_forbidden: '☄',
  undo: '↩',
  save: '💾',
  load: '📂',
  analyze: '🧠',
  stop: '⏹',
  play_move: '▶',
  database: '🗄',
};

const SET_ICON_KEY = { A: 'antares', S: 'scutum', P: 'pleiades' };
const RUNE_ICON_KEY = {
  AL: 'rune_alter', GL: 'rune_gleam', DI: 'rune_dim',
  HE: 'rune_herald', BE: 'rune_beckon', EX: 'rune_expand', RE: 'rune_recast',
};

let customIcons = {};
let customIconsDir = 'assets/icons';
let currentView = 'hub';
let bgFiles = [], bgIdx = -1, bgActiveSlot = 0, bgDirPath = '', bgTimerHandle = null;
let bgRenderEnabled = (localStorage.getItem('gtulu_bg_render') !== '0');
let versionInfoCache = null;

function iconHtml(key, extraClass = '') {
  const url = customIcons[key];
  if (url) {
    return `<img class="ui-icon ${esc(extraClass)}" src="${esc(url)}" alt="" />`;
  }
  const fb = DEFAULT_ICONS[key] || '';
  return fb ? `<span class="ui-emoji ${extraClass}">${fb}</span>` : '';
}

function actionIconHtml(actStr) {
  if (actStr.startsWith('PLAY ')) {
    const code = actStr.slice(5).trim();
    return iconHtml(SET_ICON_KEY[code[0]] || '');
  }
  if (actStr.startsWith('RUNE ')) {
    const code = actStr.slice(5).replace('(0)', '').trim();
    return iconHtml(RUNE_ICON_KEY[code] || '');
  }
  return '';
}

function applyStaticIcons() {
  document.querySelectorAll('[data-icon]').forEach(el => {
    const key = el.getAttribute('data-icon');
    el.innerHTML = iconHtml(key);
  });
  if (customIcons.app_logo) {
    const fav = document.getElementById('faviconLink');
    if (fav) fav.href = customIcons.app_logo;
  }
}

async function api(url, body = null) {
  const opts = body !== null
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : {};
  let res;
  try {
    res = await fetch(url, opts);
  } catch (e) {
    throw new Error('Cannot reach the GTulu server - is it still running?');
  }
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    if (res.ok) throw new Error('The server sent an unreadable response.');
  }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status} ${res.statusText})`);
  return data;
}

async function initIcons() {
  try {
    const info = await api('/api/icons');
    customIcons = info.icons || {};
    customIconsDir = info.dir || 'assets/icons';
    applyStaticIcons();
    if (window.liveView) window.liveView.rerender();       // the Preact components draw icons too
  } catch (e) {}
}

function applyBgRenderState() {
  const a = document.getElementById('bgA');
  const b = document.getElementById('bgB');
  const scrim = document.querySelector('.bg-scrim');
  if (a) a.style.display = bgRenderEnabled ? 'block' : 'none';
  if (b) b.style.display = bgRenderEnabled ? 'block' : 'none';
  if (scrim) scrim.style.backdropFilter = bgRenderEnabled ? '' : 'none';

  const label = bgRenderEnabled ? 'BG: On' : 'BG: Off';
  const hdrBtn = document.getElementById('bgRenderToggleBtn');
  const trBtn = document.getElementById('trBgToggleBtn');
  if (hdrBtn) hdrBtn.textContent = label;
  if (trBtn) trBtn.textContent = label;
}

function toggleBackgroundRender() {
  bgRenderEnabled = !bgRenderEnabled;
  localStorage.setItem('gtulu_bg_render', bgRenderEnabled ? '1' : '0');
  applyBgRenderState();
  if (bgRenderEnabled) {
    const savedSec = localStorage.getItem('gtulu_bg_sec') || '45';
    setBgTimer(savedSec);
    if (bgIdx < 0 && bgFiles.length > 0) nextBackground(true);
  } else if (bgTimerHandle) {
    clearInterval(bgTimerHandle);
    bgTimerHandle = null;
  }
}

async function initBackgrounds() {
  try {
    const info = await api('/api/backgrounds');
    bgFiles = info.files || [];
    bgDirPath = info.dir || 'assets/backgrounds';
    applyBgRenderState();
    if (bgFiles.length > 0) {
      document.getElementById('bgNextBtn').style.display = 'inline-block';
      document.getElementById('bgTimerWrap').style.display = 'inline-flex';
      const savedSec = localStorage.getItem('gtulu_bg_sec') || '45';
      document.getElementById('bgTimerSelect').value = savedSec;
      if (bgRenderEnabled) {
        if (bgIdx < 0 || bgIdx >= bgFiles.length) nextBackground(true);
        setBgTimer(savedSec);
      }
    }
  } catch (e) {
  }
}

function setBgTimer(secStr) {
  localStorage.setItem('gtulu_bg_sec', String(secStr));
  if (bgTimerHandle) {
    clearInterval(bgTimerHandle);
    bgTimerHandle = null;
  }
  const sec = parseInt(secStr, 10);
  if (bgRenderEnabled && sec > 0 && bgFiles.length > 1) {
    bgTimerHandle = setInterval(() => nextBackground(true), sec * 1000);
  }
}

function showBgIndex(idx) {
  if (!bgFiles.length) return;
  bgIdx = ((idx % bgFiles.length) + bgFiles.length) % bgFiles.length;
  const url = bgFiles[bgIdx];
  const loader = new Image();
  loader.onload = () => {
    const elShow = document.getElementById(bgActiveSlot === 0 ? 'bgA' : 'bgB');
    const elHide = document.getElementById(bgActiveSlot === 0 ? 'bgB' : 'bgA');
    elShow.style.backgroundImage = `url("${url}")`;
    elShow.style.opacity = '1';
    elHide.style.opacity = '0';
    bgActiveSlot = 1 - bgActiveSlot;
  };
  loader.src = url;
}

function nextBackground(randomPick = true) {
  if (!bgFiles.length) return;
  if (!bgRenderEnabled) return;
  if (bgFiles.length === 1) {
    showBgIndex(0);
    return;
  }
  if (randomPick) {
    let pick = Math.floor(Math.random() * bgFiles.length);
    if (pick === bgIdx) pick = (bgIdx + 1 + Math.floor(Math.random() * (bgFiles.length - 1))) % bgFiles.length;
    showBgIndex(pick);
  } else {
    showBgIndex(bgIdx + 1);
  }
}

const VIEW_TITLES = {
  live: 'Live Play Advisor',
  train: 'Offline Training & Replay',
  ana: 'Visual Analyzer',
  db: 'Database Management',
  assets: 'Assets Manager',
  changelog: 'Changelog & Build Info',
  readme: 'Disclaimers, Scope & Documentation',
};

function switchView(v) {
  currentView = v;
  closeSpoiler();
  const insp = document.getElementById('dbRowInspector');
  if (insp && v !== 'db') insp.style.display = 'none';

  const isHub = (v === 'hub');
  document.body.classList.toggle('in-workspace', !isHub);
  document.getElementById('workspaceBar').style.display = isHub ? 'none' : 'flex';
  if (!isHub) {
    document.getElementById('workspaceTitle').textContent = VIEW_TITLES[v] || v;
  }

  for (const k of ['hub', 'live', 'train', 'ana', 'db', 'assets', 'changelog', 'readme']) {
    const cap = k[0].toUpperCase() + k.slice(1);
    const el = document.getElementById('view' + cap);
    if (!el) continue;
    if (k === 'hub') el.style.display = isHub ? 'flex' : 'none';
    else if (k === 'live') el.style.display = (v === 'live') ? 'grid' : 'none';
    else el.style.display = (v === k) ? 'block' : 'none';
  }

  if (v === 'hub') loadHubSummary();
  if (window.liveView) { if (v === 'live') window.liveView.activate(); else window.liveView.deactivate(); }
  if (v === 'train') { initDeadlineInput(); pollTrainingStatus(); }
  if (v === 'ana') loadAnalytics();
  if (v === 'db') loadDbInventory();
  if (v === 'assets') loadAssetsStudio();
  if (v === 'changelog') renderChangelogPage();
}

function escapeHtml(str) {
  return esc(str);   // escapes & < > " ' (ui.js)
}

function inlineMd(text) {
  let s = escapeHtml(text);
  s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  // `s` is already escaped, so label/href cannot contain raw quotes or angle brackets.
  s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_m, label, href) => {
    const h = href.trim();
    if (/^https?:\/\//i.test(h)) {
      return `<a href="${h}" target="_blank" rel="noopener noreferrer">${label}</a>`;
    }
    if (/^[\w./-]+$/.test(h)) {                       // repo-relative document: opened by the built-in viewer
      const doc = (h === 'docs/' || h === 'docs') ? 'docs/01_Architecture.md' : h;
      return `<a href="#doc" data-doc="${doc}">${label}</a>`;
    }
    return `${label} (${h})`;                          // javascript:, data:, odd characters -> plain text
  });
  return s;
}

function renderHighlightItem(h) {
  if (typeof h === 'string') {
    return `<li>${inlineMd(h)}</li>`;
  }
  const subs = (h.sub && h.sub.length)
      ? `<ul>${h.sub.map(s => `<li>${inlineMd(s)}</li>`).join('')}</ul>`
      : '';
  return `<li>${inlineMd(h.text || '')}${subs}</li>`;
}

function renderMarkdown(md) {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  let html = '';
  let inCode = false, codeBuf = [];
  let inUl = false, inOl = false;
  let tableBuf = [];

  const flushLists = () => {
    if (inUl) { html += '</ul>'; inUl = false; }
    if (inOl) { html += '</ol>'; inOl = false; }
  };
  const flushTable = () => {
    if (!tableBuf.length) return;
    const rows = tableBuf.map(r => r.split('|').slice(1, -1).map(c => c.trim()));
    html += '<table class="md-table"><thead><tr>' + rows[0].map(h => `<th>${inlineMd(h)}</th>`).join('') + '</tr></thead><tbody>';
    for (let i = 2; i < rows.length; i++) {
      html += '<tr>' + rows[i].map(c => `<td>${inlineMd(c)}</td>`).join('') + '</tr>';
    }
    html += '</tbody></table>';
    tableBuf = [];
  };

  for (const line of lines) {
    if (line.trim().startsWith('```')) {
      flushLists();
      flushTable();
      if (!inCode) { inCode = true; codeBuf = []; }
      else {
        html += `<pre class="md-pre"><code>${escapeHtml(codeBuf.join('\n'))}</code></pre>`;
        inCode = false;
      }
      continue;
    }
    if (inCode) { codeBuf.push(line); continue; }

    if (line.trim().startsWith('|') && line.trim().endsWith('|')) {
      flushLists();
      tableBuf.push(line.trim());
      continue;
    }
    flushTable();

    const t = line.trim();
    if (!t) { flushLists(); continue; }
    if (t === '---' || t === '***') { flushLists(); html += '<hr />'; continue; }
    if (t.startsWith('### ')) { flushLists(); html += `<h3>${inlineMd(t.slice(4))}</h3>`; continue; }
    if (t.startsWith('## '))  { flushLists(); html += `<h2>${inlineMd(t.slice(3))}</h2>`; continue; }
    if (t.startsWith('# '))   { flushLists(); html += `<h1>${inlineMd(t.slice(2))}</h1>`; continue; }

    const ulMatch = line.match(/^\s*[-*]\s+(.*)$/);
    if (ulMatch) {
      if (inOl) { html += '</ol>'; inOl = false; }
      if (!inUl) { html += '<ul>'; inUl = true; }
      html += `<li>${inlineMd(ulMatch[1])}</li>`;
      continue;
    }
    const olMatch = line.match(/^\s*\d+\.\s+(.*)$/);
    if (olMatch) {
      if (inUl) { html += '</ul>'; inUl = false; }
      if (!inOl) { html += '<ol>'; inOl = true; }
      html += `<li>${inlineMd(olMatch[1])}</li>`;
      continue;
    }
    flushLists();
    html += `<p>${inlineMd(t)}</p>`;
  }
  flushLists();
  flushTable();
  return html;
}

async function openDocViewer(docPath = 'README.md') {
  switchView('readme');
  document.getElementById('docFileName').textContent = docPath;
  document.getElementById('docBackReadmeBtn').style.display = (docPath !== 'README.md') ? 'inline-block' : 'none';
  document.getElementById('readmeContent').innerHTML = 'Loading...';
  try {
    const res = await api(`/api/doc?path=${encodeURIComponent(docPath)}`);
    if (docPath === 'LICENSE') {
      document.getElementById('readmeContent').innerHTML = `<pre class="md-pre">${escapeHtml(res.content)}</pre>`;
    } else {
      document.getElementById('readmeContent').innerHTML = renderMarkdown(res.content);
    }
  } catch (e) {
    document.getElementById('readmeContent').textContent = `Could not load ${docPath}: ${e.message}`;
  }
}

async function loadHubSummary() {
  try {
    const [ana, ps, tr, st, ver] = await Promise.all([
      api('/api/analytics'),
      api('/api/presets'),
      api('/api/train/status'),
      api('/api/state'),
      api('/api/version'),
    ]);
    versionInfoCache = ver;
    const c = ana.counts;
    const turns = c.trained_turns.map((on, i) => (on ? `T${i + 1}` : '·')).join('');
    document.getElementById('modelBadge').textContent = st.model_loaded ? 'ValueNet Active' : 'Analytical Mode';
    document.getElementById('metaLeft').textContent =
      `GTulu-Stockfish • ${st.model_loaded ? 'ValueNet [' + turns + ']' : 'Analytical Mode'}` +
      (tr.running ? ' • Training Active' : '');
    document.getElementById('metaMid').textContent =
      `v${ver.version} • Built ${ver.compile_date} ${ver.compile_time} • ▸ Changelog`;
    document.getElementById('metaRight').textContent =
      `DB: ${c.cached_states.toLocaleString()} cached | ${c.bellman_samples_total.toLocaleString()} samples | ${c.db_size_kb} KB`;

    const latest = (ver.changelog && ver.changelog[0]) || null;
    if (latest) {
      document.getElementById('spoilerTitle').textContent = `v${latest.version} — ${latest.title} (${latest.date})`;
      document.getElementById('spoilerList').innerHTML = latest.highlights.slice(0, 3).map(h => renderHighlightItem(h)).join('');
    }

    presetsCache = ps.presets || [];
    renderPresets();
  } catch (e) {}
}

function toggleSpoiler(ev) {
  ev.stopPropagation();
  const box = document.getElementById('changelogSpoiler');
  box.style.display = (box.style.display === 'block') ? 'none' : 'block';
}
function closeSpoiler() {
  const box = document.getElementById('changelogSpoiler');
  if (box) box.style.display = 'none';
}
document.addEventListener('click', (ev) => {
  const docLink = ev.target.closest && ev.target.closest('a[data-doc]');
  if (docLink) {
    ev.preventDefault();
    openDocViewer(docLink.dataset.doc);
    return;
  }
  const pop = document.getElementById('changelogSpoiler');
  const trigger = document.getElementById('metaMid');
  if (pop && pop.style.display === 'block' && !pop.contains(ev.target) && ev.target !== trigger) {
    pop.style.display = 'none';
  }
});

async function renderChangelogPage() {
  const ver = versionInfoCache || await api('/api/version');
  versionInfoCache = ver;
  const entries = ver.changelog || [];
  document.getElementById('changelogBuildMeta').textContent =
    `Version v${ver.version} • C++ Engine Compiled: ${ver.compile_date} ${ver.compile_time}`;
  document.getElementById('changelogBody').innerHTML = entries.map((entry, listIdx) => {
    const chronoIdx = entries.length - 1 - listIdx;
    return `
      <div class="changelog-entry" data-cidx="${chronoIdx}" onclick="focusRoadmapIndex(${chronoIdx})">
        <h4>v${esc(entry.version)} — ${esc(entry.title)} <span style="color:var(--muted);font-weight:400;font-size:11px">(${esc(entry.date)})</span></h4>
        <ul>${entry.highlights.map(h => renderHighlightItem(h)).join('')}</ul>
      </div>
    `;
  }).join('');
  if (typeof renderRoadmap3D === 'function') {
    renderRoadmap3D(entries);
  }
}

async function reloadModel() {
  const res = await api('/api/reload_model', {});
  if (currentView === 'live' && window.liveView) await window.liveView.refresh();
  else if (currentView === 'hub') await loadHubSummary();
  toast(res.model_loaded ? 'Reloaded value_model.bin.' : 'No value_model.bin found yet - run the offline trainer first.',
        res.model_loaded ? 'ok' : 'info');
}

// Global floating viewport-clamped tooltip for all [data-tip] (?) icons
let _activeTipEl = null;

function _positionGlobalTip(ev, tip) {
  const pad = 12;
  const x = Math.min(window.innerWidth - tip.offsetWidth - pad, ev.clientX + 14);
  const y = Math.min(window.innerHeight - tip.offsetHeight - pad, ev.clientY + 14);
  tip.style.left = Math.max(8, x) + 'px';
  tip.style.top = Math.max(8, y) + 'px';
}

document.addEventListener('mouseover', (ev) => {
  const el = ev.target.closest('[data-tip]');
  if (!el) return;
  const tip = document.getElementById('anaTooltip');
  if (!tip) return;
  _activeTipEl = el;
  tip.innerHTML = `<div style="font-size:12px;line-height:1.45;color:#e6edf3">${escapeHtml(el.getAttribute('data-tip') || '')}</div>`;
  tip.style.display = 'block';
  _positionGlobalTip(ev, tip);
});

document.addEventListener('mousemove', (ev) => {
  if (!_activeTipEl) return;
  const tip = document.getElementById('anaTooltip');
  if (tip && tip.style.display === 'block') _positionGlobalTip(ev, tip);
});

document.addEventListener('mouseout', (ev) => {
  if (!_activeTipEl) return;
  const leaving = ev.target.closest('[data-tip]');
  if (leaving === _activeTipEl && !leaving.contains(ev.relatedTarget)) {
    _activeTipEl = null;
    const tip = document.getElementById('anaTooltip');
    if (tip) tip.style.display = 'none';
  }
});

document.addEventListener('DOMContentLoaded', () => {
  applyBgRenderState();
  initIcons();
  initBackgrounds();
  switchView('hub');
});