"""Regression tests for lib/flush.py: flush objects added to a multi-colour plate.

The Studio round trip needs Studio installed and takes a few minutes; it runs
only with PRINTCAD_STUDIO_TESTS=1, as in test_colours.py.
"""

from __future__ import annotations

import json
import os
import re
import zipfile

import numpy as np
import pytest
import trimesh

import colours
import flush

CFG = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "layer_height": "0.2",
       "initial_layer_print_height": "0.2", "prime_tower_width": "35", "wall_loops": "3",
       "sparse_infill_density": "15%", "sparse_infill_pattern": "gyroid",
       "wipe_tower_x": ["15"], "wipe_tower_y": ["220"]}


def _write(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for n, d in members.items():
            z.writestr(n, d)
    return path


def _project(tmp_path):
    """A 100 mm square block in grey and a small orange one, centred on the plate."""
    scene = trimesh.Scene()
    for n, b in (("block", [[78, 78, 0], [178, 178, 20]]), ("pip", [[120, 185, 0], [130, 195, 30]])):
        scene.add_geometry(trimesh.creation.box(bounds=b), node_name=n, geom_name=n)
    path = tmp_path / "toy.3mf"
    scene.export(str(path))
    members = flush.read_members(path)
    members[flush.PROJECT_SETTINGS] = json.dumps(CFG).encode()
    _write(path, members)
    plan = colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                          "objects": {"pip": "orange"}}, ["block", "pip"])
    colours.apply(path, plan, CFG)
    return path


def _fidget(tmp_path, name="fidget.3mf", size=(30, 20, 10), cfg=None):
    path = tmp_path / name
    box = trimesh.creation.box(bounds=[[5, 5, 5], np.add(5, size)])
    trimesh.Scene([box]).export(str(path))
    if cfg:
        members = flush.read_members(path)
        members[flush.PROJECT_SETTINGS] = json.dumps(cfg).encode()
        _write(path, members)
    return path


class FakeStudio:
    """Stands in for slice_summary: 100 changes up to 30 mm, less waste per object."""

    def __init__(self, tower=(15.0, 15.0, 45.0, 45.0)):
        self.tower, self.sliced = tower, []

    def __call__(self, threemf, plate, cache=None):
        ms = flush.read_members(threemf)[flush.MODEL_SETTINGS].decode()
        names = re.findall(r'<object id="\d+">\s*<metadata key="name" value="([^"]+)"', ms)
        self.sliced.append(threemf.name)
        n = sum("(flush)" in x for x in names)
        return {"wasted": 50.0 - 10 * n, "total": 100.0 + 5 * n, "time": "1h 0m 0s",
                "changes": [round(0.3 * i, 1) for i in range(1, 101)],
                "slots": {"1": 60.0, "2": 5.0}, "objects": names, "tower": self.tower}


@pytest.fixture
def studio(monkeypatch, tmp_path):
    import build
    import print_profile

    fake = FakeStudio()
    monkeypatch.setattr(flush, "slice_summary", fake)
    monkeypatch.setattr(print_profile, "studio_root", lambda: tmp_path)
    monkeypatch.setattr(build, "OUT", tmp_path / "out")
    return fake


def _boxes(path):
    """name -> (min, max) of every build item, read back through the file."""
    model = flush.Model(flush.read_members(path))
    names, out = model.names(), {}
    for i, tag in enumerate(model.items):
        v, _ = flush._join(model.item(i))
        out[names[flush._attr(tag, "objectid")]] = (v.min(0), v.max(0))
    return out


def _gap(lo, hi, a, b):
    """The distance between two boxes seen from above."""
    return float(np.linalg.norm(np.maximum(0, np.maximum(np.subtract(a[:2], hi[:2]),
                                                         np.subtract(lo[:2], b[:2])))))


# ---- the file ---------------------------------------------------------------

def test_adds_the_object_clear_of_everything_with_flush_on_only_for_it(tmp_path, studio):
    src = _project(tmp_path)
    before = src.read_bytes()
    out = flush.flush(str(src), [flush.Want(str(_fidget(tmp_path)), 2)])
    assert src.read_bytes() == before, "the input is never changed"
    boxes = _boxes(out)
    assert set(boxes) == {"block", "pip", "fidget 1 (flush)", "fidget 2 (flush)"}
    taken = {**boxes, "tower": (np.array([15, 15, 0]), np.array([45, 45, 1]))}
    for n in ("fidget 1 (flush)", "fidget 2 (flush)"):
        lo, hi = boxes[n]
        assert lo[2] == pytest.approx(0), "standing on the bed"
        assert (lo[:2] >= flush.EDGE).all() and (hi[:2] <= 256 - flush.EDGE).all()
        for o, (a, b) in taken.items():
            if o != n:
                gap = _gap(lo, hi, a, b)
                assert gap >= flush.GAP - 1e-6, f"{n} is {gap:.1f} mm from {o}"
    ms = flush.read_members(out)[flush.MODEL_SETTINGS].decode()
    blocks = dict(re.findall(r'<object id="\d+">\s*<metadata key="name" value="([^"]+)"/>(.*?)</object>',
                             ms, re.S))
    for n, b in blocks.items():
        assert all((f'key="{k}" value="1"' in b) == ("(flush)" in n) for k in flush.FLUSH_KEYS), n
    assert 'key="extruder" value="1"' in blocks["fidget 1 (flush)"], "the plate's main filament"
    assert ms.count("<model_instance>") == 4


def test_a_studio_saved_project_keeps_its_meshes_in_other_files(tmp_path, studio):
    """Studio moves meshes to 3D/Objects/*.model and points at them (p:path).
    Missed, the plate looks empty and the flush object lands on the part."""
    src = _project(tmp_path)
    members = flush.read_members(src)
    xml = members[flush.MODEL].decode()
    oid, mesh = re.search(r'<object id="(\d+)" name="block"[^>]*>(<mesh>.*?</mesh>)</object>',
                          xml, re.S).groups()
    members["3D/Objects/object_1.model"] = (
        f'<model><resources><object id="1" type="model">{mesh}</object></resources></model>').encode()
    xml = xml.replace(mesh, '<components><component p:path="/3D/Objects/object_1.model" objectid="1" '
                            'transform="1 0 0 0 1 0 0 0 1 0 0 0"/></components>')
    members[flush.MODEL] = xml.encode()
    assert _boxes(_write(tmp_path / "saved.3mf", members)) .keys() == {"block", "pip"}
    lo, hi = _boxes(tmp_path / "saved.3mf")["block"]
    assert (hi - lo)[:2] == pytest.approx([100, 100])
    out = flush.flush(str(tmp_path / "saved.3mf"), [flush.Want(str(_fidget(tmp_path)))])
    flo, fhi = _boxes(out)["fidget (flush)"]
    assert np.maximum(lo[:2] - fhi[:2], flo[:2] - hi[:2]).max() >= flush.GAP


def test_stretch_stops_at_the_last_filament_change(tmp_path, studio, capsys):
    out = flush.flush(str(_project(tmp_path)), [flush.Want(str(_fidget(tmp_path)), match_height=True),
                                                flush.Want(str(_fidget(tmp_path, "low.3mf")))])
    boxes = _boxes(out)
    assert boxes["fidget (flush)"][1][2] == pytest.approx(30)
    assert boxes["low (flush)"][1][2] == pytest.approx(10)
    assert "misses the 67 of 100 changes above it" in capsys.readouterr().out


def test_it_keeps_its_own_walls_and_infill(tmp_path, studio):
    """A 3-wall dragon made its fidget 3 walls too: hours, for nothing."""
    f = _fidget(tmp_path, cfg={"wall_loops": "2", "sparse_infill_density": "10%",
                               "sparse_infill_pattern": "gyroid", "layer_height": "0.3"})
    out = flush.flush(str(_project(tmp_path)),
                      [flush.Want(str(f), settings={"sparse_infill_density": "5%"})])
    ms = flush.read_members(out)[flush.MODEL_SETTINGS].decode()
    b = re.search(r'value="fidget \(flush\)"/>(.*?)<part', ms, re.S).group(1)
    assert 'key="wall_loops" value="2"' in b
    assert 'key="sparse_infill_density" value="5%"' in b, "print.json's own value wins"
    assert "layer_height" not in b, "a layer height is the plate's"
    assert "gyroid" not in b, "same as the plate's: nothing to say"


def test_each_writes_a_file_per_object_to_choose_between(tmp_path, studio, capsys):
    out = flush.flush(str(_project(tmp_path)), [flush.Want(str(_fidget(tmp_path)), 3)], each=True)
    assert studio.sliced == ["toy.3mf", "toy_flush_1of3.3mf", "toy_flush_2of3.3mf", "toy_flush.3mf"]
    assert len(_boxes(out)) == 5
    assert "30 g less waste; 15 g more filament in all" in capsys.readouterr().out


def test_an_old_slice_is_not_carried_over(tmp_path, studio):
    src = _project(tmp_path)
    members = flush.read_members(src)
    members |= {"Metadata/plate_1.gcode": b"G1", "Metadata/slice_info.config": b"<config/>",
                "Metadata/plate_1.png": b"png"}
    out = flush.flush(str(_write(src, members)), [flush.Want(str(_fidget(tmp_path)))])
    names = set(flush.read_members(out))
    assert "Metadata/plate_1.gcode" not in names and "Metadata/slice_info.config" not in names
    assert "Metadata/plate_1.png" in names


def test_a_part_names_its_flush_objects_in_print_json(tmp_path, studio, monkeypatch):
    """Files are found beside print.json, wherever ./cad is run from, and a
    filament goes by the name the part's colours give it."""
    import build

    monkeypatch.setattr(build, "PARTS", tmp_path / "parts")
    part, built = tmp_path / "parts" / "toy", tmp_path / "out" / "toy"
    part.mkdir(parents=True)
    built.mkdir(parents=True)
    _project(tmp_path).rename(built / "toy.3mf")
    _fidget(part)
    (part / "part.json").write_text(json.dumps({"objects": [{"name": "block"}, {"name": "pip"}]}))
    (part / "print.json").write_text(json.dumps({
        "colours": {"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                    "objects": {"pip": "orange"}},
        "flush_objects": [{"source": "fidget.3mf", "match_height": True, "filament": "orange"}]}))
    out = flush.flush("toy")
    assert out == built / "toy_flush.3mf"
    assert _boxes(out)["fidget (flush)"][1][2] == pytest.approx(30)
    ms = flush.read_members(out)[flush.MODEL_SETTINGS].decode()
    assert re.search(r'value="fidget \(flush\)"/>\s*<metadata key="extruder" value="2"/>', ms)


# ---- finding room -----------------------------------------------------------

def test_the_hollow_of_a_curved_part_is_room():
    """Bounding boxes alone would call a ring's middle taken."""
    ring = trimesh.creation.annulus(r_min=95, r_max=115, height=5)
    bed = flush.Bed(256, 256)
    bed.add_mesh(np.asarray(ring.vertices) + [128, 128, 2.5], np.asarray(ring.faces))
    assert not bed.taken[256, 256], "the middle is free"
    assert bed.taken[256, 256 + 210], "the ring is not"
    x, y = bed.find(100, 100, (1, 1))              # too big for the corners outside it
    far = max(np.hypot(a - 128, b - 128) for a in (x, x + 100) for b in (y, y + 100))
    assert far <= 95 - flush.GAP


def test_what_does_not_fit_is_said_and_left_out(tmp_path, studio, capsys):
    big = _fidget(tmp_path, "big.3mf", (90, 90, 10))
    out = flush.flush(str(_project(tmp_path)), [flush.Want(str(_fidget(tmp_path))), flush.Want(str(big))])
    assert "no room for big" in capsys.readouterr().out
    assert "big (flush)" not in _boxes(out)
    with pytest.raises(SystemExit, match="nothing fits.*--move"):
        flush.flush(str(_project(tmp_path)), [flush.Want(str(big))])


def test_move_slides_the_plate_aside_and_the_tower_with_it(tmp_path, studio):
    big = _fidget(tmp_path, "big.3mf", (90, 90, 10))
    src = _project(tmp_path)
    was = _boxes(src)
    out = flush.flush(str(src), [flush.Want(str(big))], move=True)
    now = _boxes(out)
    d = now["block"][0] - was["block"][0]
    assert np.abs(d[:2]).max() > 50
    assert now["pip"][0] - was["pip"][0] == pytest.approx(d, abs=1e-3), "everything moves together"
    old = json.loads(flush.read_members(src)[flush.PROJECT_SETTINGS])
    cfg = json.loads(flush.read_members(out)[flush.PROJECT_SETTINGS])
    # the fake tower is measured at (15, 15), whatever the settings called it
    x = 15 + float(cfg["wipe_tower_x"][0]) - float(old["wipe_tower_x"][0])
    y = 15 + float(cfg["wipe_tower_y"][0]) - float(old["wipe_tower_y"][0])
    for n, (lo, hi) in now.items():
        assert _gap(lo, hi, (x, y), (x + 30, y + 30)) >= flush.GAP - 1e-6, n


# ---- what is refused --------------------------------------------------------

def test_a_plate_with_no_changes_has_no_purge(tmp_path, studio, monkeypatch):
    one = FakeStudio()
    monkeypatch.setattr(flush, "slice_summary", lambda *a: {**one(*a), "changes": []})
    with pytest.raises(SystemExit, match="never changes filament"):
        flush.flush(str(_project(tmp_path)), [flush.Want(str(_fidget(tmp_path)))])


@pytest.mark.parametrize("want, message", [
    ({"filament": 3}, "not printed on this plate"),
    ({"settings": {"wal_loops": "2"}}, "not in this project's profile"),
])
def test_a_bad_flush_object_says_what_is_wrong(tmp_path, studio, want, message):
    with pytest.raises(SystemExit, match=message):
        flush.flush(str(_project(tmp_path)), [flush.Want(str(_fidget(tmp_path)), **want)])


@pytest.mark.parametrize("block", [[], {}, [{"count": 2}], [{"source": "a.3mf", "hieght": 1}],
                                   [{"source": "a.3mf", "count": 0}]])
def test_bad_print_json_is_refused(block):
    with pytest.raises(SystemExit, match="print.json"):
        flush.parse_wants(block, "print.json")


def test_a_source_with_several_objects_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="holds 2 objects .*block.*pip"):
        flush.load_source(_project(tmp_path))


def test_counts_and_stretch_from_the_command_line():
    import argparse

    ap = argparse.ArgumentParser()
    flush.add_parser(ap.add_subparsers())
    a = ap.parse_args(["flush", "x.3mf", "--stretch", "a b.3mf", "--with", "bin:4", "--each"])
    assert [flush._cli_want(*o) for o in a.objects] == [
        flush.Want("a b.3mf", 1, True), flush.Want("bin", 4, False)]


# ---- reading a slice --------------------------------------------------------

def test_the_tower_is_measured_from_what_it_extrudes():
    g = "\n".join(["; FEATURE: Outer wall", "G1 X200 Y200 E1", "; FEATURE: Prime tower",
                   "G1 X20 Y30 F600", "G1 X50 Y30 E.5", "G1 X50 Y61.5 E.5", "G1 E-2 F1800",
                   "G1 X240 Y240", "; FEATURE: Inner wall", "G1 X241 Y241 E1"])
    assert flush.tower_box(g) == (20, 30, 50, 61.5)
    assert flush.tower_box("; FEATURE: Outer wall\nG1 X1 Y1 E1") is None


@pytest.mark.skipif(os.environ.get("PRINTCAD_STUDIO_TESTS") != "1",
                    reason="slices with Studio; set PRINTCAD_STUDIO_TESTS=1")
def test_studio_puts_the_purge_into_the_flush_object(tmp_path, monkeypatch):
    """End to end on a painted-by-assembly part: two colours on every layer."""
    import build
    import print_profile

    monkeypatch.setattr(build, "OUT", tmp_path / "out")
    scene = trimesh.Scene()
    for n, b in (("left", [[-10, -10, 0], [0, 10, 6]]), ("right", [[0, -10, 0], [10, 10, 6]])):
        scene.add_geometry(trimesh.creation.box(bounds=b), node_name=n, geom_name=n)
    src = tmp_path / "two.3mf"
    scene.export(str(src))
    plan = colours.parse({"filaments": {"grey": "#8E9089", "orange": "#F98C36"},
                          "objects": {"right": "orange"},
                          "assemble": {"both": ["left", "right"]}}, ["left", "right"])
    presets = plan.preset_list(print_profile.DEFAULT_FILAMENT)
    cfg = colours.widen(print_profile.base_profile(filament=presets[0], extra=tuple(presets[1:])), plan)
    print_profile.write_settings(src, cfg)
    colours.apply(src, plan, cfg)
    before = flush.slice_summary(src, 1)
    out = flush.flush(str(src), [flush.Want(str(_fidget(tmp_path, size=(50, 50, 10))), match_height=True)])
    after = flush.slice_summary(out, 1)
    assert len(after["changes"]) == pytest.approx(len(before["changes"]), abs=2)
    assert after["wasted"] < before["wasted"] * 0.8
