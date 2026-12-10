// printcad's headless driver for the support-fins engine.
//
// Reads a triangle soup from a binary file (float64, 9 per face, already in the
// PRINT POSE -- see lib/fins.py, which applies the 3MF's placement transform
// before it gets here), runs the upstream engine, and writes the fin + pad
// triangles back out as a binary float32 soup plus a JSON stats line on stdout.
//
// Binary rather than JSON on the wire because a 64k-face part is ~7 MB of
// float text and the parse dominated the runtime.
//
// Frame contract, inherited from fins_entry.js: the engine seats the part with
// its XY bbox centre at the origin and its lowest point at z=0, and emits fins
// in that seated frame. It reports the offset it applied, so the caller maps a
// fin back onto the part with  world = seated - offset. lib/fins.py does that.
import fs from 'fs';
import { computeFins } from './fins_entry.js';

const [, , inPath, outPath, optsJson] = process.argv;
if (!inPath || !outPath) {
  console.error('usage: cli.mjs <in.f64> <out.f32> [opts-json]');
  process.exit(2);
}

const buf = fs.readFileSync(inPath);
// Node may hand back a Buffer whose byteOffset is not 8-aligned; copy if so,
// because a Float64Array view requires alignment and throws otherwise.
const aligned = (buf.byteOffset % 8 === 0)
  ? new Float64Array(buf.buffer, buf.byteOffset, buf.length / 8)
  : new Float64Array(Uint8Array.from(buf).buffer);

const opts = optsJson ? JSON.parse(optsJson) : {};

let r;
try {
  r = computeFins(aligned, opts);
} catch (err) {
  console.error(JSON.stringify({ error: String(err && err.message || err) }));
  process.exit(1);
}

fs.writeFileSync(outPath, Buffer.from(
  r.triangles.buffer, r.triangles.byteOffset, r.triangles.byteLength));

// stdout is the machine channel: exactly one JSON object, nothing else.
process.stdout.write(JSON.stringify({
  offset: r.offset,
  stats: r.stats,
  faces: r.triangles.length / 9,
}));
