let dbCurrentPane = 'overview';
let dbTableOffset = 0;
const DB_PAGE_SIZE = 25;
let dbPendingConfirmFn = null;
let dbRows = [];
let dbRowsTable = 'cache';

const DB_PANE_TITLES = {
    overview: 'Database & Storage Overview',
    explorer: 'SQLite Table Explorer',
    maint: 'Maintenance & Danger Zone',
};

function switchDbPane(pane) {
    dbCurrentPane = pane;
    document.getElementById('dbPaneTitle').textContent = DB_PANE_TITLES[pane] || pane;
    const insp = document.getElementById('dbRowInspector');
    if (insp && pane !== 'explorer') insp.style.display = 'none';

    for (const k of ['overview', 'explorer', 'maint']) {
        const cap = k[0].toUpperCase() + k.slice(1);
        document.getElementById('dbPane' + cap).style.display = (k === pane) ? 'block' : 'none';
        document.getElementById('dbNav' + cap).classList.toggle('active', k === pane);
    }
    if (pane === 'overview' || pane === 'maint') loadDbInventory();
    if (pane === 'explorer') loadDbTable();
}

function openTableInExplorer(tableName) {
    document.getElementById('dbTableSelect').value = tableName;
    dbTableOffset = 0;
    switchDbPane('explorer');
}

async function loadDbInventory() {
    const inv = await api('/api/db/inventory');
    document.getElementById('dbPathMeta').textContent = inv.db_path;
    document.getElementById('dbTotalKb').textContent = `${inv.total_footprint_kb} KB`;
    document.getElementById('stDbKb').textContent = inv.db_size_kb;
    document.getElementById('stWalKb').textContent = inv.wal_size_kb;
    document.getElementById('stVnKb').textContent = inv.model_size_kb;
    document.getElementById('stCkKb').textContent = inv.ckpt_total_kb;

    const tot = Math.max(0.1, inv.total_footprint_kb);
    document.getElementById('dbStorageBar').innerHTML =
        `<div class="st-seg-db" style="width:${(inv.db_size_kb / tot * 100).toFixed(1)}%" title="SQLite DB: ${inv.db_size_kb} KB"></div>` +
        `<div class="st-seg-wal" style="width:${(inv.wal_size_kb / tot * 100).toFixed(1)}%" title="WAL: ${inv.wal_size_kb} KB"></div>` +
        `<div class="st-seg-vn" style="width:${(inv.model_size_kb / tot * 100).toFixed(1)}%" title="ValueNet: ${inv.model_size_kb} KB"></div>` +
        `<div class="st-seg-ckpt" style="width:${(inv.ckpt_total_kb / tot * 100).toFixed(1)}%" title="Checkpoints: ${inv.ckpt_total_kb} KB"></div>`;

    document.getElementById('ecCache').textContent = inv.cache_rows.toLocaleString();
    document.getElementById('ecTrain').textContent = inv.training_rows.toLocaleString();
    document.getElementById('ecBench').textContent = inv.benchmark_rows.toLocaleString();
    document.getElementById('ecCfg').textContent = inv.configs_rows.toLocaleString();
    document.getElementById('dbBadgeRows').textContent = inv.cache_rows.toLocaleString();
    document.getElementById('maintStaleCount').textContent = inv.stale_cache_rows;

    const staleTag = document.getElementById('ecStaleTag');
    const pill = document.getElementById('dbHealthPill');
    const navBadge = document.getElementById('dbBadgeHealth');
    if (inv.stale_cache_rows > 0) {
        staleTag.textContent = `${inv.stale_cache_rows} stale`;
        staleTag.className = 'badge warn';
        pill.textContent = `${inv.stale_cache_rows} Stale Entries Detected`;
        pill.className = 'health-pill health-warn';
        navBadge.textContent = 'Warn';
        navBadge.className = 'badge warn';
    } else {
        staleTag.textContent = `v${inv.engine_version}`;
        staleTag.className = 'badge';
        pill.textContent = `Healthy • WAL • Engine v${inv.engine_version}`;
        pill.className = 'health-pill health-ok';
        navBadge.textContent = 'OK';
        navBadge.className = 'badge live';
    }

    document.getElementById('dbGaugeGrid').innerHTML = inv.checkpoints.map(c => {
        const pct = Math.min(100, (c.samples / c.cap) * 100);
        return `
      <div class="gauge-item">
        <div class="row" style="justify-content:space-between;font-size:12px">
          <b>Turn ${c.turn}</b>
          <span style="color:var(--muted)">${c.samples.toLocaleString()} / ${c.cap.toLocaleString()}</span>
        </div>
        <div class="gauge-track"><div class="gauge-fill" style="width:${pct.toFixed(1)}%"></div></div>
        <div style="font-size:10px;color:var(--muted)">${pct.toFixed(1)}% full • ${c.size_kb} KB</div>
      </div>
    `;
    }).join('');
}

async function loadDbTable() {
    const tbl = document.getElementById('dbTableSelect').value;
    const tf = document.getElementById('dbTableTurn').value;
    const stale = document.getElementById('dbTableStale').checked ? '1' : '0';
    const q = document.getElementById('dbTableSearch').value.trim();

    document.getElementById('dbTableTurn').style.display = (tbl === 'cache' || tbl === 'training_rounds') ? 'inline-block' : 'none';
    document.getElementById('dbTableStale').parentElement.style.display = (tbl === 'cache') ? 'inline-flex' : 'none';

    const res = await api(`/api/db/table?name=${encodeURIComponent(tbl)}&limit=${DB_PAGE_SIZE}&offset=${dbTableOffset}&turn=${tf}&stale=${stale}&q=${encodeURIComponent(q)}`);
    dbRows = res.rows;
    dbRowsTable = tbl;
    const start = res.total ? (dbTableOffset + 1) : 0;
    const end = Math.min(res.total, dbTableOffset + res.rows.length);
    document.getElementById('dbPageInfo').textContent = `${start}–${end} / ${res.total}`;
    document.getElementById('dbPrevBtn').disabled = dbTableOffset <= 0;
    document.getElementById('dbNextBtn').disabled = (dbTableOffset + DB_PAGE_SIZE) >= res.total;

    const wrap = document.getElementById('dbTableWrap');
    if (!res.rows.length) {
        wrap.innerHTML = '<div style="padding:18px;text-align:center;color:var(--muted)">No rows found.</div>';
        return;
    }

    if (tbl === 'cache') {
        wrap.innerHTML = '<table><thead><tr><th>Turn</th><th>Hash</th><th>EM</th><th>E2</th><th>Top Move</th><th>6T DMG</th><th>Hits</th><th>Pass</th><th>Ver</th></tr></thead><tbody>' +
            res.rows.map((r, i) => `
        <tr class="clickable-row" data-row="${i}">
          <td><b>T${esc(r.turn)}</b></td>
          <td style="font-family:Consolas,monospace">${esc(String(r.zobrist_hex).slice(0, 10))}…</td>
          <td>${r.em >= 0 ? esc(r.em) : '—'}</td>
          <td>${r.has_e2 ? 'Yes' : 'No'}</td>
          <td><b>${esc(r.top_action)}</b></td>
          <td>${Math.round(r.top_dmg).toLocaleString()}</td>
          <td>${Number(r.top_hits).toFixed(2)}</td>
          <td>P${esc(r.completed_pass)}</td>
          <td>${r.stale ? `<span class="badge warn">v${esc(r.engine_version)}</span>` : `v${esc(r.engine_version)}`}</td>
        </tr>
      `).join('') + '</tbody></table>';
    } else {
        const cols = Object.keys(res.rows[0]);
        wrap.innerHTML = '<table><thead><tr>' + cols.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>' +
            res.rows.map((r, i) => `<tr class="clickable-row" data-row="${i}">` +
                cols.map(c => `<td>${esc(r[c])}</td>`).join('') + '</tr>').join('') + '</tbody></table>';
    }
    wrap.onclick = ev => {
        const tr = ev.target.closest('tr[data-row]');
        if (tr) inspectDbRow(dbRowsTable, dbRows[Number(tr.dataset.row)]);
    };
}

function pageDbTable(delta) {
    dbTableOffset = Math.max(0, dbTableOffset + delta * DB_PAGE_SIZE);
    loadDbTable();
}

function inspectDbRow(tbl, r) {
    const box = document.getElementById('dbRowInspector');
    box.style.display = 'block';
    if (tbl === 'cache') {
        box.innerHTML = `
      <div class="row" style="justify-content:space-between;margin-bottom:8px">
        <div><b style="color:#fde68a">Cached State</b> • T${esc(r.turn)} • ${r.em >= 0 ? esc(r.em) + ' EM' : '? EM'} • ${r.has_e2 ? 'E2' : 'No E2'}</div>
        <div class="row">
          <button class="btn-danger" id="dbDeleteRowBtn">Delete</button>
          <button onclick="document.getElementById('dbRowInspector').style.display='none'">×</button>
        </div>
      </div>
      <div style="font-size:11px;color:var(--muted);margin-bottom:8px">Hash: <code>${esc(r.zobrist_hex)}</code> | Cfg: <code>${esc(r.cfg_sig)}</code></div>
      <table><thead><tr><th>#</th><th>Action</th><th>6T DMG</th><th>Hits</th><th>P(15)</th><th>End EM</th></tr></thead><tbody>
        ${(r.ranked || []).map((m, idx) => `
          <tr class="${idx === 0 ? 'top-pick' : ''}"><td>${idx + 1}</td><td><b>${actionIconHtml(m.action)} ${esc(m.action)}</b></td><td>${Math.round(m.total_dmg).toLocaleString()}</td><td>${Number(m.turn_hits).toFixed(2)}</td><td>${(Number(m.prob_15_hits) * 100).toFixed(1)}%</td><td>${Number(m.end_em).toFixed(1)}</td></tr>
        `).join('')}
      </tbody></table>
    `;
        document.getElementById('dbDeleteRowBtn').addEventListener('click', () => deleteSingleCacheRow(r.zobrist_hex, r.cfg_sig));
    } else {
        box.innerHTML = `
      <div class="row" style="justify-content:space-between;margin-bottom:8px">
        <b style="color:#fde68a">Row Details (${esc(tbl)})</b>
        <button onclick="document.getElementById('dbRowInspector').style.display='none'">×</button>
      </div>
      <table><tbody>
        ${Object.entries(r).map(([k, v]) => `<tr><td style="color:var(--muted)">${esc(k)}</td><td><code>${esc(String(v))}</code></td></tr>`).join('')}
      </tbody></table>
    `;
    }
}

async function deleteSingleCacheRow(zhex, sig) {
    await api('/api/db/delete_row', {zobrist_hex: zhex, cfg_sig: sig});
    document.getElementById('dbRowInspector').style.display = 'none';
    await loadDbTable();
    await loadDbInventory();
}

function confirmDbAction(url, title, desc) {
    document.getElementById('dbModalTitle').textContent = title;
    document.getElementById('dbModalDesc').textContent = desc;
    document.getElementById('dbConfirmModal').style.display = 'flex';
    dbPendingConfirmFn = async () => {
        closeDbModal();
        await runDbActionDirect(url);
    };
    document.getElementById('dbModalConfirmBtn').onclick = dbPendingConfirmFn;
}

function closeDbModal() {
    document.getElementById('dbConfirmModal').style.display = 'none';
}

async function runDbActionDirect(url) {
    const res = await api(url, {});
    document.getElementById('dbActionMsg').textContent = 'Completed: ' + JSON.stringify(res);
    await loadDbInventory();
}