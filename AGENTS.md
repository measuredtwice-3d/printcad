# AGENTS.md

For an AI coding agent asked to set up or work in printcad. Claude Code reads
[CLAUDE.md](CLAUDE.md) and the skills in `.claude/skills/` automatically; any
other agent should read them too, because they are the working rules.

## Set it up

Run these yourself; stop and hand over to the human only where marked.

1. `./setup.sh` installs system libraries, uv and the Python environment,
   OpenSCAD, BOSL2 and Bambu Studio's Linux engine, then runs the doctor.
   **Human:** it needs their sudo password once, for `apt-get`. If you cannot
   answer a prompt, ask them to run `./setup.sh` themselves.
2. `./cad doctor` checks every dependency. Each line is `ok`, `WARN` or `MISS`,
   says what it is needed for, and gives the exact command that fixes it. It
   exits 1 while anything required is missing. Run the fixes, then doctor
   again, until it exits 0. `WARN` lines are optional (Node.js only matters
   for `./cad fins`).
3. Verify: `./cad test` (the regression tests) and `./cad all l_bracket`, which
   should end `l_bracket: PASS` and write `out/l_bracket/l_bracket.3mf`.

**Human, if they print from Windows:** Bambu Studio installed on Windows is
what they open the 3MF in. printcad finds it from WSL and uses a Linux engine
of the same version (`./setup.sh` fetches it). They open
`out/<part>/<part>.3mf` with File > Open Project.

## Work in it

- Every part lives in `parts/<name>/` and is worked through `./cad`; start one
  with `./cad new <name>`. Never write geometry in a scratch script.
- After every change: `./cad all <part>`, then read `out/<part>/report.json`.
  Fix what FAILs; a WARN needs a judgement written in the part's `NOTES.md`.
- Before changing anything under `lib/`: `./cad test` and `./cad sweep --build`,
  and explain every change the sweep reports.
- `./cad --version` says which printcad and which Bambu Studio are in use.

Requirements in full: README.md and SETUP.md; the authoritative list is
`lib/doctor.py`.
