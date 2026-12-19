// One store for the Live Advisor: the last server snapshot, the setup form, the pending input, and every
// action that talks to the server. Components only read state (useStore) and call these functions.
import { useEffect, useReducer } from '../../vendor/htm-preact.js';
import { api } from './api.js';

const toast = (message, kind) => window.toast(message, kind);

export const CARDS = [];
for (const s of ['A', 'S', 'P']) for (let b = 1; b <= 5; b++) CARDS.push(s + b);
export const RUNES = ['AL', 'GL', 'DI', 'HE', 'BE', 'EX', 'RE'];
export const RUNE_NAMES = { AL: 'Alter', GL: 'Gleam', DI: 'Dim', HE: 'Herald', BE: 'Beckon', EX: 'Expand', RE: 'Recast' };
export const MODE_LABELS = { dmg: 'Max DMG', hits: 'Max hits', balanced: 'Balanced', turn_burst: 'Turn burst' };
export const CFG_FIELDS = ['cfgEm', 'cfgMirror', 'cfgE2', 'cfgTent', 'cfgTentPct', 'cfgAtk', 'cfgDef', 'cfgHorizon', 'cfgMode'];
const CFG_DEFAULTS = { cfgAtk: 194, cfgDef: 108 };

// phase -> [Asterisms, Runes] the server expects
export const PHASE_NEEDS = {
  awaiting_turn_draw: [4, 2], awaiting_recast: [4, 2], awaiting_beckon: [2, 0],
  awaiting_expand: [0, 3], awaiting_herald: [0, 3], awaiting_alter: [0, 0],
};
export const DISTINCT_RUNE_PHASES = ['awaiting_recast', 'awaiting_expand', 'awaiting_herald'];
export const AST_OVERFLOW_PHASES = ['awaiting_turn_draw', 'awaiting_recast', 'awaiting_beckon'];
export const RUNE_OVERFLOW_PHASES = ['awaiting_turn_draw', 'awaiting_recast', 'awaiting_expand'];

// ------------------------------------------------------------------ state
let state = {
  snap: null,
  presets: [],
  auto: true,
  think: '2500',
  form: { cfgEm: '25', cfgMirror: false, cfgE2: true, cfgTent: '0', cfgTentPct: '0', cfgAtk: '194', cfgDef: '108', cfgHorizon: '6', cfgMode: 'dmg' },
  dirty: {},                                   // form fields edited but not applied yet
  sel: { ast: [], runes: [], alter: [], quick: '' },
  herald: null,                                // ranking of the 3 offered Herald runes
};
const subscribers = new Set();
export const getState = () => state;
export function setState(patch) {
  state = { ...state, ...(typeof patch === 'function' ? patch(state) : patch) };
  subscribers.forEach(f => f());
}
export function useStore() {
  const [, bump] = useReducer(x => x + 1, 0);
  useEffect(() => { subscribers.add(bump); bump(); return () => subscribers.delete(bump); }, []);   // bump: catch up with updates that landed before the subscription
  return state;
}

// ------------------------------------------------------------------ setup form <-> running session
export function cfgFromSnap(s) {
  return {
    cfgEm: String(s.cfg.initial_etched_memory),
    cfgMirror: !!s.cfg.has_mirror,
    cfgE2: !!s.cfg.has_e2,
    cfgTent: String(s.cfg.init_base_tentacle_dmg),
    cfgTentPct: String(Number(((s.cfg.tentacle_dmg_bonus_pct || 0) * 100).toFixed(6))),
    cfgAtk: String(s.cfg.atk),
    cfgDef: String(s.cfg.def_stat),
    cfgHorizon: String(s.horizon_turns),
    cfgMode: s.mode,
  };
}

export function readField(id, value) {          // the value as the combat would use it
  if (typeof value === 'boolean' || id === 'cfgHorizon' || id === 'cfgMode') return value;
  const n = id === 'cfgEm' ? parseInt(value, 10) : parseFloat(value);
  return Number.isNaN(n) ? (CFG_DEFAULTS[id] ?? 0) : n;
}
const same = (a, b) => (typeof a === 'number' && typeof b === 'number') ? Math.abs(a - b) < 1e-6 : a === b;
export const mirrorLocked = form => readField('cfgEm', form.cfgEm) > 50;

export function formDiffers(form, snap) {
  if (!snap) return false;
  const want = cfgFromSnap(snap);
  return CFG_FIELDS.some(id => {
    let mine = readField(id, form[id]);
    if (id === 'cfgMirror') mine = !!form.cfgMirror || mirrorLocked(form);
    return !same(mine, readField(id, want[id]));
  });
}

function syncedForm(st, snap, force) {
  const want = cfgFromSnap(snap);
  const form = { ...st.form };
  const dirty = { ...st.dirty };
  for (const id of CFG_FIELDS) {
    if (force) delete dirty[id];
    if (dirty[id] && !same(readField(id, form[id]), readField(id, want[id]))) continue;   // the user is editing this one
    delete dirty[id];
    form[id] = want[id];
  }
  return force ? { form, dirty, think: String(snap.time_limit_ms) } : { form, dirty };
}

export function setField(id, value) {
  setState(st => {
    const form = { ...st.form, [id]: value };
    if (id === 'cfgEm' && parseInt(value, 10) > 50) form.cfgMirror = true;
    return { form, dirty: { ...st.dirty, [id]: true } };
  });
}
export function clampEm() {
  setState(st => {
    const v = String(Math.max(0, Math.min(65, parseInt(st.form.cfgEm, 10) || 0)));
    return v === st.form.cfgEm ? {} : { form: { ...st.form, cfgEm: v } };
  });
}
export const setThink = value => setState({ think: value });
export const setAuto = value => setState({ auto: value });

export function applyPreset(p) {
  setState({
    form: {
      cfgEm: String(p.initial_em), cfgMirror: !!p.has_mirror, cfgE2: !!p.has_e2,
      cfgTent: String(p.base_tentacle_dmg), cfgTentPct: String(Number(((p.tentacle_dmg_bonus_pct || 0) * 100).toFixed(6))),
      cfgAtk: String(p.atk), cfgDef: String(p.def_stat), cfgHorizon: String(p.horizon_turns || 6), cfgMode: p.mode || 'dmg',
    },
    dirty: Object.fromEntries(CFG_FIELDS.map(id => [id, true])),       // a loadout is an edit until a new combat applies it
  });
}

// ------------------------------------------------------------------ polling
let pollSeq = 0;                 // newest request wins: replies from older requests are dropped
let pollTimer = null;
let boardVersion = -1;           // state_version of the last snapshot that updated the form
let forceFormSync = false;       // set after loading a save: replace even the fields the user edited
let active = false;
let lastShownError = null;

function applySnapshot(s) {
  const changed = s.state_version !== boardVersion;
  boardVersion = s.state_version;
  setState(st => ({ snap: s, ...(changed ? syncedForm(st, s, forceFormSync) : {}) }));
  if (changed) forceFormSync = false;
  const badge = document.getElementById('modelBadge');
  if (badge) badge.textContent = s.model_loaded ? 'ValueNet Active' : 'Analytical Mode';
  if (s.last_error && s.last_error !== lastShownError) {
    lastShownError = s.last_error;
    toast('Search failed: ' + s.last_error, 'error');
  } else if (!s.last_error) {
    lastShownError = null;
  }
}

function schedulePoll() {
  clearTimeout(pollTimer);
  pollTimer = null;
  const snap = state.snap;
  if (active && snap && snap.searching && !document.hidden) pollTimer = setTimeout(pollOnce, 250);
}

async function pollOnce() {
  clearTimeout(pollTimer);
  pollTimer = null;
  const mine = ++pollSeq;
  let s;
  try {
    s = await api.state();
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
  } else if (active && state.snap && state.snap.searching) {
    pollOnce();
  }
});

export async function refresh(autoTrigger = true) {
  await pollOnce();
  const { snap, auto } = state;
  if (autoTrigger && auto && snap && snap.phase === 'ready' && !snap.searching && snap.analysis === null) {
    await startAnalyze(false);
  }
}

export async function startAnalyze(bypassCache) {
  const { snap, think } = state;
  if (!snap || snap.phase !== 'ready') return;
  const ms = parseInt(think || '2500', 10);
  const mine = ++pollSeq;                        // supersedes any poll that is still in flight
  const s = await api.analyzeStart(ms, bypassCache);
  if (mine !== pollSeq) return;
  applySnapshot(s);
  schedulePoll();
}
export const cancelSearch = () => api.cancel();

export async function loadPresets() {
  try {
    setState({ presets: (await api.presets()).presets || [] });
  } catch (e) { /* the hub shows presets too; a failure here is not worth a toast */ }
}
export function setPresets(list) { setState({ presets: list || [] }); }

export function activate() {
  active = true;
  loadPresets();
  refresh(false);
}
export function deactivate() {
  active = false;
  clearTimeout(pollTimer);
  pollTimer = null;
}

// ------------------------------------------------------------------ pending input (draws, Herald, Alter ...)
export function clearPending() {
  setState({ sel: { ast: [], runes: [], alter: [], quick: '' }, herald: null });
}
export const addAst = code => setState(st => ({ sel: { ...st.sel, ast: [...st.sel.ast, code] }, herald: null }));
export const addRune = code => setState(st => ({ sel: { ...st.sel, runes: [...st.sel.runes, code] }, herald: null }));
export const removeAst = i => setState(st => ({ sel: { ...st.sel, ast: st.sel.ast.filter((_, k) => k !== i) } }));
export const removeRune = i => setState(st => ({ sel: { ...st.sel, runes: st.sel.runes.filter((_, k) => k !== i) } }));
export const setQuick = text => setState(st => ({ sel: { ...st.sel, quick: text } }));
export const setAlter = (idx, code, count) => setState(st => {
  const cur = st.sel.alter.length === count ? [...st.sel.alter] : null;
  const next = cur || (st.snap.pending_meta.source_cards || []).map(c => (c[0] === 'A' ? 'S' : 'A') + c[1]);
  next[idx] = code;
  return { sel: { ...st.sel, alter: next } };
});

const words = text => text.trim().split(/\s+/).filter(Boolean).map(x => x.toUpperCase());

export async function submitPending() {
  const { snap, sel } = state;
  try {
    let ast = sel.ast, runes = sel.runes;
    const qt = sel.quick.trim();
    const [needAst] = PHASE_NEEDS[snap.phase] || [0, 0];
    if (qt) {
      if (qt.includes('|')) {
        const [l, r] = qt.split('|');
        ast = words(l);
        runes = words(r);
      } else if (needAst > 0) ast = words(qt);
      else runes = words(qt);
    }
    const p = snap.phase;
    if (p === 'awaiting_turn_draw') await api.drawTurn(ast, runes);
    else if (p === 'awaiting_recast') await api.resolveRecast(ast, runes);
    else if (p === 'awaiting_beckon') await api.resolveBeckon(ast);
    else if (p === 'awaiting_expand') await api.resolveExpand(runes);
    else if (p === 'awaiting_alter') {
      const src = snap.pending_meta.source_cards || [];
      const choices = sel.alter.length === src.length ? sel.alter : src.map(c => (c[0] === 'A' ? 'S' : 'A') + c[1]);
      await api.resolveAlter(choices);
    } else if (p === 'awaiting_herald') {
      const res = await api.rankHerald(runes);
      setState(st => ({ herald: res.ranked, sel: { ...st.sel, ast, runes } }));
      return;
    }
    clearPending();
    await refresh(true);
  } catch (e) { toast(e.message, 'error'); }
}

export async function pickHerald(rune) {
  try {
    await api.resolveHerald(rune);
    clearPending();
    await refresh(true);
  } catch (e) { toast(e.message, 'error'); }
}

// ------------------------------------------------------------------ moves
export async function execMove(action) {
  try {
    clearPending();
    await api.play(action);
    await refresh(true);
  } catch (e) { toast(e.message, 'error'); }
}

export async function applyLine(actions) {
  try {
    clearPending();
    await api.applyLine(actions);
    await refresh(true);
  } catch (e) { toast(e.message, 'error'); }
}

export async function undo() {
  clearPending();
  await api.undo();
  await refresh(false);
}

// ------------------------------------------------------------------ combat lifecycle, saves, loadouts
export function combatInProgress(s) {
  return !!(s && (s.can_undo || s.turn_log.length > 0 || s.state.turn > 1));
}

export async function startNewCombat() {
  if (!state.snap) await pollOnce();             // know what is running before deciding to replace it
  const snap = state.snap;
  if (combatInProgress(snap)) {
    const maxT = snap.horizon_turns || 6;
    const ok = await window.confirmModal({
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
  const { form, think } = state;
  const f = Object.fromEntries(CFG_FIELDS.map(id => [id, readField(id, form[id])]));
  await api.newCombat({
    initial_em: f.cfgEm,
    has_mirror: f.cfgMirror || f.cfgEm > 50,
    has_e2: f.cfgE2,
    base_tentacle_dmg: f.cfgTent,
    tentacle_dmg_bonus_pct: f.cfgTentPct / 100.0,
    atk: f.cfgAtk,
    def_stat: f.cfgDef,
    mode: f.cfgMode,
    horizon_turns: parseInt(f.cfgHorizon, 10),
    time_limit_ms: parseInt(think || '2500', 10),
  });
  setState({ dirty: {} });                       // the running combat now matches the form
  await refresh(false);
}

export async function startFromPreset(p) {
  applyPreset(p);
  await startNewCombat();
}

export async function exportSave() {
  const text = await api.exportSave();
  const blob = new Blob([text], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `gtulu_t${state.snap ? state.snap.state.turn : 0}.json`;
  a.click();
}

export async function importSave(file) {
  if (!file) return;
  await api.importSave(await file.text());
  clearPending();
  forceFormSync = true;                          // the loaded save decides what the form shows
  await refresh(false);
  toast('Save loaded.', 'ok');
}

export async function savePreset() {
  const name = await window.promptModal({
    title: 'Save loadout',
    message: 'Name for the current setup. Saving under an existing name replaces that loadout.',
    label: 'Loadout name',
    placeholder: 'e.g. Mirror 65 + tentacle team',
    confirmText: 'Save',
  });
  if (name === null) return;
  const clean = name.trim();
  if (!clean) { toast('Enter a name for the loadout.', 'error'); return; }
  const { form } = state;
  const f = Object.fromEntries(CFG_FIELDS.map(id => [id, readField(id, form[id])]));
  const res = await api.savePreset({
    name: clean,
    initial_em: f.cfgEm,
    has_mirror: f.cfgMirror || f.cfgEm > 50,
    has_e2: f.cfgE2,
    base_tentacle_dmg: f.cfgTent,
    tentacle_dmg_bonus_pct: f.cfgTentPct / 100.0,
    atk: f.cfgAtk,
    def_stat: f.cfgDef,
    mode: f.cfgMode,
    horizon_turns: parseInt(f.cfgHorizon, 10),
  });
  setState({ presets: res.presets });
  if (window.setPresetsCache) window.setPresetsCache(res.presets);      // keep the hub pills in sync
  toast(`Saved loadout "${clean}".`, 'ok');
}
