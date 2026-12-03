let asCurrentPane = 'bg';
let asPendingIconSlot = null;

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

async function loadAssetsStudio() {
    const [bg, ic, ps] = await Promise.all([
        api('/api/backgrounds'),
        api('/api/icons'),
        api('/api/presets'),
    ]);

    const bgFilesList = bg.files || [];
    const customMap = ic.icons || {};
    const presets = ps.presets || [];
    const totalSlots = Object.keys(DEFAULT_ICONS).length;
    const customCount = Object.keys(customMap).length;

    document.getElementById('asBadgeBg').textContent = bgFilesList.length;
    document.getElementById('asBadgeIcons').textContent = `${customCount}/${totalSlots}`;
    document.getElementById('asBadgePresets').textContent = presets.length;
    document.getElementById('asSubMeta').textContent = `${bgFilesList.length} PNG(s) • ${customCount} custom icon(s)`;

    document.getElementById('asBgDirLbl').textContent = bg.dir;
    document.getElementById('asBgGallery').innerHTML = bgFilesList.length
        ? bgFilesList.map((url, idx) => {
            const fname = bg.names[idx];
            return `
          <div class="asset-thumb">
            <img src="${url}?t=${Date.now()}" alt="" />
            <div class="at-bar">
              <span class="at-name" title="${escapeHtml(fname)}">${escapeHtml(fname)}</span>
              <div class="row" style="gap:4px">
                <button onclick="showBgIndex(${idx})" title="Apply now">Use</button>
                <button class="btn-danger" onclick="deleteWallpaper('${fname.replace(/'/g, "\\'")}')">×</button>
              </div>
            </div>
          </div>
        `;
        }).join('')
        : '<span style="color:var(--muted);font-size:12px">No .png wallpapers found — monochrome dark theme active.</span>';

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

    document.getElementById('asPresetsList').innerHTML = presets.length
        ? presets.map((p, idx) => `
        <div class="icon-slot-card customized" style="width:100%">
          <div>
            <b>${escapeHtml(p.name)}</b>
            <div style="font-size:11px;color:var(--muted)">EM: ${p.initial_em} | E2: ${p.has_e2 ? 'Yes' : 'No'} | Mirror: ${p.has_mirror ? 'Yes' : 'No'} | Tent: ${p.base_tentacle_dmg} (+${Math.round((p.tentacle_dmg_bonus_pct || 0) * 100)}%) | ${p.horizon_turns || 6}T</div>
          </div>
          <div class="row">
            <button class="btn-primary" onclick="loadPresetFromAssets(${idx})">Load in Advisor</button>
            <button class="btn-danger" onclick="deletePresetFromAssets('${p.name.replace(/'/g, "\\'")}')">Delete</button>
          </div>
        </div>
      `).join('')
        : '<span style="color:var(--muted)">No saved loadouts yet.</span>';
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
    await api('/api/assets/icon/upload', {
        slot: asPendingIconSlot,
        filename: file.name,
        data_b64: b64,
    });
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