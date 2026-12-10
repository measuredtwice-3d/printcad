"""An override VALUE Bambu Studio does not recognise is silently replaced.

`parts/dessicant_cartridge/print.json` shipped
`"brim_type": "outer_brim_only"`. The KEY is real -- `brim_type` is in every
P2S profile -- so `tests/test_override_keys.py` passed it. The VALUE is not:
Bambu's enum is `auto_brim`, `brim_ears`, `inner_only`, `no_brim`,
`outer_and_inner`, `outer_only`.

Studio fell back to `auto_brim`, which then decided the part needed no brim,
and **no brim was printed at all** on a 159 mm tower with a 1 d 12 h slice.
The 3MF itself was correct -- `project_settings.config` carried
`outer_brim_only` verbatim -- so nothing in printcad could see the problem;
it only surfaced when the user sliced and looked.

This is the same defect class as the unknown-key case, one level down: the
key check cannot catch it, because only the value is wrong.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

PROJ = Path(__file__).resolve().parent.parent

from lib.print_intent import enum_values_for, bad_override_values   # noqa: E402


def test_brim_type_enum_is_read_from_studio():
    """The enum the failure hinged on. Skips where Studio is not installed."""
    vals = enum_values_for("brim_type")
    if vals is None:
        pytest.skip("Bambu Studio not installed on this machine")
    assert "outer_only" in vals
    assert "auto_brim" in vals
    assert "outer_brim_only" not in vals, \
        "the invented value must not validate"


def test_the_shipped_bad_value_is_reported():
    vals = enum_values_for("brim_type")
    if vals is None:
        pytest.skip("Bambu Studio not installed on this machine")
    bad = bad_override_values({"brim_type": "outer_brim_only", "brim_width": "5"})
    assert [k for k, _, _ in bad] == ["brim_type"]

    assert bad_override_values({"brim_type": "outer_only"}) == []


def test_no_part_ships_a_bad_enum_value():
    """Sweep every part -- this is the check that stops the next silent fallback."""
    if enum_values_for("brim_type") is None:
        pytest.skip("Bambu Studio not installed on this machine")
    offenders = {}
    for pj in sorted((PROJ / "parts").glob("*/print.json")):
        cfg = json.loads(pj.read_text())
        bad = bad_override_values(cfg.get("overrides", {}))
        if bad:
            offenders[pj.parent.name] = bad
    assert not offenders, f"override values Studio will silently replace: {offenders}"
