// Entry point of the Preact front end. The other views are still the classic scripts; they find the Live view
// through window.liveView (activate / deactivate on view switches, presets shared with the hub).
import { mountLive } from './views/live.js';
import * as store from './core/store.js';

mountLive(document.getElementById('liveRoot'));
window.liveView = {
  activate: store.activate,
  deactivate: store.deactivate,
  refresh: () => store.refresh(false),
  setPresets: store.setPresets,
  startFromPreset: store.startFromPreset,
  rerender: () => store.setState({}),
};
