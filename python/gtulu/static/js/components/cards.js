import { html } from '../../vendor/htm-preact.js';
import { execMove, MODE_LABELS, RUNE_NAMES } from '../core/store.js';
import { fmtCompact, fmtInt } from '../core/format.js';

export const SET_ICON_KEY = { A: 'antares', S: 'scutum', P: 'pleiades' };
export const RUNE_ICON_KEY = {
  AL: 'rune_alter', GL: 'rune_gleam', DI: 'rune_dim', HE: 'rune_herald', BE: 'rune_beckon', EX: 'rune_expand', RE: 'rune_recast',
};
export const cardCls = code => 'btn-' + code[0];

// The icon helpers of the classic scripts return trusted markup (an <img> of a known file or an emoji span).
export function Icon({ k }) {
  return html`<span class="icon-wrap" dangerouslySetInnerHTML=${{ __html: window.iconHtml(k) }}></span>`;
}

export function StatBar({ snap }) {
  const st = snap.state, maxT = snap.horizon_turns || 6;
  const e2 = !st.has_e2 ? 'Off' : (st.e2_used_this_turn ? 'Spent' : (st.e2_armed ? 'ARMED (-2)' : `${st.asterisms_played_this_turn} / 2`));
  return html`
    <div class="stat-bar">
      <div class="stat-box"><div class="k"><${Icon} k="stat_turn" /> Turn</div><div class="v" id="stTurn">${Math.min(maxT, st.turn)} / ${maxT}</div></div>
      <div class="stat-box"><div class="k"><${Icon} k="stat_em" /> Etched Memory</div><div class="v" id="stEm">${st.etched_memory} / ${st.max_etched_memory}</div></div>
      <div class="stat-box"><div class="k"><${Icon} k="stat_e2" /> E2 Status</div><div class="v" id="stE2">${e2}</div></div>
      <div class="stat-box"><div class="k"><${Icon} k="stat_dmg" /> Total DMG / Hits</div><div class="v" id="stTot">${fmtInt(snap.totals.total_dmg)} / ${snap.totals.total_hits}</div></div>
    </div>
    <div class="row" style="margin-bottom:10px;font-size:12px;color:var(--muted)">
      <span><${Icon} k="stat_buff" /> Stars Surge Buff: <strong id="stBuff" style="color:var(--text)">+${st.stars_surge_buff_pct.toFixed(0)}%</strong></span>
      <span><${Icon} k="stat_tentacle" /> Scaled Tentacle: <strong id="stTent" style="color:var(--text)">${st.scaled_tentacle_dmg.toFixed(1)}</strong></span>
      <span><${Icon} k="stat_forbidden" /> 15-Hit Pursuits: <strong id="stForb" style="color:var(--gold)">${snap.totals.forbidden_count}</strong></span>
    </div>`;
}

// Read-only summary of the combat in progress (the form may already show something else).
export function CfgPill({ snap }) {
  const c = snap.cfg;
  const bits = [`EM ${c.initial_etched_memory}`, c.has_e2 ? 'E2' : 'no E2', c.has_mirror ? 'Mirror (cap 65)' : 'cap 50',
                `${snap.horizon_turns}T`, MODE_LABELS[snap.mode] || snap.mode];
  if (c.atk !== 194 || c.def_stat !== 108) bits.push(`ATK ${c.atk} / DEF ${c.def_stat}`);
  if (c.init_base_tentacle_dmg || c.tentacle_dmg_bonus_pct) {
    bits.push(`Tentacle ${c.init_base_tentacle_dmg} (+${Number((c.tentacle_dmg_bonus_pct * 100).toFixed(2))}%)`);
  }
  return html`<div id="cfgPill" class="cfg-pill" title="Setup of the combat in progress. Change it in Combat Setup and press Start New Combat.">${bits.join(' · ')}</div>`;
}

export function Orbit({ orbit }) {
  return html`
    <h3>Orbit (1x / 2x / 3x)</h3>
    <div class="orbit-slots" id="orbitBox">
      ${[0, 1, 2].map(i => {
        const c = orbit[i];
        return html`<div key=${i} class=${'slot' + (c ? ' filled-' + c[0] : '')}>
          ${c
            ? html`<div style="font-size:18px;font-weight:700"><${Icon} k=${SET_ICON_KEY[c[0]]} /> ${c}</div><div style="font-size:11px">Slot ${i + 1} (${i + 1}x)</div>`
            : html`<div style="color:var(--muted)">Slot ${i + 1} (${i + 1}x)</div>`}
        </div>`;
      })}
    </div>`;
}

// markers: { 'PLAY A3': '★', 'RUNE GL': '#2' }  (from the engine's ranking); previews: hits / damage per card with two cards in the Orbit
export function Hand({ snap, markers }) {
  const st = snap.state;
  const cand = Object.fromEntries((snap.candidates || []).map(c => [c.card, c]));
  const seen = {};
  const mark = action => markers[action]
    ? html`<span class=${'mark' + (markers[action] === '★' ? ' mark-best' : '')} title="Engine ranking">${markers[action]}</span>` : null;
  return html`
    <h3>Hand Asterisms (Click to Play)</h3>
    <div class="row" id="handAstBox" style="margin-bottom:12px">
      ${st.hand_asterisms.map(c => {
        seen[c] = (seen[c] || 0) + 1;
        const action = 'PLAY ' + c, cd = cand[c];
        return html`<button key=${c + '#' + seen[c]} class=${'hand-btn ' + cardCls(c)} data-action=${action} onClick=${() => execMove(action)}>
          <${Icon} k=${SET_ICON_KEY[c[0]]} /> ${c}${mark(action)}
          ${cd ? html`<small class=${'cand' + (cd.forbidden ? ' forbidden' : '')} title=${fmtInt(cd.dmg) + ' DMG'}>${cd.hits} hits · ${fmtCompact(cd.dmg)}</small>` : null}
        </button>`;
      })}
    </div>
    <h3>Hand Runes (Click to Play)</h3>
    <div class="row" id="handRuneBox" style="margin-bottom:12px">
      ${st.hand_runes.map((r, i) => {
        const action = r.cost_tier === 0 ? 'RUNE ' + r.code + '(0)' : 'RUNE ' + r.code;
        return html`<button key=${action + '#' + i} class="hand-btn btn-R" disabled=${r.cost_tier === 5 && !r.affordable} data-action=${action} onClick=${() => execMove(action)}>
          <${Icon} k=${RUNE_ICON_KEY[r.code]} /> ${RUNE_NAMES[r.code]} (${r.effective_cost})${mark(action)}
        </button>`;
      })}
    </div>`;
}

export function DeckTracker({ st }) {
  const td = Math.max(0, st.total_draw);
  let sumA = 0, sumS = 0, sumP = 0;
  const bril = [0, 0, 0, 0, 0];
  for (let b = 1; b <= 5; b++) {
    const cA = st.draw_hist['A' + b], cS = st.draw_hist['S' + b], cP = st.draw_hist['P' + b];
    sumA += cA; sumS += cS; sumP += cP;
    bril[b - 1] = cA + cS + cP;
  }
  const denom = Math.max(1, td);
  const pA = sumA / denom * 100, pS = sumS / denom * 100, pP = sumP / denom * 100;
  const rom = ['I', 'II', 'III', 'IV', 'V'];
  const cells = [];
  for (const s of ['A', 'S', 'P']) {
    for (let b = 1; b <= 5; b++) {
      const code = s + b;
      const d = st.draw_hist[code], disc = st.discard_hist[code];
      const hand = (st.hand_hist && st.hand_hist[code]) || 0, orb = (st.orbit_hist && st.orbit_hist[code]) || 0;
      const sub = [disc > 0 ? `D:${disc}` : '', hand > 0 ? `H:${hand}` : '', orb > 0 ? `O:${orb}` : ''].filter(Boolean).join(' ');
      cells.push(html`<div key=${code} class=${'tcell set-' + s + (d === 0 ? ' empty' : '')}>
        <div class="lbl">${code}</div><div class="cnt">${d}</div><div class="pct">${(td > 0 ? d / td * 100 : 0).toFixed(1)}%</div><div class="sub">${sub || '\u00a0'}</div>
      </div>`);
    }
  }
  return html`
    <div class="row" style="justify-content:space-between;margin-top:14px">
      <h3 style="margin:0">Draw Pile (<span id="drawCount">${td}</span>) | Disc (<span id="discCount">${st.total_discard}</span>)</h3>
      ${td < 4 ? html`<span id="reshuffleBadge" class="badge warn">Reshuffle Next!</span>` : null}
    </div>
    <div class="set-bar"><div class="set-bar-A" style=${{ width: pA + '%' }}></div><div class="set-bar-S" style=${{ width: pS + '%' }}></div><div class="set-bar-P" style=${{ width: pP + '%' }}></div></div>
    <div id="setLegend" class="set-legend">
      <span style="color:#ffb3b3"><${Icon} k="antares" /> Antares: <b>${sumA}</b> (${pA.toFixed(0)}%)</span>
      <span style="color:#b6d8ff"><${Icon} k="scutum" /> Scutum: <b>${sumS}</b> (${pS.toFixed(0)}%)</span>
      <span style="color:#fde68a"><${Icon} k="pleiades" /> Pleiades: <b>${sumP}</b> (${pP.toFixed(0)}%)</span>
    </div>
    <div id="brilPills" class="bril-pills">${bril.map((v, i) => html`<div key=${i} class="bril-pill"><b>${rom[i]}</b>: ${v}</div>`)}</div>
    <div id="deckGrid" class="tracker-grid">${cells}</div>`;
}

export function CombatLog({ log }) {
  return html`
    <h3 style="margin-top:14px">Combat Log</h3>
    <div id="combatLog" class="log">
      ${log.slice().reverse().map((x, i) => html`<div key=${i}>T${x.turn}: <b>${x.event}</b>${x.dmg ? ` — ${Math.round(x.dmg).toLocaleString()} DMG` : ''}${x.hits ? ` (${x.hits} hits)` : ''}</div>`)}
    </div>`;
}
