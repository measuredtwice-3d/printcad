"""views.png: drawn by VTK in the part's colours, each view fitted to its
panel, and never a reason for a build to fail."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import render  # noqa: E402

PIL = pytest.importorskip("PIL.Image")


def _box_stl(tmp_path: Path, extents=(40.0, 10.0, 4.0)) -> Path:
    stl = tmp_path / "box.stl"
    trimesh.creation.box(extents=extents).export(stl)
    return stl


def test_stl_renders_and_fills_each_panel(tmp_path):
    pytest.importorskip("vtk")
    png = render.render(_box_stl(tmp_path), tmp_path / "views.png", title="box")
    img = np.asarray(PIL.open(png).convert("RGB")).astype(int)
    w, h = render.PANEL
    assert img.shape[1] == 2 * w
    plain = render._display(render._hex(render.PLAIN)) * 255
    for i in range(len(render.VIEWS)):
        x0 = (i % 2) * w
        y0 = render.HEADER + (i // 2) * (h + render.CAPTION) + render.CAPTION
        panel = img[y0:y0 + h, x0:x0 + w]
        # the part's own colour, lit: within reach of PLAIN, not the background
        near = np.abs(panel - plain).max(axis=2) < 60
        # fitted: a 40 x 10 x 4 box fills a good share of every view, where
        # one shared scale left the old sheet's parts a few pixels across
        assert near.mean() > 0.04, f"view {i} ({render.VIEWS[i][0]}) barely shows the part"


def test_vtk_failure_falls_back_to_matplotlib(tmp_path, monkeypatch, capsys):
    def boom(_bodies):
        raise RuntimeError("no GL here")

    monkeypatch.setattr(render, "_render_views", boom)
    png = render.render(_box_stl(tmp_path), tmp_path / "views.png")
    assert png.exists() and png.stat().st_size > 0
    assert "matplotlib" in capsys.readouterr().out


def test_black_filament_is_lifted_so_its_shading_shows():
    black = render._display(np.zeros(3))
    assert black.min() > 0.1
    green = render._hex("#00AE42")
    assert np.allclose(render._display(green), green)
