"""Regression tests for lib/gauge_rules.py.

Every case here is a real defect that shipped. All three rules were already
written in CLAUDE.md as prose when they were broken, which is why they are
checks now: a rule nothing enforces is a rule that gets skipped under deadline.

Run with:  ./cad test
"""

from __future__ import annotations

import json

import gauge_rules  # noqa: E402  (lib/ is on sys.path via conftest.py)
import inspect_mesh  # noqa: E402


def _report(mass: float = 300.0):
    r = inspect_mesh.Report()
    r.metrics["mass_g_solid"] = mass
    return r


def _status(report, name):
    for check in report.checks:
        if check["name"] == name:
            return check["status"]
    return None


def _part(parts, name: str, spec: dict | None = None, scad: str = "cube([1,1,1]);"):
    d = parts / name
    d.mkdir(exist_ok=True)
    (d / "part.scad").write_text(scad)
    if spec is not None:
        (d / "spec.json").write_text(json.dumps(spec))
    return d


FITS = {"fits": {"microscope recess": {"object": [134.0, 118.8], "depth": 12.0}}}


def test_gauge_exists_warns_on_a_heavy_fitting_part_without_one(tmp_parts):
    """micro_tray v1: a 6-hour, 350 g print of a pocket sized to the object's
    base, which then could not accept the microscope. "Print a gauge before a
    long print" was already in CLAUDE.md and was ignored; a 13 g slice of the
    funnel would have said so in twenty minutes."""
    _part(tmp_parts, "widget_tray", FITS)

    report = _report(mass=300.0)
    gauge_rules.check("widget_tray", report)

    assert _status(report, "gauge") == inspect_mesh.WARN


def test_gauge_exists_is_quiet_when_the_family_has_one(tmp_parts):
    """The pairing is by family stem, not by full name: no pair in this repo is
    named <x>/<x>_gauge. micro_tray/micro_gauge, ws2812_jig/ws2812_gauge and
    solar_visor/solar_fitcheck would all have been reported as gaugeless."""
    _part(tmp_parts, "widget_tray", FITS, scad='include <../../libs/shared.scad>\n')
    _part(tmp_parts, "widget_gauge", FITS, scad='include <../../libs/shared.scad>\n')

    report = _report(mass=300.0)
    gauge_rules.check("widget_tray", report)

    assert _status(report, "gauge") is None


def test_gauge_exists_is_quiet_below_the_mass_threshold(tmp_parts):
    """A gauge for a part that is itself a ten-minute print buys nothing. The
    rule is about a long print failing at the end, not about every pocket."""
    _part(tmp_parts, "widget_tray", FITS)

    report = _report(mass=12.0)
    gauge_rules.check("widget_tray", report)

    assert _status(report, "gauge") is None


def test_gauge_exists_is_suppressed_by_a_declared_reason(tmp_parts):
    """A part may genuinely need no gauge. The escape is a declaration in
    spec.json with the reason in NOTES.md, not tuning the threshold."""
    _part(tmp_parts, "widget_tray", dict(FITS, gauge=False))

    report = _report(mass=300.0)
    gauge_rules.check("widget_tray", report)

    assert _status(report, "gauge") is None


def test_shared_source_warns_when_the_gauge_copies_its_numbers(tmp_parts):
    """micro_gauge held micro_tray's seven measured constants under a "Must
    match micro_tray/part.scad" comment, plus a byte-identical copy of the
    traced outline. A comment is not a mechanism; the same drift later bit the
    ws2812 pair."""
    _part(tmp_parts, "widget_tray", FITS, scad="base_long_max = 134.0;\n")
    _part(tmp_parts, "widget_gauge", FITS, scad="base_long_max = 134.0;\n")

    report = _report()
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge shares source") == inspect_mesh.WARN


def test_shared_source_is_quiet_when_both_include_the_same_file(tmp_parts):
    """The fix: one include, reached from both sides. The gauge names the
    part's own file ("../widget_tray/object.scad"), so the two paths must
    resolve to one identity rather than comparing as different strings."""
    (tmp_parts / "widget_tray").mkdir()
    (tmp_parts / "widget_tray" / "object.scad").write_text("base_long_max = 134.0;\n")
    _part(tmp_parts, "widget_tray", FITS, scad="include <object.scad>\n")
    _part(tmp_parts, "widget_gauge", FITS,
          scad="include <../widget_tray/object.scad>\n")

    report = _report()
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge shares source") is None


def test_shared_source_ignores_the_common_library(tmp_parts):
    """Every remix includes libs/printcad.scad, so sharing only that proves
    nothing about the two parts describing the same feature."""
    _part(tmp_parts, "widget_tray", FITS,
          scad="include <../../libs/printcad.scad>\n")
    _part(tmp_parts, "widget_gauge", FITS,
          scad="include <../../libs/printcad.scad>\n")

    report = _report()
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge shares source") == inspect_mesh.WARN


def test_gauge_spec_warns_when_the_gauge_skips_the_parts_fits_block(tmp_parts):
    """The first gauge written on this project put its test wall on the closed
    end of a slot and would have validated nothing. A gauge that does not
    declare the kind of feature its part is worried about is that failure
    again — now checkable rather than noticed by eye."""
    _part(tmp_parts, "widget_tray", FITS, scad="include <../../libs/shared.scad>\n")
    _part(tmp_parts, "widget_gauge", {"bodies": 1},
          scad="include <../../libs/shared.scad>\n")

    report = _report()
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge tests the feature") == inspect_mesh.WARN


def test_gauge_spec_matches_on_kind_not_on_the_blocks_name(tmp_parts):
    """ws2812_jig calls its feature "wire channel" and ws2812_gauge calls the
    same one "test channel". Requiring the names to match would make this a
    spelling check and would have flagged a correct pair."""
    _part(tmp_parts, "widget_tray",
          {"slots": {"wire channel": {"count": 4}}},
          scad="include <../../libs/shared.scad>\n")
    _part(tmp_parts, "widget_gauge",
          {"slots": {"test channel": {"count": 1}}},
          scad="include <../../libs/shared.scad>\n")

    report = _report()
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge tests the feature") is None


def test_a_gauge_is_not_asked_for_a_gauge_of_its_own(tmp_parts):
    """A gauge declares the same fits block as its part by design. Without the
    exemption every gauge would report itself as a fitting part with no gauge,
    which is the rule eating its own tail."""
    _part(tmp_parts, "widget_tray", FITS, scad="include <../../libs/shared.scad>\n")
    _part(tmp_parts, "widget_gauge", FITS, scad="include <../../libs/shared.scad>\n")

    report = _report(mass=300.0)
    gauge_rules.check("widget_gauge", report)

    assert _status(report, "gauge") is None


# ---------------------------------------------------------------- duplicate bodies
#
# The gauge rules above only ever compare a part with its own gauge, paired by
# name stem. Three sibling parts that are not a gauge pair sit outside all of
# them, which is how the desiccant family shipped the same slot field three
# times over.


def test_duplicate_module_warns_across_sibling_parts(tmp_parts):
    """dessicant_cartridge, dessicant_gate and dessicant_basket each carried
    their own copy of slot_row() — same width, pitch, tilt and min-run, each
    under a "MUST MATCH" comment. CLAUDE.md already said two parts carrying
    such a comment must share a file instead; nothing enforced it, so the copy
    was made twice more before anyone noticed."""
    body = ('''module slot_row(a0, a1, h, tilt) {
    w = a1 - a0;
    diag = sqrt(w * w + h * h) + 2 * 4.5;
    n = floor(diag / 4.5);
    for (i = [0 : n]) {
        off = (i - n / 2) * 4.5;
        c = cos(tilt);
        sn = sin(tilt);
        tlo = max(-w / 2 / c, -h / 2 / sn);
        thi = min( w / 2 / c,  h / 2 / sn);
        if (thi - tlo >= 6.0)
            translate([off, 0, 0]) rotate([0, 0, tilt])
                cube([thi - tlo, 1.5, h], center = true);
    }
}
''')
    _part(tmp_parts, "widget_one", scad=body + "slot_row(0, 10, 3, 60);\n")
    _part(tmp_parts, "widget_two", scad=body + "slot_row(2, 20, 4, -60);\n")

    report = _report()
    gauge_rules.check("widget_one", report)

    assert _status(report, "duplicate module") == inspect_mesh.WARN


def test_duplicate_module_is_quiet_once_the_body_is_shared(tmp_parts):
    """The fix: one libs/ file, included from both. This is the state the
    desiccant parts ended in, via libs/vent_slots.scad."""
    libs = tmp_parts.parent / "libs"
    libs.mkdir(exist_ok=True)
    (libs / "widget_slots.scad").write_text(
        "module slot_row(a0, a1, h) {\n"
        "    for (i = [0 : 9])\n"
        "        translate([a0 + i * 4.5, 0, 0])\n"
        "            cube([a1, 1.5, h], center = true);\n"
        "}\n")
    inc = "include <../../libs/widget_slots.scad>\n"
    _part(tmp_parts, "widget_one", scad=inc + "slot_row(0, 10, 3);\n")
    _part(tmp_parts, "widget_two", scad=inc + "slot_row(2, 20, 4);\n")

    report = _report()
    gauge_rules.check("widget_one", report)

    assert _status(report, "duplicate module") is None


def test_duplicate_module_ignores_a_trivial_body(tmp_parts):
    """Two parts both defining a one-liner wrapper is not drift worth a WARN —
    there is nothing in it to disagree about. Only bodies with enough substance
    to hold a measurement are compared."""
    body = "module lift() {\n    translate([0, 0, 1]) children();\n}\n"
    _part(tmp_parts, "widget_one", scad=body + "lift() cube(1);\n")
    _part(tmp_parts, "widget_two", scad=body + "lift() cube(2);\n")

    report = _report()
    gauge_rules.check("widget_one", report)

    assert _status(report, "duplicate module") is None


def test_duplicate_module_ignores_whitespace_and_comment_drift(tmp_parts):
    """Two copies that have drifted only in formatting are still one body
    written twice — the comparison must not be defeated by a reflow or by one
    side gaining a comment."""
    a = """module slot_row(a0, a1, h, tilt) {
    w = a1 - a0;
    diag = sqrt(w * w + h * h) + 2 * 4.5;
    n = floor(diag / 4.5);
    for (i = [0 : n]) {
        off = (i - n / 2) * 4.5;
        c = cos(tilt);
        sn = sin(tilt);
        tlo = max(-w / 2 / c, -h / 2 / sn);
        thi = min( w / 2 / c,  h / 2 / sn);
        if (thi - tlo >= 6.0)
            translate([off, 0, 0]) rotate([0, 0, tilt])
                cube([thi - tlo, 1.5, h], center = true);
    }
}
"""
    b = """module slot_row(a0, a1, h, tilt) {
  // pitch 4.5, width 1.5 - MUST MATCH widget_one
  w = a1 - a0;
  diag = sqrt(w * w + h * h) + 2 * 4.5;   /* long enough at any angle */
  n = floor(diag / 4.5);
  for (i = [0 : n]) {
    off = (i - n / 2) * 4.5;
    c = cos(tilt); sn = sin(tilt);
    tlo = max(-w / 2 / c, -h / 2 / sn);
    thi = min( w / 2 / c,  h / 2 / sn);
    if (thi - tlo >= 6.0)
      translate([off, 0, 0]) rotate([0, 0, tilt]) cube([thi - tlo, 1.5, h], center = true);
  }
}
"""
    _part(tmp_parts, "widget_one", scad=a + "slot_row(0, 10, 3, 60);\n")
    _part(tmp_parts, "widget_two", scad=b + "slot_row(2, 20, 4, -60);\n")

    report = _report()
    gauge_rules.check("widget_one", report)

    assert _status(report, "duplicate module") == inspect_mesh.WARN
