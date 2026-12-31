"""Check the complete helper workflow against hand-counted reference events."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import mido
import music21 as m21
import score
from test_accompaniment import ENDINGS, PICKUP


# Each event is (onset, release, sounding MIDI note) in quarter-note units.
def kit(stop, first_kick):
    hats = [(i / 2, (i + 1) / 2, 42) for i in range(stop * 2)]
    accents = [(i, i + 0.5, 36 if i % 2 == first_kick else 38) for i in range(stop)]
    return sorted(hats + accents)


PICKUP_WRITTEN = {
    "Melody": [(0, 1, 69), (1, 3, 65), (3, 5, 67), (5, 7, 71), (7, 8, 69)],
    "Generated Bass": [(0, 1, 38), (1, 3, 38), (3, 5, 28), (7, 8, 29)],
    "Generated Drums": kit(8, 1),
}
ENDINGS_WRITTEN = {
    "Melody": [(0, 4, 71), (4, 8, 72), (8, 10, 67)],
    "Generated Bass": [(0, 2, 31), (2, 4, 31), (4, 6, 38), (6, 8, 38), (8, 10, 31)],
    "Generated Drums": kit(10, 0),
}
# Play bars 1, 2, 1, 3. The second ending stops sounding at 14 of 16.
ENDINGS_PLAYED = {
    "Melody": [(0, 4, 71), (4, 8, 72), (8, 12, 71), (12, 14, 67)],
    "Generated Bass": [
        (0, 2, 31),
        (2, 4, 31),
        (4, 6, 38),
        (6, 8, 38),
        (8, 10, 31),
        (10, 12, 31),
        (12, 14, 31),
    ],
    "Generated Drums": kit(14, 0),
}


def written_notes(part):
    events = []
    for event in part.flatten().notes:
        if isinstance(event, m21.harmony.Harmony):
            continue
        for note in getattr(event, "notes", (event,)):
            if isinstance(note, m21.note.Unpitched):
                pitch = {"F4": 36, "C5": 38, "G5": 42}[note.displayName]
            else:
                pitch = note.pitch.midi
            events.append((event.offset, event.offset + event.quarterLength, pitch))
    return sorted(events)


class TestDelivery(unittest.TestCase):
    def check_files(self, xml, names, written, played, length):
        imported = score.check(xml, None).toSoundingPitch()
        self.assertEqual([part.partName for part in imported.parts], names)
        for part in imported.parts:
            self.assertEqual(written_notes(part), written[part.partName])
            bars = list(part.getElementsByClass(m21.stream.Measure))
            self.assertEqual(
                [bar.highestTime for bar in bars],
                [1, 4, 4] if length == 9 else [4, 4, 4],
            )
            expanded = part.expandRepeats()
            self.assertEqual(written_notes(expanded), played[part.partName])
            self.assertEqual(expanded.highestTime, length)
            last = expanded.flatten().notesAndRests.last()
            self.assertTrue(last.isRest)
            self.assertEqual(last.quarterLength, 1 if length == 9 else 2)

        midi = mido.MidiFile(xml.with_suffix(".mid"))
        unit = midi.ticks_per_beat
        self.assertEqual([track.name for track in midi.tracks[1:]], [*names, "Chords"])
        # Hand-count the MIDI-only chord changes, including C/E and N.C.
        if length == 9:
            blocks = [(0, 3, (50, 53, 57)), (3, 5, (52, 55, 60)), (7, 8, (53, 57, 60))]
        else:
            g = (55, 59, 62)
            blocks = [(0, 4, g), (4, 8, (50, 54, 57, 60)), (8, 12, g), (12, 14, g)]
        played = dict(played, Chords=[(a, b, p) for a, b, pitches in blocks for p in pitches])
        for track in midi.tracks:
            tick = 0
            edges = []
            for msg in track:
                tick += msg.time
                if msg.type in ("note_on", "note_off"):
                    edges.append(
                        (tick, msg.note, msg.type == "note_on" and msg.velocity > 0)
                    )
            expected = []
            for start, end, note in played.get(track.name, []):
                expected.extend([(start * unit, note, True), (end * unit, note, False)])
            self.assertEqual(sorted(edges), sorted(expected), track.name)
            self.assertEqual(tick, length * unit, track.name)

    def check_study(self, xml, written, played, length):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "Study - From PDF.musicxml"
            original.write_text(xml)
            for option, added in (
                ("none", []),
                ("bass", ["Bass"]),
                ("drums", ["Drums"]),
                ("both", ["Bass", "Drums"]),
            ):
                with self.subTest(selection=option):
                    args = [
                        sys.executable,
                        score.__file__,
                        "check",
                        str(original),
                        "--layout",
                        "3",
                        "--quarters",
                        str(length),
                    ]
                    if added:
                        args.extend(["--accompaniment", option])
                        result = original.with_name(
                            "Study - With " + " and ".join(added) + ".musicxml"
                        )
                    else:
                        args.extend(["--midi", str(original.with_suffix(".mid"))])
                        result = original
                    run = subprocess.run(
                        args, check=False, cwd=folder, text=True, capture_output=True
                    )
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(original.read_text(), xml)
                    self.check_files(
                        result,
                        ["Melody", *["Generated " + n for n in added]],
                        written,
                        played,
                        length,
                    )

    def test_pickup(self):
        self.check_study(PICKUP, PICKUP_WRITTEN, PICKUP_WRITTEN, 9)

    def test_alternate_endings(self):
        self.check_study(ENDINGS, ENDINGS_WRITTEN, ENDINGS_PLAYED, 16)
