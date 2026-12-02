let trainPollTimer = null;

function initDeadlineInput() {
  const el = document.getElementById('trUntil');
  if (!el.value) {
    const d = new Date(Date.now() + 8 * 3600 * 1000);
    el.value = `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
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
  } catch (e) { alert(e.message); }
}

async function sendTrainCmd(cmd) {
  await api('/api/train/command', { cmd });
  pollTrainingStatus();
}

async function pollTrainingStatus() {
  const st = await api('/api/train/status');
  const running = st.running;
  document.getElementById('trStartBtn').disabled = running;
  document.getElementById('trStopBtn').disabled = !running;
  document.getElementById('trSkipBtn').disabled = !(running && st.meta && st.meta.phase === 'breaking');
  document.getElementById('trainHeaderBadge').style.display = running ? 'inline-block' : 'none';

  const m = st.meta || {};
  document.getElementById('trStatusLine').textContent = running
    ? `Running | Round ${m.round || 1} | Phase: ${m.phase || 'active'} ${m.turn ? '(T' + m.turn + ')' : ''} ${m.break_remaining_sec ? '(Break: ' + m.break_remaining_sec + 's left)' : ''} | Threads: ${m.threads || '-'} (${m.priority || '-'})`
    : `Idle${st.exit_code !== null ? ' (last exit code=' + st.exit_code + ')' : ''}`;

  const con = document.getElementById('trConsole');
  if (st.logs && st.logs.length) {
    con.textContent = st.logs.join('\n');
    con.scrollTop = con.scrollHeight;
  }

  if (running && !trainPollTimer) {
    trainPollTimer = setInterval(pollTrainingStatus, 1000);
  } else if (!running && trainPollTimer) {
    clearInterval(trainPollTimer);
    trainPollTimer = null;
    api('/api/reload_model', {}).catch(() => {});
  }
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