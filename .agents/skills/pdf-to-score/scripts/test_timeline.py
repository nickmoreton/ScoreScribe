"""Independent expectations for written bars and performed visits."""

import unittest
from fractions import Fraction

import music21 as m21
from music21.musicxml.m21ToXml import GeneralObjectExporter
from test_accompaniment import ENDINGS, PICKUP
from timeline import Harmony, build_timeline


def read(xml):
    return m21.converter.parseData(xml, format="musicxml")


def study(count):
    score = m21.stream.Score()
    part = m21.stream.Part()
    score.insert(0, part)
    bars = []
    for number in range(1, count + 1):
        bar = m21.stream.Measure(number=number)
        if number == 1:
            bar.insert(0, m21.meter.TimeSignature("4/4"))
        bar.insert(0, m21.note.Note("A4", quarterLength=4))
        part.append(bar)
        bars.append(bar)
    return score, bars


class TestTimeline(unittest.TestCase):
    def test_pickup_and_harmony(self):
        source = read(PICKUP)
        timeline = build_timeline(source)
        self.assertEqual([b.start for b in timeline.bars], [0, 1, 5])
        self.assertEqual(timeline.bars[0].padding_left, 3)
        self.assertEqual(timeline.length, 9)
        self.assertFalse(timeline.diagnostics)
        self.assertEqual(
            [
                (v.start + s.offset, s.length, s.state.harmony, s.state.stop)
                for v in timeline.visits
                for s in v.spans
            ],
            [
                (0, 1, Harmony("chord", "D", "minor", "D", (50, 53, 57)), False),
                (1, 2, Harmony("chord", "D", "minor", "D", (50, 53, 57)), False),
                (3, 2, Harmony("chord", "C", "major", "E", (52, 55, 60)), False),
                (5, 2, Harmony("none"), False),
                (7, 1, Harmony("chord", "F", "major", "F", (53, 57, 60)), False),
                (8, 1, Harmony("chord", "F", "major", "F", (53, 57, 60)), True),
            ],
        )
        self.assertEqual(build_timeline(source), timeline)

    def test_endings(self):
        timeline = build_timeline(read(ENDINGS))
        self.assertEqual(len(timeline.bars), 3)
        self.assertEqual(
            [
                (v.bar.label, v.start, v.spans[0].state.harmony.root)
                for v in timeline.visits
            ],
            [("1", 0, "G"), ("2", 4, "D"), ("1", 8, "G"), ("3", 12, "G")],
        )
        self.assertIs(timeline.visits[2].bar, timeline.bars[0])
        self.assertEqual(timeline.length, 16)
        self.assertTrue(timeline.visits[-1].spans[-1].state.stop)
        self.assertEqual(timeline.visits[-1].spans[-1].offset, 2)

    def test_repeat_carries_last_performed_chord(self):
        score, bars = study(3)
        bars[0].insert(0, m21.harmony.ChordSymbol("C"))
        bars[1].leftBarline = m21.bar.Repeat(direction="start")
        bars[2].insert(0, m21.harmony.ChordSymbol("G"))
        bars[2].rightBarline = m21.bar.Repeat(direction="end")
        timeline = build_timeline(score)
        self.assertEqual(
            [(v.bar.index, v.spans[0].state.harmony.root) for v in timeline.visits],
            [(0, "C"), (1, "C"), (2, "G"), (1, "G"), (2, "G")],
        )
        self.assertEqual(timeline.length, 20)
        self.assertNotIn("sourceIndex", bars[0].editorial)

    def test_repeat_restores_written_context(self):
        score, bars = study(3)
        bars[0].insert(0, m21.key.Key("D"))
        bars[0].insert(0, m21.tempo.MetronomeMark(number=100))
        bars[1].leftBarline = m21.bar.Repeat(direction="start")
        bars[2].insert(0, m21.meter.TimeSignature("2/2"))
        bars[2].insert(0, m21.key.Key("F"))
        bars[2].insert(0, m21.tempo.MetronomeMark(number=80))
        bars[2].rightBarline = m21.bar.Repeat(direction="end")
        before = ((4, 4), 2, 100)
        after = ((2, 2), -1, 80)
        states = [v.spans[0].state for v in build_timeline(score).visits]
        self.assertEqual(
            [(s.meter, s.fifths, s.tempo) for s in states],
            [before, before, after, before, after],
        )

    def test_ds_al_coda(self):
        score, bars = study(7)
        bars[0].insert(0, m21.harmony.ChordSymbol("F"))
        bars[1].insert(0, m21.repeat.Segno())
        bars[2].insert(4, m21.repeat.Coda("To Coda"))
        bars[4].insert(4, m21.repeat.DalSegnoAlCoda())
        bars[5].insert(0, m21.repeat.Coda())
        score = read(GeneralObjectExporter(score).parse().decode())
        timeline = build_timeline(score)
        self.assertEqual([v.bar.label for v in timeline.visits], list("123452367"))
        self.assertEqual([v.start for v in timeline.visits], list(range(0, 36, 4)))
        self.assertEqual(timeline.length, 36)

    def test_metadata_and_explicit_break(self):
        score, bars = study(2)
        bars[0].insert(0, m21.key.Key("G"))
        bars[0].insert(0, m21.tempo.MetronomeMark(number=90))
        bars[0].insert(0, m21.harmony.ChordSymbol("F#m/A"))
        bars[0].insert(Fraction(1, 3), m21.expressions.TextExpression("Break"))
        bars[1].insert(0, m21.meter.TimeSignature("8/8"))
        bars[1].insert(0, m21.key.Key("g"))
        bars[1].insert(0, m21.expressions.RehearsalMark("B"))
        bars[1].insert(
            1,
            m21.tempo.MetronomeMark(
                number=120, referent=m21.duration.Duration("eighth")
            ),
        )
        bars[1].insert(1, m21.expressions.TextExpression("Resume"))
        timeline = build_timeline(score)
        a, b = timeline.visits
        self.assertEqual(a.spans[1].length, Fraction(11, 3))
        self.assertEqual(a.spans[0].state.harmony, Harmony("chord", "F#", "minor", "A", (45, 49, 54)))
        self.assertEqual(
            [
                (
                    s.state.meter,
                    s.state.fifths,
                    s.state.mode,
                    s.state.tempo,
                    s.state.section,
                    s.state.stop,
                )
                for s in (*a.spans, *b.spans)
            ],
            [
                ((4, 4), 1, "major", 90, None, False),
                ((4, 4), 1, "major", 90, None, True),
                ((8, 8), -2, "minor", 90, "B", True),
                ((8, 8), -2, "minor", 60, "B", False),
            ],
        )

    def test_unresolved_harmony_and_no_chord(self):
        score, bars = study(3)
        bars[0].insert(1, m21.harmony.ChordSymbol("B-9"))
        bars[1].insert(2, m21.harmony.NoChord())
        bars[2].insert(3, m21.harmony.ChordSymbol("E-/B-"))
        timeline = build_timeline(score)
        self.assertEqual(
            timeline.diagnostics,
            (
                "bar 1 beat 1: missing harmony",
                "bar 1 beat 2: unsupported harmony",
                "bar 2 beat 1: unsupported harmony",
            ),
        )
        self.assertEqual(
            [s.state.harmony.status for v in timeline.visits for s in v.spans],
            ["missing", "unsupported", "unsupported", "none", "none", "chord"],
        )
        self.assertEqual(
            timeline.visits[-1].spans[-1].state.harmony,
            Harmony("chord", "E-", "major", "B-", (46, 51, 55)),
        )

    def test_chords_from_other_parts_and_final_silence(self):
        score, bars = study(2)
        other, second = study(2)
        score.insert(0, other.parts[0])
        second[0].insert(0, m21.harmony.ChordSymbol("G"))
        bars[0].insert(0, m21.harmony.ChordSymbol("C"))
        second[0].insert(2, m21.harmony.ChordSymbol("D"))
        for bar in (bars[1], second[1]):
            bar.replace(bar.notes[0], m21.note.Rest(quarterLength=4))
        timeline = build_timeline(score)
        self.assertEqual(timeline.diagnostics, ("bar 1 beat 1: unsupported harmony",))
        self.assertEqual(timeline.visits[0].spans[1].state.harmony.root, "D")
        self.assertTrue(timeline.visits[-1].spans[0].state.stop)
