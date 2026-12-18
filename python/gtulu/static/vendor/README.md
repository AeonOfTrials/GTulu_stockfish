# Vendored front-end libraries (offline, no CDN)

| File | What | Version | Licence |
| :--- | :--- | :--- | :--- |
| `htm-preact.js` | `htm/preact/standalone.module.js`: htm (tagged-template JSX) bundled with Preact and `preact/hooks` as one ES module | htm 3.1.1 (bundles Preact 10.x) | htm: Apache-2.0 (`LICENSE-htm.txt`), Preact: MIT (`LICENSE-preact.txt`) |

Update: `npm pack htm@3`, copy `package/preact/standalone.module.js` over `htm-preact.js`, refresh the licence files.
Nothing here is loaded from the internet at run time.
