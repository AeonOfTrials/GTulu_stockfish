import { html } from '../../vendor/htm-preact.js';
import {
  setField, clampEm, setThink, applyPreset, savePreset, startNewCombat, formDiffers, mirrorLocked, MODE_LABELS,
} from '../core/store.js';
import { Icon, DeckTracker, CombatLog } from './cards.js';

export function SetupCard({ st }) {
  const { snap, form, presets, think } = st;
  const locked = mirrorLocked(form);
  const num = (id, label, attrs = {}) => html`
    <label>${label} <input id=${id} type="number" ...${attrs} value=${form[id]}
      onInput=${e => setField(id, e.target.value)} onChange=${id === 'cfgEm' ? clampEm : null} /></label>`;
  const modes = Object.keys(MODE_LABELS).filter(m => m !== 'turn_burst' || form.cfgMode === 'turn_burst');
  if (!modes.includes(form.cfgMode)) modes.push(form.cfgMode);
  return html`
    <div class="card">
      <div class="row" style="justify-content:space-between;margin-bottom:8px">
        <h3 style="margin:0">Combat Setup</h3>
        <div class="row">
          <select id="presetSelect" style="max-width:165px" onChange=${e => { if (e.target.value !== '') applyPreset(presets[parseInt(e.target.value, 10)]); }}>
            <option value="">-- Loadouts --</option>
            ${presets.map((p, i) => html`<option key=${i} value=${String(i)}>${p.name}</option>`)}
          </select>
          <button id="savePresetBtn" onClick=${savePreset}><${Icon} k="save" /> Save</button>
        </div>
      </div>
      <div class="row" style="margin-bottom:8px">
        ${num('cfgEm', 'Initial EM', { min: 0, max: 65 })}
        ${num('cfgTent', 'Base Tent', { step: 1 })}
        ${num('cfgTentPct', 'Tent %', { step: 5 })}
      </div>
      <div class="row" style="margin-bottom:8px">
        ${num('cfgAtk', 'ATK')}
        ${num('cfgDef', 'DEF')}
        <label>Horizon
          <select id="cfgHorizon" value=${form.cfgHorizon} onChange=${e => setField('cfgHorizon', e.target.value)}>
            ${[1, 2, 3, 4, 5, 6].map(n => html`<option key=${n} value=${String(n)}>${n} ${n === 1 ? 'Turn' : 'Turns'}</option>`)}
          </select>
        </label>
        <label>Objective
          <select id="cfgMode" value=${form.cfgMode} onChange=${e => setField('cfgMode', e.target.value)}>
            ${modes.map(m => html`<option key=${m} value=${m}>${MODE_LABELS[m] || m}</option>`)}
          </select>
        </label>
      </div>
      <div class="row" style="margin-bottom:10px">
        <label style="flex-direction:row;align-items:center;gap:5px"><input id="cfgE2" type="checkbox" style="width:auto" checked=${form.cfgE2} onChange=${e => setField('cfgE2', e.target.checked)} /> E2</label>
        <label style="flex-direction:row;align-items:center;gap:5px"><input id="cfgMirror" type="checkbox" style="width:auto" checked=${locked || form.cfgMirror} disabled=${locked}
          title=${locked ? 'More than 50 initial EM needs the Mirror (cap 65)' : ''} onChange=${e => setField('cfgMirror', e.target.checked)} /> Mirror (65)</label>
        <label>Think (ms) <input id="cfgMs" type="number" min="100" step="500" value=${think} onInput=${e => setThink(e.target.value)} /></label>
      </div>
      <button id="startCombatBtn" class="btn-primary" style="width:100%" onClick=${startNewCombat}>Start New Combat</button>
      ${formDiffers(form, snap) ? html`<div id="cfgDirtyBadge" class="badge warn cfg-dirty">Unapplied changes: Start New Combat to use them</div>` : null}
      <${DeckTracker} st=${snap.state} />
      <${CombatLog} log=${snap.turn_log} />
    </div>`;
}
