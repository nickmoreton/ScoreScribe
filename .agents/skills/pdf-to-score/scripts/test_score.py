"""Run with the same Python dependencies as score.py."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_section_names_follow_expanded_repeats(self):
        xml = EXAMPLE.replace(
            "<harmony>",
            "<direction><direction-type><rehearsal>A</rehearsal></direction-type>"
            "</direction><direction><direction-type><words>Verse</words>"
            "</direction-type></direction><harmony>",
        ).replace(
            '<measure number="2">',
            '<measure number="2"><direction><direction-type><rehearsal>Bridge</rehearsal>'
            "</direction-type></direction>",
        )
        source = score.m21.converter.parseData(xml, format="musicxml")
        target = self.path.with_suffix(".mid")
        score.export(source, target, 16)
        midi = score.mido.MidiFile(target)
        at = 0
        markers = []
        for event in midi.tracks[0]:
            at += event.time
            if event.type == "marker":
                markers.append((at / midi.ticks_per_beat, event.text))
        self.assertEqual(markers, [(0, "Verse"), (4, "Bridge"), (8, "Verse"), (12, "Bridge")])
        self.assertEqual(at, 16 * midi.ticks_per_beat)

    def test_unlabelled_and_invalid_sections(self):
        source = score.m21.converter.parseData(EXAMPLE, format="musicxml")
        target = self.path.with_suffix(".mid")
        for sections in [[(0, "Bar 4")], [(0, "A"), (0, "B")], [(16, "Coda")]]:
            with self.assertRaises(ValueError):
                score.export(source, target, 16, sections)
            self.assertFalse(target.exists())
        score.export(source, target, 16)
        midi = score.mido.MidiFile(target)
        self.assertEqual([e.text for e in midi.tracks[0] if e.type == "marker"], ["Start"])

    def add_second_voice(self, events, backup=16):
        xml = self.path.read_text()
        extra = f"<backup><duration>{backup}</duration></backup>{events}"
        self.path.write_text(xml.replace("</measure>", extra + "</measure>", 1))

    def test_incomplete_second_voice(self):
        self.add_second_voice(
            "<note><rest/><duration>4</duration><voice>2</voice></note>"
        )
        with self.assertRaisesRegex(ValueError, "P1 bar 1 voice 2 missing 3 quarters"):
            score.validate_xml(self.path)

    def test_complete_or_intentionally_partial_voice(self):
        rest = "<note><rest/><duration>4</duration><voice>2</voice></note>"
        skip = "<forward><duration>12</duration><voice>2</voice></forward>"
        for backup, events in [
            (16, rest * 4),
            (4, rest),
            (16, skip + rest),
            (16, rest + skip),
            (16, rest + "<forward><duration>12</duration></forward>"),
        ]:
            with self.subTest(backup=backup, events=events):
                self.path.write_text(EXAMPLE)
                self.add_second_voice(events, backup)
                score.validate_xml(self.path)

    def test_gap_between_entries(self):
        rest = "<note><rest/><duration>4</duration><voice>2</voice></note>"
        skip = "<forward><duration>8</duration><voice>3</voice></forward>"
        self.add_second_voice(rest + skip + rest)
        with self.assertRaisesRegex(ValueError, "P1 bar 1 voice 2 missing 2 quarters"):
            score.validate_xml(self.path)

    def test_overlap_cannot_fill_a_gap(self):
        half = "<note><rest/><duration>8</duration><voice>2</voice></note>"
        self.add_second_voice(half + "<backup><duration>2</duration></backup>" + half)
        with self.assertRaisesRegex(ValueError, "P1 bar 1 voice 2 missing 1/2 quarters"):
            score.validate_xml(self.path)

    def test_pickup_uses_actual_extent(self):
        pickup = EXAMPLE.replace('number="1"', 'number="1" implicit="yes"')
        self.path.write_text(pickup.replace("duration>16", "duration>8"))
        rest = "<note><rest/><duration>4</duration><voice>2</voice></note>"
        self.add_second_voice(rest * 2, backup=8)
        score.validate_xml(self.path)
        self.path.write_text(self.path.read_text().replace(rest * 2, rest))
        with self.assertRaisesRegex(ValueError, "P1 bar 1 voice 2 missing 1 quarter"):
            score.validate_xml(self.path)

    def test_interrupted_cross_bar_tie(self):
        for interruption in ("note", "rest"):
            with self.subTest(interruption=interruption):
                root = score.et.fromstring(EXAMPLE)
                bar = root.find("part/measure[@number='2']")
                other = bar.findall("note")[1]
                if interruption == "rest":
                    other.replace(other.find("pitch"), score.et.Element("rest"))
                bar.insert(0, other)
                score.et.ElementTree(root).write(self.path)
                with self.assertRaisesRegex(
                    ValueError, "P1 bar 2 voice 1 E4.*tie.*expected 4.*got 6"
                ):
                    score.validate_xml(self.path)

    def test_open_tie_reports_origin(self):
        xml = EXAMPLE.replace('<tie type="stop"/>', "")
        root = score.et.fromstring(xml)
        root.findall("part/measure")[1].find("note/pitch/step").text = "F"
        score.et.ElementTree(root).write(self.path)
        with self.assertRaisesRegex(ValueError, "P1 bar 1 voice 1 E4 missing tie stop"):
            score.validate_xml(self.path)

    def test_tie_chain(self):
        root = score.et.fromstring(EXAMPLE)
        middle, last = root.findall("part/measure")[1].findall("note")
        middle.find("tie").addnext(score.et.Element("tie", type="start"))
        last.find("pitch/step").text = "E"
        last.find("duration").addnext(score.et.Element("tie", type="stop"))
        score.et.ElementTree(root).write(self.path)
        score.validate_xml(self.path)

    def test_simultaneous_ties_in_independent_voices(self):
        self.add_second_voice(
            "<note><rest/><duration>8</duration><voice>2</voice></note>"
            "<note><pitch><step>E</step><octave>4</octave></pitch>"
            '<duration>8</duration><tie type="start"/><voice>2</voice></note>'
        )
        continuation = (
            "<backup><duration>16</duration></backup>"
            "<note><pitch><step>E</step><octave>4</octave></pitch>"
            '<duration>16</duration><tie type="stop"/><voice>2</voice></note>'
        )
        right = '<barline location="right">'
        self.path.write_text(self.path.read_text().replace(right, continuation + right))
        score.validate_xml(self.path)

    def test_tie_from_pickup_with_new_divisions(self):
        xml = EXAMPLE.replace('number="1"', 'number="1" implicit="yes"')
        xml = xml.replace("duration>16", "duration>4").replace("whole", "quarter")
        xml = xml.replace(
            '<measure number="2">',
            '<measure number="2"><attributes><divisions>8</divisions></attributes>',
        )
        self.path.write_text(xml.replace("duration>8", "duration>16"))
        score.validate_xml(self.path)

    def test_export(self):
        dest = self.path.with_suffix(".mid")
        score.export(score.check(self.path, "2"), dest, 16)
        self.assertEqual(score.audit(dest.read_bytes()), 16)
        midi = score.mido.MidiFile(dest)
        self.assertEqual(
            [m.note for m in midi.tracks[1] if m.type == "note_on" and m.velocity],
            [64, 67, 64, 67],
        )

    def test_export_preserves_chord_symbol_and_offset(self):
        self.path.write_text(EXAMPLE.replace("</harmony>", "<offset>4</offset></harmony>"))
        dest = self.path.with_suffix(".mid")
        harmony = score.m21.harmony.Harmony
        for expected in (15, 16):
            with self.subTest(expected=expected):
                original = score.check(self.path, None)
                (symbol,) = original.recurse().getElementsByClass(harmony)
                self.assertEqual(symbol.offset, 1)
                if expected == 15:
                    with self.assertRaisesRegex(ValueError, "Expected 15 quarters"):
                        score.export(original, dest, expected)
                else:
                    score.export(original, dest, expected)
                remaining = list(original.recurse().getElementsByClass(harmony))
                self.assertEqual(len(remaining), 1)
                self.assertIs(remaining[0], symbol)
                self.assertEqual(symbol.offset, 1)

    def score_with_final_rest(self):
        self.path.write_text(
            EXAMPLE.replace("<pitch><step>G</step><octave>4</octave></pitch>", "<rest/>")
        )
        return score.check(self.path, None)

    def test_export_preserves_repeated_final_rest(self):
        dest = self.path.with_suffix(".mid")
        score.export(self.score_with_final_rest(), dest, 16)
        midi = score.mido.MidiFile(dest)
        tick = 0
        attacks, releases = [], []
        for msg in midi.tracks[1]:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity:
                attacks.append(tick)
            elif msg.type in ("note_on", "note_off"):
                releases.append(tick)
        unit = midi.ticks_per_beat
        self.assertEqual(attacks, [0, 8 * unit])
        self.assertEqual(releases, [6 * unit, 14 * unit])
        self.assertEqual(tick, 16 * unit)

    def test_export_rejects_lost_music_before_writing(self):
        translate = score.m21.midi.translate
        render = translate.streamToMidiFile
        dest = self.path.with_suffix(".mid")

        def truncate(played, **kwargs):
            last = played.parts[0].getElementsByClass(score.m21.stream.Measure)[-1]
            note = last.notes[-1]
            if missing:
                last.remove(note)
            else:
                note.quarterLength = 1
            return render(played, **kwargs)

        for missing, error in [(True, "MIDI attack"), (False, "MIDI release")]:
            with self.subTest(error=error):
                original = score.check(self.path, None)
                with patch.object(translate, "streamToMidiFile", side_effect=truncate):
                    with self.assertRaisesRegex(ValueError, error):
                        score.export(original, dest, 16)
                self.assertFalse(dest.exists())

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
        for msg in mf.tracks[1]:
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

    def test_shared_channels_reserve_percussion_and_later_instruments(self):
        midi = score.mido.MidiFile()
        for channel in (0, 0, 9, 9, *range(1, 9)):
            track = midi.add_track()
            track.append(score.mido.Message("program_change", channel=channel))
            track.append(score.mido.Message("note_on", channel=channel))
            track.append(score.mido.Message("note_off", channel=channel, time=120))
        score.separate_channels(midi)
        self.assertEqual(
            [{msg.channel for msg in track} for track in midi.tracks],
            [{c} for c in (0, 10, 9, 9, *range(1, 9))],
        )

    def test_channel_exhaustion_does_not_reuse_percussion(self):
        midi = score.mido.MidiFile()
        for channel in (*range(9), *range(10, 16), 0):
            midi.add_track().append(score.mido.Message("note_on", channel=channel))
        with self.assertRaisesRegex(ValueError, "No free MIDI channel"):
            score.separate_channels(midi)

    def audit_tracks(self, *tracks):
        midi = score.mido.MidiFile(ticks_per_beat=120)
        for messages in tracks:
            midi.add_track().extend(messages)
        dest = self.path.with_suffix(".mid")
        midi.save(dest)
        return score.audit(dest.read_bytes())

    def test_audit_rejects_overlapping_attacks(self):
        attack = score.mido.Message("note_on", note=60, velocity=80)
        release = score.mido.Message("note_off", note=60, time=120)
        for tracks in [
            ([attack, attack.copy(time=120), release, release],),
            (
                [attack, release.copy(time=240)],
                [attack.copy(time=120), release.copy(time=240)],
            ),
        ]:
            with self.subTest(track_count=len(tracks)):
                with self.assertRaisesRegex(ValueError, "channel 0, pitch 60, tick 120"):
                    self.audit_tracks(*tracks)

    def test_audit_allows_same_tick_reattack(self):
        attack = score.mido.Message("note_on", note=60, velocity=80)
        for kind in ("note_off", "note_on"):
            with self.subTest(release=kind):
                release = score.mido.Message(kind, note=60, velocity=0, time=120)
                self.assertEqual(self.audit_tracks([attack, release, attack, release]), 2)

    def test_audit_distinguishes_channels_and_pitches(self):
        attacks = [
            score.mido.Message("note_on", channel=channel, note=pitch)
            for channel, pitch in [(0, 60), (1, 60), (0, 61)]
        ]
        releases = [msg.copy(velocity=0, time=120) for msg in attacks]
        self.assertEqual(self.audit_tracks(attacks + releases), 3)

    def test_audit_still_rejects_release_before_attack(self):
        release = score.mido.Message("note_off", note=61)
        attack = score.mido.Message("note_on", note=61)
        with self.assertRaisesRegex(ValueError, "Unmatched release"):
            self.audit_tracks([release, attack])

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
