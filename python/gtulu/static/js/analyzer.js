let lastAnaData = null;
let heroMetric = 'mean_6t_dmg';
let bellMetric = 'rmse_log';
let legendExpanded = (localStorage.getItem('gtulu_ana_legend') !== '0');
let hiddenSeries = new Set(JSON.parse(localStorage.getItem('gtulu_ana_hidden') || '[]'));

const SERIES_META = [
  {key: 'greedy', label: 'Greedy', color: '#98a2b3', group: 'policy'},
  {key: 'analytical', label: 'Analytical', color: '#4c9aff', group: 'policy'},
  {key: 'value_net', label: 'ValueNet', color: '#3fb950', group: 'policy'},
  {key: 'T1', label: 'Turn 1', color: '#e05252', group: 'turn'},
  {key: 'T2', label: 'Turn 2', color: '#f59e0b', group: 'turn'},
  {key: 'T3', label: 'Turn 3', color: '#eab308', group: 'turn'},
  {key: 'T4', label: 'Turn 4', color: '#3fb950', group: 'turn'},
  {key: 'T5', label: 'Turn 5', color: '#4c9aff', group: 'turn'},
  {key: 'T6', label: 'Turn 6', color: '#a78bfa', group: 'turn'},
];

function applyLegendState() {
  const body = document.getElementById('legendBody');
  const btn = document.getElementById('legendToggleBtn');
  if (body) body.style.display = legendExpanded ? 'block' : 'none';
  if (btn) btn.textContent = legendExpanded ? 'Hide Legend & Policy Guide' : 'Show Legend & Policy Guide';
}

function toggleAnaLegend() {
  legendExpanded = !legendExpanded;
  localStorage.setItem('gtulu_ana_legend', legendExpanded ? '1' : '0');
  applyLegendState();
}

function toggleSeries(key) {
  if (hiddenSeries.has(key)) hiddenSeries.delete(key);
  else hiddenSeries.add(key);
  localStorage.setItem('gtulu_ana_hidden', JSON.stringify([...hiddenSeries]));
  renderLegendPills();
  if (lastAnaData) renderAllAnaCharts(lastAnaData);
}

function renderLegendPills() {
  const box = document.getElementById('seriesLegendPills');
  if (!box) return;
  box.innerHTML = '<span style="font-size:11px;color:var(--muted);margin-right:4px">Toggle Series:</span>' +
      SERIES_META.map(s => {
        const off = hiddenSeries.has(s.key) ? ' muted' : '';
        return `<span class="legend-pill${off}" onclick="toggleSeries('${s.key}')"><span class="dot" style="background:${s.color}"></span>${s.label}</span>`;
      }).join('');
}

function setHeroMetric(metric, btn) {
  heroMetric = metric;
  document.querySelectorAll('#heroMetricSwitch button').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  if (lastAnaData) renderHeroLearningChart(lastAnaData);
}

function setBellMetric(metric, btn) {
  bellMetric = metric;
  document.querySelectorAll('#bellMetricSwitch button').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  if (lastAnaData) renderBellmanChart(lastAnaData);
}

function showHudTip(ev, title, rows) {
  const tip = document.getElementById('anaTooltip');
  if (!tip) return;
  tip.innerHTML = `<div class="ht-title">${esc(title)}</div>` +
      rows.map(([k, v, c]) => `<div class="ht-row"><span style="color:${esc(c || '#98a2b3')}">${esc(k)}</span><b>${esc(v)}</b></div>`).join('');
  tip.style.display = 'block';
  const x = Math.min(window.innerWidth - tip.offsetWidth - 14, ev.clientX + 14);
  const y = Math.min(window.innerHeight - tip.offsetHeight - 14, ev.clientY + 14);
  tip.style.left = Math.max(8, x) + 'px';
  tip.style.top = Math.max(8, y) + 'px';
}

function hideHudTip() {
  const tip = document.getElementById('anaTooltip');
  if (tip) tip.style.display = 'none';
}

function emptySvg(msg) {
  return `<svg viewBox="0 0 600 220" width="100%" height="100%"><text x="300" y="110" text-anchor="middle" fill="#8b949e" font-size="13">${esc(msg)}</text></svg>`;
}

function selectComparableBenchmarks(benchmarks) {
  const vnList = benchmarks.filter(b => b.label === 'value_net');
  const ref = vnList.length ? vnList[vnList.length - 1] : null;
  const byKey = new Map();
  for (const lbl of ['greedy', 'analytical', 'value_net']) {
    let list = benchmarks.filter(b => b.label === lbl);
    if (ref && lbl !== 'value_net') {
      const exact = list.filter(b => b.num_games === ref.num_games && b.eval_seed === ref.eval_seed);
      if (exact.length) list = exact;
    }
    list.forEach(b => byKey.set(`${b.label}|${b.round}`, b));
  }
  return [...byKey.values()];
}

function renderRichLineChart(containerId, series, yFmt, opts = {}) {
  const el = document.getElementById(containerId);
  const visible = series.filter(s => !hiddenSeries.has(s.key) && s.pts.length > 0);
  const ptsAll = visible.flatMap(s => s.pts);
  if (!ptsAll.length) {
    el.innerHTML = emptySvg(series.some(s => s.pts.length) ? 'All series hidden in Legend.' : 'No data yet — run training or Quick Benchmark.');
    return;
  }

  const W = opts.width || 620, H = opts.height || 235;
  const padL = 62, padR = 24, padT = 22, padB = 34;
  const xs = ptsAll.map(p => p.x);
  const ys = ptsAll.map(p => p.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  let minY = opts.zeroBase ? Math.min(0, ...ys) : Math.min(...ys);
  let maxY = Math.max(...ys);
  if (maxY === minY) {
    maxY += 1;
    minY = Math.min(0, minY);
  }
  const padSpan = (maxY - minY) * 0.1;
  maxY += padSpan;
  if (!opts.zeroBase) minY -= padSpan * 0.4;

  const sx = x => (maxX === minX) ? (padL + (W - padL - padR) / 2) : (padL + (x - minX) / (maxX - minX) * (W - padL - padR));
  const sy = y => H - padB - (y - minY) / (maxY - minY) * (H - padT - padB);

  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">`;
  svg += '<defs>';
  visible.forEach((s, idx) => {
    svg += `<linearGradient id="grad_${containerId}_${idx}" x1="0" y1="0" x2="0" y2="1">` +
        `<stop offset="0%" stop-color="${s.color}" stop-opacity="0.28"/>` +
        `<stop offset="100%" stop-color="${s.color}" stop-opacity="0.01"/></linearGradient>`;
  });
  svg += '</defs>';

  for (let i = 0; i <= 4; i++) {
    const val = minY + (maxY - minY) * i / 4;
    const yy = sy(val);
    svg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="rgba(74,88,114,0.28)" stroke-dasharray="3,3"/>`;
    svg += `<text x="${padL - 8}" y="${yy + 4}" text-anchor="end" fill="#8b949e" font-size="10">${yFmt(val)}</text>`;
  }

  const uniqX = [...new Set(xs)].sort((a, b) => a - b);
  uniqX.forEach(xv => {
    svg += `<text x="${sx(xv)}" y="${H - 10}" text-anchor="middle" fill="#8b949e" font-size="10">R${xv}</text>`;
  });

  visible.forEach((s, idx) => {
    const sorted = [...s.pts].sort((a, b) => a.x - b.x);
    if (s.baseline && sorted.length === 1) {
      const p0 = sorted[0];
      const yy = sy(p0.y).toFixed(1);
      svg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="${s.color}" stroke-width="1.8" stroke-dasharray="6,4" opacity="0.85"/>`;
      svg += `<text x="${W - padR - 4}" y="${Math.max(padT + 10, Number(yy) - 5)}" text-anchor="end" fill="${s.color}" font-size="10" font-weight="700">${esc(s.label)}: ${yFmt(p0.y)}</text>`;
    } else {
      const lineD = sorted.map((p, i) => `${i === 0 ? 'M' : 'L'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' ');
      if (opts.area && sorted.length >= 2) {
        const areaD = lineD + ` L${sx(sorted[sorted.length - 1].x).toFixed(1)},${(H - padB).toFixed(1)} L${sx(sorted[0].x).toFixed(1)},${(H - padB).toFixed(1)} Z`;
        svg += `<path d="${areaD}" fill="url(#grad_${containerId}_${idx})"/>`;
      }
      svg += `<path d="${lineD}" fill="none" stroke="${s.color}" stroke-width="2.4"/>`;
    }
    sorted.forEach((p, pi) => {
      const cx = sx(p.x).toFixed(1), cy = sy(p.y).toFixed(1);
      svg += `<circle cx="${cx}" cy="${cy}" r="7" fill="transparent" class="hover-pt" data-sidx="${idx}" data-pidx="${pi}"/>`;
      svg += `<circle cx="${cx}" cy="${cy}" r="3.8" fill="${s.color}" stroke="#0c1016" stroke-width="1.3" pointer-events="none"/>`;
    });
  });

  svg += '</svg>';
  el.innerHTML = svg;

  // Bind rich floating HUD tooltips
  el.querySelectorAll('.hover-pt').forEach(node => {
    const s = visible[parseInt(node.getAttribute('data-sidx'), 10)];
    const p = [...s.pts].sort((a, b) => a.x - b.x)[parseInt(node.getAttribute('data-pidx'), 10)];
    node.addEventListener('mousemove', ev => showHudTip(ev, `${s.label} • Round ${p.x}`, p.rows));
    node.addEventListener('mouseleave', hideHudTip);
  });
}

function renderHeroLearningChart(data) {
  const fmt = heroMetric === 'forbidden_per_game'
      ? v => v.toFixed(2)
      : v => `${Math.round(v / 1000)}k`;

  const byLbl = {greedy: [], analytical: [], value_net: []};
  selectComparableBenchmarks(data.benchmarks).forEach(b => {
    if (!byLbl[b.label]) return;
    byLbl[b.label].push({
      x: b.round,
      y: b[heroMetric],
      rows: [
        ['Mean 6T DMG', Math.round(b.mean_6t_dmg).toLocaleString(), '#e6edf3'],
        ['Median DMG', Math.round(b.median_6t_dmg).toLocaleString(), '#9ecbff'],
        ['P90 Ceiling', Math.round(b.p90_6t_dmg).toLocaleString(), '#fde68a'],
        ['Mean Hits (Total)', `${b.mean_hits.toFixed(1)} (${(b.mean_hits / 6).toFixed(2)}/T)`, '#7ee787'],
        ['15-Hits / Game', b.forbidden_per_game.toFixed(2), '#eab308'],
        ['Games / Seed', `${b.num_games} (seed ${b.eval_seed || '?'})`, '#98a2b3'],
      ],
    });
  });

  renderRichLineChart('chartLearning', [
    {key: 'greedy', label: 'Greedy', color: '#98a2b3', pts: byLbl.greedy, baseline: true},
    {key: 'analytical', label: 'Analytical', color: '#4c9aff', pts: byLbl.analytical, baseline: true},
    {key: 'value_net', label: 'ValueNet', color: '#3fb950', pts: byLbl.value_net, baseline: false},
  ], fmt, {width: 1120, height: 270, area: true, zeroBase: true});
}

function renderBellmanChart(data) {
  const fmt = bellMetric === 'samples' ? v => `${Math.round(v)}` : v => v.toFixed(3);
  const tMeta = SERIES_META.filter(m => m.group === 'turn');
  const series = tMeta.map((m, idx) => {
    const t = idx + 1;
    return {
      key: m.key,
      label: m.label,
      color: m.color,
      pts: data.training_history.filter(r => r.turn === t).map(r => ({
        x: r.round,
        y: r[bellMetric],
        rows: [
          ['RMSE (Log)', r.rmse_log.toFixed(4), '#9ecbff'],
          ['Mean Residual', (r.mean_log_res >= 0 ? '+' : '') + r.mean_log_res.toFixed(4), '#fde68a'],
          ['Buffer Samples', r.samples.toLocaleString(), '#7ee787'],
          ['Mean True DMG', Math.round(r.mean_true_dmg).toLocaleString(), '#e6edf3'],
          ['Gen + Fit Time', `${r.elapsed_sec.toFixed(1)}s`, '#98a2b3'],
        ],
      })),
    };
  });
  renderRichLineChart('chartRmse', series, fmt, {
    width: 620,
    height: 235,
    area: false,
    zeroBase: (bellMetric !== 'mean_log_res')
  });
}

function renderStrategyChart(benchmarks) {
  const el = document.getElementById('chartStrategy');
  const dedup = selectComparableBenchmarks(benchmarks).filter(b => !hiddenSeries.has(b.label));
  const gr = dedup.filter(b => b.label === 'greedy').slice(-1);
  const an = dedup.filter(b => b.label === 'analytical').slice(-1);
  const vnAll = dedup.filter(b => b.label === 'value_net');
  const vn = vnAll.length > 6 ? [vnAll[0], ...vnAll.slice(-5)] : vnAll;
  const shown = [...gr, ...an, ...vn];

  if (!shown.length) {
    el.innerHTML = emptySvg('No benchmark runs visible.');
    return;
  }

  const W = 620, H = 235, padL = 46, padR = 16, padT = 26, padB = 38;
  const n = shown.length;
  const bw = Math.min(46, (W - padL - padR) / n * 0.68);
  const colors = {p: '#eab308', a: '#e05252', s: '#4c9aff', m: '#6e7681'};
  const plotH = H - padT - padB;

  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">`;
  svg += `<text x="${padL}" y="15" fill="#eab308" font-size="11">■ Pleiades</text>` +
      `<text x="${padL + 78}" y="15" fill="#e05252" font-size="11">■ Antares</text>` +
      `<text x="${padL + 150}" y="15" fill="#4c9aff" font-size="11">■ Scutum</text>` +
      `<text x="${padL + 220}" y="15" fill="#8b949e" font-size="11">■ Mixed</text>`;

  for (let i = 0; i <= 3; i++) {
    const yy = H - padB - plotH * i / 3;
    svg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="rgba(74,88,114,0.25)" stroke-dasharray="3,3"/>`;
    svg += `<text x="${padL - 6}" y="${yy + 4}" text-anchor="end" fill="#8b949e" font-size="10">${i * 2}T</text>`;
  }

  shown.forEach((b, i) => {
    const x = padL + (i + 0.5) * ((W - padL - padR) / n) - bw / 2;
    const tot = Math.max(1e-6, b.mean_pleiades + b.mean_antares + b.mean_scutum + b.mean_mixed);
    let curY = H - padB;
    for (const [k, v] of [['p', b.mean_pleiades], ['a', b.mean_antares], ['s', b.mean_scutum], ['m', b.mean_mixed]]) {
      const hh = (v / tot) * plotH;
      curY -= hh;
      svg += `<rect x="${x}" y="${curY}" width="${bw}" height="${hh}" fill="${colors[k]}" opacity="0.88" class="strat-bar" data-bidx="${i}"/>`;
    }
    svg += `<text x="${x + bw / 2}" y="${H - 12}" text-anchor="middle" fill="#98a2b3" font-size="10">${esc(b.label.slice(0, 4))} R${esc(b.round)}</text>`;
  });
  el.innerHTML = svg + '</svg>';

  el.querySelectorAll('.strat-bar').forEach(node => {
    const b = shown[parseInt(node.getAttribute('data-bidx'), 10)];
    node.addEventListener('mousemove', ev => showHudTip(ev, `${b.label} • Round ${b.round}`, [
      ['Pleiades Turns', b.mean_pleiades.toFixed(2), '#eab308'],
      ['Antares Turns', b.mean_antares.toFixed(2), '#e05252'],
      ['Scutum Turns', b.mean_scutum.toFixed(2), '#4c9aff'],
      ['Mixed Turns', b.mean_mixed.toFixed(2), '#98a2b3'],
      ['Mean 6T DMG', Math.round(b.mean_6t_dmg).toLocaleString(), '#7ee787'],
    ]));
    node.addEventListener('mouseleave', hideHudTip);
  });
}

function renderHitsEmChart(buckets) {
  const el = document.getElementById('chartHitsEm');
  const active = buckets.filter(b => b.count > 0);
  if (!active.length) {
    el.innerHTML = emptySvg('No cached EM states matching filter.');
    return;
  }

  const W = 620, H = 235, padL = 44, padR = 46, padT = 28, padB = 34;
  const bw = Math.min(48, (W - padL - padR) / active.length * 0.58);
  const plotH = H - padT - padB;

  let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%">`;
  svg += `<text x="${padL}" y="15" fill="#4c9aff" font-size="11">■ Avg Turn Hits (0–15)</text>` +
      `<text x="${padL + 150}" y="15" fill="#eab308" font-size="11">● P(15-Hit) %</text>` +
      `<text x="${padL + 245}" y="15" fill="#a78bfa" font-size="11">◆ P(12+ Hit) %</text>`;

  for (let h = 3; h <= 15; h += 3) {
    const yy = H - padB - (h / 15.0) * plotH;
    svg += `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="rgba(74,88,114,0.25)" stroke-dasharray="3,3"/>`;
    svg += `<text x="${padL - 6}" y="${yy + 4}" text-anchor="end" fill="#8b949e" font-size="10">${h}</text>`;
    svg += `<text x="${W - padR + 6}" y="${yy + 4}" text-anchor="start" fill="#eab308" font-size="10">${Math.round(h / 15 * 100)}%</text>`;
  }

  let pts15 = [], pts12 = [];
  active.forEach((b, i) => {
    const cx = padL + (i + 0.5) * ((W - padL - padR) / active.length);
    const barH = (b.avg_hits / 15.0) * plotH;
    svg += `<rect x="${cx - bw / 2}" y="${H - padB - barH}" width="${bw}" height="${barH}" rx="4" fill="rgba(76,154,255,.55)" stroke="#4c9aff" class="em-bar" data-idx="${i}"/>`;
    svg += `<text x="${cx}" y="${H - padB - barH - 5}" text-anchor="middle" fill="#cfe4ff" font-size="10" font-weight="700">${b.avg_hits}</text>`;
    svg += `<text x="${cx}" y="${H - 12}" text-anchor="middle" fill="#98a2b3" font-size="10">${b.bucket} (${b.count})</text>`;
    pts15.push({x: cx, y: H - padB - (b.avg_p15_pct / 100.0) * plotH, idx: i});
    pts12.push({x: cx, y: H - padB - (b.avg_p12_pct / 100.0) * plotH, idx: i});
  });

  if (pts12.length) {
    svg += `<path d="${pts12.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}" fill="none" stroke="#a78bfa" stroke-width="1.8" stroke-dasharray="4,3"/>`;
    pts12.forEach(p => {
      svg += `<circle cx="${p.x}" cy="${p.y}" r="3" fill="#a78bfa" pointer-events="none"/>`;
    });
  }
  if (pts15.length) {
    svg += `<path d="${pts15.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}" fill="none" stroke="#eab308" stroke-width="2.4"/>`;
    pts15.forEach(p => {
      svg += `<circle cx="${p.x}" cy="${p.y}" r="4" fill="#eab308" stroke="#0c1016" stroke-width="1.2" class="em-bar" data-idx="${p.idx}"/>`;
    });
  }
  el.innerHTML = svg + '</svg>';

  el.querySelectorAll('.em-bar').forEach(node => {
    const b = active[parseInt(node.getAttribute('data-idx'), 10)];
    node.addEventListener('mousemove', ev => showHudTip(ev, `Etched Memory ${b.bucket}`, [
      ['Sample States', b.count, '#98a2b3'],
      ['Avg Turn Hits', `${b.avg_hits} / 15`, '#4c9aff'],
      ['P(15-Hit Forbidden)', `${b.avg_p15_pct}%`, '#eab308'],
      ['P(12+ Hits)', `${b.avg_p12_pct}%`, '#a78bfa'],
    ]));
    node.addEventListener('mouseleave', hideHudTip);
  });
}

function renderActionHeatmap(actionMix) {
  const box = document.getElementById('actionMixTable');
  const cats = new Set();
  Object.values(actionMix).forEach(m => Object.keys(m).forEach(k => cats.add(k)));
  const catList = [...cats].sort();
  if (!catList.length) {
    box.innerHTML = '<div style="color:var(--muted);padding:16px;text-align:center">No cached turn decisions matching filters yet.</div>';
    return;
  }

  const catColors = {
    Pleiades: '#eab308', Antares: '#e05252', Scutum: '#4c9aff',
    HE: '#a78bfa', EX: '#3fb950', RE: '#f97316', BE: '#38bdf8', GL: '#fbbf24', DI: '#818cf8', AL: '#f472b6',
  };

  let tbl = '<table><thead><tr><th>Turn</th><th>Visual Share</th>' + catList.map(k => `<th>${esc(k)}</th>`).join('') + '</tr></thead><tbody>';
  for (let t = 1; t <= 6; t++) {
    const m = actionMix[String(t)] || {};
    const tot = Object.values(m).reduce((a, b) => a + b, 0);
    const bar = tot > 0
        ? '<div class="mix-bar">' + catList.map(k => {
      const v = m[k] || 0;
      if (!v) return '';
      const pct = (v / tot * 100).toFixed(1);
      return `<div style="width:${pct}%;background:${catColors[k] || '#6e7681'}" title="T${t} ${esc(k)}: ${v} (${pct}%)"></div>`;
    }).join('') + '</div>'
        : '<span style="color:var(--muted)">—</span>';

    tbl += `<tr><td><b>Turn ${t}</b></td><td>${bar}</td>` + catList.map(k => {
      const v = m[k] || 0;
      const pct = tot > 0 ? Math.round(v / tot * 100) : 0;
      const alpha = tot > 0 ? (0.08 + 0.45 * (v / tot)) : 0;
      const col = catColors[k] || '#9ecbff';
      return `<td><span class="heat-cell" style="background:${v ? col + Math.round(alpha * 255).toString(16).padStart(2, '0') : 'transparent'}">${v}${v ? ` <small style="color:var(--muted)">(${pct}%)</small>` : ''}</span></td>`;
    }).join('') + '</tr>';
  }
  box.innerHTML = tbl + '</tbody></table>';
}

function renderInsights(data) {
  const pills = [];
  const vnList = data.benchmarks.filter(b => b.label === 'value_net');
  const anList = data.benchmarks.filter(b => b.label === 'analytical');
  const grList = data.benchmarks.filter(b => b.label === 'greedy');

  const matchFor = (list, ref) => {
    if (!list.length) return null;
    if (!ref) return list[list.length - 1];
    const exact = list.filter(b => b.num_games === ref.num_games && b.eval_seed === ref.eval_seed);
    return (exact.length ? exact : list)[(exact.length ? exact : list).length - 1];
  };

  if (vnList.length && (grList.length || anList.length)) {
    const vnLast = vnList[vnList.length - 1];
    const grLast = matchFor(grList, vnLast);
    const anLast = matchFor(anList, vnLast);
    const refBase = grLast || anLast;
    const refName = grLast ? 'Greedy' : 'Analytical';
    const pct = ((vnLast.mean_6t_dmg / Math.max(1, refBase.mean_6t_dmg)) - 1.0) * 100;
    document.getElementById('anaGain').textContent = `${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%`;

    if (anLast) {
      const anPct = ((vnLast.mean_6t_dmg / Math.max(1, anLast.mean_6t_dmg)) - 1.0) * 100;
      document.getElementById('anaGainSub').textContent =
          `vs ${refName} • vs Analytical: ${anPct >= 0 ? '+' : ''}${anPct.toFixed(1)}%`;
      pills.push(
          `ValueNet vs Analytical: <b>${anPct >= 0 ? '+' : ''}${anPct.toFixed(1)}%</b> ` +
          `(${Math.round(vnLast.mean_6t_dmg / 1000)}k vs ${Math.round(anLast.mean_6t_dmg / 1000)}k)`
      );
      if (vnLast.num_games !== anLast.num_games || vnLast.eval_seed !== anLast.eval_seed) {
        pills.push(`Seed/game mismatch (${vnLast.num_games}g vs ${anLast.num_games}g) — click Run Quick Benchmark to align`);
      }
    } else {
      document.getElementById('anaGainSub').textContent =
          `${Math.round(vnLast.mean_6t_dmg / 1000)}k vs ${Math.round(refBase.mean_6t_dmg / 1000)}k ${refName}`;
    }
    if (grLast) {
      pills.push(`ValueNet vs Greedy: <b>${pct >= 0 ? '+' : ''}${pct.toFixed(1)}%</b> 6-Turn DMG`);
    }
  } else {
    document.getElementById('anaGain').textContent = '—';
    document.getElementById('anaGainSub').textContent = 'Run Quick Benchmark to measure';
  }

  const activeEm = data.hits_vs_em.filter(b => b.count > 0);
  if (activeEm.length) {
    const bestEm = activeEm.reduce((a, b) => (b.avg_p15_pct > a.avg_p15_pct ? b : a));
    pills.push(`Peak 15-Hit rate in cache: <b>${bestEm.avg_p15_pct}%</b> at <b>${bestEm.bucket} EM</b>`);
  }

  const t1Mix = data.action_mix['1'] || {};
  const t1Best = Object.entries(t1Mix).sort((a, b) => b[1] - a[1])[0];
  if (t1Best) {
    pills.push(`Most frequent Turn-1 recommendation: <b>${esc(t1Best[0])}</b> (${t1Best[1]} states)`);
  }

  document.getElementById('anaInsights').innerHTML = pills.map(p => `<span class="insight-pill">${p}</span>`).join('');
}

function renderAllAnaCharts(data) {
  renderHeroLearningChart(data);
  renderStrategyChart(data.benchmarks);
  renderHitsEmChart(data.hits_vs_em);
  renderBellmanChart(data);
  renderActionHeatmap(data.action_mix);
}

async function loadAnalytics() {
  applyLegendState();
  renderLegendPills();

  const f = document.getElementById('anaE2Filter').value;
  const tf = document.getElementById('anaTurnFilter').value;
  const data = await api(`/api/analytics?e2=${f}&turn=${tf}`);
  lastAnaData = data;
  const c = data.counts;

  document.getElementById('anaCached').textContent = c.cached_states.toLocaleString();
  document.getElementById('anaCachedSub').textContent = `${c.stale_cached_states} stale (v<latest)`;
  document.getElementById('anaBellman').textContent = c.bellman_samples_total.toLocaleString();
  document.getElementById('anaBellSub').textContent = `${c.training_round_entries} turn updates`;
  document.getElementById('anaGames').textContent = c.benchmark_games_total.toLocaleString();
  document.getElementById('anaGamesSub').textContent = `${(c.benchmark_games_total * 6).toLocaleString()} turns played`;
  document.getElementById('anaDbSize').textContent = `${c.db_size_kb} KB`;
  document.getElementById('anaRoundsSub').textContent = `${c.max_round} overnight round(s)`;
  document.getElementById('anaTurns').textContent = c.trained_turns.map((on, i) => (on ? `T${i + 1}` : '·')).join(' ');
  document.getElementById('anaModelSub').textContent = c.model_exists ? `${c.model_size_kb} KB` : 'Analytical fallback';

  const cbt = Object.entries(c.cached_by_turn).map(([t, v]) => `T${t}:${v}`).join(' ');
  const bbt = Object.entries(c.bellman_by_turn).map(([t, v]) => `T${t}:${v}`).join(' ');
  document.getElementById('anaDetailLine').textContent =
      `Model: ${c.model_exists ? `${c.model_size_kb} KB (${c.model_mtime})` : 'Untrained'} | ` +
      `Cached by Turn: [${cbt || 'none'}] | Replay Buffers: [${bbt || 'none'}]`;

  renderInsights(data);
  renderAllAnaCharts(data);
}

async function runQuickBench() {
  const btn = document.getElementById('benchBtn');
  btn.disabled = true;
  btn.textContent = 'Running 20 games...';
  try {
    await api('/api/run_benchmark', {num_games: 20});
    await loadAnalytics();
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${iconHtml('play_move')} Run Quick Benchmark (20 Games)`;
  }
}