# ScoreScribe

Turn sheet music PDFs into editable MusicXML scores and playable MIDI files.

## PDF conversion

- Use `.agents/skills/pdf-to-score/SKILL.md` for direct transcription from a supplied sheet-music PDF. The PDF is the only musical source. Ignore other scores, recordings and earlier transcriptions.
- Unless the user requests a single format, deliver both uncompressed MusicXML 4.0 and full-score MIDI in `scores/`. Preserve existing files and use descriptive names.
- Preserve the PDF’s bars per system and page for Dorico, with compatible page and staff dimensions. Keep written repeats in the score and expand them for MIDI. Review alternate verses and ambiguous passages visually.
- Run the skill’s schema, duration, tie, layout and MIDI checks. Link the outputs and report assumptions, validation results and anything that still needs checking in Dorico. Do not launch notation software or print unless requested.

## Development

- Use uv with Python 3.12. The skill declares its dependencies inline. Keep it independent of other project directories and preserve the notices in the bundled validation schemas.
- Test changes to conversion or export with the skill’s regression tests. Keep temporary transcriptions, page images and generated files out of version control.
