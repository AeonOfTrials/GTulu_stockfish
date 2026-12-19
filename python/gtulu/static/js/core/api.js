// Typed wrappers around the local HTTP API: the only place in the new front end that knows the URLs.
async function request(url, body = null) {
  const opts = body !== null
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : {};
  let res;
  try {
    res = await fetch(url, opts);
  } catch (e) {
    throw new Error('Cannot reach the GTulu server - is it still running?');
  }
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    if (res.ok) throw new Error('The server sent an unreadable response.');
  }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status} ${res.statusText})`);
  return data;
}

export const api = {
  state: () => request('/api/state'),
  newCombat: body => request('/api/new', body),
  drawTurn: (cards, runes) => request('/api/draw_turn', { cards, runes }),
  play: action => request('/api/play', { action }),
  applyLine: actions => request('/api/apply_line', { actions }),
  rankHerald: options => request('/api/rank_herald', { options }),
  resolveHerald: chosen => request('/api/resolve_herald', { chosen }),
  resolveBeckon: cards => request('/api/resolve_beckon', { cards }),
  resolveExpand: runes => request('/api/resolve_expand', { runes }),
  resolveAlter: cards => request('/api/resolve_alter', { cards }),
  resolveRecast: (cards, runes) => request('/api/resolve_recast', { cards, runes }),
  analyzeStart: (ms, bypassCache) => request('/api/analyze_start', { time_limit_ms: ms, bypass_cache: bypassCache }),
  cancel: () => request('/api/cancel', {}),
  undo: () => request('/api/undo', {}),
  importSave: raw => request('/api/import', { raw }),
  exportSave: async () => (await fetch('/api/export')).text(),
  presets: () => request('/api/presets'),
  savePreset: preset => request('/api/presets/save', preset),
};
