---
name: pdf-to-score
description: Transcribe sheet music directly from a supplied PDF, including scanned pages, to editable MusicXML and full-score MIDI, or either format alone. Use for PDF-only transcription, including when existing XML or MIDI must be ignored. On explicit request, also create a separate bass, drum or combined arrangement from the verified transcription. Use other workflows for correcting an existing score, other arrangements or restyling PDF chord symbols.
---

# Direct PDF transcription

Use the user's PDF as the sole musical source. Do not read existing scores, MIDI, prior transcription scripts, or recordings for the piece. Do not look up missing music. Resolve an ambiguous source filename before transcribing. Codex reads the notation visually. The helper renders pages, checks the new transcription and exports MIDI. It does not recognize notes by itself.

Use no repository Python package, CLI, schemas or code from `src/`. Run the bundled script with uv and its inline dependencies. No project install or activation is needed. The first run may download Python packages. The included [W3C MusicXML 4.0 schemas](https://github.com/w3c/musicxml/tree/v4.0/schema) validate offline. Keep their notices intact.

## Read the source

From the workspace root, substitute the actual input filename. Set `tool` to the script beside this skill if installed elsewhere.

```sh
tool=".agents/skills/pdf-to-score/scripts/score.py"
work=$(mktemp -d)
uv run --no-project --python 3.12 "$tool" pages "scores/Title.pdf" "$work/pages"
```

For large files use batches such as `--pages 1 2 3`. Re-render ambiguous pages at `--dpi 300` or crop the source locally with PyMuPDF. Inspect the images even when text extraction succeeds. For temporary transcription scripts use `uv run --no-project --python 3.12` with inline dependencies as in the helper.

- Record page dimensions, title, credits, instrumentation, clefs, transpositions, keys, meters, tempo and pickup. Map every system to written bar numbers and bar widths. A layout string such as `3,4/4,2` means two pages with two systems each.
- Independently trace the playback route through repeats, alternate endings, D.C., D.S., Fine and coda. Sum actual performed quarter-note lengths, including partial bars and meter changes. For an indefinite fade choose a finite playback count, retain the printed instruction in notation and disclose the choice.
- Read each staff against its own clef and key. Check accidental scope, octave marks, beams, dots, triplets, cross-staff notes, grace notes, rests, chords, ties versus slurs, and simultaneous voices. Check small alternate verse notes separately. Compare every recurrence for variations before reusing a pattern.
- Align lyrics by verse and syllable, including melismas and elisions. Preserve printed chord symbols, diagrams, dynamics, articulations and navigation. Keep generated accompaniment out of the transcription. Never silently supply missing passages. Identify unreadable locations by page and bar.

## Build one written score

Construct an uncompressed MusicXML 4.0 `score-partwise` document in the temporary directory. Use music21 for notation and lxml for precise control where needed. Keep a single piano part with two staves, independent voice IDs, exact divisions and correct backup/forward timing. Use explicit rests, chord membership, sounding and visual ties, time modifications and tuplet marks. Mark genuine incomplete measures appropriately. Keep printed repeats and endings intact.

The validator checks each sounding or resting voice from its first entry to the bar end, using the actual span for implicit pickups. Late entries are allowed. For intentional gaps or early finishes, encode rests or a `<forward>` with the appropriate `<voice>`. A forward without a voice continues the current voice until a backup. Missing durations are reported in quarter-note units. A tie must continue on the same pitch in the same voice exactly when the preceding note ends. Tie offsets are measured in quarter notes from the start of the written part.

For Dorico, set scaling, page size, margins, staff distances, system spacing and measure widths using the source. For example, divide 40 by a representative five-line staff height in PDF points to get tenths per point. Multiply source dimensions by this factor, and set millimeters per 40 tenths to staff height times 25.4/72. Encode the first measure of each subsequent system or page with matching print breaks across parts. Preserve space for lyrics and credits.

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

## Check and export

Use the actual layout string and independently counted performance length. The following example assumes 13 full 4/4 bars without repeats.

```sh
uv run --no-project --python 3.12 "$tool" check "$work/Title.musicxml" \
  --layout "3,4/4,2" --midi "$work/Title.mid" --quarters 52
```

For MusicXML alone omit both MIDI options. For MIDI alone keep the new MusicXML temporary. Use fresh output names on retries. The helper validates schema, bar lengths, voice coverage and ties, compares Verovio's encoded system counts, reimports the score with music21 and, when requested, expands repeats and exports MIDI. Both MIDI exports follow the top staff’s repeat and jump order across all staves. Check numbered endings and ties at jump boundaries. Only matching sound ties sustain across a jump. Independent pitched voices use separate MIDI tracks and channels, so printed alternate verses can sound together until you select the intended voice for each pass. The exporter removes chord symbols only from the playback copy, preserving them in the original score even if export fails. On-beat grace notes get up to an eighth of a quarter note each, together using at most half the anchor duration. The exporter preserves sustained ties and the next beat. It checks MIDI attack and release times against the expanded score before saving. Trailing rests extend end-of-track timing without adding notes. Check ornaments without an anchor in the same voice separately. Diagnose discrepancies against the PDF. Never change the expected counts just to pass. For unusual meters, independent staff timing, multi-rests or atypical navigation, inspect the affected bars directly and document any limitations of the checks.

Both MIDI exports automatically add a separate audible `Chords` track when
printed symbols yield playable notes. Check held chords against the PDF,
including slash basses, N.C., breaks and endings. Preserve that track in
custom performances and keep it out of MusicXML. Never infer missing symbols.
For Logic Pro, drag the imported Chords region onto the global Chord Track
at its original position for analysis, then mute the MIDI part if desired.

- Compare the rendered notation with each source page, especially system starts, accidentals and verse changes. Render temporary previews with Verovio using encoded breaks. Layout counts alone cannot detect wrong pitches or collisions. Do not open a notation app or automate printing.
- Check MIDI tracks, instruments, tempo and meter changes, pickups, performed order, sustained notes, endings and duration against the route. For alternate voices, complex jumps, fades, or poor automatic track separation, build an explicit performance with mido from the same new transcription. Play only the intended voice on each pass. Keep independent parts on named tracks and check for same-channel note conflicts. Run `uv run --no-project --python 3.12 "$tool" audit "$work/Title.mid"` after edits. Check any gap after the last note against printed rests. The audit reports timing and rejects unmatched releases, hanging notes and overlapping attacks on the same channel and pitch across all tracks. A release may precede a new attack at the same tick. Check musical accuracy separately.
- Deliver both formats for an unrestricted invocation of this skill. Honor requests for just one format or a different destination. By default, keep the source PDF in `scores/` and create or reuse a subfolder named after the PDF filename with only its final extension removed. For `scores/Title.pdf`, copy all requested final outputs into `scores/Title/`. Keep temporary files in the work directory. Use a matching stem such as `Title - From PDF` for each MusicXML and MIDI pair. If either name is taken, append ` (2)`, ` (3)` and so on to the stem until both names are free. Leave existing files in place. Link the outputs, report validation, written and played lengths, assumptions, uncertain readings and what remains to confirm in Dorico.

## Optional bass and drums

Only add a separate arrangement when explicitly requested. For example,
“Convert Title.pdf and add bass and drums” selects `both`. For one instrument
use `bass` or `drums`. If the user requests unspecified accompaniment, ask
which instruments to add. Otherwise finish with the transcription alone.
For “Convert Title.pdf and add drums only”, keep all original parts and
add just Generated Drums. For “Add bass only”, add just Generated Bass.

1. Complete and verify the transcription above. Use only that new MusicXML
   as input. Keep the original files intact. Identify dedicated bass and kit
   parts from the PDF and omit existing instruments from the selection.
   A bass clef, piano left hand or isolated percussion sound alone is
   insufficient. Ask about unclear identities. Report any skips. If both
   requested parts already exist, deliver the transcription alone.
2. Run the helper once with the remaining selection and the independently
   counted performed length. Use the same temporary file and actual layout
   as above. Keep the entire bundled scripts directory together.

```sh
uv run --no-project --python 3.12 "$tool" check "$work/Title.musicxml" \
  --layout "3,4/4,2" --quarters 52 --accompaniment both
```

3. The helper writes matching files beside the input. To restrict arrangement
   output, add `--arrangement-format musicxml` or `--arrangement-format midi`.
   Omit `--midi` on this second run because that option writes the original
   transcription. Never use a generated arrangement as the source.
4. Review the printed diagnostics by instrument and bar. Check the generated
   bass against the piano bass voice in the PDF. Preserve its rhythm, ties
   and rests. Keep low anchors of broken chords and complete walking lines.
   Review flagged bars for ambiguous patterns or overlapping voices. Expect
   an octave below the piano when the phrase fits E1–G4. Missing or conflicting
   harmony does not override piano notes. Explicit N.C. silences bass.
   Only without piano, check the chord fallback against printed roots,
   slash basses and inversions. Never infer missing chords. Modified degrees
   and unsupported qualities silence the chord fallback. Drums can continue
   through N.C. Both parts respect Break, Resume and final silence.
   The chord fallback and drums support 2/2, 2/4, 3/4, 4/4, 6/8, 9/8
   and 12/8. Report unsupported bars and repeat conflicts.
5. Check the arrangement separately. Allow automatic reflow in Verovio.
   Confirm original parts, lyrics, chords, repeat navigation, bass octave
   and simultaneous kit hits. For MIDI check the performed route, independent
   named tracks, tempo changes and final rests. Report what remains to
   confirm in Dorico and a MIDI player. Check navigation against the first
   part and flag discrepancies. Channel 10 must be free for generated drums.
   Verify each kit sound individually because a MusicXML reader may load
   only the first instrument declaration.
6. Deliver the transcription and separate arrangement in the same score folder. Use
   `Title - With Bass`, `Title - With Drums` or `Title - With Bass and Drums`
   according to the parts actually added. If either destination filename
   exists, append ` (2)`, ` (3)` and so on to the shared stem until both
   names are free. Link the files and distinguish generated parts from
   the supplied music.
