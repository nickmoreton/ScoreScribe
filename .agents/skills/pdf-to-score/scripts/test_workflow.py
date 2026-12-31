"""Exercise the same check command used by the standalone skill."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import accompaniment
import mido
import score
from test_accompaniment import PICKUP


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.xml = self.folder / "Study - From PDF.musicxml"
        self.xml.write_text(PICKUP)

    def check(self, *args):
        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["score.py", "check", str(self.xml), *args]),
            redirect_stdout(output),
        ):
            score.main()
        return output.getvalue()

    def test_pickup_sections_match_in_both_exports(self):
        self.check(
            "--midi", str(self.xml.with_suffix(".mid")), "--quarters", "9",
            "--accompaniment", "both", "--section", "0", "Pickup",
            "--section", "1", "Verse", "--section", "11/2", "Final Chorus",
        )
        files = list(self.folder.glob("*.mid"))
        self.assertEqual(len(files), 2)
        for path in files:
            midi = mido.MidiFile(path)
            at = 0
            markers = []
            for event in midi.tracks[0]:
                at += event.time
                if event.type == "marker":
                    markers.append((at / midi.ticks_per_beat, event.text))
            self.assertEqual(markers, [(0, "Pickup"), (1, "Verse"), (5.5, "Final Chorus")])
            self.assertEqual(at, 9 * midi.ticks_per_beat)

    def test_default_and_all_selections(self):
        original = self.xml.with_suffix(".mid")
        self.check("--midi", str(original), "--quarters", "9")
        before = original.read_bytes()
        self.assertEqual(set(self.folder.iterdir()), {self.xml, original})
        for option, names in (
            ("bass", ["Bass"]),
            ("drums", ["Drums"]),
            ("both", ["Bass", "Drums"]),
        ):
            with self.subTest(option=option):
                log = self.check("--accompaniment", option, "--quarters", "9")
                stem = "Study - With " + " and ".join(names)
                xml = self.folder / (stem + ".musicxml")
                midi = xml.with_suffix(".mid")
                expected = ["Melody", *["Generated " + n for n in names]]
                self.assertEqual(
                    score.validate_xml(xml).xpath(
                        "part-list/score-part/part-name/text()"
                    ),
                    expected,
                )
                self.assertEqual(
                    [t.name for t in mido.MidiFile(midi).tracks[1:]], [*expected, "Chords"]
                )
                self.assertIn(str(xml), log)
                self.assertIn(str(midi), log)
                self.assertEqual(self.xml.read_text(), PICKUP)
                self.assertEqual(original.read_bytes(), before)

    def test_single_generation_shared_plan(self):
        with (
            patch.object(
                accompaniment, "generate_bass", wraps=accompaniment.generate_bass
            ) as bass,
            patch.object(
                accompaniment, "generate_drums", wraps=accompaniment.generate_drums
            ) as drums,
            patch.object(
                accompaniment,
                "export_arrangement",
                wraps=accompaniment.export_arrangement,
            ) as xml,
            patch.object(
                accompaniment,
                "export_arrangement_midi",
                wraps=accompaniment.export_arrangement_midi,
            ) as midi,
        ):
            self.check("--accompaniment", "both", "--quarters", "9")
        bass.assert_called_once()
        drums.assert_called_once()
        self.assertIs(xml.call_args.args[2], midi.call_args.args[2])

    def test_collision_and_single_format(self):
        old = self.folder / "Study - With Bass.mid"
        old.write_bytes(b"keep")
        self.check("--accompaniment", "bass", "--quarters", "9")
        self.assertEqual(old.read_bytes(), b"keep")
        for ext in ("mid", "musicxml"):
            self.assertTrue((self.folder / f"Study - With Bass (2).{ext}").exists())
        self.check(
            "--accompaniment", "bass", "--quarters", "9", "--arrangement-format", "midi"
        )
        self.assertTrue((self.folder / "Study - With Bass (3).mid").exists())
        self.assertFalse((self.folder / "Study - With Bass (3).musicxml").exists())

    def test_existing_parts(self):
        self.xml.write_text(PICKUP.replace("Melody", "Electric Bass"))
        log = self.check("--accompaniment", "bass", "--quarters", "9")
        self.assertIn("Skipped bass", log)
        self.assertEqual(list(self.folder.iterdir()), [self.xml])
        self.check(
            "--accompaniment",
            "both",
            "--quarters",
            "9",
            "--arrangement-format",
            "musicxml",
        )
        result = self.folder / "Study - With Drums.musicxml"
        self.assertEqual(
            score.validate_xml(result).xpath("part/@id"), ["P1", "GeneratedDrums"]
        )
        self.assertFalse(result.with_suffix(".mid").exists())
        self.xml.write_text(PICKUP.replace("Melody", "Drum Kit"))
        self.assertIn(
            "Skipped drums", self.check("--accompaniment", "drums", "--quarters", "9")
        )

    def test_skipped_harmony_reported(self):
        self.xml.write_text(
            PICKUP.replace("<kind>minor</kind>", "<kind>dominant-ninth</kind>")
        )
        log = self.check("--accompaniment", "bass", "--quarters", "9")
        self.assertIn("bass: bar 0 beat 4: unsupported harmony", log)

    def test_wrong_length_and_failed_midi_leave_no_arrangement(self):
        with self.assertRaisesRegex(ValueError, "Expected 10 quarters"):
            self.check("--accompaniment", "both", "--quarters", "10")
        with (
            patch.object(
                accompaniment,
                "export_arrangement_midi",
                side_effect=ValueError("channel conflict"),
            ),
            self.assertRaisesRegex(ValueError, "channel conflict"),
        ):
            self.check("--accompaniment", "both", "--quarters", "9")
        self.assertEqual(list(self.folder.iterdir()), [self.xml])
