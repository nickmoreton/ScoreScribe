"""Round-trip the written arrangement independently of MIDI playback."""

import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import music21 as m21
import score
from arrangement import Event, Hit, SourcePart, arrange
from arrangement_xml import export_arrangement
from bass import generate_bass
from drums import generate_drums
from lxml import etree as et
from test_accompaniment import ENDINGS, PICKUP
from test_arrangement import BASS, DRUMS
from test_timeline import read
from timeline import build_timeline


class TestArrangementXML(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "source.musicxml"
        self.target = self.source.with_name("arrangement.musicxml")

    def export(self, xml, bass=None, drums=None):
        self.source.write_text(xml)
        timeline = build_timeline(read(xml))
        plan = arrange(timeline, (SourcePart("P1", 1, (1,)),), bass=bass, drums=drums)
        export_arrangement(self.source, self.target, plan)
        self.assertEqual(self.source.read_text(), xml)
        root = score.validate_xml(self.target)
        imported = score.check(self.target, None)
        return root, imported

    def test_selections_render_and_repeat(self):
        timeline = build_timeline(read(ENDINGS))
        bass = generate_bass(timeline).events
        drums = generate_drums(timeline).events
        for selection in ("bass", "drums", "both"):
            with self.subTest(selection=selection):
                self.target = self.source.with_name(f"{selection}.musicxml")
                ids = ["P1"]
                if selection != "drums":
                    ids.append("GeneratedBass")
                if selection != "bass":
                    ids.append("GeneratedDrums")
                root, imported = self.export(
                    ENDINGS,
                    bass if selection != "drums" else None,
                    drums if selection != "bass" else None,
                )
                self.assertEqual(root.xpath("part/@id"), ids)
                for part in imported.parts:
                    played = part.expandRepeats()
                    self.assertEqual(played.highestTime, 16)
                    self.assertEqual(
                        [
                            m.number
                            for m in played.getElementsByClass(m21.stream.Measure)
                        ],
                        [1, 2, 1, 3],
                    )
                self.check_render(ids)

    def check_render(self, ids):
        toolkit = score.verovio.toolkit()
        toolkit.setOptions({"breaks": "auto", "pageWidth": 1500})
        self.assertTrue(toolkit.loadData(self.target.read_text()))
        counts = []
        for page in range(1, toolkit.getPageCount() + 1):
            svg = et.fromstring(toolkit.renderToSVG(page).encode())
            for system in svg.xpath('.//*[@class="system"]'):
                bars = system.xpath('.//*[@class="measure"]')
                counts.append(len(bars))
                for bar in bars:
                    self.assertEqual(len(bar.xpath('.//*[@class="staff"]')), len(ids))
        self.assertEqual(sum(counts), 3)
        if len(ids) == 3:
            self.assertGreater(len(counts), 1)

    def test_bass_octave_and_ties(self):
        root, imported = self.export(PICKUP, bass=BASS)
        self.assertEqual(
            root.findtext("part[@id='GeneratedBass']/measure/attributes/clef/sign"), "F"
        )
        written = list(imported.parts[1].recurse().notes)
        self.assertEqual([n.pitch.midi for n in written], [50, 50, 52, 53])
        self.assertEqual([n.tie.type for n in written[:2]], ["start", "stop"])
        sounding = imported.toSoundingPitch().parts[1]
        self.assertEqual(
            [n.pitch.midi for n in sounding.recurse().notes], [38, 38, 40, 41]
        )

    def test_kit_mapping_and_simultaneous_hits(self):
        root, imported = self.export(PICKUP, drums=DRUMS)
        kit = root.find("part[@id='GeneratedDrums']")
        self.assertEqual(kit.findtext("measure/attributes/clef/sign"), "percussion")
        mapping = {
            m.get("id"): int(m.findtext("midi-unpitched")) - 1
            for m in root.findall(
                "part-list/score-part[@id='GeneratedDrums']/midi-instrument"
            )
        }
        notes = kit.xpath("measure/note[unpitched]")
        self.assertEqual(
            [
                (
                    mapping[n.find("instrument").get("id")],
                    n.findtext("unpitched/display-step"),
                    n.findtext("unpitched/display-octave"),
                    n.findtext("notehead"),
                )
                for n in notes
            ],
            [
                (36, "F", "4", "normal"),
                (42, "G", "5", "x"),
                (38, "C", "5", "normal"),
                (42, "G", "5", "x"),
            ],
        )
        first = imported.parts[1].recurse().notes.first()
        self.assertIsInstance(first, m21.percussion.PercussionChord)
        self.assertEqual([n.displayName for n in first.notes], ["F4", "G5"])
        self.assertEqual(first.quarterLength, 2)

    def test_independent_voices(self):
        second = (
            Event(0, 0, 1, 2),
            Event(1, 0, 2, 2, hits=(Hit.SNARE,)),
            Event(1, 2, 2, 2),
            Event(2, 0, 4, 2),
        )
        root, imported = self.export(PICKUP, drums=DRUMS + second)
        self.assertEqual(
            root.xpath("part[2]/measure/backup/duration/text()"), ["1", "4", "4"]
        )
        self.assertEqual(imported.parts[1].highestTime, 9)
        self.assertEqual(len(imported.parts[1].measure(1).voices), 2)

    def test_source_content_reflow_and_overwrite_protection(self):
        xml = PICKUP.replace(
            '<measure number="1">',
            '<measure number="1" width="88"><print new-system="yes"/>',
        )
        xml = xml.replace("</note>", "<lyric><text>La</text></lyric></note>", 1)
        xml = xml.replace(
            "<harmony>",
            '<direction><direction-type><segno/></direction-type><sound segno="A"/></direction><harmony>',
            1,
        )
        root, _ = self.export(xml, bass=BASS, drums=DRUMS)
        self.assertFalse(root.xpath("//print|//measure/@width"))
        original = et.fromstring(xml).find("part")
        for tag in ("lyric", "direction", "harmony"):
            self.assertEqual(
                [et.tostring(n) for n in root.find("part").iter(tag)],
                [et.tostring(n) for n in original.iter(tag)],
            )
        before = self.target.read_bytes()
        with self.assertRaises(FileExistsError):
            self.export(xml, bass=BASS)
        self.assertEqual(self.target.read_bytes(), before)

    def test_fractional_and_split_notes(self):
        third = Fraction(1, 3)
        events = (
            Event(0, 0, third, pitch=33),
            Event(0, third, 2 * third, pitch=35),
            Event(1, 0, Fraction(5, 2), pitch=36),
            Event(1, Fraction(5, 2), Fraction(3, 2)),
            Event(2, 0, 4),
        )
        root, imported = self.export(PICKUP, bass=events)
        notes = list(imported.parts[1].recurse().notes)
        self.assertEqual([n.quarterLength for n in notes], [third, 2 * third, 2, 0.5])
        self.assertEqual(root.xpath("part[2]//tied/@type"), ["start", "stop"])

    def test_mismatched_timeline_leaves_no_file(self):
        self.source.write_text(ENDINGS)
        plan = arrange(build_timeline(read(PICKUP)), (), bass=BASS)
        with self.assertRaisesRegex(ValueError, "timelines differ"):
            export_arrangement(self.source, self.target, plan)
        self.assertFalse(self.target.exists())

    def test_drum_beams_and_split_attack(self):
        events = generate_drums(build_timeline(read(PICKUP))).events
        root, _ = self.export(PICKUP, drums=events)
        self.assertEqual(
            root.xpath("part[2]/measure[2]/note/beam/text()"), ["begin", "end"] * 4
        )
        self.assertFalse(root.xpath("part[2]//note[chord]/beam"))
        self.target = self.source.with_name("split.musicxml")
        split = (
            Event(0, 0, 1),
            Event(1, 0, Fraction(5, 2), hits=(Hit.SNARE,)),
            Event(1, Fraction(5, 2), Fraction(3, 2)),
            Event(2, 0, 4),
        )
        root, _ = self.export(PICKUP, drums=split)
        self.assertEqual(len(root.xpath("part[2]//unpitched")), 1)
