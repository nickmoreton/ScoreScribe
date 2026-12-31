"""Generated accompaniment timing and resource allocation."""

import unittest
from fractions import Fraction

import music21 as m21
from arrangement import Event, Hit, Instrument, SourcePart, arrange
from test_accompaniment import ENDINGS, PICKUP
from test_timeline import read
from timeline import build_timeline

SOURCE = (SourcePart("Piano", 2, (1, 2)), SourcePart("Melody", 1, (3,)))
BASS = (
    Event(0, 0, 1, pitch=38, tie_out=True),
    Event(1, 0, 2, pitch=38, tie_in=True),
    Event(1, 2, 2, pitch=40),
    Event(2, 0, 2),
    Event(2, 2, 1, pitch=41),
    Event(2, 3, 1),
)
DRUMS = (
    Event(0, 0, 1),
    Event(1, 0, 2, hits=(Hit.KICK, Hit.HI_HAT)),
    Event(1, 2, 2, hits=(Hit.SNARE,)),
    Event(2, 0, 3, hits=(Hit.HI_HAT,)),
    Event(2, 3, 1),
)


class TestArrangement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.timeline = build_timeline(read(PICKUP))

    def test_mixed_parts(self):
        bass = list(reversed(BASS))
        result = arrange(self.timeline, SOURCE, bass=bass, drums=DRUMS)
        self.assertIs(result.timeline, self.timeline)
        self.assertEqual(bass, list(reversed(BASS)))
        bass.clear()
        low, kit = result.parts
        self.assertEqual(low.events, BASS)
        self.assertEqual(kit.events, DRUMS)
        self.assertEqual(
            [
                (p.id, p.label, p.instrument, p.staff, p.channel, p.role)
                for p in result.parts
            ],
            [
                (
                    "GeneratedBass",
                    "Generated Bass",
                    Instrument.BASS,
                    4,
                    4,
                    "accompaniment",
                ),
                (
                    "GeneratedDrums",
                    "Generated Drums",
                    Instrument.DRUMS,
                    5,
                    10,
                    "accompaniment",
                ),
            ],
        )
        self.assertTrue(kit.events[0].rest)
        self.assertFalse(kit.events[1].rest)
        self.assertEqual(arrange(self.timeline, SOURCE).parts, ())
        solo = arrange(self.timeline, SOURCE, drums=DRUMS).parts[0]
        self.assertEqual((solo.id, solo.staff, solo.channel), (kit.id, 4, 10))

    def test_piano_and_melody_source_unchanged(self):
        score = read(PICKUP)
        for name in ("Piano RH", "Piano LH"):
            staff = m21.stream.PartStaff(id=name)
            for number, length in enumerate((1, 4, 4)):
                bar = m21.stream.Measure(number=number)
                bar.append(m21.note.Rest(quarterLength=length))
                staff.append(bar)
            score.insert(0, staff)
        before = tuple(score.parts)
        timeline = build_timeline(score)
        result = arrange(timeline, SOURCE, bass=BASS, drums=DRUMS)
        self.assertEqual([p.staff for p in result.parts], [4, 5])
        self.assertEqual(tuple(score.parts), before)
        self.assertEqual(build_timeline(score), self.timeline)

    def test_reserved_assignments(self):
        for part, message in [
            (SourcePart("GeneratedBass"), "part ID"),
            (SourcePart("Other", channels=(0,)), "channels 1-16"),
            (SourcePart("Other", staves=0), "staff count"),
            (SourcePart("Other", channels=(10,)), "channel 10"),
            (SourcePart("Other", channels=tuple(range(1, 17))), "No free melodic"),
        ]:
            with self.subTest(part=part), self.assertRaisesRegex(ValueError, message):
                arrange(self.timeline, (part,), bass=BASS, drums=DRUMS)
        part = SourcePart("Other", channels=tuple(range(1, 10)))
        self.assertEqual(
            arrange(self.timeline, (part,), bass=BASS).parts[0].channel, 11
        )

    def test_exact_pickup_and_range_limits(self):
        third = Fraction(1, 3)
        events = (
            Event(0, 0, third, pitch=28),
            Event(0, third, 2 * third, pitch=67),
            Event(1, 0, 4),
            Event(2, 0, 4),
        )
        self.assertEqual(
            arrange(self.timeline, SOURCE, bass=events).parts[0].events, events
        )

    def test_boundaries_and_coverage(self):
        for event, message in [
            (Event(0, 0, 4), "bar 0 voice 1.*exceeds bar length 1"),
            (Event(0, 0, 0), "invalid onset or duration"),
            (Event(0, -1, 1), "invalid onset or duration"),
            (Event(0, 0, 0.5), "exact quarter"),
            (Event(0, Fraction(1, 2), Fraction(1, 2)), "gap at 0"),
            (Event(3, 0, 1), "unknown bar index"),
            (Event(0, 0, 1, pitch=27), "outside E1-G4"),
            (Event(0, 0, 1, pitch=68), "outside E1-G4"),
            (Event(0, 0, 1, hits=(Hit.SNARE,)), "pitched voice"),
            (Event(0, 0, 1, tie_out=True), "only bass notes"),
        ]:
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, message):
                arrange(self.timeline, SOURCE, bass=(event, *BASS[1:]))
        with self.assertRaisesRegex(ValueError, "bar 2 voice 1: missing 1"):
            arrange(self.timeline, SOURCE, bass=BASS[:-1])
        with self.assertRaisesRegex(ValueError, "overlap at 1"):
            arrange(self.timeline, SOURCE, bass=(*BASS, Event(1, 1, 1)))

    def test_independent_drum_voices(self):
        second = (
            Event(0, 0, 1, 2),
            Event(1, 0, 2, 2, hits=(Hit.SNARE,)),
            Event(1, 2, 2, 2),
            Event(2, 0, 4, 2),
        )
        arrange(self.timeline, SOURCE, drums=DRUMS + second)
        with self.assertRaisesRegex(ValueError, "bar 2 voice 2: missing 4"):
            arrange(self.timeline, SOURCE, drums=DRUMS + second[:-1])
        with self.assertRaisesRegex(ValueError, "duplicate or overlapping kick"):
            arrange(
                self.timeline,
                SOURCE,
                drums=DRUMS + (Event(1, 0, 1, 2, hits=(Hit.KICK,)),),
            )
        with self.assertRaisesRegex(ValueError, "unpitched"):
            arrange(self.timeline, SOURCE, drums=BASS)

    def test_overlapping_kit_hit_across_voices(self):
        extra = Event(1, 1, 1, 2, hits=(Hit.HI_HAT,))
        with self.assertRaisesRegex(ValueError, "overlapping closed-hi-hat"):
            arrange(self.timeline, SOURCE, drums=(*DRUMS, extra))

    def test_interrupted_ties(self):
        for pitch in (None, 38, 40):
            with (
                self.subTest(pitch=pitch),
                self.assertRaisesRegex(ValueError, "bar 1.*interrupted tie.*bar 0"),
            ):
                arrange(
                    self.timeline,
                    SOURCE,
                    bass=(
                        BASS[0],
                        Event(1, 0, 2, pitch=pitch, tie_in=pitch == 40),
                        *BASS[2:],
                    ),
                )
        with self.assertRaisesRegex(ValueError, "unmatched tie stop"):
            arrange(self.timeline, SOURCE, bass=(Event(0, 0, 1), *BASS[1:]))
        with self.assertRaisesRegex(ValueError, "missing tie stop"):
            arrange(
                self.timeline,
                SOURCE,
                bass=(*BASS[:-1], Event(2, 3, 1, pitch=41, tie_out=True)),
            )

    def test_playback_tie_cannot_jump_across_repeat(self):
        timeline = build_timeline(read(ENDINGS))
        events = (
            Event(0, 0, 4),
            Event(1, 0, 4, pitch=38, tie_out=True),
            Event(2, 0, 4, pitch=38, tie_in=True),
        )
        with self.assertRaisesRegex(ValueError, "playback bar 1.*interrupted tie"):
            arrange(timeline, SOURCE, bass=events)
