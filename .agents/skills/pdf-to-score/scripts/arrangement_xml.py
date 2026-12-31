"""Export generated written parts alongside an unchanged MusicXML transcription."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import groupby
from math import lcm
from pathlib import Path
from tempfile import TemporaryDirectory

import score
from arrangement import Arrangement, Hit, Instrument
from lxml import etree as et
from music21 import converter, duration, pitch
from timeline import build_timeline

# GM note numbers are zero-based. MusicXML midi-unpitched is one-based.
KIT = {
    Hit.KICK: ("Bass Drum 1", 36, "F", 4, "normal"),
    Hit.SNARE: ("Acoustic Snare", 38, "C", 5, "normal"),
    Hit.HI_HAT: ("Closed Hi-Hat", 42, "G", 5, "x"),
}


def _text(parent, tag, value):
    et.SubElement(parent, tag).text = str(value)


def _declare(part_list, part):
    entry = et.SubElement(part_list, "score-part", id=part.id)
    _text(entry, "part-name", part.label)
    bass = part.instrument == Instrument.BASS
    ids = {}
    for hit in [None] if bass else KIT:
        key = f"{part.id}-I{len(ids) + 1}"
        ids[hit] = key
        inst = et.SubElement(entry, "score-instrument", id=key)
        _text(inst, "instrument-name", "Electric Bass" if bass else KIT[hit][0])
    for hit, key in ids.items():
        midi = et.SubElement(entry, "midi-instrument", id=key)
        _text(midi, "midi-channel", part.channel)
        if bass:
            _text(midi, "midi-program", 34)
        else:
            _text(midi, "midi-unpitched", KIT[hit][1] + 1)
    return ids


def _copy_mark(element):
    mark = deepcopy(element)
    for child in mark.iter():
        child.attrib.pop("id", None)
    return mark


def _attributes(measure, original, bass, first, divisions):
    attrs = et.SubElement(measure, "attributes")
    _text(attrs, "divisions", divisions)
    for tag in ("key", "time"):
        source = original.find(f"attributes/{tag}")
        if source is not None and (bass or tag == "time"):
            mark = _copy_mark(source)
            mark.attrib.pop("number", None)
            attrs.append(mark)
    if first:
        clef = et.SubElement(attrs, "clef")
        _text(clef, "sign", "F" if bass else "percussion")
        _text(clef, "line", 4 if bass else 2)
        if bass:
            trans = et.SubElement(attrs, "transpose")
            _text(trans, "diatonic", 0)
            _text(trans, "chromatic", 0)
            _text(trans, "octave-change", -1)


def _sound(note, event, hit):
    if event.rest:
        et.SubElement(note, "rest")
    elif hit is not None:
        _, _, step, octave, _ = KIT[hit]
        display = et.SubElement(note, "unpitched")
        _text(display, "display-step", step)
        _text(display, "display-octave", octave)
    else:
        written = pitch.Pitch(midi=event.pitch + 12)
        sound = et.SubElement(note, "pitch")
        _text(sound, "step", written.step)
        if written.alter:
            _text(sound, "alter", int(written.alter))
        _text(sound, "octave", written.octave)


def _beams(events, meter, padding):
    """Group regular kit eighths by simple or compound beats, never across rests."""
    beat = Fraction(3, 2) if meter in ((6, 8), (9, 8), (12, 8)) else Fraction(1)

    def group(event):
        if event.hits and event.duration == Fraction(1, 2):
            return (event.onset + padding) // beat
        return None

    for key, run in groupby(events, group):
        notes = list(run)
        for i, event in enumerate(notes):
            beam = None
            if key is not None and len(notes) > 1:
                beam = (
                    "begin" if i == 0 else "end" if i == len(notes) - 1 else "continue"
                )
            yield event, beam


def _event(measure, event, ids, divisions, beam):
    value = duration.Duration(event.duration)
    # Long or irregular values can require several tied written notes.
    multiplier = Fraction(value.aggregateTupletMultiplier())
    for i, component in enumerate(value.components):
        length = Fraction(component.quarterLength) * multiplier
        ticks = length * divisions
        if ticks != int(ticks) or component.type in ("zero", "inexpressible"):
            raise ValueError(
                f"Cannot notate duration {event.duration} in bar {event.bar}"
            )
        ties = []
        if event.pitch is not None:
            if event.tie_in or i:
                ties.append("stop")
            if event.tie_out or i + 1 < len(value.components):
                ties.append("start")
        # A split kit duration must not introduce another attack.
        if i and event.hits:
            event = replace(event, hits=())
        for j, hit in enumerate(event.hits or (None,)):
            note = et.SubElement(measure, "note")
            if j:
                et.SubElement(note, "chord")
            _sound(note, event, hit)
            _text(note, "duration", int(ticks))
            for tie in ties:
                et.SubElement(note, "tie", type=tie)
            if not event.rest:
                et.SubElement(note, "instrument", id=ids[hit])
            _text(note, "voice", event.voice)
            _text(note, "type", component.type)
            for _ in range(component.dots):
                et.SubElement(note, "dot")
            if value.tuplets:
                ratio = 1 / multiplier
                mod = et.SubElement(note, "time-modification")
                _text(mod, "actual-notes", ratio.numerator)
                _text(mod, "normal-notes", ratio.denominator)
            if hit is not None:
                if component.type not in ("whole", "breve", "longa"):
                    _text(note, "stem", "up" if event.voice == 1 else "down")
                _text(note, "notehead", KIT[hit][4])
                if beam and not j:
                    et.SubElement(note, "beam", number="1").text = beam
            if ties:
                notation = et.SubElement(note, "notations")
                for tie in ties:
                    et.SubElement(notation, "tied", type=tie)


def _append_part(root, timeline, part):
    ids = _declare(root.find("part-list"), part)
    target = et.SubElement(root, "part", id=part.id)
    grouped = defaultdict(lambda: defaultdict(list))
    for event in part.events:
        grouped[event.bar][event.voice].append(event)
    divisions = lcm(*(e.duration.denominator for e in part.events))
    meter = None
    for bar, original in zip(
        timeline.bars, root.find("part").findall("measure"), strict=True
    ):
        for change in bar.changes:
            if change.kind == "meter":
                meter = change.value
        attrs = {
            k: v
            for k, v in original.attrib.items()
            if k in ("number", "implicit", "non-controlling")
        }
        measure = et.SubElement(target, "measure", attrs)
        _attributes(
            measure,
            original,
            part.instrument == Instrument.BASS,
            bar.index == 0,
            divisions,
        )
        for mark in original.findall("barline[@location='left']"):
            measure.append(_copy_mark(mark))
        for i, voice in enumerate(sorted(grouped[bar.index])):
            if i:
                _text(
                    et.SubElement(measure, "backup"),
                    "duration",
                    int(bar.length * divisions),
                )
            for event, beam in _beams(
                grouped[bar.index][voice], meter, bar.padding_left
            ):
                _event(measure, event, ids, divisions, beam)
        for mark in original.findall("barline"):
            if mark.get("location", "right") == "right":
                measure.append(_copy_mark(mark))


def export_arrangement(source: Path, target: Path, arrangement: Arrangement):
    """Validate a separate, reflowable MusicXML 4.0 score before exclusive creation."""
    root = score.validate_xml(source)
    source_score = converter.parseData(
        et.tostring(root, encoding="unicode"), format="musicxml"
    )
    if build_timeline(source_score) != arrangement.timeline:
        raise ValueError("Source and arrangement timelines differ")
    for measure in root.findall("part/measure"):
        measure.attrib.pop("width", None)
        for layout in measure.findall("print"):
            for attr in ("new-page", "new-system", "page-number", "blank-page"):
                layout.attrib.pop(attr, None)
            for item in layout.xpath("system-layout|staff-layout|page-layout"):
                layout.remove(item)
            if not len(layout) and not layout.attrib:
                measure.remove(layout)
    for part in arrangement.parts:
        _append_part(root, arrangement.timeline, part)
    data = et.tostring(root, encoding="UTF-8", xml_declaration=True)
    with TemporaryDirectory() as work:
        path = Path(work) / "arrangement.musicxml"
        path.write_bytes(data)
        score.validate_xml(path)
    with target.open("xb") as output:
        output.write(data)
