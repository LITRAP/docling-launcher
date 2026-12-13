---
name: docling-launcher
description: Work on the owner's Docling Launcher (E:\DoclingLauncherApp) — the Windows front end for `docling convert`. Use for anything about converting their documents or recordings (formulas, charts, picture descriptions, OCR, who said what, speakers, transcripts), about the launcher's window, settings, updates, models, estimates or releases, and whenever a converted .md file of theirs looks wrong or incomplete. Read before changing code, building the exe, or answering why a conversion produced what it produced.
---

# Working on the Docling Launcher

**Read first:** `E:\DoclingLauncherApp\docs\RESUME_HERE.md` (state, what is open, what the
owner decided) · `docs/KNOWLEDGE.md` (measurements, model behaviour, traps) · `CLAUDE.md`
(the standing rules — plain words, build-drive-look, never steal the screen, defaults are
the owner's call, measure before claiming). The board is the owner's one list `C:\Users\rapuc\.claude\IDEAS.md`, section 13 (`IDEAS_AND_TODO.md` here is made from it).

This file is the **procedure**: what to run, in what order, and what has to be true before
anything is called done.

## The map, in one table

| Where | What |
|---|---|
| `src/docling_launcher/app.py` | the window. Tabs Convert · Settings · Updates · Log; the "What's in these documents?" strip lives at the bottom of the Convert tab |
| `…/docling_cli.py` | builds every command (`ConversionOptions`), one Docling process per output folder, `probe_files`, the job object that kills children |
| `…/estimate.py` | what is in the chosen files and how long the ticked abilities take; learns this machine's speed |
| `…/settings.py` | `LauncherSettings`, `SETTINGS_VERSION`, the one-time upgrade steps |
| `…/chart_note.py` · `media.py` · `safety.py` · `watcher.py` · `windows.py` | after-steps on the Markdown · sound/video road and transcript by speaker · the reference check · folder watching · keep-awake, toast, theme, Explorer menu |
| `…/assets/*.py` | run **inside `.venv`**, import nothing from the package, ship inside the exe: `convert_tool` (the one road into Docling + describe pass + the speech/speaker patches), `speakers_tool` (pyannote 3 pipeline), `models_tool` (model check/download), `media_tool` (audio→MKV) |
| `tests/` | 99 guards; `fake_docling.py` stands in for Docling, `WindowFixture` gives a withdrawn real window |
| `tools/snap_window.py` · `tools/release.ps1` | pictures of every tab · tag, push, publish |

## The loop

```powershell
cd E:\DoclingLauncherApp

# 1. guards first — write the new one BEFORE the change when touching shared behaviour
.venv\Scripts\python.exe -m unittest discover tests            # ~125-200 s, must end OK
.venv\Scripts\python.exe -m unittest tests.test_contents       # one file while iterating

# 2. build (fails loudly if the launcher is open — close it, do not work around it)
powershell -NoProfile -ExecutionPolicy Bypass -File build_exe.ps1

# 3. drive the built exe without a window on their screen
$env:DOCLING_LAUNCHER_SELFTEST = "$env:TEMP\selftest.json"
.\dist\DoclingLauncher.exe ; Start-Sleep 10 ; Get-Content $env:TEMP\selftest.json

# 4. look at anything they will see
.venv\Scripts\python.exe tools\snap_window.py C:\...\snaps light
.venv\Scripts\python.exe tools\snap_window.py C:\...\snaps\dark dark
#    then Read the .png files and actually read them

# 5. ship
git add -A ; git commit    # full prose: found, measured, decided
git push origin master
powershell -NoProfile -ExecutionPolicy Bypass -File tools\release.ps1 -SkipBuild
```

⚠ Before the self-test, copy `%APPDATA%\DoclingLauncher\settings.json` aside and compare
afterwards. It must be **byte-identical** — a proof run never writes the owner's settings.

## Trying something on a real document

Work in the scratch folder, never in their output folder, and hand them a **new file
beside** the old one when the result is good:

```powershell
$env:HF_HUB_DISABLE_SYMLINKS = "1" ; $env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe src\docling_launcher\assets\convert_tool.py convert `
    --to md --image-export-mode referenced --enrich-formula --enrich-code --no-ocr `
    --num-threads 8 "<file.pdf>" --output "<scratch>"
.venv\Scripts\python.exe src\docling_launcher\assets\convert_tool.py describe `
    --model better --threads 8 "<scratch>\<file>.md"
```

For media, add `--launcher-language fr --launcher-speakers best [--launcher-people N]`
before Docling's own flags, plus `--asr-model whisper_turbo --video-diarization
--video-sampling-mode scene --to vtt`.

**Always time it** (`Measure-Command`, or two `date +%s` around it) and put the number in
`docs/KNOWLEDGE.md`; `estimate.py`'s seeds and its guard depend on those numbers staying
honest.

## When the owner says a converted file is wrong

Look at the file and at the picture before theorising:

1. `grep -c "formula-not-decoded"` — formulas were off (or the formula model missing).
2. A picture line with no paragraph under it — descriptions were off; a paragraph that is
   nonsense is the 2 B model's limit, not a bug.
3. A table under "Line chart" / "Bar chart" — that is the **chart model's reading of a
   picture**, not a document table. Open the PNG in `<name>_artifacts` and check it.
   It invents values on engineering charts; every such table carries a warning line.
4. A transcript that changes speaker every sentence — that is Docling's built-in
   separation; the "best" engine plus a known head count is the answer.

Then check their `settings.json` before changing code: an ability that was simply off is
the commonest cause, and the fix is a default (see rule 4 in `CLAUDE.md`), not a patch.

## Adding an ability — the checklist

1. `ConversionOptions` field → flag in `build_command_plan` → tick box in the window
   (Settings, and in the strip if it is something the owner would say about a *document*)
   → `LauncherSettings` field → tooltip → the "How to use" text.
2. Show it only where it can matter (hidden, not greyed) and keep the layout from
   shifting when it hides.
3. If it needs a model: a row in `constants.MODELS` with its **pinned revision** and the
   ability that needs it, so Update can fetch and replace it.
4. If it costs time: a seed in `estimate.py` **measured**, not guessed.
5. Guards in `tests/`, in the same commit. Then the loop above.

## Norms/PDF conversion: traps (2026-12-11)
- Pages whose text comes out as control characters or shifted letters: patch /ToUnicode by glyph-outline matching (E:\NormsConversion\fixpdf.py), reconvert with --no-ocr; never trust OCR alone for tables. Docling md drops text inside figures (use the JSON).
- Docling reads an equation number "(12)" as its own formula item, and the equation beside it often as a plain TEXT item with flattened subscripts: check bare number items and what stands on their line, not only formula items.
- Fonts that store Greek letters AND math signs under Latin codes give wrong text: Greek fonts give Latin letters (q for θ), Pi fonts give digits for signs (8 for ±, 9 for ≤, 0 for ≥, 6 for ≠, x for ×), which reads as a wrong number. Some files use custom-coded Symbol subsets (the same code is another letter in each file) and the glyph names are Latin ('zero', 'six'): decide each group on the page picture. Tool and maps: E:\NormsConversion\greek_fix (README); check: E:\NormsConversion\greek_check.py (TO FIX must be 0).
- Deleting json items moves every formula index: renumber every "stem|index" key with E:\NormsConversion\render_check\eqnum_fixes\renumber_keys.py and prove each fix still sits at its key.
- Text a PDF holds but the page does not print (label copies under a drawing, white text) must not go into the md: a glyph is printed where the page drawn with its text differs from the page drawn without it (PyMuPDF text-only redaction in memory). Mask only the boxes of glyphs on ANOTHER text line, never widened: a box is the glyph's advance, not its ink, so a base letter's box covers its kerned subscript (masking it held 193 printed subscripts; widened masks held 2,377 stretches). Find the glyph itself by its box centre or left edge. "Its box is dark" is wrong: a drawing's grey fill passes. Compare every full run with the last: a hold jumping from tens to hundreds is a fault of the tool.
- Judge raised or lowered glyphs (superscripts, subscripts) only on glyphs written along the line (texttrace `dir`): a turned table header read as a line steps up glyph by glyph and looks raised.
- Spacing beside a written symbol: count the PDF's space glyphs from `page.get_texttrace()` (char code 32 in drawing order), never from `get_text('rawdict')`, which inserts spaces of its own at gaps. A missing space glyph is evidence only on a line that draws every word gap as one (some PDFs move the pen instead). A box gap is not the ink gap (a centred dot or an equals sign carries wide side bearings): judge a doubtful gap by its ink against the same line's word gaps (2026-12-12).
- Docling's json stores every table twice: `table_cells` and the computed `grid` (one cell per position). docling_core builds the grid again when it loads a json, so an md made through it follows the cells, but a reader of the raw json takes the stored grid: a tool that changes a cell must write the grid too (E:\NormsConversion\table_grid.py; build_md.py runs it, audit.py fails on a stale one). Our cell fixes had left 306 old texts there (2026-12-13).
- A glyph with no Unicode can come out of Docling as the glyph's internal NAME (a token like 'L50135' stood for a diameter sign): check odd designations against the font. A simple PDF font's codes are named by the PDF's /Encoding /Differences first, then by the font program; a picture made to decide a glyph must use the same naming as the reader (2026-12-13).
- Tools, fix sources and hand-over: E:\NormsConversion (PRIVATE repo LITRAP/norms-conversion; it holds content of licensed standards, never put it in this public repo, nor in IDEAS.md section 13, which is published here). Global check: E:\NormsConversion\audit.py (exit 0 at the start of work and before every commit). Hand-over: E:\NormsConversion\docs\HANDOVER_NORMS_CONVERSION.md
