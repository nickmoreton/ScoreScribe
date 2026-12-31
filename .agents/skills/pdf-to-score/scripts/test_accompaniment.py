"""Original reference scores for the planned accompaniment workflow."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score

HEADER = """<score-partwise version="4.0">
<part-list><score-part id="P1"><part-name>Melody</part-name></score-part></part-list>
<part id="P1">"""
ATTRIBUTES = """<attributes><divisions>1</divisions>
<time><beats>4</beats><beat-type>4</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>"""

PICKUP = f"""{HEADER}
<measure number="0" implicit="yes">{ATTRIBUTES}
<harmony><root><root-step>D</root-step></root><kind>minor</kind></harmony>
<note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
</measure>
<measure number="1">
<harmony><root><root-step>C</root-step></root><kind>major</kind>
<bass><bass-step>E</bass-step></bass><offset>2</offset></harmony>
<note><pitch><step>F</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
<note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
</measure>
<measure number="2">
<harmony><root><root-step text="">C</root-step></root><kind text="N.C.">none</kind></harmony>
<note><pitch><step>B</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
<harmony><root><root-step>F</root-step></root><kind>major</kind></harmony>
<note><pitch><step>A</step><octave>4</octave></pitch><duration>1</duration><type>quarter</type></note>
<note><rest/><duration>1</duration><type>quarter</type></note>
</measure></part></score-partwise>"""

ENDINGS = f"""{HEADER}
<measure number="1">{ATTRIBUTES}
<barline location="left"><repeat direction="forward"/></barline>
<harmony><root><root-step>G</root-step></root><kind>major</kind></harmony>
<note><pitch><step>B</step><octave>4</octave></pitch><duration>4</duration><type>whole</type></note>
</measure>
<measure number="2">
<barline location="left"><ending number="1" type="start"/></barline>
<harmony><root><root-step>D</root-step></root><kind>dominant</kind></harmony>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>
<barline location="right"><ending number="1" type="stop"/><repeat direction="backward"/></barline>
</measure>
<measure number="3">
<barline location="left"><ending number="2" type="start"/></barline>
<harmony><root><root-step>G</root-step></root><kind>major</kind></harmony>
<note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><type>half</type></note>
<note><rest/><duration>2</duration><type>half</type></note>
<barline location="right"><ending number="2" type="stop"/></barline>
</measure></part></score-partwise>"""


class TestReferenceScores(unittest.TestCase):
    def check_study(self, xml, changes, route, quarters, attacks, last_release):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "study.musicxml"
            path.write_text(xml)
            study = score.check(path, "3")
            measures = score.m21.stream.Measure
            self.assertEqual(
                [(bar.number, h.offset, h.figure)
                 for bar in study.parts[0].getElementsByClass(measures)
                 for h in bar.getElementsByClass(score.m21.harmony.Harmony)],
                changes,
            )
            played = study.expandRepeats().parts[0]
            self.assertEqual([bar.number for bar in played.getElementsByClass(measures)], route)
            target = path.with_suffix(".mid")
            score.export(study, target, quarters)
            midi = score.mido.MidiFile(target)
            tick = 0
            starts, stops = [], []
            for msg in score.mido.merge_tracks(midi.tracks):
                tick += msg.time
                if msg.type == "note_on" and msg.velocity:
                    starts.append((tick, msg.note))
                elif msg.type in ("note_on", "note_off"):
                    stops.append(tick)
            unit = midi.ticks_per_beat
            self.assertEqual(starts, [(q * unit, pitch) for q, pitch in attacks])
            self.assertEqual(stops[-1], last_release * unit)
            self.assertEqual(tick, quarters * unit)

    def test_pickup(self):
        self.check_study(
            PICKUP,
            changes=[(0, 0, "Dm"), (1, 2, "C/E"), (2, 0, "N.C."), (2, 2, "F")],
            route=[0, 1, 2],
            quarters=9,
            attacks=[(0, 69), (1, 65), (3, 67), (5, 71), (7, 69)],
            last_release=8,
        )

    def test_endings(self):
        self.check_study(
            ENDINGS,
            changes=[(1, 0, "G"), (2, 0, "D7"), (3, 0, "G")],
            route=[1, 2, 1, 3],
            quarters=16,
            attacks=[(0, 71), (4, 72), (8, 71), (12, 67)],
            last_release=14,
        )
