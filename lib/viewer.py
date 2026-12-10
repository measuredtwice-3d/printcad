"""Talk to the OCP CAD Viewer panel in VS Code.

The viewer is a live 3D window the user watches while a part is being worked
on. Two things about it matter enough to be centralised here rather than
scattered through the pipeline:

**Resolution.** ocp_vscode tessellates for the screen with a coarse default
(``deviation=0.1``), which is fine for a rough shape and useless for judging a
fillet, a thread, or a 0.3 mm clearance. The deflection it actually applies is

    chordal error (mm) = (xsize + ysize + zsize) / 300 * deviation

so ``deviation`` is a *relative* factor, not a millimetre figure — the same
number gives a coarser mesh on a big part. :func:`deviation_for` inverts the
formula when you want to ask for a specific mm error instead.

**Failure.** A push must never break a build, but a push that fails silently is
exactly the bug the user reports as "the viewer stopped updating". Everything
here is non-fatal and says why it did not work.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Tessellation fine enough that a printed feature and its render agree.
# ~0.01 mm chordal error on a 100 mm part; well under a 0.4 mm nozzle.
DEVIATION = 0.01
ANGULAR_TOLERANCE = 0.1

# Coarse-but-instant, for a part heavy enough that the webview drags.
DRAFT_DEVIATION = 0.1
DRAFT_ANGULAR_TOLERANCE = 0.2

# The port the OCP CAD Viewer extension listens on. The extension records the
# live one in ~/.ocpvscode; this is only the fallback when it has not.
DEFAULT_PORT = 3939

_AXES = {"x": 0, "y": 1, "z": 2}


def enabled() -> bool:
    return os.environ.get("PRINTCAD_NOVIEW") != "1"


def deviation_for(size_mm: float, error_mm: float = 0.01) -> float:
    """The ``deviation`` that yields ``error_mm`` chordal error on a part whose
    bounding-box edges sum to ``size_mm``."""
    return max(error_mm * 300.0 / max(size_mm, 1e-6), 1e-4)


def resolve_port() -> int:
    """Port the viewer is on: env override, then the extension's own record.

    The record is ~/.ocpvscode, plain JSON ({"services": {"3939": ""}}).
    Reading it costs nothing; importing ocp_vscode to ask it the same
    question costs 3.7 s (it pulls in OCP), and that import used to be paid
    on every build whether or not a panel was open."""
    env = os.environ.get("PRINTCAD_VIEWER_PORT")
    if env:
        return int(env)
    try:
        import json

        record = json.loads(open(os.path.expanduser("~/.ocpvscode")).read())
        services = record.get("services") or {}
        if services:
            return int(next(iter(services)))
    except Exception:
        pass
    return DEFAULT_PORT


def listening(port: int | None = None, timeout: float = 0.2) -> bool:
    """Is anything accepting connections on the viewer port right now?

    A push with no panel open is discarded anyway; the point of asking first
    is to skip the build123d/ocp_vscode imports that made a 0.1 s OpenSCAD
    build take 9 s with the panel closed, and every sweep pay that 31 times."""
    import socket

    port = port or resolve_port()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def connect() -> int | None:
    """Point ocp_vscode at the viewer. Returns the port, or None if unusable."""
    try:
        from ocp_vscode import set_port

        port = resolve_port()
        set_port(port)
        return port
    except Exception:
        return None


def status() -> dict | None:
    """Live viewer state — camera, clipping, which objects are shown — or None
    if no panel is listening."""
    if connect() is None:
        return None
    try:
        from ocp_vscode import status as _status

        return _status()
    except Exception:
        return None


def push(
    *shapes,
    name: str | None = None,
    names: list[str] | None = None,
    deviation: float | None = None,
    angular_tolerance: float | None = None,
    quiet: bool = False,
    **kw,
) -> bool:
    """Show one or more ``shapes`` in the viewer at printcad's resolution.
    Never raises.

    The camera is left alone by default (ocp_vscode's ``reset_camera`` default
    is KEEP), so an iteration lands in the view the user was already looking at
    instead of snapping back to isometric.
    """
    if not enabled():
        return False
    if not listening():
        if not quiet:
            print(f"  viewer: nothing listening on :{resolve_port()} — skipped")
        return False

    port = connect()
    if port is None:
        if not quiet:
            print("  viewer: ocp_vscode not importable — no live view")
        return False

    ticket = kw.pop("_ticket", None)
    if ticket is not None and superseded(kw.pop("_ticket_name", name or ""), ticket):
        # A newer push for this part was claimed while this one was
        # converting. Showing now would put older geometry on top of it.
        return False

    try:
        from ocp_vscode import show

        show(
            *shapes,
            names=names or ([name] if name else None),
            progress=None,
            deviation=DEVIATION if deviation is None else deviation,
            angular_tolerance=(
                ANGULAR_TOLERANCE if angular_tolerance is None else angular_tolerance
            ),
            **kw,
        )
        if not quiet:
            dev = DEVIATION if deviation is None else deviation
            print(f"  pushed to OCP CAD Viewer on :{port}  (deviation {dev})")
        return True
    except Exception as e:
        # Loud but harmless. "Viewer not updating" is a real bug the user hits;
        # swallowing the reason is what makes it hard to fix.
        if not quiet:
            print(f"  viewer: push to :{port} failed — {type(e).__name__}: {e}")
            print("  (is the OCP CAD Viewer panel open? it is optional; the build is fine)")
        return False


def detached() -> bool:
    """Should a mesh push be handed to a background process?

    On by default; PRINTCAD_VIEWER_SYNC=1 forces the old inline behaviour
    (the tests use it, and so should anything that needs the push to have
    finished before it returns).
    """
    return os.environ.get("PRINTCAD_VIEWER_SYNC") != "1"


def _seq_file(name: str) -> Path:
    d = Path(tempfile.gettempdir()) / "printcad-viewer"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.seq"


@contextlib.contextmanager
def _lock(target: Path):
    """A tiny cross-process lock, so two builds cannot claim one ticket."""
    lock = target.with_suffix(".lock")
    fd = None
    try:
        for _ in range(200):
            try:
                fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                time.sleep(0.01)
        yield
    finally:
        if fd is not None:
            os.close(fd)
            try:
                lock.unlink()
            except OSError:
                pass


def claim(name: str) -> int:
    """Take the next ticket for ``name`` and return it.

    Detached pushes race: build a part twice within a few seconds and the
    first worker can finish last, leaving the panel showing the OLDER
    geometry. That is worse than a stale panel, because it looks current.
    Each push claims a monotonic ticket before forking; a worker whose
    ticket is no longer the latest exits without showing anything, so the
    newest push wins regardless of who finishes first.
    """
    f = _seq_file(name)
    with _lock(f):
        try:
            n = int(f.read_text()) + 1
        except (OSError, ValueError):
            n = 1
        f.write_text(str(n))
    return n


def superseded(name: str, ticket: int) -> bool:
    """Has a newer push for ``name`` been claimed since ``ticket``?"""
    try:
        return int(_seq_file(name).read_text()) > ticket
    except (OSError, ValueError):
        return False


def push_stl_detached(stl: Path, name: str | None = None) -> bool:
    """Hand the push to a background process and return at once.

    Converting a mesh for the panel costs ~7 s of imports (build123d plus
    ocp_vscode) for a build whose geometry took 0.11 s. The panel does not
    need the caller to wait: it catches up a second or two later.

    The file is copied first, because the caller deletes the STL as soon as
    it has the 3MF (build._to_3mf) and would pull it out from under the
    worker. The worker removes the copy when it is done.
    """
    name = name or stl.parent.name
    ticket = claim(name)
    try:
        tmp = Path(tempfile.mkdtemp(prefix="printcad-viewer-")) / stl.name
        shutil.copy2(stl, tmp)
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), str(tmp), name, str(ticket)],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as e:
        print(f"  viewer: could not start the background push — {type(e).__name__}: {e}")
        return False
    print(f"  viewer: pushing in the background (:{resolve_port()})")
    return True


# Mesher().read() rebuilds a B-rep shell from raw triangles — that is what
# lets ocp_vscode display a mesh at all, since it only understands OCP/B-rep
# shapes, not trimesh objects directly. It does not scale: an 80k-triangle
# mesh (an ordinary size for an imported reference model) was measured to
# take well over a minute, long enough to read as a hung build. Capped on
# face count, separately from the existing file-size cap, which a heavy but
# compact mesh (like an imported reference STL) can sit well under.
MESHER_MAX_FACES = 20_000


def push_stl(stl: Path, name: str | None = None, **kw) -> bool:
    """Show a mesh file. This is how an OpenSCAD part reaches the viewer — it
    has no B-rep to send, so the mesh is read back as a shape.

    A .3mf with several independent objects (see build._build_multi) pushes
    all of them, named individually, instead of one flattened shape — so a
    part like a base+holder plus a separate logo badge shows in the panel the
    same way it prints, not merged into a single blob.

    Slow for a heavy mesh (seconds to over a minute), which is why it is
    capped on both file size and face count: past either cap the viewer is
    not the right tool and views.png is.
    """
    if not enabled():
        return False
    if not listening():
        print(f"  viewer: nothing listening on :{resolve_port()} — skipped")
        return False
    if detached() and not kw.pop("_worker", False):
        return push_stl_detached(stl, name)
    kw.pop("_worker", None)
    # _ticket/_ticket_name ride through to push(), which re-checks them just
    # before showing; see push_stl_detached on why ordering needs a guard.

    cap_mb = float(os.environ.get("PRINTCAD_VIEWER_MAX_MB", "12"))
    size_mb = stl.stat().st_size / 1e6
    if size_mb > cap_mb:
        print(f"  viewer: skipped, {stl.name} is {size_mb:.0f} MB (cap {cap_mb:.0f} MB)")
        return False

    if stl.suffix == ".3mf":
        try:
            import trimesh
            from build123d import Mesher
            import tempfile

            scene = trimesh.load(str(stl))
            geoms = scene.geometry if hasattr(scene, "geometry") else {stl.stem: scene}

            total_faces = sum(len(mesh.faces) for mesh in geoms.values())
            if total_faces > MESHER_MAX_FACES:
                print(
                    f"  viewer: skipped, {stl.name} is {total_faces} faces "
                    f"(cap {MESHER_MAX_FACES}) — too slow to convert for the panel"
                )
                return False

            shapes, names = [], []
            with tempfile.TemporaryDirectory() as td:
                for obj_name, mesh in geoms.items():
                    tmp = Path(td) / f"{obj_name}.stl"
                    mesh.export(str(tmp))
                    shapes.append(Mesher().read(str(tmp))[0])
                    names.append(obj_name)
        except Exception as e:
            print(f"  viewer: could not read {stl.name} as shapes — {type(e).__name__}: {e}")
            return False

        return push(*shapes, names=names, **kw)

    try:
        import trimesh

        face_count = len(trimesh.load(str(stl), force="mesh").faces)
        if face_count > MESHER_MAX_FACES:
            print(
                f"  viewer: skipped, {stl.name} is {face_count} faces "
                f"(cap {MESHER_MAX_FACES}) — too slow to convert for the panel"
            )
            return False

        from build123d import Mesher

        shape = Mesher().read(str(stl))[0]
    except Exception as e:
        print(f"  viewer: could not read {stl.name} as a shape — {type(e).__name__}: {e}")
        return False

    # A mesh is already flat triangles; tessellation settings buy nothing.
    return push(shape, name=name or stl.parent.name, **kw)


def configure(**kw) -> bool:
    """Drive the panel itself — camera, clipping, transparency. See
    ocp_vscode.set_viewer_config for the full set."""
    if connect() is None:
        return False
    try:
        from ocp_vscode import set_viewer_config

        set_viewer_config(**{k: v for k, v in kw.items() if v is not None})
        return True
    except Exception as e:
        print(f"  viewer: config failed — {type(e).__name__}: {e}")
        return False


def screenshot(path: Path) -> Path | None:
    """Save what the panel is currently showing.

    Only meaningful while the panel is open and focused, and it captures the
    user's camera, not one you chose. Use it to look at something *with* the
    user; report.json and views.png remain the channel that always works.
    """
    if connect() is None:
        print("  viewer: not reachable — no screenshot")
        return None
    try:
        from ocp_vscode import save_screenshot

        path.parent.mkdir(parents=True, exist_ok=True)
        save_screenshot(str(path))
        return path if path.exists() else None
    except Exception as e:
        print(f"  viewer: screenshot failed — {type(e).__name__}: {e}")
        return None


def clear() -> bool:
    """Empty the viewer. Stale objects from an earlier part read as 'it did not
    update'."""
    if connect() is None:
        return False
    try:
        from ocp_vscode import show_clear

        show_clear()
        return True
    except Exception:
        return False


def _worker_main(argv: list[str]) -> int:
    """The background half of push_stl_detached: convert and show one file.

    The ticket is checked twice — before the expensive conversion and again
    inside push_stl's own call path — so a push that is already obsolete
    costs nothing and one that goes obsolete mid-conversion does not
    overwrite the newer geometry at the last moment.
    """
    path, name, ticket = Path(argv[0]), argv[1], int(argv[2])
    try:
        if superseded(name, ticket):
            return 0
        push_stl(path, name=name, quiet=True, _worker=True,
                 _ticket=ticket, _ticket_name=name)
        return 0
    finally:
        shutil.rmtree(path.parent, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(_worker_main(sys.argv[1:]))
