import { html, useState } from '../../vendor/htm-preact.js';
import { startAnalyze, cancelSearch, setAuto, applyLine, execMove } from '../core/store.js';
import { fmtCompact, fmtInt, fmtNum, fmtPct, fmtSigned } from '../core/format.js';
import { Icon, cardCls } from './cards.js';

const BRIL = { none: 'no Brilliance pattern', consecutive: 'consecutive Brilliance', same: 'same Brilliance' };
const SETK = { split: '2+1 split', mixed: 'mixed Asterisms', same: 'same Asterism' };

// ★ best move, #2, #3 : shown on the hand cards
export function markersFrom(analysis) {
  const out = {};
  let n = 0;
  for (const r of (analysis && analysis.ranked) || []) {
    if (out[r.action]) continue;
    if (++n > 3) break;
    out[r.action] = n === 1 ? '★' : '#' + n;
  }
  return out;
}

// ------------------------------------------------------------------ a line as chips
function StepChip({ step, compact }) {
  const code = step.action.replace(/^(PLAY|RUNE) /, '').replace('(0)', '');
  if (step.kind === 'play') {
    return html`<span class=${'step-chip ' + cardCls(code)}><b>${code}</b>${compact ? null : html`<small>slot ${step.math ? step.math.slot : ''}</small>`}</span>`;
  }
  const sub = step.action.includes('(0)') ? 'free' : `${step.cost} EM${step.e2 ? ' · E2' : ''}`;
  return html`<span class=${'step-chip btn-R' + (step.kind === 'chance' ? ' chance' : '')}><b>${code}</b>${compact ? null : html`<small>${sub}</small>`}</span>`;
}

export function LineChips({ row, compact }) {
  const pv = row.pv && row.pv.length
    ? row.pv
    : [{ action: row.action, kind: row.action.startsWith('PLAY') ? 'play' : 'rune', cost: 0 }];   // cached rows carry no line
  const last = pv[pv.length - 1];
  const surge = last.ends_turn && last.math && last.math.surge;
  return html`<span class="line-chips">
    ${pv.map((st, i) => html`${i ? html`<span class="step-arrow">→</span>` : null}<${StepChip} step=${st} compact=${compact} />`)}
    ${last.kind === 'chance' ? html`<span class="step-arrow">→</span><span class="step-chip chance more">?<small>random</small></span>` : null}
    ${surge ? html`<span class=${'step-end' + (surge.hits === 15 ? ' forbidden' : '')}>⟳ ${surge.hits} hits</span>` : null}
  </span>`;
}

// ------------------------------------------------------------------ numbers of a line
function statsFor(row, snap) {
  const pv = row.pv || [];
  const last = pv.length ? pv[pv.length - 1] : null;
  const stats = [
    ['Horizon DMG', fmtCompact(row.total_dmg), `${fmtInt(row.total_dmg)} expected damage over the remaining turns`],
    ['This turn', fmtCompact(row.turn_dmg), `${fmtInt(row.turn_dmg)} expected damage this turn`],
    ['Hits (turn)', Number(row.turn_hits).toFixed(2), 'expected Stars Surge hits this turn'],
    ['P(15 hits)', fmtPct(row.prob_15_hits)],
    ['P(12+ hits)', fmtPct(row.prob_12plus_hits)],
    ['EM after turn', Number(row.end_em).toFixed(1), 'expected Etched Memory after the turn (Aftershock included)'],
  ];
  if (last && last.ends_turn) {
    stats.push(['Buff after', `+${fmtNum(last.buff_after_pct, 0)}%`, 'Stars Surge buff once this line is played']);
    stats.push(['Tentacle after', fmtNum(last.tentacle_after), 'scaled Tentacle DMG once this line is played']);
  }
  return stats;
}

function LineStats({ row, snap }) {
  return html`<div class="bl-stats">${statsFor(row, snap).map(([k, v, t]) =>
    html`<div key=${k} class="bl-stat" title=${t || ''}><div class="k">${k}</div><div class="v">${v}</div></div>`)}</div>`;
}

// ------------------------------------------------------------------ the math behind a line
const Row = ({ f, v, title }) => html`<div class="math-line"><span class="f">${f}</span><b title=${title || ''}>${v}</b></div>`;

function SurgeMath({ s }) {
  const flat = s.hit_dmg.length > 0 && s.hit_dmg.every(d => Math.abs(d - s.hit_dmg[0]) < 1e-9);
  const buff = s.buff_before_pct === s.buff_after_pct
    ? `+${fmtNum(s.buff_before_pct, 0)}%` : `+${fmtNum(s.buff_before_pct, 0)}% → +${fmtNum(s.buff_after_pct, 0)}%`;
  return html`<div class="math-surge">
    <div class="math-sub">Pursuit: Stars Surge (${s.cards.join(' · ')})</div>
    <${Row} f=${`Hits: ${s.base_hits} base + ${s.brilliance_bonus} (${BRIL[s.brilliance_kind]}) + ${s.set_bonus} (${SETK[s.set_kind]})`} v=${`${s.hits} hits`} />
    <${Row} f=${`Per hit: multiplier ${fmtNum(s.base_mv, 2)} × (1 + buff)`} v=${`buff ${buff}`} />
    <${Row} f=${s.scaled_tentacle > 0 ? `ATK incl. Tentacle bonus (scaled Tentacle ${fmtNum(s.scaled_tentacle)})` : 'ATK'} v=${fmtNum(s.eff_atk)} />
    <${Row} f=${flat ? `${s.hits} hits × ${fmtNum(s.hit_dmg[0])}` : `hit 1: ${fmtNum(s.hit_dmg[0])} … hit ${s.hits}: ${fmtNum(s.hit_dmg[s.hits - 1])}`} v=${`${fmtNum(s.dmg)} DMG`} />
    ${s.atk_red ? html`<${Row} f="Enemy ATK reduction (all hits)" v=${fmtNum(s.atk_red)} />` : null}
    ${s.shield ? html`<${Row} f="Shield (all hits)" v=${fmtNum(s.shield)} />` : null}
    ${s.pips ? html`<${Row} f="Tentacle gained (all hits)" v=${`+${s.pips} pips`} />` : null}
  </div>`;
}

function StepMath({ st, i }) {
  const cost = st.action.includes('(0)') ? 'free (0-cost)' : `costs ${st.cost} EM${st.e2 ? ' (E2 discount applied)' : ''}`;
  if (st.kind === 'play' && st.math) {
    const m = st.math, o = m.orbit;
    return html`<h5>${i + 1}. Play ${m.card} → Orbit slot ${m.slot} (${m.slot}× trigger${m.slot > 1 ? 's' : ''})</h5>
      <${Row} f=${`${m.slot} × ${fmtNum(o.mv * 100, 0)}% × ATK ${fmtNum(o.atk)}`} v=${`${fmtNum(o.dmg)} DMG`} />
      ${o.atk_red ? html`<${Row} f="Enemy ATK reduction" v=${fmtNum(o.atk_red)} />` : null}
      ${o.pips ? html`<${Row} f="Tentacle from the placement" v=${`+${o.pips} pips`} />` : null}
      ${m.surge ? html`<${SurgeMath} s=${m.surge} />` : null}
      ${st.ends_turn ? html`<${Row} f=${`Turn ends: ${st.runes_left} unplayed Rune${st.runes_left === 1 ? '' : 's'} discarded (Aftershock)`} v=${`+${st.aftershock} EM → ${st.em_after} EM`} />` : null}`;
  }
  const code = st.action.replace(/^(PLAY|RUNE) /, '').replace('(0)', '');
  return html`<h5>${i + 1}. Play ${code}</h5><${Row} f=${cost} v=${`${st.em_after} EM left`} />
    ${st.kind === 'chance' ? html`<div class="muted">The result is random: the line continues once you have entered it.</div>` : null}`;
}

export function MathDetails({ pv }) {
  if (!pv || !pv.length) {
    return html`<div class="math-box"><div class="muted">No step details for this line (cached result): run a fresh analysis.</div></div>`;
  }
  return html`<div class="math-box">${pv.map((st, i) => html`<div key=${i} class="math-step"><${StepMath} st=${st} i=${i} /></div>`)}</div>`;
}

// ------------------------------------------------------------------ cards
function BestLine({ row, analysis, snap }) {
  const [open, setOpen] = useState(false);
  const pv = row.pv || [];
  const remaining = Math.max(1, (snap.horizon_turns || 6) - snap.state.turn + 1);
  const ready = snap.phase === 'ready';
  const actions = (pv.length ? pv : [{ action: row.action }]).map(s => s.action);
  return html`<div class="bl-card" id="bestLine">
    <div class="bl-head">
      <span class="bl-title">★ Best line</span>
      ${analysis.exact_turn_solved ? html`<span class="badge live" title="This turn was solved exactly: no sampling">exact</span>` : null}
      <span class="bl-score" title=${fmtInt(row.total_dmg) + ' expected damage over the remaining turns'}>E[${remaining}T] ${fmtCompact(row.total_dmg)}</span>
    </div>
    <div class="bl-steps"><${LineChips} row=${row} /></div>
    <${LineStats} row=${row} snap=${snap} />
    <div class="bl-actions">
      <button class="btn-primary" id="applyLineBtn" disabled=${!ready} onClick=${() => applyLine(actions)}
        title="Plays the steps of this line until the game needs input">Apply line</button>
      <button id="showMathBtn" onClick=${() => setOpen(!open)}>${open ? 'Hide math' : 'Show math'}</button>
    </div>
    ${open ? html`<${MathDetails} pv=${pv} />` : null}
  </div>`;
}

function Alternatives({ rows, snap }) {
  const [openIdx, setOpen] = useState(-1);
  if (rows.length < 2) return null;
  const ready = snap.phase === 'ready';
  return html`<details class="alts" id="altLines" open>
    <summary>Other lines (${rows.length - 1})</summary>
    ${rows.slice(1, 9).map((r, i) => html`<div key=${r.action} class="alt-row">
      <span class=${'alt-rank' + (r.tie ? ' tie' : '')}>${r.rank}</span>
      <div class="alt-main"><${LineChips} row=${r} compact=${true} />${r.tie ? html`<span class="badge tie-badge" title="Within 0.1% of the best line">≈ tie</span>` : null}</div>
      <div class="alt-side">
        <span class="alt-delta" title=${`${fmtSigned(r.delta_dmg, 0)} DMG · the percentage is the objective score vs the best line`}>${fmtSigned(r.delta_pct, 1)}%</span>
        <button data-action=${r.action} disabled=${!ready} onClick=${() => execMove(r.action)}>Play</button>
        <button onClick=${() => setOpen(openIdx === i ? -1 : i)}>${openIdx === i ? 'Hide' : 'Details'}</button>
      </div>
      ${openIdx === i ? html`<div class="alt-detail"><${LineStats} row=${r} snap=${snap} /><${MathDetails} pv=${r.pv} /></div>` : null}
    </div>`)}
  </details>`;
}

function EngineInfo({ analysis }) {
  const nps = analysis.elapsed_ms ? Math.round((analysis.nodes_visited || 0) / (analysis.elapsed_ms / 1000)) : 0;
  return html`<details class="engine-info"><summary>Engine details</summary><div class="math-box">
    <${Row} f="Source" v=${analysis.source} />
    <${Row} f="Search pass" v=${`${analysis.completed_pass}${analysis.exact_turn_solved ? ' (exact)' : ''}`} />
    <${Row} f="Nodes" v=${fmtInt(analysis.nodes_visited || 0)} />
    <${Row} f="Nodes per second" v=${fmtInt(nps)} />
    <${Row} f="Transposition hits" v=${fmtInt(analysis.tt_hits || 0)} />
    <${Row} f="Time" v=${`${fmtNum(analysis.elapsed_ms || 0, 0)} ms`} />
  </div></details>`;
}

function analysisMeta(snap) {
  const a = snap.analysis;
  if (!a || !a.ranked) return snap.searching ? 'Starting live search...' : (snap.phase === 'ready' ? 'Click Analyze when Ready.' : 'Complete pending input.');
  if (a.source === 'offline_cache') return (a.stale ? 'STALE BOOK HIT (v1)' : 'OFFLINE BOOK HIT') + (snap.searching ? ' — continuing live deeper search...' : '');
  if (a.source === 'live_scout') return `Pass ${a.completed_pass} (${a.elapsed_ms}ms) — refining deeper...`;
  return `${a.source === 'book_refined' ? 'Book + ' : ''}Pass ${a.completed_pass}${a.exact_turn_solved ? ' (EXACT)' : ''} | ${a.elapsed_ms}ms | ${(a.nodes_visited || 0).toLocaleString()} nodes`;
}

export function EngineCard({ st }) {
  const { snap, auto } = st;
  const a = snap.analysis;
  const rows = (a && a.ranked) || [];
  const ready = snap.phase === 'ready';
  return html`<div class="card">
    <div class="row" style="justify-content:space-between;margin-bottom:8px">
      <div class="row"><h3 style="margin:0">Advisor</h3>
        <label style="flex-direction:row;align-items:center;gap:4px;font-size:11px"><input id="autoAnalyze" type="checkbox" style="width:auto" checked=${auto} onChange=${e => setAuto(e.target.checked)} /> Auto</label></div>
      <div class="row">
        <button class="btn-primary" id="analyzeBtn" disabled=${!ready} onClick=${() => startAnalyze(false)}><${Icon} k="analyze" /> Analyze</button>
        <button disabled=${!ready} onClick=${() => startAnalyze(true)}>Think +Deep</button>
        ${snap.searching ? html`<button class="btn-danger" id="cancelBtn" onClick=${cancelSearch}><${Icon} k="stop" /> Stop</button>` : null}
      </div>
    </div>
    <div id="analysisMeta" style="font-size:12px;color:var(--muted);margin-bottom:8px">${analysisMeta(snap)}</div>
    ${rows.length ? html`<${BestLine} row=${rows[0]} analysis=${a} snap=${snap} /><${Alternatives} rows=${rows} snap=${snap} /><${EngineInfo} analysis=${a} />` : null}
  </div>`;
}
