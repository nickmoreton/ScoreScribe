# Optional accompaniment

The verified PDF transcription supplies the original parts, chord symbols
and navigation. Accompaniment is optional.

## Request and delivery

First transcribe and verify the PDF as usual. Only an explicit request adds
a separate arrangement. For example, “Convert Study.pdf and add bass and drums”
selects both instruments. If the user asks for accompaniment without naming
instruments, ask which ones to add.

| Request | Helper selection | Additional output stem |
| --- | --- | --- |
| Convert Study.pdf | Omit the option | None |
| Add bass | `--accompaniment bass` | `Study - With Bass` |
| Add drums | `--accompaniment drums` | `Study - With Drums` |
| Add bass and drums | `--accompaniment both` | `Study - With Bass and Drums` |

Keep the original `Study - From PDF` files intact. Each arrangement includes
all source parts and labels additions as “Generated Bass” or “Generated Drums”
in both the score and MIDI tracks. Use `scores/Study/` and matching `.musicxml` and
`.mid` files unless the user requests a different destination or one format.
If either filename exists, append ` (2)`, ` (3)` and so on to the shared stem
until both names are free. Never overwrite a file.

Count a dedicated bass instrument or drum kit as already present. A piano
left hand, a bass clef or an isolated percussion instrument alone does not
establish this. Check the instrument identity and part label. Ask if unclear.
Keep existing parts unchanged and report skipped instruments. If only drums
are missing from a request for both, use the drums selection and stem, and
vice versa. If nothing remains to add, deliver only the transcription.

### Run the helper

After verifying the transcription, run the following from the project root
for a score independently counted at 52 performed quarters.

```sh
uv run --locked python .agents/skills/pdf-to-score/scripts/score.py check \
  "scores/Study/Study - From PDF.musicxml" --quarters 52 --accompaniment both
```

The helper writes the arrangement beside the input. Use
`--arrangement-format musicxml` or `--arrangement-format midi` to limit
the arrangement to one format. The existing `--midi PATH` option writes
the original transcription only. Both generators share the same timeline
and each requested part is generated once for both exporters.

Review the source instrumentation before choosing a selection. The helper
recognizes common English part and instrument names and GM bass programs.
Unusual labels require visual confirmation. If channel 10 is occupied by
other percussion, the drum exporter reports a conflict.

## Reference scores

The [test fixtures](../.agents/skills/pdf-to-score/scripts/test_accompaniment.py)
are original one-staff studies. Positions below count quarter notes from zero
within the actual written measure, including the pickup. Playback time starts
at zero. Both studies use 4/4.

| Study | Written chord changes (bar, offset, symbol) | Performed bars | Length in quarters |
| --- | --- | --- | --- |
| Pickup | (0, 0, Dm), (1, 2, C/E), (2, 0, N.C.), (2, 2, F) | 0, 1, 2 | 1 + 4 + 4 = 9 |
| Endings | (1, 0, G), (2, 0, D7), (3, 0, G) | 1, 2, 1, 3 | 4 + 4 + 4 + 4 = 16 |

In Pickup, Dm carries into bar 1. C/E begins at playback quarter 3.
N.C. silences bass at quarters 5–7 while the melody continues. It does
not require drums to stop. Both generated parts must rest from 8 to 9.
In Endings, the return restores G at quarter 8. The second ending starts
at 12 and the last two quarters are silent.

## Shared timeline

Call `build_timeline(score)` from [timeline.py](../.agents/skills/pdf-to-score/scripts/timeline.py)
with the verified music21 score returned by `score.check`. The helper works
on a copy. It expects aligned parts, an initial meter and navigation in the
first part. Verify the performed route against the PDF, particularly for
jumps that music21 may fail to recognize.

- `bars` stores each written measure once, with a zero-based index, printed
  label, written start, actual length, pickup padding and explicit changes.
- `visits` follows playback order. Each visit references a written bar and
  has its own start. Add a span's local offset to that start for playback
  time. Starts, offsets and lengths use exact fractions of a quarter note.
  `length` includes the last rest.
- A span's state includes meter, key signature in fifths, mode when known,
  quarter notes per minute and the latest rehearsal mark. Jumps restore
  written context at the destination. Harmony carries along the performed
  route until a new symbol or N.C. appears.
- Pitch names use music21 spelling (`F#`, `B-`). Bass includes the resolved
  inversion or slash pitch. The initial vocabulary covers major, minor,
  diminished and augmented triads, suspended seconds and fourths, and
  dominant, major, minor, half-diminished and diminished sevenths.
- `none` means an explicit N.C. Missing symbols before the first chord,
  conflicting simultaneous symbols, unsupported qualities and modified
  degrees leave the chord fallback unresolved. Check `diagnostics` for the written bar
  and one-based beat, counted in denominator units with pickup padding.
- Exact text directions “Break” and “Resume” (case insensitive) toggle
  full-band silence. The final rest across all parts also sets `stop`.
  An ordinary internal melody rest or N.C. alone does not stop drums.

## Generated parts

[The arrangement model](../.agents/skills/pdf-to-score/scripts/arrangement.py)
accepts the shared timeline, a tuple of `SourcePart` records and optional
`bass` and `drums` event sequences. Call `arrange` with each source part's
ID, staff count and reserved channels. It returns the timeline and validated
accompaniment parts separately from the original score. Omit a sequence to
skip that instrument. An empty sequence cannot cover the score.

| Generated ID | Sound | Assignment |
| --- | --- | --- |
| `GeneratedBass` | Electric bass, sounding E1–G4 (28–67) | First free melodic channel, excluding 10 |
| `GeneratedDrums` | Kick, snare and closed hi-hat | Channel 10 |

Staff and channel numbers start at one. New staves follow all source staves
in bass then drums order. An occupied generated ID, unavailable channel or
invalid assignment raises an error.

Each `Event` uses a zero-based written bar index and a local onset and
duration in integer or fractional quarters. Supply a sounding pitch for bass,
a tuple of simultaneous `Hit` values for drums, or neither for a rest.
Use separate numbered drum voices for different durations. Each generated
voice must fill every actual bar, including the pickup, with explicit rests
for silence. Two voices cannot overlap on the same kit sound.

Split sustained bass notes at barlines. Set `tie_out` on the first event,
`tie_in` on the last and both on intermediate events. The same pitch must
continue without interruption in written and performed order. This catches
ties broken by a repeat or jump before either exporter runs.

## Electric bass pattern

Call [`generate_bass(timeline, piano_staff)`](../.agents/skills/pdf-to-score/scripts/bass.py)
once. Pass `line.events` to `arrange(..., bass=line.events)` and report
`line.diagnostics`. MusicXML and MIDI share the same written events.

### Piano doubling

The helper uses the second staff of the first piano part, or its only staff
for a single-staff piano. It recognises names containing “piano”, “Pno.”
and MusicXML MIDI programs 1–6. Check nonstandard labels and staff layouts.

- Follow the lower voice, preserving written rests, lengths, syncopation
  and ties. A chord change alone never starts a new bass note. Missing,
  unsupported or conflicting chords leave the piano line intact.
- For alternating low notes and higher chords, keep the low notes at
  their original lengths. In repeating broken chords, keep the low anchors.
  For example, two groups of C2–G2–E3–G2 leave two short C2 attacks.
  Each group must fit inside a bar. A low note at the end of one bar
  cannot suppress the downbeat of the next. Groups can repeat in later bars.
  Keep stepwise bass runs in full. Inspect reported bars where the voices
  cross or a repeating figure might be an intentional bass run.
- Prefer one octave down for the whole phrase within E1–G4. A gap of
  two quarter notes starts a new phrase. Keep the original octave if
  lowering the phrase would lose a low note. Shift again only as needed
  to fit the instrument. Ignore zero-duration grace notes.
- N.C., Break and final silence override the piano. If repeat visits
  disagree about silence, rest during the disputed interval on all passes.
  Check reported ties interrupted by jumps or stops.

### Chord fallback

Only an absent piano staff selects `generate_bass(timeline)`. A silent bar
in a piano part stays silent. The fallback reports unresolved harmony.

Play the resolved slash or inversion bass, otherwise the root. Use the lowest
matching pitch on a standard four-string bass, sounding E1–D♯2 (28–39).
This keeps identical chords in the same octave on every pass within the
model's wider E1–G4 range.

| Meter | Attack spacing |
| --- | --- |
| 2/2, 4/4 | Half notes |
| 2/4, 3/4 | Quarter notes |
| 6/8, 9/8, 12/8 | Dotted quarters |

Sustain each note until the next pulse, chord change, stop or barline.
A pickup starts on its first available beat and retains the full bar's
pulse positions. A chord change or resume between pulses starts a new note
immediately. Tempo changes alone do not reattack the note.

Write rests for N.C., breaks, trailing silence and unresolved harmony.
Report and rest entire bars with unsupported or changing internal meters
or no playback visits. When repeat visits require different bass pitches
or disagree about silence, report and rest only the conflicting interval.
This keeps one written part playable on every pass.

## Drum groove

Call [`generate_drums(timeline)`](../.agents/skills/pdf-to-score/scripts/drums.py)
once and pass `line.events` to `arrange(..., drums=line.events)`. Report
`line.diagnostics`. The kit follows the same pulse with or without bass.
Offbeat chord changes do not move the drum pattern.

Play closed hi-hat on every subdivision, with kick and snare accents on
the beats below. In compound meters, count each dotted quarter as one beat.

| Meter | Hi-hat spacing | Kick beats | Snare beats |
| --- | --- | --- | --- |
| 2/2 | Quarter | 1 | 2 |
| 2/4, 6/8 | Eighth | 1 | 2 |
| 3/4, 9/8 | Eighth | 1 | 2, 3 |
| 4/4, 12/8 | Eighth | 1, 3 | 2, 4 |

Pickups use the end of the pattern. Add a snare on the hi-hat-only
subdivision immediately before a rehearsal mark. At a barline, use this
fill only when every visit leads to a marked section.

Keep playing through N.C. and missing harmony. Cut hits at a break or final
rest and resume on the next available subdivision. If visits disagree about
a stop, rest that interval on every pass and report its written bar and
quarter offset. Report and rest bars with unsupported meters, mid-bar
meter changes or no playback visits.

## Editable MusicXML arrangement

Use [`export_arrangement(source, target, plan)`](../.agents/skills/pdf-to-score/scripts/arrangement_xml.py)
with the verified MusicXML source path, an unused output path and the
`Arrangement` returned by `arrange`. The exporter checks the source timeline
against the plan and validates the result before creating the file.
The source stays intact. Only the copy drops fixed measure widths, page
and system breaks and per-break spacing so the additional staves can reflow.

Written repeats and endings appear in the added parts. The original parts
retain lyrics, chord symbols and navigation directions. Use the shared
timeline for playback jumps when exporting MIDI. The bass uses an ordinary
bass clef and sounds one octave below its written pitch.

| Kit sound | Staff position | Notehead | GM note | MusicXML midi-unpitched |
| --- | --- | --- | --- | --- |
| Kick | F4 | Normal | 36 | 37 |
| Snare | C5 | Normal | 38 | 39 |
| Closed hi-hat | G5 | Cross | 42 | 43 |

Each kit sound has its own instrument ID. Simultaneous hits share an onset
and stem. Independent voices use separate passes through the measure.
Music21 can read the staff positions and simultaneous notes but only imports
the first MIDI instrument declaration for the kit. Check the individual
instrument references in the XML and confirm kit mapping in Dorico.

## Multitrack MIDI arrangement

Pass the verified music21 source score, a fresh target path and the same
`Arrangement` used for MusicXML to
[`export_arrangement_midi(source, target, plan)`](../.agents/skills/pdf-to-score/scripts/arrangement_midi.py).
The type-1 file keeps the conductor and source tracks and appends the
requested accompaniment tracks. Both MIDI exports then add a Chords track
on a free melodic channel when playable symbols are present. Each symbol
starts a block of simultaneous notes held until the next symbol, a break
or the final silence. N.C. and conflicting symbols release the previous
chord. The track uses music21’s pitches, including extensions beyond the
bass generator’s supported qualities. It adds no MusicXML staff. Playback follows the first part's route
across all staves, including jumps printed only above the melody. Tempo
and meter return to the written context at repeat destinations.

- Both MIDI exports give independent pitched staves and voices separate
  channels, even when they use the same instrument. This preserves a note
  passed between piano hands at the same tick. Channel 10 stays reserved
  for percussion. Export reports an error if melodic channels run out.
- **Generated Bass** uses fingered electric bass (GM program 34, MIDI value
  33) at sounding pitch. If the source renderer claimed the planned channel,
  the exporter takes the first free melodic channel.
- **Generated Drums** uses channel 10 and GM notes 36, 38 and 42 for kick,
  snare and closed hi-hat. An occupied percussion channel stops export.
- Tied bass notes sustain across barlines. Simultaneous kit hits share an
  attack tick. Every track ends at the performed length, including final rests.

Before creating the target, the exporter reads the serialized MIDI back,
compares all tracks and end ticks with the planned messages, and audits for
overlaps and unmatched note events. The reference tests independently check
attack and release times against the reimported MusicXML for both studies.

## Sample review

For [issue #15](https://github.com/nickmoreton/ScoreScribe/issues/15), the
reviewer confirmed that the Pickup and Endings examples passed the following
checks in Dorico and Logic Pro.

| Review | Result |
| --- | --- |
| Original and generated staves visible in Dorico | Passed |
| Electric bass sounds in the intended octave | Passed |
| Kick, snare and closed hi-hat produce the intended sounds | Passed |
| Bass and drum tracks can be muted independently in Logic Pro | Passed |
| Timing and musical fit with the melody | Passed |

[The delivery tests](../.agents/skills/pdf-to-score/scripts/test_delivery.py)
run the helper on the same two studies in four modes. They check the
transcription alone, bass only, drums only and both. Each test compares
written and expanded MusicXML notes and saved MIDI attacks and releases
with independently counted events. Pickup ends at quarter 9 after one
silent quarter. Endings returns to bar 1 at quarter 8 and ends at quarter
16 after two silent quarters. Test outputs stay in temporary directories.

### Limits of the review

These tests start with verified MusicXML. They do not assess visual
transcription accuracy on an unfamiliar PDF. The human review covers
the two short 4/4 studies. Check other meters, longer scores, unusual
instrument labels and complex navigation against the supplied PDF.
The helper uses one pattern per instrument and takes the playback route
from the first part. It cannot infer harmony from a melody or recording.
