"""./cad web reads the built 3MF the way Studio will print it.

The viewer is only worth having if what it shows is the print: each part of a
split/assembled object in its own filament, objects on their plates, and the
check's locations where the report says they are. These pin the reading, not
the page.
"""

from __future__ import annotations

import json
import struct
import zipfile

import numpy as np

import colours
import web

TETRA_V = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)]
TETRA_T = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]


def _mesh(paint: dict[int, str] | None = None) -> str:
    vs = "".join(f'<vertex x="{x}" y="{y}" z="{z}" />' for x, y, z in TETRA_V)
    ts = ""
    for i, (a, b, c) in enumerate(TETRA_T):
        extra = f' paint_color="{paint[i]}"' if paint and i in paint else ""
        ts += f'<triangle v1="{a}" v2="{b}" v3="{c}"{extra} />'
    return f"<mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh>"


def _write_3mf(path, painted=False):
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="millimeter"><resources>'
        f'<object id="1" name="plain" type="model">{_mesh({0: "8"} if painted else None)}</object>'
        f'<object id="3" name="lower" type="model">{_mesh()}</object>'
        f'<object id="4" name="upper" type="model">{_mesh()}</object>'
        '<object id="2" name="split" type="model"><components>'
        '<component objectid="3"/><component objectid="4" transform="1 0 0 0 1 0 0 0 1 0 0 5"/>'
        '</components></object>'
        '</resources><build>'
        '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 100 100 0"/>'
        '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 400 100 0"/>'
        '</build></model>'
    )
    settings = (
        '<?xml version="1.0" encoding="UTF-8"?><config>'
        '<object id="1"><metadata key="name" value="plain"/><metadata key="extruder" value="1"/></object>'
        '<object id="2"><metadata key="name" value="split"/><metadata key="extruder" value="1"/>'
        '<part id="3" subtype="normal_part"><metadata key="extruder" value="1"/></part>'
        '<part id="4" subtype="normal_part"><metadata key="extruder" value="3"/></part>'
        '</object>'
        '<plate><metadata key="plater_id" value="1"/><model_instance><metadata key="object_id" value="1"/></model_instance></plate>'
        '<plate><metadata key="plater_id" value="2"/><model_instance><metadata key="object_id" value="2"/></model_instance></plate>'
        '</config>'
    )
    project = {"filament_colour": ["#8E9089", "#F98C36", "#161616"]}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", settings)
        z.writestr("Metadata/project_settings.config", json.dumps(project))
    return path


def test_split_parts_get_their_own_filament(tmp_path):
    scene, meshes = web.read_3mf(_write_3mf(tmp_path / "part.3mf"))
    by_name = {o["name"]: o for o in scene["objects"]}
    assert set(by_name) == {"plain", "split"}
    split = by_name["split"]
    assert [(p["name"], p["slot"], p["colour"]) for p in split["parts"]] == [
        ("lower", 1, "#8E9089"), ("upper", 3, "#161616")]
    # the component's own transform is kept, the item's placement separately
    assert split["parts"][1]["transform"][-1] == 5.0
    assert split["transform"][9:] == [400.0, 100.0, 0.0]
    assert meshes["3"][0].shape == (4, 3) and meshes["3"][1].shape == (4, 3)


def test_objects_land_on_their_plates(tmp_path):
    scene, _ = web.read_3mf(_write_3mf(tmp_path / "part.3mf"))
    assert {o["name"]: o["plate"] for o in scene["objects"]} == {"plain": 1, "split": 2}
    assert set(scene["plates"]) == {"1", "2"}
    assert scene["filaments"] == ["#8E9089", "#F98C36", "#161616"]


def test_paint_codes_round_trip():
    for slot in range(1, 17):
        assert web.paint_slot(colours.paint_code(slot)) == slot
    assert web.paint_slot("") is None
    assert web.paint_slot("1A2B3C4D") is None  # a split triangle keeps its object's colour


def test_painted_triangles_are_read(tmp_path):
    _, meshes = web.read_3mf(_write_3mf(tmp_path / "part.3mf", painted=True))
    slots = meshes["1"][2]
    assert slots is not None and list(slots) == [2, 0, 0, 0]
    assert meshes["3"][2] is None


def test_mesh_bytes_layout():
    v = np.array(TETRA_V, dtype=np.float32)
    t = np.array(TETRA_T, dtype=np.uint32)
    b = web.mesh_bytes(v, t, None)
    nv, nt, painted = struct.unpack_from("<III", b)
    assert (nv, nt, painted) == (4, 4, 0)
    assert len(b) == 12 + 4 * 12 + 4 * 12
    assert np.frombuffer(b, "<f4", 12, offset=12).reshape(4, 3).tolist() == v.tolist()


def test_report_locations_become_boxes():
    report = {
        "status": "warn",
        "checks": [
            {"name": "wall thickness", "status": "warn",
             "detail": "0.5% of the surface is under 0.80 mm, around x[7.0,18.7] y[7.6,9.8] z[0.14,0.69] — two widths"},
            {"name": "bodies", "status": "pass", "detail": "1 bodies"},
        ],
        "metrics": {"thin_bounds": [[7.0, 7.63, 0.14], [18.74, 9.76, 0.69]],
                    "bed_contact_mm2": 120.0, "narrow_bounds": None},
    }
    r = web.report_locations(report)
    wall = r["checks"][0]
    assert wall["box"] == [[7.0, 7.6, 0.14], [18.7, 9.8, 0.69]]
    assert "box" not in r["checks"][1]
    assert r["boxes"] == [{"name": "thin_bounds", "box": [[7.0, 7.63, 0.14], [18.74, 9.76, 0.69]]}]
