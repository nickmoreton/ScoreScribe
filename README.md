# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

Open this folder in Codex, put sheet music in `scores/`, and ask Codex to run the skill. For example

> Use $pdf-to-score to convert scores/Title.pdf to MusicXML and MIDI.

Codex visually transcribes the PDF. The [skill](.agents/skills/pdf-to-score/SKILL.md) includes a Python helper for page rendering, MusicXML validation, layout checks and MIDI export. The helper alone does not recognize musical notation.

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
