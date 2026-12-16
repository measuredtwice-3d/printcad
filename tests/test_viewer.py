"""The viewer is best-effort and must never cost a build that nobody is watching."""

from __future__ import annotations

import socket


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_viewer_port_comes_from_env_then_record(monkeypatch, tmp_path):
    """resolve_port used to import ocp_vscode (3.7 s) to learn a number that
    ~/.ocpvscode already holds. The env override still wins."""
    import viewer

    monkeypatch.setenv("PRINTCAD_VIEWER_PORT", "4242")
    assert viewer.resolve_port() == 4242

    monkeypatch.delenv("PRINTCAD_VIEWER_PORT")
    (tmp_path / ".ocpvscode").write_text('{"version": 2, "services": {"5151": ""}}')
    monkeypatch.setenv("HOME", str(tmp_path))
    assert viewer.resolve_port() == 5151


def test_push_skips_when_nothing_is_listening(monkeypatch, capsys):
    """A .scad build with the panel closed took 9.4 s for a 0.11 s render:
    build123d and ocp_vscode were imported to push into nothing. Ask the
    socket first."""
    import viewer

    monkeypatch.delenv("PRINTCAD_NOVIEW", raising=False)
    monkeypatch.setenv("PRINTCAD_VIEWER_PORT", str(_free_port()))
    assert viewer.listening() is False
    assert viewer.push(object()) is False
    assert "nothing listening" in capsys.readouterr().out


def test_a_newer_push_wins_however_the_workers_finish(monkeypatch, tmp_path):
    """Detached pushes race. Build a part twice a second apart and the first
    worker can finish last, leaving the panel showing the OLDER geometry —
    worse than a stale panel, because it looks current. Each push claims a
    monotonic ticket; a worker holding anything but the latest must not show.
    """
    import viewer

    monkeypatch.setattr(viewer, "_seq_file", lambda name: tmp_path / f"{name}.seq")

    first = viewer.claim("widget")
    second = viewer.claim("widget")
    assert (first, second) == (1, 2)

    # Whatever order they finish in, only the newest may draw.
    assert viewer.superseded("widget", first) is True
    assert viewer.superseded("widget", second) is False

    # A different part is unaffected by its neighbour's traffic.
    assert viewer.claim("gadget") == 1
    assert viewer.superseded("gadget", 1) is False


def test_push_refuses_to_draw_over_a_newer_ticket(monkeypatch, tmp_path, capsys):
    """The second half of the guard: a worker that goes obsolete while it is
    converting (seconds, for a heavy mesh) must not overwrite the newer push
    at the last moment."""
    import viewer

    monkeypatch.setattr(viewer, "_seq_file", lambda name: tmp_path / f"{name}.seq")
    monkeypatch.setattr(viewer, "listening", lambda *a, **k: True)
    monkeypatch.setattr(viewer, "connect", lambda: 3939)

    stale = viewer.claim("widget")
    viewer.claim("widget")                      # a newer build lands meanwhile
    assert viewer.push(object(), name="widget", quiet=True,
                       _ticket=stale, _ticket_name="widget") is False


def test_sync_env_var_keeps_the_push_inline(monkeypatch):
    """PRINTCAD_VIEWER_SYNC=1 is the escape hatch for anything that needs the
    push to have finished before it returns."""
    import viewer

    monkeypatch.delenv("PRINTCAD_VIEWER_SYNC", raising=False)
    assert viewer.detached() is True
    monkeypatch.setenv("PRINTCAD_VIEWER_SYNC", "1")
    assert viewer.detached() is False


def test_viewer_client_still_has_what_printcad_calls():
    """push() and configure() swallow exceptions so a build never fails over
    the viewer, which means an upgrade that renames something would turn the
    live view off silently."""
    import ocp_vscode

    for name in ("Camera", "set_port", "status", "show", "set_viewer_config",
                 "save_screenshot", "show_clear"):
        assert hasattr(ocp_vscode, name), name
