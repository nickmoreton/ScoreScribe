# Optional accompaniment

This is the planned workflow for [issue #7](https://github.com/nickmoreton/ScoreScribe/issues/7).
Generation is not available yet. The PDF transcription remains the source of
all written parts and chord symbols.

## Request and delivery

First transcribe and verify the PDF as usual. Only an explicit request adds
a separate arrangement. For example, “Convert Study.pdf and add bass and drums”
selects both instruments. If the user asks for accompaniment without naming
instruments, ask which ones to add.

| Request | Planned helper selection | Additional output stem |
| --- | --- | --- |
| Convert Study.pdf | Omit the option | None |
| Add bass | `--accompaniment bass` | `Study - With Bass` |
| Add drums | `--accompaniment drums` | `Study - With Drums` |
| Add bass and drums | `--accompaniment both` | `Study - With Bass and Drums` |

Keep the original `Study - From PDF` files intact. Each arrangement includes
all source parts and labels additions as “Generated Bass” or “Generated Drums”
in both the score and MIDI tracks. Use `scores/` and matching `.musicxml` and
`.mid` files unless the user requests a different destination or one format.
If either filename exists, append ` (2)`, ` (3)` and so on to the shared stem
until both names are free. Never overwrite a file.

Count a dedicated bass instrument or drum kit as already present. A piano
left hand, a bass clef or an isolated percussion instrument alone does not
establish this. Check the instrument identity and part label. Ask if unclear.
Keep existing parts unchanged and report skipped instruments. If only drums
are missing from a request for both, use the drums selection and stem, and
vice versa. If nothing remains to add, deliver only the transcription.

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
