"""./cad fins — the frame contract, and the failure the buttress shipped.

The defect this guards is not a crash: it is fins that build, pass every
integrity check, and brace nothing.

`lib/fins.py` moves geometry through THREE frames — the part's model frame
(what part.scad is written in), the plate frame (the 3MF's <item transform>
applied, which is where an overhang actually points at the bed), and the
engine's own seated frame (part centred on the origin, lowest point at z=0).
Get any hop wrong and the fins land somewhere plausible-looking and useless.
That is precisely the class of bug tests/test_pose_frames.py exists for, one
level up.

The second case is the one that cost a print: a fin with a gap but no grab.
libs/print_buttress.scad's triangle stood beside the part and touched it only
through a two-layer neck; in PETG that neck yielded and welded on. The engine's
answer is TINES, and `--no-tines` must be visibly different from the default,
or the mode that failed is silently what we ship.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import trimesh

PROJ = Path(__file__).resolve().parent.parent
ENGINE = PROJ / "libs" / "support-fins" / "engine" / "cli.mjs"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not ENGINE.exists(),
    reason="./cad fins needs Node.js and the vendored support-fins engine",
)


def _tilted_cube(size=40.0, deg=45.0):
    """A cube rotated about X: the canonical near-zero-bed-contact part, and
    the shape FIN-SPEC.md's own numbers were demonstrated on."""
    m = trimesh.creation.box(extents=[size, size, size])
    m.apply_transform(trimesh.transformations.rotation_matrix(
        np.radians(deg), [1, 0, 0]))
    m.apply_translation([0, 0, -m.bounds[0][2]])
    return m


def _run_engine(mesh, opts=None, tmp_path=None):
    tri = np.asarray(mesh.triangles, dtype=np.float64).reshape(-1)
    fin_in = tmp_path / "in.f64"
    fin_out = tmp_path / "out.f32"
    tri.tofile(fin_in)
    proc = subprocess.run(
        ["node", str(ENGINE), str(fin_in), str(fin_out), json.dumps(opts or {})],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    raw = np.fromfile(fin_out, dtype=np.float32)
    return report, raw


def test_engine_produces_tines_and_braces_on_a_tilted_cube(tmp_path):
    """The baseline: on the shape the spec is written around, fins appear.

    If this ever returns zero, the vendored engine is broken or mis-wired —
    every other assertion here would pass vacuously on an empty mesh.
    """
    report, raw = _run_engine(_tilted_cube(), {"layerHeight": 0.2}, tmp_path)
    st = report["stats"]
    assert st["braces"] >= 1, f"no braces on a 45 deg cube: {st}"
    assert st["tines"] >= 1, f"a fin with no tines is the mode that FAILED: {st}"
    assert raw.size > 0


def test_tines_are_what_no_tines_removes(tmp_path):
    """--no-tines must actually change the geometry.

    The buttress's whole defect was gap-without-grab. If the flag were a no-op
    the tool would quietly ship that same failure while reporting fins.
    """
    with_t, _ = _run_engine(_tilted_cube(), {"tines": True}, tmp_path)
    without, _ = _run_engine(_tilted_cube(), {"tines": False}, tmp_path)
    assert with_t["stats"]["tines"] > 0
    assert without["stats"]["tines"] == 0
    assert with_t["stats"]["tines"] != without["stats"]["tines"]


def test_tine_height_tracks_layer_height(tmp_path):
    """A tine MUST be exactly one layer (FIN-SPEC.md): at 1.5 layers it stops
    printing as a single continuous bead, which is the entire mechanism."""
    _, raw_a = _run_engine(_tilted_cube(), {"layerHeight": 0.2}, tmp_path)
    _, raw_b = _run_engine(_tilted_cube(), {"layerHeight": 0.3}, tmp_path)
    # Compare the GEOMETRY, not the face count: at 0.2 and 0.3 the fins have
    # the same number of triangles and only the tine thickness differs, so a
    # count test passes while the tines are the wrong height.
    assert not (raw_a.size == raw_b.size and np.array_equal(raw_a, raw_b)), (
        "layer height had no effect on the fins — tine height is probably "
        "hard-coded, so it will not be one layer at any other setting")


def test_fins_land_in_the_model_frame_not_the_plate_frame(tmp_path):
    """The frame hop that would put fins metres away from the part.

    lib/fins.py computes in plate coordinates and maps back to model
    coordinates. A part built by ./cad sits at a plate offset (print_profile
    centres the build items), so if the inverse transform were dropped the
    fins would come back offset by that translation — still watertight, still
    'valid', and nowhere near the part.
    """
    import sys
    sys.path.insert(0, str(PROJ / "lib"))
    import fins as fins_mod

    name = "dessicant_cartridge_tilt45"
    built = PROJ / "out" / name / f"{name}.3mf"
    if not built.exists():
        pytest.skip(f"{name} not built")

    mesh, xf = fins_mod.posed_mesh(name)
    # The 3MF carries a real plate offset, which is the thing that would break
    # the round trip if it were ignored.
    assert not np.allclose(xf[:3, 3], 0), (
        "expected a non-zero plate transform; this test cannot detect the bug "
        "on a part sitting at the origin")

    finstl = PROJ / "parts" / name / "fins.stl"
    if not finstl.exists():
        pytest.skip("fins.stl not generated yet")
    fins = trimesh.load(str(finstl))

    # Model frame: the cartridge source is written with its min corner near the
    # origin, so fins must overlap the UNTRANSFORMED part's bbox, not the
    # plate-offset one.
    scene = trimesh.load(str(built), force="scene")
    raw = scene.geometry["cartridge"]
    lo_p, hi_p = raw.bounds[0], raw.bounds[1]
    lo_f, hi_f = fins.bounds[0], fins.bounds[1]
    overlap = np.minimum(hi_p, hi_f) - np.maximum(lo_p, lo_f)
    assert (overlap > 0).all(), (
        f"fins do not overlap the part in the model frame — plate/model frames "
        f"crossed. part {lo_p}..{hi_p}, fins {lo_f}..{hi_f}")


def test_fins_stand_on_the_bed(tmp_path):
    """A fin that starts in mid-air supports nothing.

    The engine reports floating pieces itself; this asserts the ones we ship
    actually reach z=0, which is what makes them a prop rather than a
    decoration hanging off the side of the part.
    """
    finstl = PROJ / "parts" / "dessicant_cartridge_tilt45" / "fins.stl"
    if not finstl.exists():
        pytest.skip("fins.stl not generated yet")
    fins = trimesh.load(str(finstl))
    assert fins.bounds[0][2] < 0.05, (
        f"lowest fin point is z={fins.bounds[0][2]:.3f}, not on the bed")
    # Every wall body (the tall ones) must touch down; tine bodies float by design.
    bodies = fins.split(only_watertight=False)
    tall = [b for b in bodies if (b.bounds[1][2] - b.bounds[0][2]) > 5.0]
    assert tall, "no wall-like fin bodies at all"
    for b in tall:
        assert b.bounds[0][2] < 0.05, (
            f"a {b.bounds[1][2]:.1f} mm fin wall starts at z={b.bounds[0][2]:.2f} "
            "— it is floating, and braces nothing")


def test_fins_do_not_brace_the_previous_run_s_fins(tmp_path):
    """Regenerating fins must be idempotent, not cumulative.

    SHIPPED, 2026-09-27. `./cad fins` reads the built 3MF — which, once the
    fins are wired in as an object, CONTAINS the previous run's fins. Braced as
    if they were part of the model, 2 braces / 0.68 cm3 became 6 braces /
    12.54 cm3 in one rebuild, and would have grown again every time. Nothing
    downstream catches it: the result is watertight, single-bodied per object
    and on-spec, just steadily heavier.
    """
    import sys
    sys.path.insert(0, str(PROJ / "lib"))
    import fins as fins_mod

    name = "dessicant_cartridge_tilt45"
    built = PROJ / "out" / name / f"{name}.3mf"
    if not built.exists():
        pytest.skip(f"{name} not built")

    scene = trimesh.load(str(built), force="scene")
    if "fins" not in scene.geometry:
        pytest.skip("fins not wired into this part's objects yet")

    mesh, _ = fins_mod.posed_mesh(name)
    # The mesh handed to the engine must not include the fins object.
    fin_faces = len(scene.geometry["fins"].faces)
    total = sum(len(g.faces) for g in scene.geometry.values())
    assert len(mesh.faces) == total - fin_faces, (
        "posed_mesh() fed the existing fins back into the engine — the next "
        "run would brace its own braces")


def test_fins_stay_a_separate_solid(tmp_path):
    """Fins must be their own object in the 3MF, never unioned into the part.

    Unioned, they are not sacrificial any more — they are the part, and the
    user carves them off, which is exactly what went wrong on the cartridge.
    """
    built = PROJ / "out" / "dessicant_cartridge_tilt45" / "dessicant_cartridge_tilt45.3mf"
    if not built.exists():
        pytest.skip("not built")
    scene = trimesh.load(str(built), force="scene")
    names = set(scene.geometry.keys())
    assert {"cartridge", "fins"} <= names, (
        f"expected the fins kept as their own object, got {names}")
