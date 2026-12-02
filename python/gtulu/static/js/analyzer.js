function emptySvg(msg) {
  return `<svg viewBox="0 0 600 220" width="100%" height="100%"><text x="300" y="110" text-anchor="middle" fill="#8b949e" font-size="13">${msg}</text></svg>`;
}

function renderLineChart(containerId, series, yFmt) {
  const el = document.getElementById(containerId), ptsAll = series.flatMap(s => s.pts);
  if (!ptsAll.length) { el.innerHTML = emptySvg('No data yet.'); return; }
  const W = 600, H = 220, padL = 58, padR = 20, padT = 26, padB = 32;
  const xs = ptsAll.map(p => p.x), ys = ptsAll.map(p => p.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(0, ...ys), maxY = Math.max(...ys) * 1.08 || 1;
  const sx = x => (maxX === minX) ? (padL + (W - padL - padR) / 2) : (padL + (x - minX) / (maxX - minX) * (W - padL - padR));
  const sy = y => H - padB - (y - minY) / (maxY - minY) * (H - padT - padB);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">`;
  for (let i = 0; i <= 4; i++) {
    const val = minY + (maxY - minY) * i / 4, yy = sy(val);
    svg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="#1f2632"/>`;
    svg += `<text x="${padL - 6}" y="${yy + 4}" text-anchor="end" fill="#8b949e" font-size="10">${yFmt(val)}</text>`;
  }
  [...new Set(xs)].sort((a, b) => a - b).forEach(xv => {
    svg += `<text x="${sx(xv)}" y="${H - 10}" text-anchor="middle" fill="#8b949e" font-size="10">${xv}</text>`;
  });
  series.forEach((s, si) => {
    if (!s.pts.length) return;
    const sorted = [...s.pts].sort((a, b) => a.x - b.x);
    svg += `<path d="${sorted.map((p, i) => `${i === 0 ? 'M' : 'L'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' ')}" fill="none" stroke="${s.color}" stroke-width="2.2"/>`;
    sorted.forEach(p => { svg += `<circle cx="${sx(p.x)}" cy="${sy(p.y)}" r="3.5" fill="${s.color}"><title>${s.name}: ${yFmt(p.y)}</title></circle>`; });
    svg += `<text x="${padL + si * 120}" y="15" fill="${s.color}" font-size="11" font-weight="700">● ${s.name}</text>`;
  });
  el.innerHTML = svg + '</svg>';
}

function renderStrategyChart(benchmarks) {
  const el = document.getElementById('chartStrategy');
  if (!benchmarks.length) { el.innerHTML = emptySvg('No benchmark runs yet.'); return; }
  const W = 600, H = 220, padL = 48, padR = 16, padT = 28, padB = 36, n = benchmarks.length, bw = Math.min(46, (W - padL - padR) / n * 0.7);
  const colors = { p: '#eab308', a: '#e05252', s: '#4c9aff', m: '#8b949e' };
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">` +
    `<text x="${padL}" y="15" fill="#eab308" font-size="11">■ Pleiades</text><text x="${padL + 80}" y="15" fill="#e05252" font-size="11">■ Antares</text>` +
    `<text x="${padL + 155}" y="15" fill="#4c9aff" font-size="11">■ Scutum</text><text x="${padL + 225}" y="15" fill="#8b949e" font-size="11">■ Mixed</text>`;
  const maxH = H - padT - padB;
  benchmarks.forEach((b, i) => {
    const x = padL + (i + 0.5) * ((W - padL - padR) / n) - bw / 2;
    const tot = Math.max(1e-6, b.mean_pleiades + b.mean_antares + b.mean_scutum + b.mean_mixed);
    let curY = H - padB;
    for (const [k, v] of [['p', b.mean_pleiades], ['a', b.mean_antares], ['s', b.mean_scutum], ['m', b.mean_mixed]]) {
      const hh = (v / tot) * maxH; curY -= hh;
      svg += `<rect x="${x}" y="${curY}" width="${bw}" height="${hh}" fill="${colors[k]}"><title>${b.label} R${b.round}: ${v.toFixed(2)} turns</title></rect>`;
    }
    svg += `<text x="${x + bw / 2}" y="${H - 10}" text-anchor="middle" fill="#8b949e" font-size="9">${b.label.slice(0, 4)} R${b.round}</text>`;
  });
  el.innerHTML = svg + '</svg>';
}

function renderHitsEmChart(buckets) {
  const el = document.getElementById('chartHitsEm'), active = buckets.filter(b => b.count > 0);
  if (!active.length) { el.innerHTML = emptySvg('No cached EM states yet.'); return; }
  const W = 600, H = 220, padL = 44, padR = 44, padT = 28, padB = 32, bw = Math.min(48, (W - padL - padR) / active.length * 0.6), plotH = H - padT - padB;
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%"><text x="${padL}" y="15" fill="#4c9aff" font-size="11">■ Avg Turn Hits</text><text x="${padL + 135}" y="15" fill="#eab308" font-size="11">● P(15-Hit) %</text>`;
  let pts = [];
  active.forEach((b, i) => {
    const cx = padL + (i + 0.5) * ((W - padL - padR) / active.length), barH = (b.avg_hits / 15.0) * plotH;
    svg += `<rect x="${cx - bw / 2}" y="${H - padB - barH}" width="${bw}" height="${barH}" fill="rgba(76,154,255,.55)"><title>EM ${b.bucket} (n=${b.count}): ${b.avg_hits}</title></rect>`;
    svg += `<text x="${cx}" y="${H - padB - barH - 4}" text-anchor="middle" fill="#b6d8ff" font-size="10">${b.avg_hits}</text>`;
    svg += `<text x="${cx}" y="${H - 10}" text-anchor="middle" fill="#8b949e" font-size="10">${b.bucket} (${b.count})</text>`;
    pts.push({ x: cx, y: H - padB - (b.avg_p15_pct / 100.0) * plotH, pct: b.avg_p15_pct });
  });
  if (pts.length) {
    svg += `<path d="${pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}" fill="none" stroke="#eab308" stroke-width="2.2"/>`;
    pts.forEach(p => { svg += `<circle cx="${p.x}" cy="${p.y}" r="3.5" fill="#eab308"><title>P(15): ${p.pct}%</title></circle>`; });
  }
  el.innerHTML = svg + '</svg>';
}

async function loadAnalytics() {
  const f = document.getElementById('anaE2Filter').value;
  const data = await api(`/api/analytics?e2=${f}`);
  const c = data.counts;
  document.getElementById('anaCached').textContent = c.cached_states.toLocaleString();
  document.getElementById('anaBellman').textContent = c.bellman_samples_total.toLocaleString();
  document.getElementById('anaGames').textContent = c.benchmark_games_total.toLocaleString();
  document.getElementById('anaDbSize').textContent = `${c.db_size_kb} KB`;
  document.getElementById('anaTurns').textContent = c.trained_turns.map((on, i) => on ? `T${i + 1}` : '·').join(' ');

  const cbt = Object.entries(c.cached_by_turn).map(([t, v]) => `T${t}:${v}`).join(' ');
  const bbt = Object.entries(c.bellman_by_turn).map(([t, v]) => `T${t}:${v}`).join(' ');
  document.getElementById('anaDetailLine').textContent =
    `Model: ${c.model_exists ? `${c.model_size_kb} KB (${c.model_mtime})` : 'Untrained'} | Stale Cache: ${c.stale_cached_states} | Cached by Turn: [${cbt || 'none'}] | Replay Buffers: [${bbt || 'none'}]`;

  const byLbl = { greedy: [], analytical: [], value_net: [] };
  data.benchmarks.forEach(b => { if (byLbl[b.label]) byLbl[b.label].push({ x: b.round, y: b.mean_6t_dmg }); });
  renderLineChart('chartLearning', [
    { name: 'Greedy', color: '#8b949e', pts: byLbl.greedy },
    { name: 'Analytical', color: '#4c9aff', pts: byLbl.analytical },
    { name: 'ValueNet', color: '#3fb950', pts: byLbl.value_net },
  ], v => `${Math.round(v / 1000)}k`);
  renderStrategyChart(data.benchmarks);
  renderHitsEmChart(data.hits_vs_em);
  renderLineChart('chartRmse', [1, 2, 3, 4, 5, 6].map((t, i) => ({
    name: `T${t}`, color: ['#e05252', '#f59e0b', '#eab308', '#3fb950', '#4c9aff', '#a78bfa'][i],
    pts: data.training_history.filter(r => r.turn === t).map(r => ({ x: r.round, y: r.rmse_log })),
  })), v => v.toFixed(2));

  const cats = new Set();
  Object.values(data.action_mix).forEach(m => Object.keys(m).forEach(k => cats.add(k)));
  const catList = [...cats].sort();
  if (!catList.length) {
    document.getElementById('actionMixTable').innerHTML = '<span style="color:var(--muted)">No cached turn actions yet.</span>';
  } else {
    let tbl = '<table><thead><tr><th>Turn</th>' + catList.map(k => `<th>${k}</th>`).join('') + '</tr></thead><tbody>';
    for (let t = 1; t <= 6; t++) {
      const m = data.action_mix[String(t)] || {};
      tbl += `<tr><td><b>Turn ${t}</b></td>` + catList.map(k => `<td>${m[k] || 0}</td>`).join('') + '</tr>';
    }
    document.getElementById('actionMixTable').innerHTML = tbl + '</tbody></table>';
  }
}

async function runQuickBench() {
  const btn = document.getElementById('benchBtn'); btn.disabled = true; btn.textContent = 'Running...';
  try { await api('/api/run_benchmark', { num_games: 16 }); await loadAnalytics(); }
  catch (e) { alert(e.message); }
  finally { btn.disabled = false; btn.textContent = 'Run Quick Benchmark (16 Games)'; }
}

async function loadDbInventory() {
  const [inv, bg, ic] = await Promise.all([
    api('/api/db/inventory'),
    api('/api/backgrounds'),
    api('/api/icons'),
  ]);
  const ck = inv.checkpoints.map(c => `T${c.turn}: ${c.samples} samples (${c.size_kb} KB)`).join(' | ');
  const icCount = Object.keys(ic.icons || {}).length;
  document.getElementById('dbInventoryBox').innerHTML =
    `<b>Database File:</b> ${inv.db_path} (${inv.db_size_kb} KB)<br>` +
    `<b>Engine Version:</b> v${inv.engine_version}<br>` +
    `<b>Cached Board States:</b> ${inv.cache_rows.toLocaleString()} (<b>${inv.stale_cache_rows} stale v&lt;${inv.engine_version}</b>)<br>` +
    `<b>Training Round Logs:</b> ${inv.training_rows} | <b>Benchmark Runs:</b> ${inv.benchmark_rows}<br>` +
    `<b>ValueNet Binary:</b> ${inv.model_exists ? inv.model_size_kb + ' KB' : 'Not created yet'}<br>` +
    `<b>Replay Checkpoints:</b> ${ck}<br>` +
    `<b>Background Wallpapers:</b> ${(bg.names || []).length} PNG(s) in <code>${bg.dir}</code><br>` +
    `<b>Custom UI Icons:</b> ${icCount} loaded from <code>${ic.dir}</code>`;
}

async function dbAction(url, confirmMsg) {
  if (confirmMsg && !confirm(confirmMsg)) return;
  const res = await api(url, {});
  document.getElementById('dbActionMsg').textContent = 'Completed: ' + JSON.stringify(res);
  await loadDbInventory();
}