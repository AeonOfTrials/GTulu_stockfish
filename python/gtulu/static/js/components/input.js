import { html } from '../../vendor/htm-preact.js';
import {
  CARDS, RUNES, RUNE_NAMES, PHASE_NEEDS, DISTINCT_RUNE_PHASES, AST_OVERFLOW_PHASES, RUNE_OVERFLOW_PHASES,
  addAst, addRune, removeAst, removeRune, setQuick, setAlter, submitPending, clearPending, pickHerald,
} from '../core/store.js';
import { Icon, cardCls, SET_ICON_KEY, RUNE_ICON_KEY } from './cards.js';
import { fmtInt, fmtPct } from '../core/format.js';

const TITLES = {
  awaiting_beckon: 'Beckon -> Select 2 Drawn Asterisms',
  awaiting_expand: 'Expand -> Select 3 Distinct Runes',
  awaiting_herald: 'Herald -> Select 3 Offered Runes',
  awaiting_alter: 'Alter -> Choose New Set for Each Hand Card',
};

// Entry of what the game dealt: turn draws, Recast, Beckon, Expand, the three Herald offers, Alter outcomes.
export function InputPanel({ snap, sel, herald }) {
  const p = snap.phase, st = snap.state;
  const [needAst, needRune] = PHASE_NEEDS[p] || [0, 0];
  const title = p === 'awaiting_turn_draw' ? `Turn ${st.turn} Draw (4 Asterisms + 2 Runes)`
    : p === 'awaiting_recast' ? `Recast (+${snap.pending_meta.aftershock_em || 0} Aftershock EM) -> 4 Asterisms + 2 Distinct Runes`
    : TITLES[p] || 'Select Cards';

  const allowAstOverflow = AST_OVERFLOW_PHASES.includes(p);
  const allowRuneOverflow = RUNE_OVERFLOW_PHASES.includes(p);
  const astOver = allowAstOverflow && sel.ast.length > needAst;
  const runeOver = allowRuneOverflow && sel.runes.length > needRune;

  // Only offer what can actually be drawn: copies left in the draw pile (plus the discard pile when this draw reshuffles).
  const deckSelAst = sel.ast.filter(c => !c.startsWith('+'));
  const reshuffleExact = needAst > 0 && (needAst > st.total_draw || deckSelAst.length >= st.total_draw);
  const left = {};
  for (const c of CARDS) left[c] = (st.draw_hist[c] || 0) + (reshuffleExact ? (st.discard_hist[c] || 0) : 0);
  for (const c of deckSelAst) if (c in left) left[c] -= 1;
  const astHints = [];
  if (needAst > 0 && needAst > st.total_draw) {
    astHints.push(`Only ${st.total_draw} card(s) left in the draw pile: enter those first, the rest comes from the reshuffled discard pile.`);
  }
  if (astOver) astHints.push(`Over standard deal (+${sel.ast.length - needAst} Asterism — drawn from pile; prefix +Card in text to conjure).`);

  const distinct = DISTINCT_RUNE_PHASES.includes(p);
  const baseRunes = sel.runes.map(r => r.replace(/\(0\)$/, ''));
  const runeHints = [];
  if (distinct) runeHints.push('These runes are all different - each one can be picked once.');
  if (runeOver) runeHints.push(`Over standard deal (+${sel.runes.length - needRune} Rune). Shift-click a rune for 0-cost.`);

  const src = snap.pending_meta.source_cards || [];
  const alter = sel.alter.length === src.length ? sel.alter : src.map(c => (c[0] === 'A' ? 'S' : 'A') + c[1]);

  return html`
    <div id="inputPanel">
      <h3 id="inputTitle">${title}</h3>
      ${p === 'awaiting_alter' ? html`<div id="alterContainer">
        ${src.map((c, idx) => html`<div key=${idx} class="row" style="margin-bottom:6px"><span><${Icon} k=${SET_ICON_KEY[c[0]]} /> ${c} →</span>
          ${['A', 'S', 'P'].filter(s => s !== c[0]).map(s => s + c[1]).map(o => html`<button key=${o} class=${alter[idx] === o ? cardCls(o) : ''}
            onClick=${() => setAlter(idx, o, src.length)}><${Icon} k=${SET_ICON_KEY[o[0]]} /> ${o}</button>`)}</div>`)}
      </div>` : null}
      ${needAst > 0 ? html`<div id="cardPickerSection">
        <div style="font-size:12px;color:var(--muted)">Selected Asterisms (<span id="astNeed" class=${astOver ? 'over-deal' : ''}>${sel.ast.length}/${needAst}${astOver ? ` (+${sel.ast.length - needAst} overflow)` : ''}</span>):</div>
        <div class="tray" id="astTray">${sel.ast.map((c, i) => {
          const base = c.startsWith('+') ? c.slice(1) : c;
          return html`<span key=${i + c} class=${'chip ' + (i >= needAst ? 'overflow ' : '') + cardCls(base)} onClick=${() => removeAst(i)}><${Icon} k=${SET_ICON_KEY[base[0]]} /> ${c} ×</span>`;
        })}</div>
        <div id="astHint" class="picker-hint">${astHints.join(' ')}</div>
        <div class="picker-grid" id="astButtons">${CARDS.map(c => {
          const n = left[c];
          const off = (!allowAstOverflow && sel.ast.length >= needAst) || n <= 0;
          return html`<button key=${c} class=${cardCls(c)} disabled=${off} title=${n + ' left'} onClick=${() => addAst(c)}><${Icon} k=${SET_ICON_KEY[c[0]]} /> ${c}<small class="left">×${n}</small></button>`;
        })}</div>
      </div>` : null}
      ${needRune > 0 ? html`<div id="runePickerSection">
        <div style="font-size:12px;color:var(--muted)">Selected Runes (<span id="runeNeed" class=${runeOver ? 'over-deal' : ''}>${sel.runes.length}/${needRune}${runeOver ? ` (+${sel.runes.length - needRune} overflow)` : ''}</span>):</div>
        <div class="tray" id="runeTray">${sel.runes.map((r, i) => {
          const base = r.replace(/\(0\)$/, '');
          return html`<span key=${i + r} class=${'chip ' + (i >= needRune ? 'overflow ' : '') + 'btn-R'} onClick=${() => removeRune(i)}><${Icon} k=${RUNE_ICON_KEY[base]} /> ${r} ×</span>`;
        })}</div>
        <div id="runeHint" class="picker-hint">${runeHints.join(' ')}</div>
        <div class="rune-grid" id="runeButtons">${RUNES.map(r => {
          const capBlocked = !allowRuneOverflow && sel.runes.length >= needRune;
          const distinctBlocked = distinct && (!allowRuneOverflow || sel.runes.length < needRune) && baseRunes.includes(r);
          return html`<button key=${r} class="btn-R" data-rune=${r} disabled=${capBlocked || distinctBlocked}
            onClick=${e => addRune(e.shiftKey ? `${r}(0)` : r)}><${Icon} k=${RUNE_ICON_KEY[r]} /> ${r} (${RUNE_NAMES[r]})</button>`;
        })}</div>
      </div>` : null}
      <div class="row" style="margin-top:8px">
        <input id="quickText" placeholder="Or type e.g. A1 S2 P3 A4 | HE GL" style="flex:1;width:auto" value=${sel.quick}
          onInput=${e => setQuick(e.target.value)} onKeyDown=${e => { if (e.key === 'Enter') submitPending(); }} />
        <button class="btn-primary" onClick=${submitPending}>Confirm</button>
        <button onClick=${clearPending}>Clear</button>
      </div>
      <div id="heraldRankBox" style="margin-top:10px">
        ${herald ? html`<h4>Best Herald Pick:</h4>${herald.map((r, i) => html`<button key=${r.rune} class="btn-R" style="margin-right:6px" onClick=${() => pickHerald(r.rune)}>
          ${i === 0 ? '★ ' : ''}<${Icon} k=${RUNE_ICON_KEY[r.rune]} /> ${r.rune} (${fmtInt(r.total_dmg)} DMG | P15 ${fmtPct(r.prob_15_hits)})</button>`)}` : null}
      </div>
    </div>`;
}
