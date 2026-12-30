# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

## PDF conversion

- Use `.agents/skills/pdf-to-score/SKILL.md` for direct transcription from a supplied sheet-music PDF. The PDF is the only musical source. Ignore other scores, recordings and earlier transcriptions.
- Unless the user requests a single format, deliver both uncompressed MusicXML 4.0 and full-score MIDI in `scores/`. Preserve existing files and use descriptive names.
- Preserve the PDF’s bars per system and page for Dorico, with compatible page and staff dimensions. Keep written repeats in the score and expand them for MIDI. Review alternate verses and ambiguous passages visually.
- Run the skill’s schema, duration, tie, layout and MIDI checks. Link the outputs and report assumptions, validation results and anything that still needs checking in Dorico. Do not launch notation software or print unless requested.

## Development

- Start each task on a new branch from `main`. Choose a descriptive branch name that reflects the work, such as `fix/1-incomplete-voices` or `docs/development-workflow`.
- Before committing, present the proposed changes and verification results for human review. Wait for explicit approval to commit.
- Keep each commit focused on one logical change. Include related tests and documentation in the same commit.
- Push the approved commits to the remote branch and open a pull request against `main` for human review. Share the pull request link and leave it open for review.
- Use uv with Python 3.12. Run `uv sync --locked` to set up the development environment and `uv run --locked python` for project commands.
- Keep the skill runnable independently with its inline dependencies. When changing those pins, update the `dev` group in `pyproject.toml`, run `uv lock` and include the updated `uv.lock` with the change.
- Test conversion, export and dependency changes with `uv run --locked python -m unittest discover -s .agents/skills/pdf-to-score/scripts`.
- Preserve the notices in the bundled validation schemas. Keep `.venv/`, temporary transcriptions, page images and generated files out of version control.
