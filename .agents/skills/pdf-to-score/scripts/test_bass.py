"""Written bass events and independently counted playback positions."""

import unittest
from fractions import Fraction

import music21 as m21
from arrangement import Event, SourcePart, arrange
from bass import generate_bass
from test_accompaniment import ENDINGS, PICKUP
from test_timeline import read, study
from timeline import build_timeline


class TestBass(unittest.TestCase):
    def generate(self, score):
        timeline = build_timeline(score)
        line = generate_bass(timeline)
        self.assertEqual(line, generate_bass(timeline))
        # Validate complete non-overlapping voices against each actual bar length.
        (part,) = arrange(timeline, (SourcePart("Melody"),), bass=line.events).parts
        self.assertEqual(part.events, line.events)
        for event in line.events:
            if not event.rest:
                self.assertIn(event.pitch, range(28, 40))
        return line

    def test_pickup_slash_bass_no_chord_and_ending(self):
        line = self.generate(read(PICKUP))
        self.assertEqual(line.diagnostics, ())
        self.assertEqual(
            line.events,
            (
                Event(0, 0, 1, pitch=38),
                Event(1, 0, 2, pitch=38),
                Event(1, 2, 2, pitch=28),
                Event(2, 0, 2),
                Event(2, 2, 1, pitch=29),
                Event(2, 3, 1),
            ),
        )

    def test_second_inversion(self):
        xml = PICKUP.replace(
            "<bass><bass-step>E</bass-step></bass>", "<inversion>2</inversion>"
        )
        self.assertEqual(self.generate(read(xml)).events[2], Event(1, 2, 2, pitch=31))

    def test_endings_use_same_written_events_on_return(self):
        score = read(ENDINGS)
        line = self.generate(score)
        self.assertFalse(line.diagnostics)
        self.assertEqual(len(line.events), 6)
        played = [
            (v.start + e.onset, e.duration, e.pitch)
            for v in build_timeline(score).visits
            for e in line.events
            if e.bar == v.bar.index
        ]
        self.assertEqual(
            played,
            [
                (0, 2, 31),
                (2, 2, 31),
                (4, 2, 38),
                (6, 2, 38),
                (8, 2, 31),
                (10, 2, 31),
                (12, 2, 31),
                (14, 2, None),
            ],
        )

    def test_offbeat_change_and_tempo(self):
        score, bars = study(1)
        bars[0].insert(0, m21.harmony.ChordSymbol("F#"))
        bars[0].insert(Fraction(1, 3), m21.harmony.ChordSymbol("E-/B-"))
        bars[0].insert(1, m21.tempo.MetronomeMark(number=105))
        self.assertEqual(
            self.generate(score).events,
            (
                Event(0, 0, Fraction(1, 3), pitch=30),
                Event(0, Fraction(1, 3), Fraction(5, 3), pitch=34),
                Event(0, 2, 2, pitch=34),
            ),
        )

    def test_break_and_resume(self):
        score, bars = study(2)
        bars[0].insert(0, m21.harmony.ChordSymbol("A"))
        bars[0].insert(1, m21.expressions.TextExpression("Break"))
        bars[1].insert(1, m21.expressions.TextExpression("Resume"))
        line = self.generate(score)
        self.assertFalse(line.diagnostics)
        self.assertEqual(
            line.events,
            (
                Event(0, 0, 1, pitch=33),
                Event(0, 1, 3),
                Event(1, 0, 1),
                Event(1, 1, 1, pitch=33),
                Event(1, 2, 2, pitch=33),
            ),
        )

    def test_missing_and_unsupported_until_resolved(self):
        score, bars = study(1)
        bars[0].insert(1, m21.harmony.ChordSymbol("B-9"))
        bars[0].insert(3, m21.harmony.ChordSymbol("C"))
        line = self.generate(score)
        self.assertEqual(line.events, (Event(0, 0, 3), Event(0, 3, 1, pitch=36)))
        self.assertEqual(
            line.diagnostics,
            ("bar 1 beat 1: missing harmony", "bar 1 beat 2: unsupported harmony"),
        )

    def test_meter_changes(self):
        score, bars = study(1)
        bars[0].insert(0, m21.harmony.ChordSymbol("G"))
        for i, (meter, length) in enumerate(
            [("3/4", 3), ("6/8", 3), ("5/4", 5), ("2/2", 4)], 2
        ):
            bar = m21.stream.Measure(number=i)
            bar.insert(0, m21.meter.TimeSignature(meter))
            bar.insert(0, m21.note.Note("G4", quarterLength=length))
            score.parts[0].append(bar)
        line = self.generate(score)
        self.assertEqual(line.diagnostics, ("bar 4: unsupported meter 5/4",))
        self.assertEqual(
            line.events,
            (
                Event(0, 0, 2, pitch=31),
                Event(0, 2, 2, pitch=31),
                Event(1, 0, 1, pitch=31),
                Event(1, 1, 1, pitch=31),
                Event(1, 2, 1, pitch=31),
                Event(2, 0, Fraction(3, 2), pitch=31),
                Event(2, Fraction(3, 2), Fraction(3, 2), pitch=31),
                Event(3, 0, 5),
                Event(4, 0, 2, pitch=31),
                Event(4, 2, 2, pitch=31),
            ),
        )

    def test_repeat_conflict_only_silences_ambiguous_span(self):
        score, bars = study(3)
        bars[0].insert(0, m21.harmony.ChordSymbol("C"))
        bars[1].leftBarline = m21.bar.Repeat(direction="start")
        bars[1].insert(1, m21.harmony.ChordSymbol("F"))
        bars[2].insert(0, m21.harmony.ChordSymbol("G"))
        bars[2].rightBarline = m21.bar.Repeat(direction="end")
        line = self.generate(score)
        self.assertEqual(
            line.diagnostics, ("bar 2 beat 1: conflicting bass across visits",)
        )
        self.assertEqual(
            line.events[2:5],
            (Event(1, 0, 1), Event(1, 1, 1, pitch=29), Event(1, 2, 2, pitch=29)),
        )

    def test_three_quarter_pickup_keeps_beat_three(self):
        xml = PICKUP.replace(
            "<duration>1</duration><type>quarter</type>",
            "<duration>3</duration><type>half</type><dot/>",
            1,
        )
        line = self.generate(read(xml))
        self.assertEqual(
            line.events[:2], (Event(0, 0, 1, pitch=38), Event(0, 1, 2, pitch=38))
        )

    def test_remaining_supported_meters(self):
        for meter, count, pulse in (
            ("2/4", 2, 1),
            ("9/8", 3, Fraction(3, 2)),
            ("12/8", 4, Fraction(3, 2)),
        ):
            with self.subTest(meter=meter):
                score, bars = study(1)
                bar = bars[0]
                bar.timeSignature = m21.meter.TimeSignature(meter)
                bar.notes[0].quarterLength = count * pulse
                bar.insert(0, m21.harmony.ChordSymbol("D#"))
                line = self.generate(score)
                self.assertFalse(line.diagnostics)
                self.assertEqual(
                    line.events,
                    tuple(Event(0, n * pulse, pulse, pitch=39) for n in range(count)),
                )
