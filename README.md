# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

Open this folder in Codex, put sheet music in `scores/`, and ask Codex to run the skill. For example

> Use $pdf-to-score to convert scores/Title.pdf to MusicXML and MIDI.

Codex visually transcribes the PDF. The [skill](.agents/skills/pdf-to-score/SKILL.md) includes a Python helper for page rendering, MusicXML validation, layout checks and MIDI export. The helper alone does not recognize musical notation.

For a separate arrangement, try

> Use $pdf-to-score to convert scores/Title.pdf and add bass and drums.

You can also request bass or drums alone. The [accompaniment guide](docs/accompaniment.md) covers output names, supported meters and reference scores.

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
