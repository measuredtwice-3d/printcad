"""scripts/guard.py: the check that stands between a commit and a public repo.

A guard nobody has seen fire is a guard nobody has confirmed works, so each
case plants one leak in a scratch repo and asserts the guard refuses it —
and that a clean repo with a noreply identity passes.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parent.parent / "scripts" / "guard.py"
NOREPLY = "12345+someone@users.noreply.github.com"


def _repo(tmp_path: Path, files: dict[str, bytes | str], email: str = NOREPLY,
          message: str = "init") -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=someone", "-c", f"user.email={email}",
           "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    for name, body in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode())
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", message], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "someone"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", NOREPLY], check=True)
    return repo


def _guard(repo: Path, tmp_path: Path, terms: str = "Rumpelstiltskin\n",
           mode: str = "--all", stdin: str = "") -> subprocess.CompletedProcess:
    deny = tmp_path / "denylist.txt"
    deny.write_text(terms)
    return subprocess.run([sys.executable, str(GUARD), mode], cwd=repo, input=stdin,
                          capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path),
                               "PRINTCAD_GUARD_DENYLIST": str(deny)})


def test_clean_repo_passes(tmp_path):
    repo = _repo(tmp_path, {"lib/a.py": "x = 1\n", "README.md": "# hello\n"})
    r = _guard(repo, tmp_path)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("body, why", [
    ("made for rumpelstiltskin\n", "denylisted term"),
    ('t = "ghp_' + "A" * 36 + '"\n', "GitHub token"),
    ("-----BEGIN OPENSSH " + "PRIVATE KEY-----\n", "private key"),
    ("pass" + 'word = "' + "hunter2" * 3 + '"\n', "hard-coded secret"),
    ("see /ho" + "me/alice/projects\n", "home directory path"),
    ("mail me at alice" + "@example.co.uk\n", "email address"),
])
def test_text_leaks_refused(tmp_path, body, why):
    repo = _repo(tmp_path, {"notes.md": body})
    r = _guard(repo, tmp_path)
    assert r.returncode == 1 and why in r.stderr, r.stderr


def test_denylist_is_whole_word(tmp_path):
    """A short name must not fire inside a longer word."""
    repo = _repo(tmp_path, {"notes.md": "robotic, Robinson\n"})
    r = _guard(repo, tmp_path, terms="Rob\n")
    assert r.returncode == 0, r.stderr


def test_model_file_refused(tmp_path):
    repo = _repo(tmp_path, {"parts/x/reference.stl": "solid x\nendsolid x\n"})
    r = _guard(repo, tmp_path)
    assert r.returncode == 1 and "model file" in r.stderr


def test_jpeg_exif_refused(tmp_path):
    jpeg = b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00MM\x00*" + b"\x00" * 64 + b"\xff\xd9"
    repo = _repo(tmp_path, {"docs/photo.jpg": jpeg})
    r = _guard(repo, tmp_path)
    assert r.returncode == 1 and "EXIF" in r.stderr


def test_personal_commit_identity_refused(tmp_path):
    repo = _repo(tmp_path, {"a.txt": "x\n"}, email="alice" + "@gmail.com")
    r = _guard(repo, tmp_path)
    assert r.returncode == 1 and "noreply" in r.stderr


def test_push_checks_files_deleted_in_a_later_commit(tmp_path):
    """Deleting a leaked file in a later commit does not unpublish it: the
    push carries the history. The pre-push check reads every commit's tree."""
    repo = _repo(tmp_path, {"secret.md": "for rumpelstiltskin\n"})
    git = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "rm", "-q", "secret.md"], check=True)
    (repo / "ok.md").write_text("fine\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "remove"], check=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    r = _guard(repo, tmp_path, mode="--push",
               stdin=f"refs/heads/main {head} refs/heads/main {'0' * 40}\n")
    assert r.returncode == 1 and "secret.md" in r.stderr, r.stderr
