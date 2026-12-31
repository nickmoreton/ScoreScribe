"""Check saved multitrack performances against independently counted routes."""

import tempfile
import unittest
from pathlib import Path

import mido
import music21 as m21
import score
from arrangement import SourcePart, arrange
from arrangement_midi import export_arrangement_midi
from arrangement_xml import export_arrangement
from bass import generate_bass
from drums import generate_drums
from test_accompaniment import ENDINGS, PICKUP
from test_arrangement import BASS
from test_timeline import read, study
from timeline import build_timeline


def positions(file, track, kind):
    tick = 0
    result = []
    for message in track:
        tick += message.time
        if message.type == kind:
            result.append((tick / file.ticks_per_beat, message))
    return result


def notes(file, track, kind="note_on"):
    return [(at, m.note) for at, m in positions(file, track, kind)]


class TestArrangementMidi(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def render(self, source, selection="both", tied=False):
        timeline = build_timeline(source)
        bass = BASS if tied else generate_bass(timeline).events
        plan = arrange(
            timeline,
            (SourcePart("P1"),),
            bass=bass if selection != "drums" else None,
            drums=generate_drums(timeline).events if selection != "bass" else None,
        )
        target = self.folder / f"{selection}.mid"
        export_arrangement_midi(source, target, plan)
        self.assertEqual(build_timeline(source), timeline)
        file = mido.MidiFile(target)
        self.assertEqual(file.type, 1)
        self.assertEqual(
            {sum(m.time for m in track) for track in file.tracks},
            {timeline.length * file.ticks_per_beat},
        )
        return file

    def test_numbered_endings_before_ds_al_coda_on_top_staff(self):
        source, bars = study(7)
        bars[0].insert(0, m21.repeat.Segno())
        bars[1].insert(4, m21.repeat.Coda("To Coda"))
        bars[0].leftBarline = m21.bar.Repeat(direction="start")
        bars[3].rightBarline = m21.bar.Repeat(direction="end", times=3)
        part = source.parts[0]
        part.insert(0, m21.spanner.RepeatBracket(bars[2], bars[3], number="1,2"))
        part.insert(0, m21.spanner.RepeatBracket(bars[4], number="3"))
        bars[4].insert(4, m21.repeat.DalSegnoAlCoda())
        bars[5].insert(0, m21.repeat.Coda())
        lower, measures = study(7)
        for i, bar in enumerate(measures):
            bar.notes[0].pitch.midi = 48 + i
        source.insert(0, lower.parts[0])
        route = [1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 5, 1, 2, 6, 7]
        self.assertEqual(
            [v.bar.index + 1 for v in build_timeline(source).visits], route
        )
        path = self.folder / "plain.mid"
        score.export(source, path, 60)
        for midi in (mido.MidiFile(path), self.render(source, "drums")):
            self.assertEqual(
                notes(midi, midi.tracks[2]),
                [(4 * i, 47 + bar) for i, bar in enumerate(route)],
            )

    def test_no_symbols_omit_chord_track(self):
        source, _ = study(1)
        path = self.folder / "plain.mid"
        score.export(source, path, 4)
        for midi in (mido.MidiFile(path), self.render(source, "drums")):
            self.assertNotIn("Chords", [t.name for t in midi.tracks])

    def test_chord_break_resume_and_extension(self):
        source, bars = study(2)
        bars[0].insert(1, m21.harmony.ChordSymbol("C9"))
        bars[0].insert(2, m21.expressions.TextExpression("Break"))
        bars[1].insert(1, m21.expressions.TextExpression("Resume"))
        midi = self.render(source, "drums")
        chords = midi.tracks[-1]
        self.assertEqual(chords.name, "Chords")
        for kind, times in (("note_on", (1, 5)), ("note_off", (2, 8))):
            self.assertEqual(
                notes(midi, chords, kind),
                [(t, p) for t in times for p in (48, 52, 55, 58, 62)],
            )

    def test_repeat_return_without_the_written_tie_start(self):
        source, bars = study(3)
        bars[0].notes[0].tie = m21.tie.Tie("start")
        bars[1].notes[0].tie = m21.tie.Tie("stop")
        bars[1].leftBarline = m21.bar.Repeat(direction="start")
        bars[2].rightBarline = m21.bar.Repeat(direction="end")
        midi = self.render(source, "drums")
        self.assertEqual(
            notes(midi, midi.tracks[1]), [(0, 69), (8, 69), (12, 69), (16, 69)]
        )
        self.assertEqual(bars[1].notes[0].tie.type, "stop")

    def test_partial_chord_tie_and_overlapping_voices(self):
        source, (bar,) = study(1)
        bar.remove(bar.notes[0])
        bar.insert(0, m21.tempo.MetronomeMark(number=96))
        melody = m21.stream.Voice(id="1")
        start = m21.note.Note("E4", quarterLength=2)
        start.tie = m21.tie.Tie("start")
        chord = m21.chord.Chord(["C4", "E4"], quarterLength=2)
        chord.notes[1].tie = m21.tie.Tie("stop")
        melody.append([start, chord])
        other = m21.stream.Voice(id="2")
        other.insert(1, m21.note.Note("E4", quarterLength=2))
        bar.insert(0, melody)
        bar.insert(0, other)
        path = self.folder / "voices.mid"
        score.export(source, path, 4)
        for midi in (mido.MidiFile(path), self.render(source, "drums")):
            first, second = midi.tracks[1:3]
            self.assertEqual(notes(midi, first), [(0, 64), (2, 60)])
            self.assertEqual(sorted(notes(midi, first, "note_off")), [(4, 60), (4, 64)])
            self.assertEqual(notes(midi, second), [(1, 64)])
            self.assertEqual(notes(midi, second, "note_off"), [(3, 64)])
            self.assertAlmostEqual(midi.length, 2.5)
        self.assertEqual(chord.notes[1].tie.type, "stop")
        self.assertEqual(len(bar.voices), 2)

    def test_selections_and_channel_allocation(self):
        source = read(PICKUP)
        baseline = self.folder / "source.mid"
        score.export(source, baseline, 9)
        original = mido.MidiFile(baseline)
        for selection in ("bass", "drums", "both"):
            with self.subTest(selection=selection):
                file = self.render(source, selection)
                self.assertEqual(file.tracks[1], original.tracks[1])
                self.assertEqual(
                    notes(file, file.tracks[1]),
                    [(0, 69), (1, 65), (3, 67), (5, 71), (7, 69)],
                )
                tracks = {t.name: t for t in file.tracks[2:]}
                self.assertEqual(len(tracks), 3 if selection == "both" else 2)
                chords = tracks["Chords"]
                self.assertEqual(notes(file, chords), notes(original, original.tracks[-1]))
                self.assertEqual(
                    {m.channel for m in chords if not m.is_meta},
                    {1 if selection == "drums" else 2},
                )
                if selection != "drums":
                    bass = tracks["Generated Bass"]
                    self.assertEqual({m.channel for m in bass if not m.is_meta}, {1})
                    self.assertEqual(
                        [m.program for m in bass if m.type == "program_change"], [33]
                    )
                    self.assertEqual(
                        notes(file, bass), [(0, 38), (1, 38), (3, 28), (7, 29)]
                    )
                    self.assertEqual(
                        notes(file, bass, "note_off"),
                        [(1, 38), (3, 38), (5, 28), (8, 29)],
                    )
                if selection != "bass":
                    kit = tracks["Generated Drums"]
                    self.assertEqual({m.channel for m in kit if not m.is_meta}, {9})
                    hits = notes(file, kit)
                    self.assertEqual([t for t, n in hits if n == 36], [1, 3, 5, 7])
                    self.assertEqual([t for t, n in hits if n == 38], [0, 2, 4, 6])
                    self.assertEqual(
                        [t for t, n in hits if n == 42], [i / 2 for i in range(16)]
                    )
                    self.assertEqual(
                        notes(file, kit, "note_off"), [(t + 0.5, n) for t, n in hits]
                    )
        self.assertEqual(
            len(source.recurse().getElementsByClass(m21.harmony.Harmony)), 4
        )

    def test_alternate_endings_and_silence(self):
        file = self.render(read(ENDINGS))
        self.assertEqual(
            notes(file, file.tracks[1]), [(0, 71), (4, 72), (8, 71), (12, 67)]
        )
        self.assertEqual(
            notes(file, file.tracks[2]),
            [(0, 31), (2, 31), (4, 38), (6, 38), (8, 31), (10, 31), (12, 31)],
        )
        for track in file.tracks[1:]:
            self.assertEqual(notes(file, track, "note_off")[-1][0], 14)
            self.assertEqual(track[-1].time, 2 * file.ticks_per_beat)

    def test_sustained_source_and_bass(self):
        source = read(PICKUP)
        melody = list(source.parts[0].recurse().getElementsByClass(m21.note.Note))
        melody[1].pitch = melody[0].pitch
        melody[0].tie = m21.tie.Tie("start")
        melody[1].tie = m21.tie.Tie("stop")
        file = self.render(source, "bass", tied=True)
        for track, pitch in zip(file.tracks[1:-1], (69, 38), strict=True):
            self.assertEqual(notes(file, track)[0], (0, pitch))
            self.assertEqual(notes(file, track, "note_off")[0], (3, pitch))
        self.assertEqual(melody[0].tie.type, "start")

    def test_tempo_meter_at_repeat_return(self):
        source, bars = study(3)
        bars[0].insert(0, m21.tempo.MetronomeMark(number=90))
        bars[1].leftBarline = m21.bar.Repeat(direction="start")
        bars[2].rightBarline = m21.bar.Repeat(direction="end")
        bars[2].insert(0, m21.meter.TimeSignature("2/2"))
        bars[2].insert(0, m21.tempo.MetronomeMark(number=80))
        file = self.render(source, "drums")
        conductor = file.tracks[0]
        self.assertEqual(
            [(t, m.tempo) for t, m in positions(file, conductor, "set_tempo")],
            [(0, 666667), (8, 750000), (12, 666667), (16, 750000)],
        )
        self.assertEqual(
            [
                (t, m.numerator, m.denominator)
                for t, m in positions(file, conductor, "time_signature")
            ],
            [(0, 4, 4), (8, 2, 2), (12, 4, 4), (16, 2, 2)],
        )
        self.assertIsInstance(bars[2].rightBarline, m21.bar.Repeat)

    def test_jump_only_on_top_staff(self):
        source, bars = study(7)
        other, lower = study(7)
        for i, bar in enumerate(lower):
            bar.notes[0].pitch.midi = 48 + i
        source.insert(0, other.parts[0])
        bars[0].insert(0, m21.harmony.ChordSymbol("F"))
        bars[1].insert(0, m21.repeat.Segno())
        bars[2].insert(4, m21.repeat.Coda("To Coda"))
        bars[4].insert(4, m21.repeat.DalSegnoAlCoda())
        bars[5].insert(0, m21.repeat.Coda())
        file = self.render(source)
        self.assertEqual(
            notes(file, file.tracks[2]),
            list(zip(range(0, 36, 4), [48, 49, 50, 51, 52, 49, 50, 53, 54])),
        )
        self.assertEqual(
            notes(file, file.tracks[3]), [(i, 29) for i in range(0, 36, 2)]
        )
        self.assertEqual(notes(file, file.tracks[4], "note_off")[-1][0], 36)

    def test_busy_drum_channel(self):
        source, bars = study(1)
        source.parts[0].insert(0, m21.instrument.BassDrum())
        bars[0].replace(bars[0].notes[0], m21.note.Unpitched(quarterLength=4))
        with self.assertRaisesRegex(ValueError, "drum channel 10"):
            self.render(source, "drums")
        self.assertFalse((self.folder / "drums.mid").exists())

    def test_existing_target(self):
        target = self.folder / "both.mid"
        target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.render(read(PICKUP))
        self.assertEqual(target.read_bytes(), b"keep")

    def test_saved_midi_matches_musicxml(self):
        for name, xml in (("pickup", PICKUP), ("endings", ENDINGS)):
            with self.subTest(name=name):
                source = read(xml)
                timeline = build_timeline(source)
                plan = arrange(
                    timeline,
                    (SourcePart("P1", channels=(1,)),),
                    bass=generate_bass(timeline).events,
                    drums=generate_drums(timeline).events,
                )
                original = self.folder / f"{name}-original.musicxml"
                original.write_text(xml)
                target = self.folder / f"{name}.musicxml"
                export_arrangement(original, target, plan)
                export_arrangement_midi(source, target.with_suffix(".mid"), plan)
                file = mido.MidiFile(target.with_suffix(".mid"))
                parts = score.check(target, None).toSoundingPitch().parts
                for part, track in zip(parts, file.tracks[1:-1], strict=True):
                    starts, stops = [], []
                    for event in part.expandRepeats().flatten().notes:
                        if isinstance(event, m21.harmony.Harmony):
                            continue
                        for note in getattr(event, "notes", (event,)):
                            if isinstance(note, m21.note.Unpitched):
                                pitch = {"F4": 36, "C5": 38, "G5": 42}[note.displayName]
                            else:
                                pitch = note.pitch.midi
                            starts.append((event.offset, pitch))
                            stops.append((event.offset + event.quarterLength, pitch))
                    self.assertEqual(sorted(notes(file, track)), sorted(starts))
                    self.assertEqual(
                        sorted(notes(file, track, "note_off")), sorted(stops)
                    )

    def test_wrong_timeline_does_not_write(self):
        timeline = build_timeline(read(PICKUP))
        plan = arrange(timeline, (), bass=generate_bass(timeline).events)
        target = self.folder / "mismatch.mid"
        with self.assertRaisesRegex(ValueError, "timelines differ"):
            export_arrangement_midi(read(ENDINGS), target, plan)
        self.assertFalse(target.exists())
