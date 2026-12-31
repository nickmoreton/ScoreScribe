# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

Open this folder in Codex, put sheet music in `scores/`, and ask Codex to run the skill. For example

> Use $pdf-to-score to convert scores/Title.pdf to MusicXML and MIDI.

Keep the original PDF in `scores/`. ScoreScribe creates or reuses a folder named after the PDF without its extension. For example, `scores/Title.pdf` produces `scores/Title/Title - From PDF.musicxml` and `scores/Title/Title - From PDF.mid`. Repeat conversions preserve earlier files.

Codex visually transcribes the PDF. The [skill](.agents/skills/pdf-to-score/SKILL.md) includes a Python helper for page rendering, MusicXML validation, layout checks and MIDI export. The helper alone does not recognize musical notation.

## Using chords in Logic Pro

When a score includes playable chord symbols, both MIDI exports include a
**Chords** track. It plays quiet, sustained piano chords on its own channel.
MusicXML keeps the original symbols without adding a staff.

Import the MIDI into Logic Pro for Mac, show the global Chord Track and
drag the **Chords** region onto it at the same starting position. Turn off
Cycle for whole-song analysis. Mute the MIDI track afterwards if you only
want the original performance. Check inversions and extensions against the
score because Logic identifies chords from the notes.
See [Apple’s chord analysis guide](https://support.apple.com/guide/logicpro/lgcp4993e80c/mac).

## Optional bass and drums

The transcription contains only the music supplied in the PDF. To keep that
transcription and get a separate arrangement, try one of these requests.

> Use $pdf-to-score to convert scores/Title.pdf and add bass and drums.

> Use $pdf-to-score to convert scores/Title.pdf and add drums only.

| Request | Files in `scores/Title/` (each stem gets `.musicxml` and `.mid`) |
| --- | --- |
| Transcribe | `Title - From PDF` |
| Add bass | Original pair plus `Title - With Bass` |
| Add drums | Original pair plus `Title - With Drums` |
| Add both | Original pair plus `Title - With Bass and Drums` |

Ask for MusicXML or MIDI alone if you only need one format. Existing files
are preserved. The arrangement keeps the supplied parts and labels new staves
and tracks **Generated Bass** and **Generated Drums**. A part already present
is skipped. The arrangement can reflow to fit the extra staves.

Generated bass follows the piano bass line, including passing notes, ties
and rests. It prefers an octave below the piano when the phrase fits.
Review flagged bars where a broken chord might also be a bass run.
An explicit N.C. silences bass even when the pianist keeps playing.

Without a piano part, bass follows printed chords, including slash basses
and inversions, and rests when harmony is unresolved. The chord pattern
and drums support **2/2, 2/4, 3/4, 4/4, 6/8, 9/8 and 12/8**.
Drums can continue through missing chords and N.C. Both parts respect
breaks and final silence. See the [accompaniment guide](docs/accompaniment.md)
for timing rules, limitations and the [sample review](docs/accompaniment.md#sample-review).

## Development setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the repository root. The first command creates `.venv` with Python 3.12 and installs the versions recorded in `uv.lock`. The first run may download Python and dependencies.

```sh
uv sync --locked
uv run --locked python .agents/skills/pdf-to-score/scripts/score.py --help
uv run --locked python -m unittest discover -s .agents/skills/pdf-to-score/scripts
```

The tests create temporary examples. The MusicXML schemas are bundled for offline validation. Git ignores `.venv/` and `scores/`.

## Standalone skill

The skill can run without the development environment. In this mode uv reads the dependencies declared inside `score.py`.

```sh
uv run --no-project --python 3.12 .agents/skills/pdf-to-score/scripts/score.py --help
```

When changing a helper dependency, update both the inline declaration in `score.py` and the `dev` group in `pyproject.toml`. Run `uv lock`, repeat the development checks above and include `uv.lock` in the same commit.

## MIDI section markers

Use section names on the conductor track for every MIDI, including custom
performances. Keep bar numbers in the verification plan only. Prefer printed
headings and rehearsal marks. For unlabelled music, identify clear sections
from lyrics, repeated phrases and navigation, and report inferred names.
If the form is unclear, keep a single Start marker.

The exporter reads headings from the expanded score. To supply a complete
reviewed map, add repeated options to the check command, for example
`--section 0 Intro --section 8 Verse --section 40 "Verse Reprise"`.
Positions count performed quarter notes from zero, including pickups, repeats
and endings. Check marker names and times after reopening the MIDI. Leave
the written MusicXML unchanged when inferring names.
