# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

Open this folder in Codex, put sheet music in `scores/`, and ask Codex to run the skill. For example

> Use $pdf-to-score to convert scores/Title.pdf to MusicXML and MIDI.

Codex visually transcribes the PDF. The [skill](.agents/skills/pdf-to-score/SKILL.md) includes a Python helper for page rendering, MusicXML validation, layout checks and MIDI export. The helper alone does not recognize musical notation.

## Setup and checks

Install uv. Run these commands from this folder. The first run may download Python and dependencies. The MusicXML schemas are bundled for offline validation.

```sh
uv run --no-project --python 3.12 .agents/skills/pdf-to-score/scripts/score.py --help
uv run --no-project --isolated --python 3.12 --with music21==10.5.0 --with verovio==6.3.0 --with pymupdf==1.28.2 --with mido==1.3.3 --with lxml==6.1.3 python -B -m unittest discover -s .agents/skills/pdf-to-score/scripts
```

The tests create their own temporary examples. The `scores/` folder is ignored by Git.
