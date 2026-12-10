let trainPollHandle = null;
let trainWasRunning = false;
let trainPollSeq = 0;

// One request at a time; paused while the tab is hidden; slower when another view is open.
function scheduleTrainPoll(ms) {
  clearTimeout(trainPollHandle);
  trainPollHandle = null;
  if (!document.hidden) trainPollHandle = setTimeout(pollTrainingStatus, ms);
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    clearTimeout(trainPollHandle);
    trainPollHandle = null;
  } else if (trainWasRunning) {
    pollTrainingStatus();
  }
});
let trLastLogsOpen = false;

function initDeadlineInput() {
  const el = document.getElementById('trUntil');
  if (!el.value) {
    const d = new Date(Date.now() + 8 * 3600 * 1000);
    el.value = `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
  updateTrainPreview();
}

function updateTrainPreview() {
  const until = document.getElementById('trUntil').value.trim();
  const th = document.getElementById('trThreads').value.trim();
  const pri = document.getElementById('trPriority').value;
  const brE = document.getElementById('trBreakEvery').value || '60';
  const brL = document.getElementById('trBreakLen').value || '5';
  const thLabel = th ? `${th} thread(s)` : (until ? 'All CPU cores (auto)' : '2 threads');
  const priLabel = pri || (until ? 'normal' : 'below_normal');
  const modeTxt = until ? `Continuous rounds until ${until}` : 'Single-round training';
  document.getElementById('trPreviewText').textContent =
      `${modeTxt} • ${thLabel} (${priLabel}) • ${brL}m break every ${brE}m`;
}

function toggleLastTrainLogs() {
  trLastLogsOpen = !trLastLogsOpen;
  document.getElementById('trLastLogsWrap').style.display = trLastLogsOpen ? 'block' : 'none';
}

function formatSec(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function renderColoredLogs(el, lines) {
  el.innerHTML = lines.map(line => {
    const esc = escapeHtml(line);
    const low = line.toLowerCase();
    if (low.includes('error') || low.includes('traceback') || low.includes('exception')) {
      return `<div class="log-line-err">${esc}</div>`;
    }
    if (line.includes('[Break]')) return `<div class="log-line-brk">${esc}</div>`;
    if (line.includes('[Benchmark')) return `<div class="log-line-bmk">${esc}</div>`;
    if (line.includes('[Offline') || line.includes('[Campaign]')) return `<div class="log-line-off">${esc}</div>`;
    return `<div>${esc}</div>`;
  }).join('');
  el.scrollTop = el.scrollHeight;
}

async function startTraining() {
  try {
    const thRaw = document.getElementById('trThreads').value.trim();
    await api('/api/train/start', {
      until: document.getElementById('trUntil').value.trim() || null,
      games: parseInt(document.getElementById('trGames').value || '80', 10),
      samples_per_turn: parseInt(document.getElementById('trSamples').value || '240', 10),
      draws: parseInt(document.getElementById('trDraws').value || '6', 10),
      opening_hands: parseInt(document.getElementById('trBook').value || '15', 10),
      threads: thRaw ? parseInt(thRaw, 10) : null,
      priority: document.getElementById('trPriority').value || null,
      break_every_min: parseFloat(document.getElementById('trBreakEvery').value || '60'),
      break_mins: parseFloat(document.getElementById('trBreakLen').value || '5'),
    });
    pollTrainingStatus();
  } catch (e) { toast(e.message, 'error'); }
}

async function sendTrainCmd(cmd) {
  if (cmd === 'stop') {
    const btn = document.getElementById('trStopBtn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Stopping...';
    }
  }
  await api('/api/train/command', { cmd });
  pollTrainingStatus();
}

async function pollTrainingStatus() {
  clearTimeout(trainPollHandle);
  trainPollHandle = null;
  const mine = ++trainPollSeq;
  const t0 = performance.now();
  let st;
  try {
    st = await api('/api/train/status');
  } catch (e) {
    toast(e.message, 'error');
    if (trainWasRunning) scheduleTrainPoll(3000);
    return;
  }
  if (mine !== trainPollSeq) return;
  const latencyMs = Math.round(performance.now() - t0);
  const running = st.running;

  document.getElementById('trSetupView').style.display = running ? 'none' : 'block';
  document.getElementById('trMissionView').style.display = running ? 'flex' : 'none';
  document.getElementById('trainHeaderBadge').style.display = running ? 'inline-block' : 'none';

  const logs = st.logs || [];
  if (!running) {
    const stopBtn = document.getElementById('trStopBtn');
    if (stopBtn) {
      stopBtn.disabled = false;
      stopBtn.innerHTML = `${iconHtml('stop')} Stop Safely`;
    }
    if (logs.length) {
      document.getElementById('trShowLastLogBtn').style.display = 'inline-block';
      renderColoredLogs(document.getElementById('trLastConsole'), logs);
    }
    if (trainWasRunning) {                       // a run just finished: pick up the new weights
      trainWasRunning = false;
      api('/api/reload_model', {}).catch(() => {});
    }
    return;
  }
  trainWasRunning = true;

  const m = st.meta || {};
  const cfg = st.config || {};
  const met = st.metrics || {};

  // Top floating pill
  const isBreak = m.phase === 'breaking';
  const stopping = !!st.stop_requested;
  const badge = document.getElementById('trLiveBadge');
  badge.textContent = stopping ? '⏸ STOPPING...' : (isBreak ? '⏸ COOLING BREAK' : '● TRAINING');
  badge.className = 'badge ' + ((isBreak || stopping) ? 'warn' : 'live');
  document.getElementById('trLivePhaseText').textContent = stopping
      ? 'Cancelling active solver batch safely...'
      : (isBreak
          ? `Cooling Break (${m.break_remaining_sec || 0}s left)`
          : `Round ${m.round || 1} • ${m.phase || 'active'}${m.turn ? ' (Turn ' + m.turn + '/6)' : ''}`);
  document.getElementById('trElapsedText').textContent = `Elapsed ${formatSec(met.elapsed_sec)}`;
  document.getElementById('trSkipBtn').disabled = !isBreak || stopping;
  const stopBtn = document.getElementById('trStopBtn');
  if (stopBtn) {
    stopBtn.disabled = stopping;
    stopBtn.innerHTML = stopping ? 'Stopping...' : `${iconHtml('stop')} Stop Safely`;
  }
  applyBgRenderState();

  // Bottom-Left: Config Summary
  document.getElementById('trActiveCfgBox').innerHTML = [
    ['Deadline', cfg.until || 'Single Round'],
    ['Threads', `${cfg.threads || '-'} (${cfg.priority || '-'})`],
    ['Games / Round', cfg.games || '-'],
    ['Samples / Turn', cfg.samples_per_turn || '-'],
    ['Draws / State', cfg.draws || '-'],
    ['Book Hands', cfg.opening_hands || '-'],
    ['Cooling Break', `${cfg.break_mins || 5}m / ${cfg.break_every_min || 60}m`],
    ['Worker PID', cfg.pid || '-'],
  ].map(([k, v]) => `<div class="tr-kv-row"><span>${k}</span><b>${escapeHtml(String(v))}</b></div>`).join('');

  // Bottom-Center: Terminal
  document.getElementById('trLogCount').textContent = `${logs.length} lines`;
  renderColoredLogs(document.getElementById('trConsole'), logs);

  // Bottom-Right: System Utility Monitor
  const cpuPct = met.cpu_pct !== null && met.cpu_pct !== undefined ? met.cpu_pct : null;
  document.getElementById('trCpuTxt').textContent = cpuPct !== null ? `${cpuPct}% (${met.cpu_cores} cores)` : 'Sampling...';
  document.getElementById('trCpuBar').style.width = `${cpuPct || 0}%`;

  const ramPct = met.sys_ram_pct !== null && met.sys_ram_pct !== undefined ? met.sys_ram_pct : null;
  document.getElementById('trRamTxt').textContent = ramPct !== null ? `${ramPct}% (${met.sys_ram_used_gb}/${met.sys_ram_total_gb} GB)` : '—';
  document.getElementById('trRamBar').style.width = `${ramPct || 0}%`;

  document.getElementById('trProcRamTxt').textContent = met.proc_ram_mb !== null && met.proc_ram_mb !== undefined ? `${met.proc_ram_mb} MB` : '— MB';
  document.getElementById('trLatencyTxt').textContent = `${latencyMs} ms`;
  document.getElementById('trErrCountTxt').textContent = String(met.error_count || 0);

  const errBox = document.getElementById('trErrBox');
  if (met.recent_errors && met.recent_errors.length) {
    errBox.classList.add('has-err');
    errBox.textContent = met.recent_errors.join('\n');
  } else {
    errBox.classList.remove('has-err');
    errBox.textContent = 'No runtime errors detected.';
  }

  scheduleTrainPoll(currentView === 'train' ? 1000 : 5000);
}

async function runReplay() {
  const out = await api('/api/sim/replay', {
    seed: parseInt(document.getElementById('repSeed').value || '42', 10),
    initial_em: parseInt(document.getElementById('repEm').value || '25', 10),
    base_tentacle_dmg: parseFloat(document.getElementById('repTent').value || '0'),
    has_e2: document.getElementById('repE2').checked,
  });
  document.getElementById('replayOut').textContent =
    `Seed ${out.seed}: ${Math.round(out.total_dmg).toLocaleString()} 6T DMG | ${out.total_hits} Hits (${out.forbidden_count} Forbidden) | P/A/S/M=${out.pleiades_turns}/${out.antares_turns}/${out.scutum_turns}/${out.mixed_turns} | Final EM=${out.final_em}, Buff=+${out.final_buff_pct}%`;
}