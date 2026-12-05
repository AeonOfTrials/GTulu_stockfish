let asCurrentPane = 'bg';
let asPendingIconSlot = null;
let asEditingOrigName = null;
let asCachedPresets = [];

const AS_TITLES = {
  bg: 'Background Wallpapers',
  icons: 'Custom UI Icons',
  loadouts: 'Saved GTulu Loadouts',
};

function switchAssetsPane(pane) {
  asCurrentPane = pane;
  document.getElementById('asPaneTitle').textContent = AS_TITLES[pane] || pane;
  for (const [k, id] of [['bg', 'Bg'], ['icons', 'Icons'], ['loadouts', 'Loadouts']]) {
    document.getElementById('asPane' + id).style.display = (k === pane) ? 'block' : 'none';
    document.getElementById('asNav' + id).classList.toggle('active', k === pane);
  }
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function computeMarqueeOverflows() {
  document.querySelectorAll('.at-marquee-span').forEach(span => {
    const box = span.parentElement;
    if (!box) return;
    const overflow = span.scrollWidth - box.clientWidth + 12;
    if (overflow > 4) {
      span.classList.add('is-long');
      span.style.setProperty('--scroll-x', `-${overflow}px`);
    } else {
      span.classList.remove('is-long');
      span.style.removeProperty('--scroll-x');
    }
  });
}

async function loadAssetsStudio() {
  const [bg, ic, ps] = await Promise.all([
    api('/api/backgrounds'),
    api('/api/icons'),
    api('/api/presets'),
  ]);

  const bgFilesList = bg.files || [];
  const customMap = ic.icons || {};
  asCachedPresets = ps.presets || [];
  const totalSlots = Object.keys(DEFAULT_ICONS).length;
  const customCount = Object.keys(customMap).length;

  document.getElementById('asBadgeBg').textContent = bgFilesList.length;
  document.getElementById('asBadgeIcons').textContent = `${customCount}/${totalSlots}`;
  document.getElementById('asBadgePresets').textContent = asCachedPresets.length;
  document.getElementById('asSubMeta').textContent = `${bgFilesList.length} PNG(s) • ${customCount} custom icon(s)`;

  document.getElementById('asBgDirLbl').textContent = bg.dir;
  document.getElementById('asBgGallery').innerHTML = bgFilesList.length
      ? bgFilesList.map((url, idx) => {
        const fname = bg.names[idx];
        return `
          <div class="asset-thumb">
            <div class="at-media">
              <img src="${esc(url)}?t=${Date.now()}" alt="" />
              <div class="at-overlay-name">
                <span class="at-marquee-span">${escapeHtml(fname)}</span>
              </div>
            </div>
            <div class="at-actions">
              <button class="btn-primary btn-set" onclick="setWallpaperNow(${idx})" title="Set as active background">Set</button>
              <button class="btn-danger" data-del-wall="${esc(fname)}" title="Delete wallpaper">×</button>
            </div>
          </div>
        `;
      }).join('')
      : '<span style="color:var(--muted);font-size:12px">No .png wallpapers found — monochrome dark theme active.</span>';

  requestAnimationFrame(computeMarqueeOverflows);

  document.getElementById('asIconDirLbl').textContent = ic.dir;
  document.getElementById('asIconGrid').innerHTML = Object.keys(DEFAULT_ICONS).map(k => {
    const hasCustom = !!customMap[k];
    return `
      <div class="icon-slot-card ${hasCustom ? 'customized' : ''}">
        <div class="row" style="gap:8px">
          <span style="font-size:18px">${iconHtml(k)}</span>
          <div>
            <div><code>${k}</code></div>
            <div style="font-size:10px;color:var(--muted)">${hasCustom ? 'Custom' : 'Default: ' + DEFAULT_ICONS[k]}</div>
          </div>
        </div>
        <div class="row" style="gap:4px">
          <button onclick="triggerIconUpload('${k}')">Upload</button>
          ${hasCustom ? `<button class="btn-danger" onclick="resetCustomIcon('${k}')" title="Reset to default">Reset</button>` : ''}
        </div>
      </div>
    `;
  }).join('');

  document.getElementById('asPresetsList').innerHTML = asCachedPresets.length
      ? asCachedPresets.map((p, idx) => `
        <div class="icon-slot-card customized" style="width:100%">
          <div>
            <b>${escapeHtml(p.name)}</b>
            <div style="font-size:11px;color:var(--muted)">
              ATK: ${esc(p.atk)} • DEF: ${esc(p.def_stat)} • EM: ${esc(p.initial_em)} • E2: ${p.has_e2 ? 'Yes' : 'No'} • Mirror: ${p.has_mirror ? 'Yes' : 'No'} •
              Tent: ${esc(p.base_tentacle_dmg)} (+${Math.round((p.tentacle_dmg_bonus_pct || 0) * 100)}%) • ${esc(p.horizon_turns || 6)}T (${esc(p.mode || 'dmg')})
            </div>
          </div>
          <div class="row">
            <button onclick="openLoadoutEditor(${idx})">Edit</button>
            <button class="btn-primary" onclick="loadPresetFromAssets(${idx})">Load in Advisor</button>
            <button class="btn-danger" data-del-preset="${esc(p.name)}">Delete</button>
          </div>
        </div>
      `).join('')
      : '<span style="color:var(--muted)">No saved loadouts yet.</span>';

  // Delegated handlers: names never travel through inline onclick="...'${name}'..." strings.
  document.getElementById('asBgGallery').onclick = ev => {
    const b = ev.target.closest('[data-del-wall]');
    if (b) deleteWallpaper(b.dataset.delWall);
  };
  document.getElementById('asPresetsList').onclick = ev => {
    const b = ev.target.closest('[data-del-preset]');
    if (b) deletePresetFromAssets(b.dataset.delPreset);
  };
}

function setWallpaperNow(idx) {
  if (!bgRenderEnabled) toggleBackgroundRender();
  showBgIndex(idx);
}

function openLoadoutEditor(idx) {
  const ed = document.getElementById('asLoadoutEditor');
  ed.style.display = 'block';
  if (idx === null || idx === undefined) {
    asEditingOrigName = null;
    document.getElementById('asEditTitle').textContent = 'New GTulu Loadout';
    document.getElementById('asEdName').value = '';
    document.getElementById('asEdEm').value = 25;
    document.getElementById('asEdTent').value = 0;
    document.getElementById('asEdTentPct').value = 0;
    document.getElementById('asEdAtk').value = 194;
    document.getElementById('asEdDef').value = 108;
    document.getElementById('asEdHorizon').value = '6';
    document.getElementById('asEdMode').value = 'dmg';
    document.getElementById('asEdE2').checked = true;
    document.getElementById('asEdMirror').checked = false;
  } else {
    const p = asCachedPresets[idx];
    asEditingOrigName = p.name;
    document.getElementById('asEditTitle').textContent = `Modify Loadout: ${p.name}`;
    document.getElementById('asEdName').value = p.name;
    document.getElementById('asEdEm').value = p.initial_em;
    document.getElementById('asEdTent').value = p.base_tentacle_dmg;
    document.getElementById('asEdTentPct').value = Math.round((p.tentacle_dmg_bonus_pct || 0) * 100);
    document.getElementById('asEdAtk').value = p.atk;
    document.getElementById('asEdDef').value = p.def_stat;
    document.getElementById('asEdHorizon').value = String(p.horizon_turns || 6);
    document.getElementById('asEdMode').value = p.mode || 'dmg';
    document.getElementById('asEdE2').checked = !!p.has_e2;
    document.getElementById('asEdMirror').checked = !!p.has_mirror;
  }
}

function closeLoadoutEditor() {
  document.getElementById('asLoadoutEditor').style.display = 'none';
  asEditingOrigName = null;
}

async function saveLoadoutEditor() {
  const newName = document.getElementById('asEdName').value.trim();
  if (!newName) {
    toast('Loadout name cannot be empty.', 'error');
    return;
  }
  const em = parseInt(document.getElementById('asEdEm').value || '0', 10);
  const mirror = document.getElementById('asEdMirror').checked || em > 50;

  if (asEditingOrigName && asEditingOrigName !== newName) {
    await api('/api/presets/delete', {name: asEditingOrigName});
  }
  const res = await api('/api/presets/save', {
    name: newName,
    initial_em: em,
    has_mirror: mirror,
    has_e2: document.getElementById('asEdE2').checked,
    base_tentacle_dmg: parseFloat(document.getElementById('asEdTent').value || '0'),
    tentacle_dmg_bonus_pct: parseFloat(document.getElementById('asEdTentPct').value || '0') / 100.0,
    atk: parseFloat(document.getElementById('asEdAtk').value || '194'),
    def_stat: parseFloat(document.getElementById('asEdDef').value || '108'),
    mode: document.getElementById('asEdMode').value,
    horizon_turns: parseInt(document.getElementById('asEdHorizon').value || '6', 10),
  });
  presetsCache = res.presets || [];
  renderPresets();
  closeLoadoutEditor();
  await loadAssetsStudio();
}

async function uploadWallpapers(fileList) {
  if (!fileList || !fileList.length) return;
  for (const file of fileList) {
    const b64 = await readFileAsBase64(file);
    await api('/api/assets/bg/upload', {filename: file.name, data_b64: b64});
  }
  document.getElementById('bgUploadInput').value = '';
  await initBackgrounds();
  await loadAssetsStudio();
}

async function deleteWallpaper(fname) {
  await api('/api/assets/bg/delete', {filename: fname});
  await initBackgrounds();
  if (!bgFiles.length) {
    document.getElementById('bgA').style.opacity = '0';
    document.getElementById('bgB').style.opacity = '0';
    document.getElementById('bgNextBtn').style.display = 'none';
    document.getElementById('bgTimerWrap').style.display = 'none';
  }
  await loadAssetsStudio();
}

function triggerIconUpload(slotKey) {
  asPendingIconSlot = slotKey;
  document.getElementById('iconUploadInput').click();
}

async function handleIconFilePicked(file) {
  if (!file || !asPendingIconSlot) return;
  const b64 = await readFileAsBase64(file);
  await api('/api/assets/icon/upload', {slot: asPendingIconSlot, filename: file.name, data_b64: b64});
  asPendingIconSlot = null;
  document.getElementById('iconUploadInput').value = '';
  await initIcons();
  await loadAssetsStudio();
}

async function resetCustomIcon(slotKey) {
  await api('/api/assets/icon/delete', {slot: slotKey});
  await initIcons();
  await loadAssetsStudio();
}

async function loadPresetFromAssets(idx) {
  const ps = await api('/api/presets');
  presetsCache = ps.presets || [];
  await loadPresetAndPlay(idx);
}

async function deletePresetFromAssets(name) {
  await api('/api/presets/delete', {name});
  await loadAssetsStudio();
}