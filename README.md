# printcad

**Hand Claude a model you downloaded, or describe one from scratch, and get a printable 3MF back.**

<p align="center">
  <img src="docs/images/parts.png" alt="Six parts made with printcad, in their filament colours: the scaled dragon egg, lilac FM-1 knob caps with coloured tops, a lilac FM-1 cover with raised pockets over the caps, a two-colour Yoto label jig, a grey spirit box prop in six parts, and a yellow articulated crystal dragon" width="100%">
</p>

<sub>Parts made with printcad. The remixes credit their designers: knob caps
after Rico2k1, cover after chilln., crystal dragon after 像素 (all on
MakerWorld).</sub>

Claude writes the model as code (build123d or OpenSCAD). This pipeline
**measures** the result: walls, overhangs, bridge spans, bed contact, whether
the pocket actually admits the thing that goes in it. Claude iterates on the
numbers until it is right, and hands you a 3MF that opens in Bambu Studio with
the print settings already in it.

Built for a **Bambu Lab P2S with AMS**; most of it applies to any FDM printer.

## Remix what you download

Most of what gets printed here starts as someone else's model. Hand Claude the
file and say what has to change:

```bash
./cad new fm1_cover --remix ~/Downloads/FM-1_Front_Cover.3mf
```

> the pockets need to fit my knob caps, not the stock knobs

What printcad does with a download:

- **Checks it is whole before using it** (`./cad check-ref`). Downloaded meshes
  often have holes; Bambu Studio's repair fixes them in one click.
- **Measures it instead of eyeballing a render** (`./cad probe`): sections,
  cavities and openings at exact coordinates, so "will my dragon fit in this
  egg?" gets a number for an answer.
- **Never scales it to fit.** Scaling shrinks screw holes, clearances and walls
  with it; the change is cut or added where it is needed.
- **Re-colours it for the AMS:** a filament per object, height splits, inlays,
  or paint on a patch of the model's own surface, proven by a real slice.
- **Re-checks what the designer's printer forgave:** bridge spans, overhangs,
  thin walls and folded surfaces, on your printer and your nozzle.

### Real prints

<!--
Photos of parts made with printcad go in docs/gallery/ (see the README
there), then here as:

| ![name](docs/gallery/name.png) | **[name](MakerWorld model URL)**: one line on what was hard about it |
-->

| | |
|---|---|
| ![Colour-coded knob caps on an M-VAVE FM-1 synth: lilac bodies, blue, green, yellow and red tops on the four track knobs, tan tops on the other four](docs/gallery/fm1-knobs.png) | **FM-1 knob caps**, remixed from Rico2k1's [Sloop Knob Caps](https://makerworld.com/en/models/3414918-sloop-knob-caps-for-the-m-vave-fm-1-sloop-firmware). A colour plan in six filaments over two plates, each track knob matched to its colour on the synth's screen. The designer's dished tops printed as terraces on the first plate, so the tops became flat colour skins over a filled pocket. The fit was checked on test knobs from the 0.2 nozzle: the first plate, in charcoal, left the caps wobbling on the stock knobs, so the bodies moved to lilac, and the slim caps print 0.05 mm tighter than the rest. |
| ![The synth with its knob caps, sitting in a lilac desk stand at 35 degrees](docs/gallery/fm1-stand.png) | In chilln.'s [FM-1 Stand Lite 35°](https://makerworld.com/en/models/3565205-m-vave-fm-1-stand-lite-35deg), printed unmodified. It found a printcad bug: the first long part built from a downloaded mesh's own frame arrived off the plate, and the Studio slice failed. The fix has its own tests. The 35° tray's overhang WARN was read rather than hidden. Studio itself treats 30° as self-supporting, so the tray prints without supports, as the designer prints it. |
| ![The lilac cover fitted over the synth, seen from the front: a raised skin over each knob cap, the four on the right standing on a wavy bar](docs/gallery/fm1-cover.png) | **FM-1 cover**, remixed from chilln.'s [FM-1 Front Cover](https://makerworld.com/en/models/3565784-m-vave-fm-1-front-cover). Its knob pockets fit the stock knobs (6.6 mm across), not the caps (up to 15 mm). Each pocket is now the cap's own outline, measured from the cap meshes, plus 0.75 mm, under a 1.6 mm skin. Each group stands on a wavy bar, kept clear of the buttons and the display by points in `spec.json`. A first version with smooth domes was built too, and dropped for looking oversized. |

## A design conversation: the dragon egg

Sometimes nothing downloadable fits. This egg was designed from scratch in
conversation, printed, and changed twice from photos of the prints. Prompts are
quoted as typed.

<p align="center">
  <img src="docs/images/dragon-egg/third-print-photos.jpg" alt="Four photos of the third egg in silk tri-colour filament. First: the closed egg in a hand, blue-green to gold, with no visible join. Second and third: a lilac crystal dragon coiled in the open bottom half, its head over the rim. Fourth: the two halves on the printer's plate" width="100%">
</p>

### Before the first print

> I need to find a dragon egg model that will fit our new folding wing
> dragon [...] something with an internal space like 115x90 mm

**Measure the candidates first.** Two downloaded eggs, sectioned every few mm,
had an 85 mm opening. A 90 mm dragon can't get in, so Claude designed one in
their style, with a 102 mm cavity and a twist lock. A collision test sweeps one
half's mesh through the other, and has been rerun after every change since.

> do the other eggs have scales down to the base, I notice ours do not.

**Two options, built and measured.** They looked the same rendered side by
side. The difference is under the egg, where every face steeper than 45° is
red. A it was: the same look, with less than half the overhang.

<p align="center">
  <img src="docs/images/dragon-egg/options-a-b.png" alt="The foot of the egg from below, two versions side by side. A, shallow scales: a thin red line of steep overhang along the scale roots, 155 square mm. B, full scales: thick red blocks under every root, 365 square mm" width="100%">
</p>

### First print: the join shows

> It's finally printed, it looks good, but [...] it's not really hiding the
> join.

**The print shows what the slicer didn't.** The petal tips stopped 2–3 mm short
of the top's scales, and the plain band between them read as a ring round the
egg.

<p align="center">
  <img src="docs/images/dragon-egg/first-print-photos.jpg" alt="Three photos of the first print in silk tri-colour filament. Left: the closed egg in a hand, a plain band visible above the bottom half's petals. Middle: the folding-wing dragon perched on the rim of the open bottom half. Right: the dragon standing upright in the bottom half, rising well above the rim" width="100%">
</p>

> there should be the shape of the next row of scales, even if you don't
> see it

**The seam took four tries, each judged on a render of the closed egg,** with
the halves in two colours so the join is easy to see. The top's first row moved
down between the petal tips, the petals leaned out 6° to make room for it, and
one stretched row of petals became two ordinary ones:

<p align="center">
  <img src="docs/images/dragon-egg/seam-stages.png" alt="Four close-ups of the closed egg at the seam, bottom half green and top gold. 1, as printed: a plain gold band with a ring line shows above the green petal tips. 2, taller petals: the band is gone but the gold scales are cut off in a line above the tips. 3, nested and splayed: the gold scales come down between the green tips, but the green petals are long. 4, two rows: two rows of normal green scales, with the gold row nesting between their tips" width="100%">
</p>

### Second print: the join is hidden

> New egg finished and looking great, still looks like we have quite a bit
> of space [...]

The band and the ring are gone. The egg is also smaller, with a thinner shell:
142 g, down from 154 g.

<p align="center">
  <img src="docs/images/dragon-egg/second-print-photos.jpg" alt="Three photos of the second print in silk tri-colour filament. Left: the closed egg in a hand, the bottom half's two crown rows running straight into the top's scales with no band between them. Middle: the folding-wing dragon perched on the rim of the open bottom half, wings spread. Right: from above, the dragon folded up inside the bottom half, with the empty top half beside it" width="100%">
</p>

### Third print: a bigger dragon, deeper scales

> It almost fits in the very first egg that we made before we shrunk it, the
> tail curve up very well but the front leg and head do need a larger egg.

**Bigger, without scaling the lock.** This one is for a crystal dragon. The egg
is built 15% larger than the first print, with a 114 mm opening, rather than
stretched in the slicer.

> I did like the deeper scales and how they have less scales on the bottom lip
> but have it line up perfectly with the scales on the top half [...]

**One count all the way up.** The rows used to count their own scales (21, 20,
19 ...) and drift out of step. Now every row has 21, each sitting between two
of the row below, and they shrink as the egg narrows. The join is spaced like
any other row.

> [...] I think the strong crease is making the scales look really thick

**Thinner edges, not a taller ridge.** A rib laid along the scale read as a
scratch, and a crease added on top looked chunky. So the edges were thinned
instead, and each scale rises from them to a crease up the middle. Claude
rendered three versions, and the pick was the one that would "look purposeful
not just a printing artifact".

> Anything we can do to speed up the egg [...]

**Slice it before choosing.** On an early version, the second egg's silk
settings took 11 h 59 m. Thicker layers (0.24 mm), a faster outer wall
(60 mm/s) and a higher flow cap (12 mm³/s) brought that to 8 h 50 m. At the
final size, the infill was the next big saving:

| infill | time | filament |
|---|---|---|
| 15% gyroid | 9 h 24 m | 220 g |
| 5% grid | 7 h 35 m | 187 g |
| 15% lightning | 6 h 43 m | 161 g |

With the final scales and the flow cap at 16 mm³/s, the egg sliced at
6 h 23 m and 158 g. The gloss didn't suffer:

> The print came out fantastically, I think this is the best shine we have had
> so far and the dragon fits in the egg too!

The third egg is on MakerWorld, with its print profile:
[Dragon Egg, creased scales, hidden seam](https://makerworld.com/en/models/3893738-dragon-egg-creased-scales-hidden-seam).
The second egg is one of the example parts (`./cad all dragon_egg`). Every step
on the way, and the parameters for the third, are in the
[design record](parts/dragon_egg/process/PROCESS.md).

## How it works

```mermaid
flowchart TD
    you(["You: what it is for, a download<br/>to remix, measurements"]) --> measure["Claude measures the download<br/>or the object it must fit<br/>./cad probe"]
    measure --> code["Claude writes or edits<br/>part.py / part.scad"]
    code --> build["./cad build<br/>3MF + P2S profile"]
    build --> check{"./cad check<br/>measures it"}
    check -- "FAIL, or a WARN to fix,<br/>with a location" --> code
    check -- "PASS, or a WARN<br/>accepted in NOTES.md" --> look{"You look:<br/>views.png, ./cad web"}
    look -- "change it: 'the petals<br/>don't blend in'" --> code
    look -- "a fit to prove" --> gauge["Print a gauge:<br/>a slice of the risky part"]
    gauge -- "too tight, too loose" --> code
    gauge -- fits --> studio
    look -- "looks right" --> studio(["Bambu Studio:<br/>slice and print"])
    studio -- "spotted in the slicer,<br/>or on the print" --> code
```

Simple jobs, like re-colouring a download or changing its print settings,
often go straight through. A part made from scratch works best with you in the
loop: the dragon egg went round nine times before its first print, each a
request after looking at it, and five more after, from photos of the print.

Every build is checked before you see it. This is what Claude reads back for
the dragon egg:

```text
dragon_egg: WARN

  [ok  ] egg_bottom: closed surface: closed manifold solid
  [ok  ] egg_bottom: bodies: 1 bodies, as declared
  [ok  ] egg_top: closed surface: closed manifold solid
  [ok  ] egg_top: bodies: 1 bodies, as declared
  [ok  ] build volume: 231.73 x 115.19 x 101.44 mm fits 256x256x256
  [ok  ] material: 219.43 cm3 -> 276.5 g / 91.2 m at 100% infill (less in practice)
  [ok  ] bed adhesion: 4518 mm2 flat on the plate
  [WARN] overhangs: 159 mm2 (0.1% of the surface) overhangs past 45 deg — 158 mm2
         (99% of that) is a genuine steep wall, not a flat bridge; needs support
         or a reorient.
  [ok  ] bridges: no flat ceiling in the air
  [ok  ] wall thickness: thinnest wall 1.98 mm (>= 0.8)
  [ok  ] narrow openings: no opening narrower than 0.45 mm across 5 section(s)
  [ok  ] hole margins: 1 through-hole(s); thinnest wall to an edge 1.31 mm
  [ok  ] orientation: as modelled is the better way up
  [ok  ] openings collar (the dragon goes through here, 96) + the top's cavity
         beside it + the inside of the crown's upper row: 3 opening(s) at z=65.10
  [WARN] support agreement: 158 mm2 of genuinely steep overhang, but the print
         settings say enable_support=0
```

A WARN asks for a judgement rather than a fix. Here the ~158 mm² is the roots
of the shallow scales just above the bed, under 1 mm proud. They print
unsupported, and supports would scar every scale above them, so the part's
[notes](parts/dragon_egg/NOTES.md) record why it stays.

When a shape question is left that numbers cannot settle, it renders the part
in its filament colours. Every build writes `views.png`: two isometric views,
front and top, every object on every plate, with the overall size and scale
bars. These two are the real files from two printed parts:

| spirit box prop: six objects over three plates | Yoto label jig: hinged frame, base and sliding bar |
|---|---|
| ![views.png for the spirit box prop: two isometric views, front and top, of the grey case halves, the antenna, six dowel pins, the black dial face with engraved scale and the orange pointer, with scale bars](docs/images/views-spirit_box.png) | ![views.png for the Yoto label jig: two isometric views, front and top, of the turquoise base, the yellow hinged frame and the yellow sliding bar, with scale bars](docs/images/views-yoto_label_jig.png) |

## Quick start

On Ubuntu 22.04+, natively or in WSL2 on Windows:

```bash
curl -fsSL https://raw.githubusercontent.com/measuredtwice-3d/printcad/main/install.sh | bash
```

That clones printcad into `~/printcad` and runs `./setup.sh`, which installs
everything below (it asks for your sudo password once) and ends with
`./cad doctor`. [`install.sh`](install.sh) is 30 lines; read it first if you
like, or do the same by hand:

```bash
git clone --recurse-submodules https://github.com/measuredtwice-3d/printcad.git printcad
cd printcad
./setup.sh
./cad doctor        # what's installed, what's missing, and the command that fixes it
claude
```

**Using another AI agent?** Point it at the repo and tell it to set printcad
up following [AGENTS.md](AGENTS.md): it runs setup, loops on `./cad doctor`
until it's clean, and hands you only the steps that need you.

Then describe what you want: "a wall bracket for a 35 mm curtain rod, two M4
screws into a stud". Claude creates `parts/<name>/`, builds it, reads the report,
and fixes what is wrong before showing you anything. [CLAUDE.md](CLAUDE.md) is
the agent's standing instructions: the workflow and the rules that apply to
every task. The detail (FDM design rules, fitting real objects, remixing,
print settings, reading the checks) is in skills under
[`.claude/skills/`](.claude/skills), which Claude loads only when the work
needs them. Each trap in them was learned on a print that failed. Read them;
edit them for your printer.

## Requirements

`./cad doctor` checks all of these and prints the fix for anything missing;
`./setup.sh` installs everything except Claude Code and (optionally) Windows
Bambu Studio.

| | needed for | installed by |
|---|---|---|
| Ubuntu 22.04+ on x86_64, native or WSL2 | everything | you |
| System libraries (libgl1, libglu1-mesa, libfontconfig1, fonts-dejavu-core) | rendering, OpenSCAD, text | setup.sh (sudo) |
| uv and Python 3.12 with build123d, trimesh, VTK ([uv.lock](uv.lock)) | build, check, render | setup.sh |
| OpenSCAD nightly + [BOSL2](https://github.com/BelfrySCAD/BOSL2) | `.scad` parts | setup.sh |
| gridfinity-rebuilt (git submodule) | gridfinity parts | setup.sh |
| Bambu Studio's Linux engine + libwebkit2gtk-4.1 | each 3MF's print settings, colour slicing | setup.sh (~190 MB) |
| Node.js 14+ | `./cad fins` only | setup.sh on Ubuntu 24.04+; by hand on 22.04 |
| [Claude Code](https://claude.com/claude-code) | the agent | you |
| Bambu Studio on Windows (optional) | opening and printing the 3MF | you |

**Which Bambu Studio?** printcad asks Studio's own command line for each part's
settings, so the version matters. The Linux engine runs headless; beside a
Windows Studio, setup fetches the same version, so a 3MF is made by the Studio
that opens it. Tested versions are in [STUDIO-VERSIONS.md](STUDIO-VERSIONS.md);
on any other, `./cad check` says so. Without any Studio, the 3MF carries
geometry only and colour parts WARN unverified. macOS isn't supported by
`setup.sh`; building and checking may work there, untested.

## Use it

```bash
./cad all dragon_egg    # build + check + render
./cad new shelf_clip    # scaffold a part; --remix <mesh> to start from a download
./cad probe dragon_egg  # measure a built part without rendering it
./cad web dragon_egg    # browser viewer: filament colours, plates, sections
./cad flush dragon.3mf --with fidget.3mf   # print something useful with the purge
./cad makerworld <part> # print files MakerWorld accepts, for the P2S and P1S
./cad sweep             # check every part, diff against the committed baseline
./cad test              # the checker's own regression tests
./cad doctor            # every dependency, and the fix for anything missing
./cad --version         # printcad version and commit, and the Studio it drives
```

Outputs land in `out/<part>/`:

| file | |
|---|---|
| `<part>.3mf` | open in Bambu Studio (File → Open Project): geometry plus a full P2S process profile |
| `report.json` | dimensions, mass, wall thickness, overhangs, bridges, bed contact |
| `views.png` | two isometric views, front and top, in the filament colours, with scale bars |

Every 3MF also records the printcad version and commit that built it
(`Metadata/printcad.json`), so a print can be traced to the code that made it.

The example parts, each a pattern worth copying:

| part | shows |
|---|---|
| `dragon_egg` | a design conversation, recorded step by step: twist lock, collision-tested, scales on a pitch the lock can share |
| `colour_knobs` | a colour plan: six filaments, inlays, two plates of four |
| `tray` | OpenSCAD with BOSL2 |
| `gf_bin_2x1x3`, `gf_baseplate_4x2` | gridfinity as nothing but parameters |

## What is checked

Every build is measured, not eyeballed. Always:

- watertight, consistent normals, and where a hole is if there is one
- body count — a boolean that quietly split apart
- bounding box against the 256 × 256 × 256 plate; volume, solid-equivalent mass
- bed contact area — flags parts that will pop off — and whether the part widens
  right above the bed into a lip the first layer cannot carry
- overhangs past 45°, split into near-flat bridging and genuinely steep wall
- wall thickness by paired ray casting, reported with the bounding box of the
  thin samples so a percentage is a place to look rather than a statistic
- screw-sized through-holes with less than a diameter of wall to the nearest edge
- orientation — a part modelled the way it is used rather than the way it prints
- a surface folded back on itself in a wall, which passes every closed-surface
  test and still makes the slicer fill a region in
- narrow openings — engraved text or a slot narrower than the nozzle can leave
  open (0.45 mm on a 0.4 nozzle), located like the thin walls
- print settings that say "no supports" over geometry that needs them
- the same module body defined in two parts, and a gauge that shares no source
  with the part it tests
- on a multi-colour part, a real slice in Bambu Studio's CLI, failing unless
  every plate prints in the planned filaments and every split changes colour
  on the layer it should

And whatever `parts/<name>/spec.json` declares: overall dimensions, `bodies`,
`min_wall`, `min_gap`, named solid/void `points`, `openings` (does the feature
exist at all), `fits` (can the object get in, at every depth), `retains` (does
it stay in), `slots`, `contacts`.

`./cad sweep` runs all of it over every part and diffs against a committed
baseline — how a new check or a library fix reaches every part in one command.

The thickness check is a sampled estimate, not a proof; a feature smaller than the
sample spacing can slip through.

## Multi-colour parts

A part declares its colours in `print.json`, and the 3MF arrives with nothing to
paint by hand: filaments per object, mixing objects on plates of their own, an
object cut at a height so its top prints in another colour with one filament
change, inlays built as several parts of one object, and paint on the
triangles of a feature: a box, or a patch cut from the part's own surface, so
the spots on a downloaded mushroom's curved cap can be coloured by their
outline. `./cad check` slices
the result with Bambu Studio's CLI and reads the G-code back, so a file that
slices in the wrong colours fails before it reaches the printer, and it reports
what the plate really costs: switches, Studio's own filament total, time. The
schema is in the print-settings skill's
[`colours.md`](.claude/skills/print-settings/colours.md), and [`parts/colour_knobs`](parts/colour_knobs) is a worked example:
four knobs, each a charcoal body with a coloured cap and a white pointer inlaid,
split over two plates so neither needs more than one AMS.

### Flush objects: print something useful with the purge

Every colour change purges filament, and by default the purge is thrown away. A
flush object is a second model on the plate that is printed with it instead.
By hand that means finding room for it, matching its height, setting its flush
options and slicing again to see whether it helped.

Instead, download a model you would like to have and point printcad at the file:

```bash
./cad flush dragon.3mf --stretch honeycomb_fidget.3mf --with gf_bin_1x1x7:4 --move --each
```

(`gf_bin_1x1x7` is a [gridfinity](#gridfinity) bin made for this plate; a file or
the name of any part will do.)

It started with a two-colour articulated dragon that changes colour 318 times:

> with that purge being so high we should have another print to purge into so
> its not wasted?

> I downloaded two fidget toys [...] can you see if you can make any of them fit
> and only if there is space try a tall bin.

The plate can be a part made here, or any Bambu Studio project with its colours
set, like the dragon. printcad:

- **slices the plate as it is**, to find what it wastes, the height of its last
  colour change and the real size of its prime tower
- **finds room** around what is on the plate, hollows included. `--move` lets it
  slide the plate's own objects aside; without it, your layout stays as you
  saved it
- **stretches** an object to the last colour change if you ask (`--stretch`), so
  it can take purge all the way up
- **sets Studio's flush options** on the new objects only, and keeps the walls
  and infill their designers chose
- **slices again** and shows what was saved beside what it cost. `--each` adds
  one object at a time

> tell me which number of bins is best?

| the dragon | wasted | all filament | time |
|---|---|---|---|
| as it was | 155 g | 328 g | 24 h 06 m |
| + honeycomb fidget | 54 g | 348 g | 30 h 44 m |
| + 1 bin | 42 g | 356 g | 31 h 16 m |
| + 2 bins | 38 g | 371 g | 31 h 58 m |
| + 3 bins | 30 g | 384 g | 32 h 30 m |
| + 4 bins | 25 g | 398 g | 33 h 08 m |

"Wasted" is the purge plus the prime tower. These are Studio's own figures from
slicing, not weighed.

**Flush objects are not free.** They need more filament than they save, and more
time: here, 70 g and 9 hours more for a fidget and four bins. They are worth it
when you want the extra objects. Two things help to choose them:

- **Solid beats hollow.** The fidget took most of the purge. A thin-walled bin
  takes little on each layer.
- **Pick something that can be any colour.** It comes out in a mix of the
  colours on the plate.

The input file is never changed: the result is a new project in `out/`. Check the
layout in Studio before you print. A plate this detailed takes about 3½ minutes
a slice; a simple one, seconds. A part can also list its flush objects in
`print.json` ([`colours.md`](.claude/skills/print-settings/colours.md)).

The fidget is Ninjake 3Designs' Honeycomb Fidget, from MakerWorld. The dragon is
RAS x1's [Articulated Crystal Dragon](https://makerworld.com/en/models/3328998).

## Gridfinity

`libs/gridfinity-rebuilt/` is kennetek's generator, driven through the same pipeline.
A gridfinity part is just parameters — no wrapper file:

```bash
./cad all gf_bin_2x1x3        # 2x1 bin, 3 height units -> 83.5 x 41.5 x 24.55 mm
./cad all gf_baseplate_4x2    # 4x2 baseplate -> 168 x 84 mm
```

To make another size, copy the directory and edit `part.json`:

```json
{
  "source": "libs/gridfinity-rebuilt/gridfinity-rebuilt-bins.scad",
  "params": {"gridx": 3, "gridy": 2, "gridz": 6, "enable_holes": true}
}
```

`params` become `-D` overrides on OpenSCAD's top-level variables; anything in the
customizer section of the source file can be set this way. `enable_holes` adds the
6 × 2 mm magnet holes in the base.

The bin raises warnings, and it is correct to: gridfinity's base really does
come to a sub-0.4 mm edge, and the bin really does have ~7% overhang under the
lip. It prints fine. Treat `warn` as "look at this", not "broken".

## Seeing the model

`./cad web <part>` opens a browser viewer of the built 3MF, the same file
Bambu Studio will slice: every object in its filament colour, the plates,
section cuts, measuring between two points, and each WARN or FAIL from the
check listed beside the model and boxed where it is. It reloads itself after
every build, keeping the camera.

<p align="center">
  <img src="docs/images/web-viewer.png" alt="The ./cad web viewer showing the dragon egg's two halves on a grid, with a side panel: display and section controls, the two objects, and the check's two overhang WARNs with 13 checks passing" width="90%">
</p>

Optionally, the **OCP CAD Viewer** VS Code extension shows a live model while
the agent works: `.vscode/settings.json` already points it at port 3939, and
every `./cad build` pushes to it. It can be temperamental under WSL; a push
with nothing listening is discarded and the build still succeeds, and
`PRINTCAD_NOVIEW=1` turns it off.

## The preset name in your 3MFs

A built 3MF's presets are named like `0.20mm Standard @BBL P2S - printcad`. The
suffix has to be there (it makes Studio use the file's settings instead of its
own), but the words do not. Anyone who opens the file can see them, so if you
publish 3MFs and would rather they did not name the tool:

```bash
export PRINTCAD_PRESET_SUFFIX="- custom"    # e.g. in ~/.bashrc
```

For MakerWorld, don't upload the part's own 3MF: it refuses the suffixed
filament name. `./cad makerworld <part>` writes a file for the P2S and one for
the P1S under Bambu's own preset names, and slices each to prove it.

## Publishing your own fork safely

`scripts/guard.py` refuses a commit or push that would publish credentials
(API keys, tokens, private keys, printer access codes), personal paths, email
addresses, image metadata (EXIF can carry GPS), model files, or anything on a
personal denylist (your name, your family's names, your handles). Turn it on
once per clone:

```bash
git config core.hooksPath .githooks
python3 scripts/guard.py --all          # check the tree and history now
```

The denylist lives at `~/.config/printcad-guard/denylist.txt`, one term per line,
**outside** the repository: a list of names you do not want published, committed
to a public repo, publishes them. Commits must use your GitHub noreply address
(GitHub → Settings → Emails → "Keep my email addresses private"). The hooks can
be skipped with `--no-verify`, so also turn on GitHub's secret scanning and push
protection for the repository.

## Credits

[gridfinity-rebuilt-openscad](https://github.com/kennetek/gridfinity-rebuilt-openscad)
by Kenneth Hodson (MIT) as a submodule, after Zack Freedman's Gridfinity; [support-fins](https://github.com/gittrahan/support-fins)
(MIT) vendored in `libs/support-fins/`; bridge-span measurement after
earthtojake/text-to-cad (MIT); [build123d](https://github.com/gumyr/build123d),
[OpenSCAD](https://openscad.org), [BOSL2](https://github.com/BelfrySCAD/BOSL2) (BSD-2),
[Bambu Studio](https://github.com/bambulab/BambuStudio) (AGPL-3.0; downloaded by
setup.sh from Bambu's releases, not included here),
[trimesh](https://trimesh.org), [VTK](https://vtk.org) for the renders;
[three.js](https://threejs.org) and
[three-mesh-bvh](https://github.com/gkjohnson/three-mesh-bvh) (both MIT)
vendored in `libs/three-web/` for the browser viewer.

## Versions

printcad uses [SemVer](https://semver.org); [CHANGELOG.md](CHANGELOG.md) says
what each release changed and which Bambu Studio it was tested on.

## Licence

[MIT](LICENSE). Use it, change it, share it, sell what you make with it. The
vendored `libs/support-fins/` and `libs/three-web/` keep their own MIT licences. Parts you design with
printcad are yours, under whatever licence you choose.
