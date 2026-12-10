"""Line weight's tools in lib/artwork.py: thinning, taper, strokes by radius.

From the Klbkch bookmark (2026-11-02), where outlines went from one grown
width to a weight per pixel. Each of these is a place the weight could go
quietly wrong: a centre line that breaks loses the stroke, a taper that
reaches the middle of a short stroke leaves it at the minimum (which is what
the first weighting did to most of the picture), and a stroke drawn at the
wrong radius changes every line at once.
"""

from __future__ import annotations

import cv2
import numpy as np

import artwork


def _bar(w=60, h=9):
    img = np.zeros((40, 100), bool)
    img[20 - h // 2:20 - h // 2 + h, 20:20 + w] = True
    return img


def test_thin_leaves_a_one_pixel_line_down_the_middle():
    skel = artwork.thin(_bar())
    rows = np.flatnonzero(skel.any(axis=1))
    assert rows.min() >= 18 and rows.max() <= 22, "the centre line is in the middle of the bar"
    cols = skel[:, 25:75].sum(axis=0)
    assert (cols == 1).all(), "one pixel thick along the bar's length"


def test_thin_keeps_a_stroke_in_one_piece():
    """An L of two bars thinned must stay one connected line."""
    img = _bar()
    img[5:35, 20:29] = True
    n, _ = cv2.connectedComponents(artwork.thin(img).astype(np.uint8), connectivity=8)
    assert n - 1 == 1


def test_taper_is_zero_at_the_ends_and_full_in_the_middle():
    skel = artwork.thin(_bar(w=60))
    t = artwork.stroke_taper(skel, 10)
    ys, xs = np.nonzero(skel)
    ends = t[ys[xs == xs.min()], xs.min()], t[ys[xs == xs.max()], xs.max()]
    assert max(map(float, np.concatenate(ends))) == 0.0
    assert t[skel & (np.arange(100) == 50)[None, :]].min() == 1.0


def test_a_closed_loop_has_no_end_to_taper():
    img = np.zeros((60, 60), np.uint8)
    cv2.circle(img, (30, 30), 20, 1, 3)
    skel = artwork.thin(img.astype(bool))
    assert artwork.stroke_taper(skel, 10)[skel].min() == 1.0


def test_strokes_are_drawn_at_their_own_radius():
    skel = np.zeros((40, 100), bool)
    skel[20, 10:90] = True
    radius = np.where(np.arange(100) < 50, 1, 4)[None, :].repeat(40, 0)
    out = artwork.draw_strokes(skel, radius)
    assert out[:, 30].sum() == 3, "radius 1 is a 3 px line"
    assert out[:, 70].sum() == 9, "radius 4 is a 9 px line"


def test_widths_are_drawn_to_the_pixel_odd_or_even():
    """The Klbkch lines jumped from 0.30 mm to 0.42 because a radius can only
    draw odd widths (2026-11-13); 6 px, 0.36 mm, is the step between."""
    skel = np.zeros((40, 100), bool)
    skel[20, 10:90] = True
    width = np.where(np.arange(100) < 50, 5, 6)[None, :].repeat(40, 0)
    out = artwork.draw_widths(skel, width)
    assert out[:, 30].sum() == 5
    assert out[:, 70].sum() == 6
    assert out[20].all() or out[20, 10:90].all(), "the centre line itself is covered"
