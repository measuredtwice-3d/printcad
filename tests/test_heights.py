"""height_ranges in print.json: other settings over part of an object's height."""

from __future__ import annotations

import re
import zipfile

import pytest
import trimesh

import heights
import print_profile as pp


def _two_boxes(tmp_path, cfg, foot=5):
    """short (10 mm, standing on z = foot) and tall (0..20), built short first, placed tall first."""
    scene = trimesh.Scene()
    for name, h, x, z in (("short", 10, -30, foot + 5), ("tall", 20, 30, 10)):
        b = trimesh.creation.box((30, 30, h))
        b.apply_translation((x, 0, z))
        scene.add_geometry(b, node_name=name, geom_name=name)
    f = tmp_path / "two.3mf"
    scene.export(f)
    pp.write_settings(f, cfg)
    with zipfile.ZipFile(f) as z:
        m = {n: z.read(n) for n in z.namelist()}
    xml = m["3D/3dmodel.model"].decode()
    a, b = re.findall(r"<item\b[^>]*>", xml)
    m["3D/3dmodel.model"] = xml.replace(a, "@@").replace(b, a).replace("@@", b).encode()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in m.items():
            z.writestr(n, d)
    return f


def _ranges(f):
    with zipfile.ZipFile(f) as z:
        return z.read(heights.MEMBER).decode()


@pytest.mark.parametrize("bad, says", [
    ([1], "must be an object"),
    ({"a": [{"from": 1, "set": {"wall_loops": "6"}}]}, "needs numbers"),
    ({"a": [{"from": 5, "to": 5, "set": {"wall_loops": "6"}}]}, "empty"),
    ({"a": [{"from": 1, "to": 5, "set": {}}]}, "sets nothing"),
    ({"a": [{"from": 1, "to": 5, "set": {"x": "1"}}, {"from": 4, "to": 9, "set": {"x": "1"}}]},
     "overlap"),
])
def test_a_bad_block_is_refused(bad, says):
    with pytest.raises(SystemExit, match=says):
        heights.parse(bad, "print.json")


def test_ranges_are_written_from_the_objects_own_foot(tmp_path):
    cfg = {"layer_height": "0.2", "wall_loops": "2"}
    f = _two_boxes(tmp_path, cfg)
    log = heights.apply(f, heights.parse({"short": [{"from": 8, "to": 12, "set": {"wall_loops": 6}}]},
                                         "p"), cfg)
    xml = _ranges(f)
    assert '<object id="2">' in xml, "its place among the build items, not its 3MF id"
    assert '<range min_z="3.000" max_z="7.000">' in xml, "short stands on z = 5"
    assert '"wall_loops">6<' in xml and '"layer_height">0.2<' in xml
    assert log == ["short 8-12 mm: wall_loops 6"]


@pytest.mark.parametrize("block, says", [
    ({"nope": [{"from": 1, "to": 5, "set": {"wall_loops": "6"}}]}, "the objects are"),
    ({"short": [{"from": 30, "to": 35, "set": {"wall_loops": "6"}}]}, "misses"),
    ({"short": [{"from": 6, "to": 9, "set": {"wall_loop": "6"}}]}, "not a key"),
])
def test_a_range_that_would_do_nothing_is_refused(tmp_path, block, says):
    cfg = {"layer_height": "0.2", "wall_loops": "2"}
    with pytest.raises(SystemExit, match=says):
        heights.apply(_two_boxes(tmp_path, cfg), heights.parse(block, "p"), cfg)


def test_studio_prints_the_range_on_that_object_at_that_height(tmp_path, monkeypatch):
    """Studio's object id here is undocumented, so the slice is the proof."""
    if pp.studio_root() is None:
        pytest.skip("needs Bambu Studio; none installed (see ./cad doctor)")
    import colours

    monkeypatch.setattr(pp, "CACHE", tmp_path / "profiles")
    cfg = pp.base_profile()
    f = _two_boxes(tmp_path, cfg, foot=0)
    heights.apply(f, heights.parse({"tall": [{"from": 8, "to": 12, "set": {"wall_loops": "40"}}]},
                                   "p"), cfg)
    result, plates = colours.slice_gcode(f)
    assert result.get("return_code") == 0, result.get("error_string")
    infill, z, feature, x = set(), 0.0, "", 0.0
    for line in plates[1].splitlines():
        if line.startswith("; Z_HEIGHT:"):
            z = float(line.split(":")[1])
        elif line.startswith("; FEATURE:"):
            feature = line.split(":")[1].strip()
        elif line.startswith("G1 ") and (m := re.search(r"X([\d.]+)", line)):
            x = float(m.group(1))
            if feature == "Sparse infill" and " E" in line:
                infill.add(("tall" if x > 128 else "short", round(z, 1)))
    assert ("tall", 6.0) in infill and ("tall", 14.0) in infill, "infill below and above the range"
    assert ("tall", 10.0) not in infill, "40 walls leave no room for infill inside it"
    assert ("short", 8.4) in infill, "the other object keeps its infill at the same height"
