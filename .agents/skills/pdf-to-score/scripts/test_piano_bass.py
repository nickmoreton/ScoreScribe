"""Piano doubling in written and performed time."""

import tempfile
import unittest
from pathlib import Path

import accompaniment
import mido
import music21 as m21
import score
from arrangement import arrange
from bass import generate_bass
from lxml import etree as et
from test_delivery import written_notes
from timeline import build_timeline


def bar(*items):
    measure = m21.stream.Measure()
    for item in items:
        if isinstance(item, int):
            item = m21.note.Note(item)
        elif isinstance(item, list):
            item = m21.chord.Chord(item)
        elif item is None:
            item = m21.note.Rest()
        measure.append(item)
    return measure


def generate(*measures):
    staff = m21.stream.Part()
    measures[0].insert(0, m21.meter.TimeSignature("4/4"))
    for i, m in enumerate(measures, 1):
        m.number = i
        staff.append(m)
    timeline = build_timeline(m21.stream.Score([staff]))
    line = generate_bass(timeline, staff)
    arrange(timeline, (), bass=line.events)
    return line


def pitches(line):
    return [e.pitch for e in line.events]


class TestPianoBass(unittest.TestCase):
    def test_walking_under_conflicting_harmony_and_rest(self):
        m = bar(48, 47, 45, 43)
        m.insert(0, m21.harmony.ChordSymbol("D/F#"))
        self.assertEqual(
            pitches(generate(m, bar(None, None, None, None))), [36, 35, 33, 31, None]
        )

    def test_alternating_chords(self):
        self.assertEqual(
            pitches(generate(bar(36, [52, 55, 60], 43, [52, 55, 60]))),
            [36, None, 43, None],
        )

    def test_independent_voices(self):
        m = bar()
        for i, items in enumerate(
            (
                [m21.note.Note(48, quarterLength=3), m21.note.Rest()],
                [m21.chord.Chord([55, 60]) for _ in range(4)],
            )
        ):
            v = m21.stream.Voice(id=str(i + 1))
            v.append(items)
            m.insert(0, v)
        line = generate(m)
        self.assertEqual(
            [(e.pitch, e.duration) for e in line.events], [(36, 3), (None, 1)]
        )

    def test_broken_chord_and_review(self):
        m = bar(36, 43, 52, 43, 36, 43, 52, 43)
        for n in m.notes:
            n.quarterLength = 0.5
        # Rebuild offsets after shortening the notes.
        line = generate(bar(*m.notes))
        self.assertEqual(
            [(e.onset, e.duration, e.pitch) for e in line.events],
            [(0, 0.5, 36), (0.5, 1.5, None), (2, 0.5, 36), (2.5, 1.5, None)],
        )
        self.assertIn("bar 1", line.diagnostics[0])
        self.assertIn("anchor", line.diagnostics[0])

    def test_low_pickup_does_not_suppress_the_next_downbeat(self):
        def figure(root):
            return bar(m21.note.Note(root, quarterLength=2), 50, 38)

        line = generate(figure(45), figure(45), figure(43))
        self.assertEqual(
            [(e.bar, e.onset, e.duration, e.pitch) for e in line.events],
            [
                (i, offset, length, pitch)
                for i, root in enumerate((45, 45, 43))
                for offset, length, pitch in [(0, 2, root), (2, 1, 50), (3, 1, 38)]
            ],
        )
        self.assertFalse(line.diagnostics)

    def test_close_arpeggio_across_bars(self):
        line = generate(bar(48, 52, 55, 52), bar(48, 52, 55, 52))
        self.assertEqual(pitches(line), [36, None, 36, None])
        self.assertEqual(len(line.diagnostics), 2)

    def test_repeat_with_conflicting_silence(self):
        m = bar(48, 49, 50, 51)
        m.leftBarline = m21.bar.Repeat(direction="start")
        m.rightBarline = m21.bar.Repeat(direction="end")
        m.insert(1, m21.harmony.ChordSymbol("C"))
        m.insert(3, m21.harmony.NoChord())
        line = generate(m)
        self.assertEqual(pitches(line), [None, 37, 38, None])
        self.assertIn("conflicting silence", line.diagnostics[0])

    def test_tie_cut_by_no_chord(self):
        a, b = bar(48, 49, 50, 51), bar(51, 52, 53, 54)
        a.notes[-1].tie = m21.tie.Tie("start")
        b.notes[0].tie = m21.tie.Tie("stop")
        b.insert(0, m21.harmony.NoChord())
        line = generate(a, b)
        self.assertFalse(line.events[3].tie_out)
        self.assertIn("interrupted bass tie", line.diagnostics[0])

    def test_syncope_and_register(self):
        m = bar(
            m21.note.Rest(quarterLength=0.5),
            m21.note.Note(40, quarterLength=1.5),
            41,
            43,
        )
        line = generate(m, bar(None, None, 39, 40))
        self.assertEqual(pitches(line), [None, 28, 29, 31, None, 39, 40])
        self.assertEqual(line.events[1].onset, 0.5)
        self.assertEqual(pitches(generate(bar(21, 23, 24, 25))), [33, 35, 36, 37])
        self.assertEqual(pitches(generate(bar(79, 78, 77, 76))), [67, 66, 65, 64])

    def test_stop_and_unknown_chord(self):
        m = bar(48, 49, 50, 51)
        m.insert(1, m21.harmony.NoChord())
        m.insert(2, m21.harmony.ChordSymbol("C9"))
        m.insert(3, m21.expressions.TextExpression("Break"))
        n = bar(52, 53, 54, 55)
        n.insert(1, m21.expressions.TextExpression("Resume"))
        self.assertEqual(
            pitches(generate(m, n)), [36, None, 38, None, None, 41, 42, 43]
        )

    def test_silent_lower_voice(self):
        first, second = bar(), bar()
        for m, lower in (
            (first, m21.note.Note(48, quarterLength=4)),
            (second, m21.note.Rest(quarterLength=4)),
        ):
            for name, obj in (
                ("low", lower),
                ("high", m21.note.Note(60, quarterLength=4)),
            ):
                v = m21.stream.Voice(id=name)
                v.append(obj)
                m.insert(0, v)
        self.assertEqual(pitches(generate(first, second)), [36, None])

    def test_hold_through_chord_change_but_not_break(self):
        m = bar(m21.note.Note(48, quarterLength=4))
        m.insert(1, m21.harmony.ChordSymbol("G"))
        m.insert(2, m21.expressions.TextExpression("Break"))
        m.insert(3, m21.expressions.TextExpression("Resume"))
        self.assertEqual(
            [(e.pitch, e.duration) for e in generate(m).events],
            [(36, 2), (None, 1), (36, 1)],
        )

    def test_piano_handoff_in_both_midi_exports(self):
        # The upper staff takes over the lower staff's pitch at the same tick.
        right = note(None, 2, staff=1) + note("E", 2, staff=1, octave=3)
        left = note("E", 2) + note(None, 2)
        xml = f"""{PIANO_HEADER}<measure number="1">{ATTRIBUTES}
{right}<backup><duration>4</duration></backup>{left}
</measure></part></score-partwise>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Study.musicxml"
            path.write_text(xml)
            verified = score.check(path, None)
            score.export(verified, path.with_suffix(".mid"), 4)
            accompaniment.deliver(path, verified, "both", 4, "midi")
            for name in ("Study.mid", "Study - With Bass and Drums.mid"):
                midi = mido.MidiFile(path.with_name(name))
                channels = []
                for track in midi.tracks[1:]:
                    channels.append({m.channel for m in track if hasattr(m, "channel")})
                self.assertTrue(all(len(c) == 1 for c in channels))
                self.assertEqual(len(set.union(*channels)), len(channels))
                self.assertNotIn(9, channels[0] | channels[1])
                for track, start in zip(midi.tracks[1:3], (2, 0), strict=True):
                    tick = 0
                    edges = []
                    for msg in track:
                        tick += msg.time
                        if msg.type in ("note_on", "note_off"):
                            edges.append((tick / midi.ticks_per_beat, msg.note))
                    self.assertEqual(edges, [(start, 52), (start + 2, 52)])

    def test_piano_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Study.musicxml"
            path.write_text(PIANO)
            verified = score.check(path, "3")
            accompaniment.deliver(path, verified, "both", 17, "both")
            xml = path.with_name("Study - With Bass and Drums.musicxml")
            result = score.check(xml, None).toSoundingPitch()
            self.assertEqual(len(result.parts), 4)
            accompaniment.deliver(path, verified, "drums", 17, "musicxml")
            drums_only = score.check(
                path.with_name("Study - With Drums.musicxml"), None
            )
            self.assertEqual(
                written_notes(result.parts[3]), written_notes(drums_only.parts[2])
            )
            for i in (0, 1):
                self.assertEqual(
                    written_notes(result.parts[i]), written_notes(verified.parts[i])
                )
            self.assertEqual(
                written_notes(result.parts[2]),
                [(0, 1, 36), (1, 2, 38), (3, 5, 40), (5, 6, 40), (6, 7, 41)],
            )
            midi = mido.MidiFile(xml.with_suffix(".mid"))
            track = next(t for t in midi.tracks if t.name == "Generated Bass")
            tick = 0
            edges = []
            for msg in track:
                tick += msg.time
                if msg.type in ("note_on", "note_off"):
                    edges.append(
                        (
                            tick / midi.ticks_per_beat,
                            msg.note,
                            msg.type == "note_on" and msg.velocity > 0,
                        )
                    )
            self.assertEqual(
                edges,
                [
                    (q, p, on)
                    for start, end, p in [
                        (0, 1, 36),
                        (1, 2, 38),
                        (3, 6, 40),
                        (6, 7, 41),
                        (9, 10, 38),
                        (11, 14, 40),
                        (14, 15, 41),
                    ]
                    for q, on in [(start, True), (end, False)]
                ],
            )
            self.assertEqual(tick, 17 * midi.ticks_per_beat)
            self.assertEqual(path.read_text(), PIANO)
            self.assertIn("bass", accompaniment._inventory(et.parse(xml))[1])


def note(step, length=1, tie="", staff=2, octave=None):
    if octave is None:
        octave = 5 if staff == 1 else 3
    pitch = (
        f"<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        if step
        else "<rest/>"
    )
    sound = f'<tie type="{tie}"/>' if tie else ""
    visual = f'<notations><tied type="{tie}"/></notations>' if tie else ""
    kind = {1: "quarter", 2: "half", 4: "whole"}[length]
    return f"<note>{pitch}<duration>{length}</duration>{sound}<voice>{staff}</voice><type>{kind}</type><staff>{staff}</staff>{visual}</note>"


def hands(length, left):
    return (
        note("A", length, staff=1)
        + f"<backup><duration>{length}</duration></backup>"
        + left
    )


PIANO_HEADER = """<score-partwise version="4.0">
<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
<part id="P1">"""
ATTRIBUTES = """<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef>
<clef number="2"><sign>F</sign><line>4</line></clef></attributes>"""
PIANO = f"""{PIANO_HEADER}<measure number="0" implicit="yes">
{ATTRIBUTES}
{hands(1, note("C"))}</measure>
<measure number="1"><barline location="left"><repeat direction="forward"/></barline>
{hands(4, note("D") + note(None) + note("E", 2, "start"))}</measure>
<measure number="2">{hands(4, note("E", 1, "stop") + note("F") + note(None, 2))}
<barline location="right"><repeat direction="backward"/></barline>
</measure></part></score-partwise>"""
