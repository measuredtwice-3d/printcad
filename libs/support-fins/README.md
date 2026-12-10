# support-fins (vendored)

The breakaway support fin engine from
[gittrahan/support-fins](https://github.com/gittrahan/support-fins), MIT
licensed. Upstream is a browser app at printfins.com; only its **geometry
engine** is vendored here — none of the UI, Three.js, STEP import or plugins.

`UPSTREAM-COMMIT` records the commit these files were taken from.

## Why this is here

printcad's own `buttress()` (`libs/print_buttress.scad`) was a gap with no grab
and welded itself into a PETG part. This engine implements the "gap **and**
grab" fin — a standoff wall plus horizontal one-layer tines — which is the part
we were missing. `FIN-SPEC.md` is upstream's spec and explains every number.

## How printcad drives it

```
lib/fins.py  ->  engine/cli.mjs  ->  engine/fins_entry.js  ->  web/*.js
```

`./cad fins <part>` reads the built `out/<part>/part.3mf`, applies the plate
transform so the part is measured **in its print pose**, runs the engine, and
maps the result back into model coordinates. Node.js is required for this one
command and nothing else in printcad.

## Local modifications

Kept deliberately minimal so the vendored tree can be re-synced:

1. `engine/fins_entry.js` — import paths changed from `../../../web/` to
   `../web/` to match this flatter layout. Nothing else.
2. `engine/cli.mjs` — **added by printcad**, not upstream. A stdin/stdout
   wrapper so Python can call the engine with a binary triangle soup.

`web/` is unmodified upstream.

## Re-syncing

Replace `web/`, re-apply modification (1), keep `cli.mjs`, update
`UPSTREAM-COMMIT`, then run `.venv/bin/python -m pytest tests/test_fins.py` —
it pins the frame contract and the tines-vs-no-tines behaviour, which are the
two things a silent upstream change would break.
