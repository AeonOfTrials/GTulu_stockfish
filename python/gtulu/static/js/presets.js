// Loadouts as the title screen and the Assets Manager show them. The Live view keeps its own copy in its store;
// renderPresets() forwards every change to it (window.liveView, see app.js).
let presetsCache = [];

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
  if (window.liveView) window.liveView.setPresets(presetsCache);
}

function setPresetsCache(list) {
  presetsCache = list || [];
  renderPresets();
}

async function loadPresetAndPlay(idx) {
  const p = presetsCache[idx];
  if (!p || !window.liveView) return;
  switchView('live');
  await window.liveView.startFromPreset(p);
}
