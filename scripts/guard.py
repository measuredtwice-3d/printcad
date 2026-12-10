#!/usr/bin/env python3
"""Refuse a commit or push that would publish something it should not.

Run by the git hooks in .githooks/ (enable once with
`git config core.hooksPath .githooks`), or by hand:

    python3 scripts/guard.py --all       # working tree + every commit's metadata
    python3 scripts/guard.py --staged    # what `git commit` is about to record
    python3 scripts/guard.py --push      # pre-push: reads git's ref lines on stdin

What it blocks:

  * credentials: API keys and tokens of the common shapes, private keys,
    `password = "..."`-style assignments, Bambu printer access codes
  * your own words: every term in your denylist (see DENYLIST below) — names,
    emails, handles — in file contents, file paths, image/3MF metadata,
    commit messages and commit author/committer names
  * personal paths: /home/<you>, C:\\Users\\<you>, /mnt/c/Users/<you>, a
    Google Drive desktop-app path
  * email addresses other than GitHub's noreply form and the allowlist
  * a commit author or committer email that is not <id>+<user>@users.noreply.github.com
  * image metadata (EXIF) — strip it before committing
  * model files (.3mf .stl .step .obj ...): this repo shares the tool, not models
  * any file over 5 MB

The denylist is deliberately NOT in this repository: a list of the names you
do not want published, committed to a public repo, publishes them. It lives at
~/.config/printcad-guard/denylist.txt (or $PRINTCAD_GUARD_DENYLIST), one term
per line, matched case-insensitively as a whole word; lines starting with # are
comments. Your login name and home directory are always on it.

Known-public strings that would otherwise trip a check (an upstream author's
email in a licence file, say) go in .guard-allow at the repo root, one exact
string per line.

Standard library only, so it runs before any environment is set up.
"""

from __future__ import annotations

import getpass
import io
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
NOREPLY = re.compile(r"^[^@\s]+@users\.noreply\.github\.com$", re.I)
DENYLIST = Path(os.environ.get(
    "PRINTCAD_GUARD_DENYLIST",
    Path.home() / ".config" / "printcad-guard" / "denylist.txt"))

MODEL_EXT = {".3mf", ".stl", ".step", ".stp", ".obj", ".f3d", ".f3z",
             ".blend", ".gcode", ".bgcode", ".amf", ".ply", ".iges", ".igs"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif",
             ".tiff", ".gif"}
ZIP_EXT = {".3mf", ".zip", ".docx", ".xlsx", ".pptx"}

SECRETS = [
    ("AWS access key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("Anthropic API key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    ("OpenAI-style API key", r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Slack token", r"\bxox[abposr]-[A-Za-z0-9\-]{10,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("Bambu access code", r"(?i)\b(?:access_code|dev_access_code|lan_code)\b\s*[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9]{6,}"),
    ("hard-coded secret", r"(?i)\b(?:api[_-]?key|secret|token|passw(?:or)?d|auth)\b[\"']?\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']"),
]
SECRETS = [(name, re.compile(p)) for name, p in SECRETS]

PATHS = [
    ("home directory path", re.compile(r"/home/(?!<|\$|\{|user\b|you\b|runner\b|ubuntu\b)[A-Za-z0-9._-]+")),
    ("Windows user path", re.compile(r"(?i)[A-Z]:\\\\?Users\\\\?(?!<|%|\{|Public\b|Default\b|you\b|user\b)[A-Za-z0-9._ -]+")),
    ("WSL Windows user path", re.compile(r"(?i)/mnt/[a-z]/Users/(?!<|\$|\{|Public\b|Default\b|you\b|user\b)[A-Za-z0-9._ -]+")),
    ("macOS user path", re.compile(r"/Users/(?!<|\$|\{|Shared\b|you\b|user\b)[A-Za-z0-9._-]+/")),
    ("Google Drive path", re.compile(r"(?i)\bMy Drive\b")),
]
EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}\b")
SAFE_EMAIL = re.compile(r"(?i)(@users\.noreply\.github\.com|@example\.(?:com|org|net)|^noreply@anthropic\.com)$")


@dataclass
class Finding:
    where: str
    what: str

    def __str__(self) -> str:
        return f"  {self.where}: {self.what}"


# --- configuration --------------------------------------------------------

def git(*args: str, input: bytes | None = None) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True,
                          input=input).stdout


def repo_root() -> Path:
    return Path(git("rev-parse", "--show-toplevel").decode().strip())


def load_terms() -> list[str]:
    terms: list[str] = []
    if DENYLIST.exists():
        for line in DENYLIST.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                terms.append(line)
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    if len(user) >= 3:
        terms.append(user)
    home = str(Path.home())
    if home not in ("/", "/root"):
        terms.append(home)
    return sorted(set(terms), key=str.lower)


def load_allow(root: Path) -> set[str]:
    f = root / ".guard-allow"
    if not f.exists():
        return set()
    return {l.strip() for l in f.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")}


def term_pattern(terms: list[str]) -> re.Pattern | None:
    if not terms:
        return None
    # Whole-word where the term starts/ends with a word character, so a name
    # does not fire inside a longer word, while a term that ends in
    # punctuation still matches as plain text.
    parts = []
    for t in terms:
        p = re.escape(t)
        if re.match(r"\w", t):
            p = r"(?<![A-Za-z0-9])" + p
        if re.search(r"\w$", t):
            p = p + r"(?![A-Za-z0-9])"
        parts.append(p)
    return re.compile("|".join(parts), re.I)


# --- scanning -------------------------------------------------------------

class Scanner:
    def __init__(self, root: Path):
        self.root = root
        self.terms = load_terms()
        self.term_re = term_pattern(self.terms)
        self.allow = load_allow(root)
        self.findings: list[Finding] = []

    def add(self, where: str, what: str) -> None:
        self.findings.append(Finding(where, what))

    def allowed(self, s: str) -> bool:
        return any(a in s for a in self.allow)

    # text --------------------------------------------------------------
    def scan_text(self, where: str, text: str) -> None:
        for n, line in enumerate(text.splitlines(), 1):
            if self.allowed(line):
                continue
            loc = f"{where}:{n}"
            if self.term_re and (m := self.term_re.search(line)):
                self.add(loc, f"denylisted term {m.group(0)!r}")
            for name, rx in SECRETS:
                if rx.search(line):
                    self.add(loc, f"looks like a {name}")
            for name, rx in PATHS:
                if m := rx.search(line):
                    self.add(loc, f"{name} {m.group(0)!r}")
            for m in EMAIL.finditer(line):
                if not SAFE_EMAIL.search(m.group(0)):
                    self.add(loc, f"email address {m.group(0)!r} "
                                  "(add it to .guard-allow if it is meant to be public)")

    # bytes -------------------------------------------------------------
    def scan_binary_terms(self, where: str, data: bytes) -> None:
        """Denylisted terms in a binary's readable strings, as `strings` sees
        them: metadata (EXIF author, a 3MF's designer, an embedded path) is
        text, while a short name's three bytes turn up by chance in a
        megabyte of compressed pixels."""
        if not self.term_re:
            return
        runs = [r.decode("ascii") for r in re.findall(rb"[\x20-\x7e]{4,}", data)]
        runs += [r.decode("utf-16-le") for r in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", data)]
        for run in runs:
            if m := self.term_re.search(run):
                self.add(where, f"denylisted term {m.group(0)!r} in embedded text {run[:60]!r}")

    def scan_image(self, where: str, data: bytes) -> None:
        head = data[:262144]
        if head[:2] == b"\xff\xd8" and (b"Exif\x00\x00" in head or b"http://ns.adobe.com/xap" in head):
            self.add(where, "JPEG carries EXIF/XMP metadata (camera, time, maybe GPS) — strip it")
        if head[:8] == b"\x89PNG\r\n\x1a\n" and (b"eXIf" in head or b"iTXt" in head and b"xmp" in head.lower()):
            self.add(where, "PNG carries EXIF/XMP metadata — strip it")
        if b"GPSLatitude" in head or b"GPS\x00" in head:
            self.add(where, "image metadata includes GPS")
        self.scan_binary_terms(where, data)

    def scan_blob(self, path: str, data: bytes) -> None:
        ext = Path(path).suffix.lower()
        if self.term_re and (m := self.term_re.search(path)):
            self.add(path, f"denylisted term {m.group(0)!r} in the file name")
        if path in self.allow:
            return
        if len(data) > MAX_BYTES:
            self.add(path, f"{len(data) / 1e6:.1f} MB — over the {MAX_BYTES // 2**20} MB limit")
        if ext in MODEL_EXT:
            self.add(path, "model file — this repo shares the tool, not models "
                           "(list the path in .guard-allow to override)")
        if ext in IMAGE_EXT:
            self.scan_image(path, data)
            return
        if ext in ZIP_EXT:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for member in z.namelist():
                        inner = z.read(member)
                        if b"DesignerUserId" in inner and re.search(
                                rb'DesignerUserId">\s*\d+', inner):
                            self.add(f"{path}!{member}", "MakerWorld/Bambu designer user id")
                        self.scan_bytes(f"{path}!{member}", inner)
            except zipfile.BadZipFile:
                self.scan_binary_terms(path, data)
            return
        self.scan_bytes(path, data)

    def scan_bytes(self, where: str, data: bytes) -> None:
        if b"\x00" in data[:8192]:
            self.scan_binary_terms(where, data)
            return
        self.scan_text(where, data.decode("utf-8", errors="replace"))

    # commits -----------------------------------------------------------
    def scan_identity(self, where: str, name: str, email: str) -> None:
        if not NOREPLY.match(email):
            self.add(where, f"identity email {email!r} is not a GitHub noreply address — "
                            "set it with: git config user.email <id>+<user>@users.noreply.github.com")
        if self.term_re and (m := self.term_re.search(f"{name} {email}")):
            self.add(where, f"denylisted term {m.group(0)!r} in the identity")

    def scan_commits(self, revs: list[str]) -> None:
        for sha in revs:
            meta = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha).decode(
                "utf-8", errors="replace")
            an, ae, cn, ce, body = meta.split("\x00", 4)
            short = sha[:9]
            self.scan_identity(f"commit {short} author", an, ae)
            self.scan_identity(f"commit {short} committer", cn, ce)
            self.scan_text(f"commit {short} message", body)

    def scan_tree(self, rev: str) -> None:
        listing = git("ls-tree", "-r", "-z", rev).split(b"\x00")
        for entry in filter(None, listing):
            meta, path = entry.split(b"\t", 1)
            mode, kind, obj = meta.split()
            if kind != b"blob":
                continue  # submodules are someone else's repository
            self.scan_blob(path.decode(), git("cat-file", "blob", obj.decode()))


# --- modes ----------------------------------------------------------------

def mode_staged(s: Scanner) -> None:
    ident = git("var", "GIT_AUTHOR_IDENT").decode()
    name, email = re.match(r"(.*) <(.*)>", ident).groups()
    s.scan_identity("commit author (git config)", name, email)
    ident = git("var", "GIT_COMMITTER_IDENT").decode()
    name, email = re.match(r"(.*) <(.*)>", ident).groups()
    s.scan_identity("commit committer (git config)", name, email)
    out = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR")
    for path in filter(None, out.decode().split("\x00")):
        try:
            data = git("show", f":{path}")
        except subprocess.CalledProcessError:
            continue
        s.scan_blob(path, data)


def mode_push(s: Scanner) -> None:
    zero = "0" * 40
    for line in sys.stdin.read().splitlines():
        local_ref, local_sha, remote_ref, remote_sha = line.split()
        if local_sha == zero:
            continue  # deleting a remote branch publishes nothing
        if remote_sha == zero:
            revs = git("rev-list", local_sha, "--not", "--remotes").decode().split()
        else:
            revs = git("rev-list", f"{remote_sha}..{local_sha}").decode().split()
        s.scan_commits(revs)
        s.scan_tree(local_sha)  # the whole tree, as the remote will have it
        # and every blob the new commits ever held, even ones deleted since
        seen: set[str] = set()
        for sha in revs:
            for entry in filter(None, git("ls-tree", "-r", "-z", sha).split(b"\x00")):
                meta, path = entry.split(b"\t", 1)
                mode, kind, obj = meta.split()
                if kind == b"blob" and obj.decode() not in seen:
                    seen.add(obj.decode())
                    s.scan_blob(f"{sha[:9]}:{path.decode()}", git("cat-file", "blob", obj.decode()))


def mode_all(s: Scanner) -> None:
    files = git("ls-files", "-z", "-c", "-o", "--exclude-standard").decode().split("\x00")
    submodules = set(git("config", "-f", ".gitmodules", "--get-regexp", "path").decode().split()[1::2]) \
        if (s.root / ".gitmodules").exists() else set()
    for path in filter(None, files):
        p = s.root / path
        if path in submodules or not p.is_file():
            continue
        s.scan_blob(path, p.read_bytes())
    try:
        revs = git("rev-list", "--all").decode().split()
    except subprocess.CalledProcessError:
        revs = []
    s.scan_commits(revs)
    if not revs:
        mode_staged_identity_only(s)


def mode_staged_identity_only(s: Scanner) -> None:
    for var, label in (("GIT_AUTHOR_IDENT", "author"), ("GIT_COMMITTER_IDENT", "committer")):
        try:
            ident = git("var", var).decode()
        except subprocess.CalledProcessError:
            s.add(f"commit {label} (git config)", "no identity configured")
            continue
        name, email = re.match(r"(.*) <(.*)>", ident).groups()
        s.scan_identity(f"commit {label} (git config)", name, email)


def main(argv: list[str]) -> int:
    modes = {"--all": mode_all, "--staged": mode_staged, "--push": mode_push}
    if len(argv) != 1 or argv[0] not in modes:
        print(__doc__)
        return 2
    root = repo_root()
    os.chdir(root)
    s = Scanner(root)
    modes[argv[0]](s)

    if not DENYLIST.exists():
        print(f"guard: no denylist at {DENYLIST} — only generic checks ran. "
              "Put the names you never want published there, one per line.",
              file=sys.stderr)
    if not s.findings:
        print(f"guard: clean ({len(s.terms)} denylisted terms checked)", file=sys.stderr)
        return 0
    seen = set()
    print("guard: refusing — this would publish:", file=sys.stderr)
    for f in s.findings:
        if str(f) not in seen:
            seen.add(str(f))
            print(f, file=sys.stderr)
    print("Fix these, or for a known-public string add it to .guard-allow.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
