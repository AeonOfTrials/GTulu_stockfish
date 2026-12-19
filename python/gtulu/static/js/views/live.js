import { html, render } from '../../vendor/htm-preact.js';
import { useStore, undo, exportSave, importSave } from '../core/store.js';
import { SetupCard } from '../components/setup.js';
import { StatBar, CfgPill, Orbit, Hand, Icon } from '../components/cards.js';
import { InputPanel } from '../components/input.js';
import { EngineCard, markersFrom } from '../components/engine.js';
import { fmtInt } from '../core/format.js';

function BoardCard({ st }) {
  const { snap, sel, herald } = st;
  const maxT = snap.horizon_turns || 6;
  return html`<div class="card">
    <div class="row" style="justify-content:space-between;margin-bottom:8px">
      <span id="phaseBadge" class=${'badge' + (snap.searching ? ' live' : '')}>${snap.searching ? 'Thinking...' : snap.phase}</span>
      <div class="row">
        <button id="undoBtn" disabled=${!snap.can_undo} onClick=${undo}><${Icon} k="undo" /> Undo</button>
        <button onClick=${exportSave}><${Icon} k="save" /> Save JSON</button>
        <button onClick=${() => document.getElementById('loadFile').click()}><${Icon} k="load" /> Load JSON</button>
        <input type="file" id="loadFile" style="display:none" onChange=${e => { const f = e.target.files[0]; e.target.value = ''; importSave(f); }} />
      </div>
    </div>
    <${CfgPill} snap=${snap} />
    <${StatBar} snap=${snap} />
    <${Orbit} orbit=${snap.state.orbit} />
    ${snap.phase === 'ready'
      ? html`<${Hand} snap=${snap} markers=${markersFrom(snap.analysis)} />`
      : snap.phase === 'finished'
        ? html`<div id="finishedPanel"><h3>Combat Horizon Complete</h3>
            <p id="finalSummary">${maxT}-Turn Total DMG: ${fmtInt(snap.totals.total_dmg)} | Total Hits: ${snap.totals.total_hits} | 15-Hit Forbidden Pursuits: ${snap.totals.forbidden_count}</p></div>`
        : html`<${InputPanel} snap=${snap} sel=${sel} herald=${herald} />`}
  </div>`;
}

function LiveView() {
  const st = useStore();
  if (!st.snap) return html`<div class="card">Connecting to the engine…</div>`;
  return html`<${SetupCard} st=${st} /><${BoardCard} st=${st} /><${EngineCard} st=${st} />`;
}

export const mountLive = el => render(html`<${LiveView} />`, el);
