let snap = null;
let presetsCache = [];
let pollTimer = null;
let pollSeq = 0;          // newest request wins: replies from older requests are dropped
let boardVersion = -1;     // state_version of the board that is currently drawn
let rankKey = '';          // what the ranking table currently shows
let needAst = 0, needRune = 0, selAst = [], selRunes = [], alterChoices = [];
let lastShownError = null;
let forceFormSync = false;     // set after loading a save: replace even the fields the user edited
const DISTINCT_RUNE_PHASES = ['awaiting_recast', 'awaiting_expand', 'awaiting_herald'];
const AST_OVERFLOW_PHASES = ['awaiting_turn_draw', 'awaiting_recast', 'awaiting_beckon'];
const RUNE_OVERFLOW_PHASES = ['awaiting_turn_draw', 'awaiting_recast', 'awaiting_expand'];

function cardCls(c) { return 'btn-' + c[0]; }

async function loadPresets() {
  try {
    const ps = await api('/api/presets');
    presetsCache = ps.presets || [];
    renderPresets();
  } catch (e) {}
}

function renderPresets() {
  const hubBox = document.getElementById('hubPresets');
  if (hubBox) {
    hubBox.replaceChildren(...presetsCache.map((p, idx) => {
      const pill = document.createElement('span');
      pill.className = 'hub-pill';
      pill.innerHTML = iconHtml('play_move');                       // trusted markup (icon)
      pill.append(` ${p.name} (${p.initial_em} EM${p.has_e2 ? ' • E2' : ''})`);   // text node: names render literally
      pill.addEventListener('click', () => loadPresetAndPlay(idx));
      return pill;
    }));
  }
  const sel = document.getElementById('presetSelect');
  if (sel) {
    sel.replaceChildren(new Option('-- Loadouts --', ''), ...presetsCache.map((p, idx) => new Option(p.name, String(idx))));
  }
}

function applyPresetObj(p) {
  byId('cfgEm').value = p.initial_em;
  byId('cfgMirror').checked = !!p.has_mirror;
  byId('cfgE2').checked = !!p.has_e2;
  byId('cfgTent').value = p.base_tentacle_dmg;
  byId('cfgTentPct').value = Number(((p.tentacle_dmg_bonus_pct || 0) * 100).toFixed(6));
  byId('cfgAtk').value = p.atk;
  byId('cfgDef').value = p.def_stat;
  writeCfgField('cfgMode', p.mode || 'dmg');
  writeCfgField('cfgHorizon', String(p.horizon_turns || 6));
  CFG_FIELDS.forEach(id => cfgDirty.add(id));        // a loadout is an edit until a new combat applies it
  applyMirrorLock();
  updateCfgBadge();
}

async function loadPresetAndPlay(idx) {
  const p = presetsCache[idx];
  if (!p) return;
  switchView('live');
  applyPresetObj(p);
  await startNewCombat();
}

function applySelectedPreset() {
  const idx = document.getElementById('presetSelect').value;
  if (idx !== '') applyPresetObj(presetsCache[parseInt(idx, 10)]);
}

async function saveCurrentAsPreset() {
  const name = await promptModal({
    title: 'Save loadout',
    message: 'Name for the current setup. Saving under an existing name replaces that loadout.',
    label: 'Loadout name',
    placeholder: 'e.g. Mirror 65 + tentacle team',
    confirmText: 'Save',
  });
  if (name === null) return;
  const clean = name.trim();
  if (!clean) { toast('Enter a name for the loadout.', 'error'); return; }
  const res = await api('/api/presets/save', {
    name: clean,
    initial_em: parseInt(document.getElementById('cfgEm').value || '0', 10),
    has_mirror: document.getElementById('cfgMirror').checked,
    has_e2: document.getElementById('cfgE2').checked,
    base_tentacle_dmg: parseFloat(document.getElementById('cfgTent').value || '0'),
    tentacle_dmg_bonus_pct: parseFloat(document.getElementById('cfgTentPct').value || '0') / 100.0,
    atk: parseFloat(document.getElementById('cfgAtk').value || '194'),
    def_stat: parseFloat(document.getElementById('cfgDef').value || '108'),
    mode: document.getElementById('cfgMode').value,
    horizon_turns: parseInt(document.getElementById('cfgHorizon').value || '6', 10),
  });
  presetsCache = res.presets;
  renderPresets();
  toast(`Saved loadout "${clean}".`, 'ok');
}

// Polling: one request at a time, only while a search runs and the tab is visible.
// The board is redrawn only when the server's state_version changes, so buttons are never swapped out under the mouse.
function applySnapshot(s) {
  snap = s;
  if (s.state_version !== boardVersion) {
    boardVersion = s.state_version;
    renderBoard(s);
  }
  renderEngine(s);
}

function schedulePoll() {
  clearTimeout(pollTimer);
  pollTimer = null;
  if (snap && snap.searching && !document.hidden) pollTimer = setTimeout(pollOnce, 250);
}

async function pollOnce() {
  clearTimeout(pollTimer);
  pollTimer = null;
  const mine = ++pollSeq;
  let s;
  try {
    s = await api('/api/state');
  } catch (e) {
    toast(e.message, 'error');
    return;
  }
  if (mine !== pollSeq) return;                  // a newer request has already been issued
  applySnapshot(s);
  schedulePoll();
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) {                         // a timer that is already scheduled must not fire while hidden
    clearTimeout(pollTimer);
    pollTimer = null;
  } else if (snap && snap.searching) {
    pollOnce();
  }
});

async function refresh(autoTrigger = true) {
  await pollOnce();
  if (autoTrigger && snap && document.getElementById('autoAnalyze').checked
      && snap.phase === 'ready' && !snap.searching && snap.analysis === null) {
    await startAnalyze(false);
  }
}

function renderDeckTracker(st) {
  const td = Math.max(0, st.total_draw);
  document.getElementById('drawCount').textContent = td;
  document.getElementById('discCount').textContent = st.total_discard;
  document.getElementById('reshuffleBadge').style.display = (td < 4) ? 'inline-block' : 'none';

  let sumA = 0, sumS = 0, sumP = 0;
  const bril = [0, 0, 0, 0, 0];
  for (let b = 1; b <= 5; b++) {
    const cA = st.draw_hist['A' + b], cS = st.draw_hist['S' + b], cP = st.draw_hist['P' + b];
    sumA += cA; sumS += cS; sumP += cP;
    bril[b - 1] = cA + cS + cP;
  }
  const denom = Math.max(1, td);
  const pA = (sumA / denom * 100), pS = (sumS / denom * 100), pP = (sumP / denom * 100);
  document.getElementById('barA').style.width = pA + '%';
  document.getElementById('barS').style.width = pS + '%';
  document.getElementById('barP').style.width = pP + '%';
  document.getElementById('setLegend').innerHTML =
    `<span style="color:#ffb3b3">${iconHtml('antares')} Antares: <b>${sumA}</b> (${pA.toFixed(0)}%)</span>` +
    `<span style="color:#b6d8ff">${iconHtml('scutum')} Scutum: <b>${sumS}</b> (${pS.toFixed(0)}%)</span>` +
    `<span style="color:#fde68a">${iconHtml('pleiades')} Pleiades: <b>${sumP}</b> (${pP.toFixed(0)}%)</span>`;

  const rom = ['I', 'II', 'III', 'IV', 'V'];
  document.getElementById('brilPills').innerHTML = bril.map((v, idx) => `<div class="bril-pill"><b>${rom[idx]}</b>: ${v}</div>`).join('');

  let html = '';
  for (const s of ['A', 'S', 'P']) {
    for (let b = 1; b <= 5; b++) {
      const code = s + b;
      const d = st.draw_hist[code], disc = st.discard_hist[code];
      const hand = (st.hand_hist && st.hand_hist[code]) || 0, orb = (st.orbit_hist && st.orbit_hist[code]) || 0;
      const pct = td > 0 ? (d / td * 100).toFixed(1) : '0.0';
      const subParts = [];
      if (disc > 0) subParts.push(`D:${disc}`);
      if (hand > 0) subParts.push(`H:${hand}`);
      if (orb > 0) subParts.push(`O:${orb}`);
      html += `<div class="tcell set-${s}${d === 0 ? ' empty' : ''}">` +
              `<div class="lbl">${code}</div><div class="cnt">${d}</div>` +
              `<div class="pct">${pct}%</div><div class="sub">${subParts.join(' ') || '&nbsp;'}</div></div>`;
    }
  }
  document.getElementById('deckGrid').innerHTML = html;
}

// Board = everything that only changes when the game state changes.
function renderBoard(s) {
  const st = s.state, maxT = s.horizon_turns || 6;
  syncFormFromSession(s, forceFormSync);
  forceFormSync = false;
  renderCfgPill(s);
  document.getElementById('undoBtn').disabled = !s.can_undo;
  document.getElementById('stTurn').textContent = `${Math.min(maxT, st.turn)} / ${maxT}`;
  document.getElementById('stEm').textContent = `${st.etched_memory} / ${st.max_etched_memory}`;
  document.getElementById('stE2').textContent = !st.has_e2 ? 'Off' : (st.e2_used_this_turn ? 'Spent' : (st.e2_armed ? 'ARMED (-2)' : `${st.asterisms_played_this_turn} / 2`));
  document.getElementById('stTot').textContent = `${Math.round(snap.totals.total_dmg).toLocaleString()} / ${snap.totals.total_hits}`;
  document.getElementById('stBuff').textContent = `+${st.stars_surge_buff_pct.toFixed(0)}%`;
  document.getElementById('stTent').textContent = st.scaled_tentacle_dmg.toFixed(1);
  document.getElementById('stForb').textContent = snap.totals.forbidden_count;

  const obox = document.getElementById('orbitBox');
  obox.innerHTML = '';
  for (let i = 0; i < 3; i++) {
    const c = st.orbit[i];
    const div = document.createElement('div');
    div.className = 'slot' + (c ? ` filled-${c[0]}` : '');
    div.innerHTML = c
      ? `<div style="font-size:18px;font-weight:700">${iconHtml(SET_ICON_KEY[c[0]])} ${c}</div><div style="font-size:11px">Slot ${i + 1} (${i + 1}x)</div>`
      : `<div style="color:var(--muted)">Slot ${i + 1} (${i + 1}x)</div>`;
    obox.appendChild(div);
  }
  renderDeckTracker(st);

  document.getElementById('combatLog').innerHTML = snap.turn_log.slice().reverse().map(
    x => `<div>T${esc(x.turn)}: <b>${esc(x.event)}</b>${x.dmg ? ` — ${Math.round(x.dmg).toLocaleString()} DMG` : ''}${x.hits ? ` (${x.hits} hits)` : ''}</div>`
  ).join('');

  document.getElementById('readyPanel').style.display = (snap.phase === 'ready') ? 'block' : 'none';
  document.getElementById('finishedPanel').style.display = (snap.phase === 'finished') ? 'block' : 'none';
  document.getElementById('inputPanel').style.display = (!['ready', 'finished'].includes(snap.phase)) ? 'block' : 'none';

  if (snap.phase === 'ready') {
    document.getElementById('handAstBox').innerHTML = st.hand_asterisms.map(
      c => `<button class="${cardCls(c)}" data-action="PLAY ${esc(c)}">${iconHtml(SET_ICON_KEY[c[0]])} ${esc(c)}</button>`
    ).join('');
    document.getElementById('handRuneBox').innerHTML = st.hand_runes.map(
      r => `<button class="btn-R" ${r.cost_tier === 5 && !r.affordable ? 'disabled' : ''} data-action="${esc(r.cost_tier === 0 ? 'RUNE ' + r.code + '(0)' : 'RUNE ' + r.code)}">${iconHtml(RUNE_ICON_KEY[r.code])} ${esc(RUNE_NAMES[r.code])} (${r.effective_cost})</button>`
    ).join('');
  } else if (snap.phase !== 'finished') {
    setupInputPanel();
  } else {
    document.getElementById('finalSummary').textContent =
      `${maxT}-Turn Total DMG: ${Math.round(snap.totals.total_dmg).toLocaleString()} | Total Hits: ${snap.totals.total_hits} | 15-Hit Forbidden Pursuits: ${snap.totals.forbidden_count}`;
  }
}

// Engine panel = cheap, runs on every poll; the ranking table is rebuilt only when its content changed.
function renderEngine(s) {
  document.getElementById('modelBadge').textContent = s.model_loaded ? 'ValueNet Active' : 'Analytical Mode';
  const badge = document.getElementById('phaseBadge');
  badge.textContent = s.searching ? 'Thinking...' : s.phase;
  badge.className = 'badge' + (s.searching ? ' live' : '');
  if (s.last_error && s.last_error !== lastShownError) {
    lastShownError = s.last_error;
    toast('Search failed: ' + s.last_error, 'error');
  } else if (!s.last_error) {
    lastShownError = null;
  }
  renderAnalysis();
}

function setupInputPanel() {
  if (!snap) return;
  const p = snap.phase;
  document.getElementById('alterContainer').style.display = 'none';
  document.getElementById('heraldRankBox').innerHTML = '';
  if (p === 'awaiting_turn_draw') { needAst = 4; needRune = 2; document.getElementById('inputTitle').textContent = `Turn ${snap.state.turn} Draw (4 Asterisms + 2 Runes)`; }
  else if (p === 'awaiting_recast') { needAst = 4; needRune = 2; document.getElementById('inputTitle').textContent = `Recast (+${snap.pending_meta.aftershock_em || 0} Aftershock EM) -> 4 Asterisms + 2 Distinct Runes`; }
  else if (p === 'awaiting_beckon') { needAst = 2; needRune = 0; document.getElementById('inputTitle').textContent = 'Beckon -> Select 2 Drawn Asterisms'; }
  else if (p === 'awaiting_expand') { needAst = 0; needRune = 3; document.getElementById('inputTitle').textContent = 'Expand -> Select 3 Distinct Runes'; }
  else if (p === 'awaiting_herald') { needAst = 0; needRune = 3; document.getElementById('inputTitle').textContent = 'Herald -> Select 3 Offered Runes'; }
  else if (p === 'awaiting_alter') {
    needAst = 0; needRune = 0;
    document.getElementById('inputTitle').textContent = 'Alter -> Choose New Set for Each Hand Card';
    const box = document.getElementById('alterContainer'); box.style.display = 'block';
    const src = snap.pending_meta.source_cards || [];
    if (alterChoices.length !== src.length) alterChoices = src.map(c => (c[0] === 'A' ? 'S' : 'A') + c[1]);
    box.innerHTML = src.map((c, idx) => {
      const opts = ['A', 'S', 'P'].filter(s => s !== c[0]).map(s => s + c[1]);
      return `<div class="row" style="margin-bottom:6px"><span>${iconHtml(SET_ICON_KEY[c[0]])} ${c} →</span>` +
        opts.map(o => `<button class="${alterChoices[idx] === o ? cardCls(o) : ''}" onclick="alterChoices[${idx}]='${o}';setupInputPanel()">${iconHtml(SET_ICON_KEY[o[0]])} ${o}</button>`).join('') + `</div>`;
    }).join('');
  }

  const allowAstOverflow = AST_OVERFLOW_PHASES.includes(p);
  const allowRuneOverflow = RUNE_OVERFLOW_PHASES.includes(p);
  const astOver = allowAstOverflow && selAst.length > needAst;
  const runeOver = allowRuneOverflow && selRunes.length > needRune;

  document.getElementById('cardPickerSection').style.display = needAst > 0 ? 'block' : 'none';
  document.getElementById('runePickerSection').style.display = needRune > 0 ? 'block' : 'none';

  const astNeedEl = document.getElementById('astNeed');
  astNeedEl.textContent = astOver
      ? `${selAst.length}/${needAst} (+${selAst.length - needAst} overflow)`
      : `${selAst.length}/${needAst}`;
  astNeedEl.classList.toggle('over-deal', astOver);

  const runeNeedEl = document.getElementById('runeNeed');
  runeNeedEl.textContent = runeOver
      ? `${selRunes.length}/${needRune} (+${selRunes.length - needRune} overflow)`
      : `${selRunes.length}/${needRune}`;
  runeNeedEl.classList.toggle('over-deal', runeOver);

  document.getElementById('astTray').innerHTML = selAst.map((c, i) => {
    const base = c.startsWith('+') ? c.slice(1) : c;
    const cls = (i >= needAst ? 'overflow ' : '') + cardCls(base);
    return `<span class="chip ${esc(cls)}" onclick="selAst.splice(${i},1);setupInputPanel()">${iconHtml(SET_ICON_KEY[base[0]])} ${esc(c)} ×</span>`;
  }).join('');

  document.getElementById('runeTray').innerHTML = selRunes.map((r, i) => {
    const base = r.replace(/\(0\)$/, '');
    const cls = (i >= needRune ? 'overflow ' : '') + 'btn-R';
    return `<span class="chip ${esc(cls)}" onclick="selRunes.splice(${i},1);setupInputPanel()">${iconHtml(RUNE_ICON_KEY[base])} ${esc(r)} ×</span>`;
  }).join('');

  // Only offer what can actually be drawn: copies left in the draw pile (plus the discard pile when this draw reshuffles).
  const stP = snap.state;
  const deckSelAst = selAst.filter(c => !c.startsWith('+'));
  const reshuffle = needAst > 0 && Math.max(needAst, deckSelAst.length + 1) > stP.total_draw && stP.total_discard > 0 && needAst > stP.total_draw;
  const reshuffleExact = needAst > 0 && (needAst > stP.total_draw || deckSelAst.length >= stP.total_draw);
  const left = {};
  for (const c of CARDS) left[c] = (stP.draw_hist[c] || 0) + (reshuffleExact ? (stP.discard_hist[c] || 0) : 0);
  for (const c of deckSelAst) if (c in left) left[c] -= 1;

  const hintsAst = [];
  if (needAst > 0 && needAst > stP.total_draw) {
    hintsAst.push(`Only ${stP.total_draw} card(s) left in the draw pile: enter those first, the rest comes from the reshuffled discard pile.`);
  }
  if (astOver) {
    hintsAst.push(`Over standard deal (+${selAst.length - needAst} Asterism — drawn from pile; prefix +Card in text to conjure).`);
  }
  document.getElementById('astHint').textContent = hintsAst.join(' ');

  document.getElementById('astButtons').innerHTML = CARDS.map(c => {
    const n = left[c];
    const capBlocked = !allowAstOverflow && selAst.length >= needAst;
    const off = capBlocked || n <= 0;
    return `<button class="${cardCls(c)}" ${off ? 'disabled' : ''} title="${n} left" onclick="selAst.push('${c}');setupInputPanel()">${iconHtml(SET_ICON_KEY[c[0]])} ${c}<small class="left">×${n}</small></button>`;
  }).join('');

  const distinct = DISTINCT_RUNE_PHASES.includes(p);          // Herald / Expand / Recast base runes are distinct
  const baseRunes = selRunes.map(r => r.replace(/\(0\)$/, ''));
  const hintsRune = [];
  if (distinct) hintsRune.push('These runes are all different - each one can be picked once.');
  if (runeOver) hintsRune.push(`Over standard deal (+${selRunes.length - needRune} Rune). Shift-click a rune for 0-cost.`);
  document.getElementById('runeHint').textContent = hintsRune.join(' ');

  document.getElementById('runeButtons').innerHTML = RUNES.map(r => {
    const capBlocked = !allowRuneOverflow && selRunes.length >= needRune;
    const distinctBlocked = distinct && (!allowRuneOverflow || selRunes.length < needRune) && baseRunes.includes(r);
    const off = capBlocked || distinctBlocked;
    return `<button class="btn-R" data-rune="${r}" ${off ? 'disabled' : ''}>${iconHtml(RUNE_ICON_KEY[r])} ${r} (${RUNE_NAMES[r]})</button>`;
  }).join('');
}

function clearPending() { selAst = []; selRunes = []; alterChoices = []; document.getElementById('quickText').value = ''; setupInputPanel(); }

async function submitPending() {
  try {
    const qt = document.getElementById('quickText').value.trim();
    if (qt) {
      if (qt.includes('|')) {
        const [l, r] = qt.split('|');
        selAst = l.trim().split(/\s+/).filter(Boolean).map(x => x.toUpperCase());
        selRunes = r.trim().split(/\s+/).filter(Boolean).map(x => x.toUpperCase());
      } else if (needAst > 0) selAst = qt.split(/\s+/).filter(Boolean).map(x => x.toUpperCase());
      else selRunes = qt.split(/\s+/).filter(Boolean).map(x => x.toUpperCase());
    }
    const p = snap.phase;
    if (p === 'awaiting_turn_draw') await api('/api/draw_turn', {cards: selAst, runes: selRunes});
    else if (p === 'awaiting_recast') await api('/api/resolve_recast', {cards: selAst, runes: selRunes});
    else if (p === 'awaiting_beckon') await api('/api/resolve_beckon', { cards: selAst });
    else if (p === 'awaiting_expand') await api('/api/resolve_expand', { runes: selRunes });
    else if (p === 'awaiting_alter') await api('/api/resolve_alter', { cards: alterChoices });
    else if (p === 'awaiting_herald') {
      const res = await api('/api/rank_herald', { options: selRunes });
      document.getElementById('heraldRankBox').innerHTML = '<h4>Best Herald Pick:</h4>' +
        res.ranked.map((r, i) => `<button class="btn-R" style="margin-right:6px" onclick="pickHerald('${r.rune}')">${i === 0 ? '★ ' : ''}${iconHtml(RUNE_ICON_KEY[r.rune])} ${r.rune} (${Math.round(r.total_dmg).toLocaleString()} DMG | P15 ${(r.prob_15_hits * 100).toFixed(1)}%)</button>`).join('');
      return;
    }
    clearPending();
    await refresh(true);
  } catch (e) { toast(e.message, 'error'); }
}

async function pickHerald(r) { await api('/api/resolve_herald', { chosen: r }); clearPending(); await refresh(true); }
async function execMove(actionStr) {
  try {
    clearPending();
    await api('/api/play', { action: actionStr });
    await refresh(true);
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function startAnalyze(bypassCache) {
  if (!snap || snap.phase !== 'ready') return;
  const ms = parseInt(document.getElementById('cfgMs').value || '2500', 10);
  const mine = ++pollSeq;                        // supersedes any poll that is still in flight
  const s = await api('/api/analyze_start', { time_limit_ms: ms, bypass_cache: bypassCache });
  if (mine !== pollSeq) return;
  applySnapshot(s);
  schedulePoll();
}

async function cancelSearch() { await api('/api/cancel', {}); }

function renderAnalysis() {
  const a = snap.analysis, tbody = document.getElementById('rankBody');
  document.getElementById('cancelBtn').style.display = snap.searching ? 'inline-block' : 'none';
  document.getElementById('analyzeBtn').disabled = (snap.phase !== 'ready');

  if (!a || !a.ranked) {
    if (rankKey !== 'none') { tbody.innerHTML = ''; rankKey = 'none'; }
    document.getElementById('analysisMeta').textContent = snap.searching ? 'Starting live search...' : (snap.phase === 'ready' ? 'Click Analyze when Ready.' : 'Complete pending input.');
    return;
  }
  let status = '';
  if (a.source === 'offline_cache') {
    status = a.stale ? 'STALE BOOK HIT (v1)' : 'OFFLINE BOOK HIT';
    if (snap.searching) status += ' — continuing live deeper search...';
  } else if (a.source === 'live_scout') {
    status = `Pass ${a.completed_pass} (${a.elapsed_ms}ms) — refining deeper...`;
  } else {
    status = `${a.source === 'book_refined' ? 'Book + ' : ''}Pass ${a.completed_pass}${a.exact_turn_solved ? ' (EXACT)' : ''} | ${a.elapsed_ms}ms | ${(a.nodes_visited || 0).toLocaleString()} nodes`;
  }
  document.getElementById('analysisMeta').textContent = status;

  const key = `${snap.analysis_version}|${snap.phase}`;
  if (key === rankKey) return;                   // same ranking and same button states: leave the DOM alone
  rankKey = key;
  tbody.innerHTML = a.ranked.slice(0, 10).map((r, i) => `
    <tr class="${i === 0 ? 'top-pick' : ''}">
      <td>${i + 1}</td><td><b>${actionIconHtml(r.action)} ${esc(r.action)}</b></td><td>${Math.round(r.total_dmg).toLocaleString()}</td>
      <td>${Math.round(r.turn_dmg).toLocaleString()}</td><td>${r.turn_hits.toFixed(2)}</td>
      <td>${(r.prob_15_hits * 100).toFixed(1)}%</td><td>${r.end_em.toFixed(1)}</td>
      <td><button data-action="${esc(r.action)}" ${snap.phase !== 'ready' ? 'disabled' : ''}>${iconHtml('play_move')} Play</button></td>
    </tr>
  `).join('');
}

function combatInProgress(s) {
  return !!(s && (s.can_undo || s.turn_log.length > 0 || s.state.turn > 1));
}

async function startNewCombat() {
  if (!snap) await pollOnce();                      // know what is running before deciding to replace it
  if (combatInProgress(snap)) {
    const maxT = snap.horizon_turns || 6;
    const ok = await confirmModal({
      title: 'Start a new combat?',
      message: `This discards the current combat (turn ${Math.min(maxT, snap.state.turn)} of ${maxT}, ${snap.totals.total_hits} hits, ` +
               `${Math.round(snap.totals.total_dmg).toLocaleString()} DMG so far). Use Save JSON first if you want to keep it.`,
      confirmText: 'Discard and start new',
      cancelText: 'Keep playing',
      danger: true,
    });
    if (!ok) return;
  }
  clearPending();
  const f = Object.fromEntries(CFG_FIELDS.map(id => [id, readCfgField(id)]));
  await api('/api/new', {
    initial_em: f.cfgEm,
    has_mirror: f.cfgMirror || f.cfgEm > 50,
    has_e2: f.cfgE2,
    base_tentacle_dmg: f.cfgTent,
    tentacle_dmg_bonus_pct: f.cfgTentPct / 100.0,
    atk: f.cfgAtk,
    def_stat: f.cfgDef,
    mode: f.cfgMode,
    horizon_turns: parseInt(f.cfgHorizon, 10),
    time_limit_ms: parseInt(byId('cfgMs').value || '2500', 10),
  });
  cfgDirty.clear();                                 // the running combat now matches the form
  await refresh(false);
}

async function undoAction() { clearPending(); await api('/api/undo', {}); await refresh(false); }
async function exportSave() {
  const res = await fetch('/api/export');
  const blob = new Blob([await res.text()], { type: 'application/json' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `gtulu_t${snap.state.turn}.json`; a.click();
}
async function importSave(file) {
  if (!file) return;
  await api('/api/import', { raw: await file.text() });
  byId('loadFile').value = '';                      // allow loading the same file again
  clearPending();
  forceFormSync = true;                             // the loaded save decides what the form shows
  await refresh(false);
  toast('Save loaded.', 'ok');
}

function onMoveClick(ev) {
  const b = ev.target.closest('button[data-action]');
  if (b && !b.disabled) execMove(b.dataset.action);
}
document.addEventListener('DOMContentLoaded', () => {
  for (const id of ['handAstBox', 'handRuneBox', 'rankBody']) {
    document.getElementById(id).addEventListener('click', onMoveClick);
  }
  document.getElementById('runeButtons').addEventListener('click', ev => {
    const b = ev.target.closest('button[data-rune]');
    if (!b || b.disabled) return;
    const code = ev.shiftKey ? `${b.dataset.rune}(0)` : b.dataset.rune;
    selRunes.push(code);
    setupInputPanel();
  });
});

// ---------------------------------------------------------------------------
// Combat setup form <-> running session (UI-1).
// The form always starts from, and returns to, what the session is really running;
// fields the user has edited are never overwritten by a poll.
// ---------------------------------------------------------------------------
const CFG_FIELDS = ['cfgEm', 'cfgMirror', 'cfgE2', 'cfgTent', 'cfgTentPct', 'cfgAtk', 'cfgDef', 'cfgHorizon', 'cfgMode'];
const CFG_DEFAULTS = { cfgAtk: 194, cfgDef: 108 };
const MODE_LABELS = { dmg: 'Max DMG', hits: 'Max hits', balanced: 'Balanced', turn_burst: 'Turn burst' };
const cfgDirty = new Set();                         // ids of fields edited but not applied yet
const byId = id => document.getElementById(id);

function cfgFromSession(s) {
  return {
    cfgEm: s.cfg.initial_etched_memory,
    cfgMirror: !!s.cfg.has_mirror,
    cfgE2: !!s.cfg.has_e2,
    cfgTent: s.cfg.init_base_tentacle_dmg,
    cfgTentPct: Number(((s.cfg.tentacle_dmg_bonus_pct || 0) * 100).toFixed(6)),
    cfgAtk: s.cfg.atk,
    cfgDef: s.cfg.def_stat,
    cfgHorizon: String(s.horizon_turns),
    cfgMode: s.mode,
  };
}

function readCfgField(id) {
  const e = byId(id);
  if (e.type === 'checkbox') return e.checked;
  if (e.tagName === 'SELECT') return e.value;
  const n = id === 'cfgEm' ? parseInt(e.value, 10) : parseFloat(e.value);
  return Number.isNaN(n) ? (CFG_DEFAULTS[id] ?? 0) : n;
}

function writeCfgField(id, value) {
  const e = byId(id);
  if (e.type === 'checkbox') { e.checked = !!value; return; }
  if (e.tagName === 'SELECT' && ![...e.options].some(o => o.value === String(value))) {
    e.add(new Option(MODE_LABELS[value] || String(value), String(value)));   // e.g. a mode the form does not list
  }
  e.value = String(value);
}

function sameValue(a, b) {
  return (typeof a === 'number' && typeof b === 'number') ? Math.abs(a - b) < 1e-6 : a === b;
}

// More than 50 initial EM only exists with the Mirror (cap 65), so the box is ticked and locked.
function applyMirrorLock() {
  const mirror = byId('cfgMirror');
  const em = parseInt(byId('cfgEm').value || '0', 10);
  if (em > 50) {
    mirror.checked = true;
    mirror.disabled = true;
    mirror.title = 'More than 50 initial EM needs the Mirror (cap 65)';
  } else {
    mirror.disabled = false;
    mirror.title = '';
  }
}

function updateCfgBadge() {
  const badge = byId('cfgDirtyBadge');
  if (!badge) return;
  const want = snap ? cfgFromSession(snap) : null;
  const differs = !!want && CFG_FIELDS.some(id => !sameValue(readCfgField(id), want[id]));
  badge.style.display = differs ? 'block' : 'none';
}

function syncFormFromSession(s, force = false) {
  const want = cfgFromSession(s);
  for (const id of CFG_FIELDS) {
    if (force) cfgDirty.delete(id);
    if (cfgDirty.has(id) && !sameValue(readCfgField(id), want[id])) continue;   // the user is editing this one
    cfgDirty.delete(id);
    writeCfgField(id, want[id]);
  }
  if (force) byId('cfgMs').value = s.time_limit_ms;
  applyMirrorLock();
  updateCfgBadge();
}

// Read-only summary of the combat in progress (the form may already show something else).
function renderCfgPill(s) {
  const c = s.cfg;
  const bits = [`EM ${c.initial_etched_memory}`, c.has_e2 ? 'E2' : 'no E2', c.has_mirror ? 'Mirror (cap 65)' : 'cap 50',
                `${s.horizon_turns}T`, MODE_LABELS[s.mode] || s.mode];
  if (c.atk !== 194 || c.def_stat !== 108) bits.push(`ATK ${c.atk} / DEF ${c.def_stat}`);
  if (c.init_base_tentacle_dmg || c.tentacle_dmg_bonus_pct) {
    bits.push(`Tentacle ${c.init_base_tentacle_dmg} (+${Number((c.tentacle_dmg_bonus_pct * 100).toFixed(2))}%)`);
  }
  const pill = byId('cfgPill');
  pill.textContent = bits.join(' · ');
  pill.title = 'Setup of the combat in progress. Change it in Combat Setup and press Start New Combat.';
}

document.addEventListener('DOMContentLoaded', () => {
  const onEdit = ev => {
    const id = ev.target.id;
    if (id === 'cfgEm' && ev.type === 'change') {
      const v = Math.max(0, Math.min(65, parseInt(ev.target.value, 10) || 0));
      if (String(v) !== ev.target.value) ev.target.value = String(v);
    }
    cfgDirty.add(id);
    if (id === 'cfgEm') applyMirrorLock();
    updateCfgBadge();
  };
  for (const id of CFG_FIELDS) {
    byId(id).addEventListener('input', onEdit);
    byId(id).addEventListener('change', onEdit);
  }
});