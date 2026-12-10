# three-web

Vendored for `./cad web` (lib/web.py, lib/web_viewer.html), so the viewer
works offline and never depends on a CDN being reachable.

| file | from | licence |
|---|---|---|
| three.module.js | three@0.170.0 `build/three.module.min.js` | MIT (LICENSE-three) |
| OrbitControls.js, BufferGeometryUtils.js, CSS2DRenderer.js | three@0.170.0 `examples/jsm/` | MIT |
| three-mesh-bvh.js | three-mesh-bvh@0.8.3 `build/index.module.js` | MIT (LICENSE-three-mesh-bvh) |

The addons import the bare specifier `'three'`, which the page's import map
resolves to `/vendor/three.module.js`. Upgrade all of them together.
