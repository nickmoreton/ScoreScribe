"""Run with the same Python dependencies as score.py."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score

# A two-bar sight-reading exercise with a tie and a repeat.
EXAMPLE = """<score-partwise version="4.0">
<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
<part id="P1"><measure number="1">
<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>
<barline location="left"><repeat direction="forward"/></barline>
<harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>
<note><pitch><step>E</step><octave>4</octave></pitch><duration>16</duration><tie type="start"/><type>whole</type></note>
</measure><measure number="2">
<note><pitch><step>E</step><octave>4</octave></pitch><duration>8</duration><tie type="stop"/><type>half</type></note>
<note><pitch><step>G</step><octave>4</octave></pitch><duration>8</duration><type>half</type></note>
<barline location="right"><repeat direction="backward"/></barline>
</measure></part></score-partwise>"""


class TestScore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "study.musicxml"
        self.path.write_text(EXAMPLE)

    def test_export(self):
        dest = self.path.with_suffix(".mid")
        score.export(score.check(self.path, "2"), dest, 16)
        self.assertEqual(score.audit(dest.read_bytes()), 16)
        midi = score.mido.MidiFile(dest)
        self.assertEqual(
            [m.note for m in midi if m.type == "note_on" and m.velocity],
            [64, 67, 64, 67],
        )

    def test_graces_at_repeat_and_tie(self):
        grace = '<note><grace slash="yes"/><pitch><step>C</step><alter>1</alter><octave>4</octave></pitch><type>eighth</type></note>'
        self.path.write_text(
            EXAMPLE.replace(
                '<measure number="2">', '<measure number="2">' + grace
            ).replace("<note><pitch><step>G", grace + grace + "<note><pitch><step>G")
        )
        dest = self.path.with_suffix(".mid")
        original = score.check(self.path, None)
        score.export(original, dest, 16)
        self.assertEqual(sum(n.duration.isGrace for n in original.recurse().notes), 3)
        mf = score.mido.MidiFile(dest)
        active = {}
        tick = 0
        spans = []
        for msg in score.mido.merge_tracks(mf.tracks):
            tick += msg.time
            if msg.type == "note_on" and msg.velocity:
                self.assertNotIn(msg.note, active)
                active[msg.note] = tick
            elif msg.type in ("note_off", "note_on"):
                start = active.pop(msg.note)
                self.assertGreater(tick, start)
                spans.append(
                    (msg.note, start / mf.ticks_per_beat, tick / mf.ticks_per_beat)
                )
        self.assertFalse(active)
        for base in [0, 8]:
            self.assertIn((64, base, base + 6), spans)
            self.assertIn((61, base + 4, base + 4.125), spans)
            self.assertIn((61, base + 6, base + 6.125), spans)
            self.assertIn((61, base + 6.125, base + 6.25), spans)
            self.assertIn((67, base + 6.25, base + 8), spans)
        self.assertEqual(len(spans), 10)

    def test_audit_still_rejects_release_before_attack(self):
        mf = score.mido.MidiFile()
        track = mf.add_track()
        track.append(score.mido.Message("note_off", note=61))
        track.append(score.mido.Message("note_on", note=61))
        dest = self.path.with_suffix(".mid")
        mf.save(dest)
        with self.assertRaisesRegex(ValueError, "Unmatched release"):
            score.audit(dest.read_bytes())

    def test_invalid(self):
        for old, new, error in [
            ("duration>16", "duration>15", ValueError),
            ('<tie type="stop"/>', "", ValueError),
            ("whole", "unknown", score.et.DocumentInvalid),
        ]:
            with self.subTest(old=old), self.assertRaises(error):
                self.path.write_text(EXAMPLE.replace(old, new))
                score.validate_xml(self.path)

    def test_pages(self):
        pdf = self.path.with_suffix(".pdf")
        with score.pymupdf.open() as doc:
            doc.new_page().insert_text((50, 70), "Study")
            doc.save(pdf)
        score.pages(pdf, pdf.parent, 72, [1])
        self.assertTrue((pdf.parent / "p001-72.png").is_file())
