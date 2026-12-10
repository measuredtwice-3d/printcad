"""The bridges check: the SPAN of a flat ceiling, not its area.

spirit_box (2026-10-18): a 35.5 mm micro:bit-seat ceiling with 265 grille
holes through it, and 27.6 mm battery-pocket roofs, were reported as "bridges
the P2S handles" because the only number the checker gave was
`overhang_bridge_mm2` -- an area, which says nothing about how far the bead
has to travel through air. These cases pin the span measurement: the short
way across, holes through the ceiling not counted as support, a chamfer
counted as support, and a shelf held on one side read as a cantilever.

The measurement follows earthtojake/text-to-cad (MIT): a region of near-flat
down-facing triangles is held where the triangle across its edge descends (a
wall below); its span is twice the farthest any point lies from those edges
when that point is among them, else it is a cantilever of that reach.

Also here: a check that could not run says so, and is never a silent pass.
"""

from __future__ import annotations

import numpy as np
import pytest
import trimesh

import inspect_mesh


def _status(report, name):
    return next((c["status"] for c in report.checks if c["name"] == name), None)


def _detail(report, name):
    return next((c["detail"] for c in report.checks if c["name"] == name), "")


def _box(size, centre):
    b = trimesh.creation.box(size)
    b.apply_translation(centre)
    return b


def _block_with_cavity(cw, cd, ch=6.0, wall=3.0, floor=2.0, roof=2.0):
    """A closed cavity cw x cd under a roof: its ceiling held on four sides."""
    w, d, h = cw + 2 * wall, cd + 2 * wall, floor + ch + roof
    outer = _box([w, d, h], [0, 0, h / 2])
    cavity = _box([cw, cd, ch], [0, 0, floor + ch / 2])
    return trimesh.boolean.difference([outer, cavity], engine="manifold")


def _bridges(mesh, spec=None):
    r = inspect_mesh.Report()
    inspect_mesh._check_bridges(r, mesh, spec)
    return r


def test_a_cube_has_no_bridges():
    r = _bridges(_box([20, 20, 20], [0, 0, 10]))
    assert _status(r, "bridges") == inspect_mesh.PASS
    assert r.metrics["bridge_span_max_mm"] is None


def test_span_is_the_short_way_across():
    """A 12 x 60 roof spans 12, not 60 -- the slicer bridges the short way."""
    r = _bridges(_block_with_cavity(12, 60))
    span = r.metrics["bridge_span_max_mm"]
    assert span == pytest.approx(12.0, abs=0.5), span
    assert _status(r, "bridges") == inspect_mesh.PASS


def test_spirit_box_ceiling_warns_and_says_where():
    """35.5 x 52 mm (the micro:bit seat): over 25 mm, a redesign, with the
    place and the number in the detail."""
    r = _bridges(_block_with_cavity(35.5, 52))
    span = r.metrics["bridge_span_max_mm"]
    assert span == pytest.approx(35.5, abs=0.6), span
    assert _status(r, "bridges") == inspect_mesh.WARN
    detail = _detail(r, "bridges")
    assert "35." in detail and "z" in detail, detail
    x, y, z = r.metrics["bridges"][0]["xyz"]
    assert abs(x) < 2 and z == pytest.approx(8.0, abs=0.05), (x, y, z)


def test_grille_holes_do_not_hold_up_a_ceiling():
    """spirit_box's grille: holes through a roof end every bead in mid-air;
    their walls rise from the ceiling and carry nothing, so the span is the
    cavity's, not the hole pitch."""
    part = _block_with_cavity(30, 30)
    holes = [trimesh.creation.cylinder(radius=1.0, height=4.0) for _ in range(9)]
    for h, (i, j) in zip(holes, [(i, j) for i in (-8, 0, 8) for j in (-8, 0, 8)]):
        h.apply_translation([i + 4, j + 4, 9.0])     # through the roof, z 8..10
    part = trimesh.boolean.difference([part] + holes, engine="manifold")
    r = _bridges(part)
    span = r.metrics["bridge_span_max_mm"]
    assert span > 25.0, span
    assert _status(r, "bridges") == inspect_mesh.WARN


def test_a_45_degree_chamfer_narrows_the_span():
    """The fix memory recommends: chamfer the ceiling edges at 45 deg and the
    span narrows by twice the chamfer height. A chamfer descends from the
    ceiling, so it holds it."""
    from shapely.geometry import Polygon

    # cavity cross-section in XZ: 30 wide, ceiling at z 8, 4 mm chamfers
    prof = Polygon([(-15, 2), (15, 2), (15, 4), (11, 8), (-11, 8), (-15, 4)])
    cavity = trimesh.creation.extrude_polygon(prof, 40)          # along +Z
    cavity.apply_transform(trimesh.transformations.rotation_matrix(
        np.pi / 2, [1, 0, 0]))                                   # extrude along -Y
    cavity.apply_translation([0, 20, 0])                         # y -20..20
    outer = _box([36, 46, 10], [0, 0, 5])
    part = trimesh.boolean.difference([outer, cavity], engine="manifold")
    r = _bridges(part)
    span = r.metrics["bridge_span_max_mm"]
    assert span == pytest.approx(22.0, abs=0.6), span


def test_a_shelf_held_on_one_side_is_a_cantilever():
    """A flat lip standing 8 mm off a wall has one side to hang from: its
    reach is 8, and it is not a bridge."""
    wall = _box([4, 30, 20], [0, 0, 10])
    shelf = _box([8, 30, 2], [6, 0, 11])                         # x 2..10, z 10..12
    part = trimesh.boolean.union([wall, shelf], engine="manifold")
    r = _bridges(part)
    assert r.metrics["bridge_span_max_mm"] is None
    assert r.metrics["cantilever_reach_max_mm"] == pytest.approx(8.0, abs=0.4)
    assert _status(r, "bridges") == inspect_mesh.WARN
    assert "cantilever" in _detail(r, "bridges")


def test_a_body_resting_on_another_is_not_a_bridge():
    """An inlay or a stacked object sits face to face on the one below:
    its underside has no wall below it and is not in the air either."""
    base = _box([40, 40, 4], [0, 0, 2])
    top = _box([30, 30, 2], [0, 0, 5])                           # rests on z = 4
    r = _bridges(trimesh.util.concatenate([base, top]))
    assert r.metrics["bridge_span_max_mm"] is None
    assert r.metrics["cantilever_reach_max_mm"] is None
    assert _status(r, "bridges") == inspect_mesh.PASS


def test_a_horizontal_bore_crown_is_a_short_bridge():
    """lego_vacuum's 50 mm intake bore: its crown is held along both sides by
    the next facets of the arch, which descend at just over 10 deg. Counted
    only by material under a steep wall, it read as an 80 mm island."""
    block = _box([80, 60, 60], [0, 0, 30])
    bore = trimesh.creation.cylinder(radius=25, height=90, sections=72)
    bore.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    bore.apply_translation([0, 0, 30])
    r = _bridges(trimesh.boolean.difference([block, bore], engine="manifold"))
    kinds = {b["kind"] for b in r.metrics["bridges"]}
    assert kinds == {"bridge"}, r.metrics["bridges"]
    assert r.metrics["bridge_span_max_mm"] < 10.0, r.metrics["bridge_span_max_mm"]


def test_an_island_in_the_air_is_reported_but_not_a_sliver():
    """A flat underside with no wall under any edge prints in mid-air -- but
    one narrower than a bead is part of a perimeter: ws2812_jig's 0.1 mm step
    at its deck edge read as an island until the width was measured."""
    block = _box([20, 20, 10], [0, 0, 5])
    wide = _box([5, 20, 2], [20, 0, 6])                          # floats at z 5..7
    r = _bridges(trimesh.util.concatenate([block, wide]))
    assert _status(r, "bridges") == inspect_mesh.WARN
    assert "mid-air" in _detail(r, "bridges")
    sliver = _box([0.2, 20, 2], [20, 0, 6])
    r = _bridges(trimesh.util.concatenate([block, sliver]))
    assert _status(r, "bridges") == inspect_mesh.PASS, _detail(r, "bridges")


def test_supports_on_is_said_beside_a_long_span():
    """D13_case's 39.5 mm hinge rods print because print.json turns supports
    on; the WARN stays (the check cannot see the supports) and says so."""
    r = inspect_mesh.Report()
    r.metrics["supports_on"] = True
    inspect_mesh._check_bridges(r, _block_with_cavity(35.5, 52), None)
    assert _status(r, "bridges") == inspect_mesh.WARN
    assert "supports are on" in _detail(r, "bridges")


def test_max_bridge_declared_makes_a_long_span_fail():
    r = _bridges(_block_with_cavity(20, 40), {"max_bridge": 15})
    assert _status(r, "bridges") == inspect_mesh.FAIL
    r = _bridges(_block_with_cavity(12, 40), {"max_bridge": 15})
    assert _status(r, "bridges") == inspect_mesh.PASS


def test_bridges_check_that_cannot_run_says_so(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("planted")
    monkeypatch.setattr(inspect_mesh, "_bridge_regions", broken)
    r = _bridges(_block_with_cavity(20, 40))
    assert _status(r, "bridges") == inspect_mesh.WARN
    assert "not checked" in _detail(r, "bridges").lower()
    r = _bridges(_block_with_cavity(20, 40), {"max_bridge": 15})
    assert _status(r, "bridges") == inspect_mesh.FAIL


# --- a check that could not run is not a pass ---------------------------

def _thin_fin():
    slab = _box([40, 20, 3], [0, 0, 1.5])
    fin = _box([20, 0.4, 5], [0, 0, 5.5])
    return trimesh.boolean.union([slab, fin], engine="manifold")


def test_wall_thickness_that_cannot_run_says_so(monkeypatch):
    """_thickness_samples swallowed every exception and _check_thickness
    returned without a line: a part declaring min_wall lost its FAIL with
    nothing in the report to say so."""
    def broken(*a, **k):
        raise RuntimeError("planted sampler failure")
    monkeypatch.setattr(trimesh.sample, "sample_surface", broken)
    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _thin_fin(), None)
    assert _status(r, "wall thickness") == inspect_mesh.WARN
    assert "not checked" in _detail(r, "wall thickness").lower()
    assert "planted" in _detail(r, "wall thickness")

    r = inspect_mesh.Report()
    inspect_mesh._check_thickness(r, _thin_fin(), {"min_wall": 0.8})
    assert _status(r, "wall thickness") == inspect_mesh.FAIL
