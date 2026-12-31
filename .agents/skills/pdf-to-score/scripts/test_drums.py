"""Independent kit attack positions in written and playback order."""

import unittest
from fractions import Fraction

import music21 as m21
from arrangement import Event, Hit, SourcePart, arrange
from bass import generate_bass
from drums import generate_drums
from test_accompaniment import ENDINGS, PICKUP
from test_timeline import read, study
from timeline import build_timeline


def attacks(events, hit):
    return [e.onset for e in events if hit in e.hits]


class TestDrums(unittest.TestCase):
    def generate(self, score):
        timeline = build_timeline(score)
        line = generate_drums(timeline)
        self.assertEqual(line, generate_drums(timeline))
        for bass in (None, generate_bass(timeline).events):
            result = arrange(
                timeline, (SourcePart("Melody"),), bass=bass, drums=line.events
            )
            self.assertEqual(result.parts[-1].events, line.events)
            self.assertEqual(result.parts[-1].channel, 10)
        return line

    def test_pickup_no_chord_and_last_rest(self):
        score = read(PICKUP)
        line = self.generate(score)
        self.assertFalse(line.diagnostics)
        self.assertEqual(
            line.events[:2],
            (
                Event(0, 0, Fraction(1, 2), hits=(Hit.SNARE, Hit.HI_HAT)),
                Event(0, Fraction(1, 2), Fraction(1, 2), hits=(Hit.HI_HAT,)),
            ),
        )
        last = [e for e in line.events if e.bar == 2]
        self.assertEqual(attacks(last, Hit.KICK), [0, 2])
        self.assertEqual(attacks(last, Hit.SNARE), [1])
        self.assertEqual(last[-1], Event(2, 3, 1))
        bass = generate_bass(build_timeline(score))
        self.assertIn(Event(2, 0, 2), bass.events)
        self.assertEqual(
            [(e.bar, e.onset) for e in line.events if Hit.KICK in e.hits],
            [(1, 0), (1, 2), (2, 0), (2, 2)],
        )

    def test_repeat_and_alternate_endings(self):
        score = read(ENDINGS)
        line = self.generate(score)
        self.assertEqual(len(line.events), 8 + 8 + 5)
        played = [
            (v.start + e.onset, e.hits)
            for v in build_timeline(score).visits
            for e in line.events
            if e.bar == v.bar.index
        ]
        self.assertEqual([t for t, h in played if Hit.KICK in h], list(range(0, 14, 2)))
        self.assertEqual(
            [t for t, h in played if Hit.SNARE in h], list(range(1, 14, 2))
        )
        self.assertEqual(played[-1], (14, ()))
        self.assertEqual(line.events[-1], Event(2, 2, 2))

    def test_supported_meters_and_bass_alignment(self):
        for meter, length, hats, kicks, snares in (
            ("2/2", 4, 4, [0], [2]),
            ("2/4", 2, 4, [0], [1]),
            ("3/4", 3, 6, [0], [1, 2]),
            ("4/4", 4, 8, [0, 2], [1, 3]),
            ("6/8", 3, 6, [0], [1.5]),
            ("9/8", 4.5, 9, [0], [1.5, 3]),
            ("12/8", 6, 12, [0, 3], [1.5, 4.5]),
        ):
            with self.subTest(meter=meter):
                score, bars = study(1)
                bar = bars[0]
                bar.timeSignature = m21.meter.TimeSignature(meter)
                bar.notes[0].quarterLength = length
                bar.insert(0, m21.harmony.ChordSymbol("C"))
                line = self.generate(score)
                self.assertFalse(line.diagnostics)
                self.assertEqual(attacks(line.events, Hit.KICK), kicks)
                self.assertEqual(attacks(line.events, Hit.SNARE), snares)
                self.assertEqual(
                    attacks(line.events, Hit.HI_HAT),
                    [i * Fraction(length) / hats for i in range(hats)],
                )
                bass = generate_bass(build_timeline(score))
                self.assertTrue(all(e.onset in kicks + snares for e in bass.events))

    def test_meter_change_and_unsupported_bar(self):
        score, _ = study(1)
        for number, meter, length in [(2, "5/4", 5), (3, "6/8", 3)]:
            bar = m21.stream.Measure(number=number)
            bar.insert(0, m21.meter.TimeSignature(meter))
            bar.insert(0, m21.note.Note("A4", quarterLength=length))
            score.parts[0].append(bar)
        line = self.generate(score)
        self.assertEqual(line.diagnostics, ("bar 2: unsupported meter 5/4",))
        self.assertEqual(line.events[8], Event(1, 0, 5))
        self.assertEqual(attacks(line.events[9:], Hit.SNARE), [Fraction(3, 2)])

    def test_break_cuts_hit_and_resume_keeps_grid(self):
        score, bars = study(1)
        bars[0].insert(Fraction(1, 3), m21.expressions.TextExpression("Break"))
        bars[0].insert(Fraction(5, 3), m21.expressions.TextExpression("Resume"))
        line = self.generate(score)
        self.assertEqual(line.events[0].duration, Fraction(1, 3))
        self.assertEqual(line.events[1], Event(0, Fraction(1, 3), Fraction(5, 3)))
        self.assertEqual(attacks(line.events, Hit.KICK), [0, 2])
        self.assertEqual(attacks(line.events, Hit.SNARE), [3])

    def test_fill_before_rehearsal_mark_stays_in_bar(self):
        score, bars = study(2)
        bars[1].insert(0, m21.expressions.RehearsalMark("B"))
        line = self.generate(score)
        self.assertEqual(attacks(line.events[:8], Hit.SNARE), [1, 3, Fraction(7, 2)])
        self.assertEqual(line.events[7].onset + line.events[7].duration, 4)
        self.assertEqual(line.events[8].hits, (Hit.KICK, Hit.HI_HAT))

    def test_no_fill_if_only_one_repeat_visit_leads_to_section(self):
        score, bars = study(3)
        bars[0].leftBarline = m21.bar.Repeat(direction="start")
        bars[1].rightBarline = m21.bar.Repeat(direction="end")
        bars[2].insert(0, m21.expressions.RehearsalMark("B"))
        line = self.generate(score)
        self.assertEqual(
            attacks([e for e in line.events if e.bar == 1], Hit.SNARE), [1, 3]
        )

    def test_fully_silent_final_bar(self):
        score, bars = study(2)
        bars[1].replace(bars[1].notes[0], m21.note.Rest(quarterLength=4))
        line = self.generate(score)
        self.assertEqual(line.events[-1], Event(1, 0, 4))

    def test_repeated_final_rest_is_silent_on_both_visits(self):
        score, bars = study(2)
        bars[0].leftBarline = m21.bar.Repeat(direction="start")
        bars[1].rightBarline = m21.bar.Repeat(direction="end")
        bars[1].notes[0].quarterLength = 3
        bars[1].insert(3, m21.note.Rest(quarterLength=1))
        line = self.generate(score)
        self.assertEqual(line.events[-1], Event(1, 3, 1))
        self.assertEqual(
            line.diagnostics, ("bar 2 at 3: conflicting stops across visits",)
        )
