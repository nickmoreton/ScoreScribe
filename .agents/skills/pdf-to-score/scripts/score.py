# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "lxml==6.1.3", "mido==1.3.3", "music21==10.5.0",
#   "pymupdf==1.28.2", "verovio==6.3.0",
# ]
# ///
"""Independent tools for a visually transcribed, partwise score."""

import argparse
import io
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction
from itertools import groupby
from pathlib import Path

import mido
import music21 as m21
import pymupdf
import verovio
from lxml import etree as et

from section_markers import add_sections, printed_sections

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pages(pdf, output, dpi, selected):
    output.mkdir(exist_ok=True, parents=True)
    with pymupdf.open(pdf) as doc:
        for number in selected or range(1, len(doc) + 1):
            require(1 <= number <= len(doc), f"Invalid page {number}")
            page = doc[number - 1]
            target = output / f"p{number:03d}-{dpi}.png"
            pix = page.get_pixmap(dpi=dpi)
            with target.open("xb") as dest:
                dest.write(pix.tobytes("png"))
            print(
                target,
                page.rect.width,
                page.rect.height,
                "pt",
                len(page.get_text()),
                "text chars",
            )


def check_voice_coverage(label, voice, spans, extent):
    # A voice may enter late. Backups can put later XML events earlier in time.
    spans.sort()
    end = spans[0][0]
    missing = 0
    for start, stop in spans:
        missing += max(0, start - end)
        end = max(end, stop)
    missing += extent - end
    if missing:
        unit = "quarter" if missing == 1 else "quarters"
        raise ValueError(f"{label} voice {voice} missing {missing} {unit}")


def validate_xml(path):
    parser = et.XMLParser(load_dtd=False, resolve_entities=False, no_network=True)
    doc = et.parse(str(path), parser)
    root = doc.getroot()
    require(
        root.tag == "score-partwise" and root.get("version") == "4.0",
        "Expected score-partwise 4.0",
    )
    schema = et.parse(str(SCHEMAS / "musicxml.xsd"), parser)
    for dep in schema.findall("{http://www.w3.org/2001/XMLSchema}import"):
        name = dep.get("schemaLocation").split("/")[-1]
        require(name in ("xlink.xsd", "xml.xsd"), "Unknown schema dependency")
        dep.set("schemaLocation", (SCHEMAS / name).as_uri())
    et.XMLSchema(schema).assertValid(doc)
    parts = root.findall("part")
    expected = [p.get("id") for p in root.findall("part-list/score-part")]
    require([p.get("id") for p in parts] == expected, "Part list mismatch")
    for part in parts:
        require(len(part) == len(parts[0]), "Unequal written bar counts")
        meter = divisions = None
        bar_start = 0
        tie_ends = {}
        for bar in part:
            if bar.tag != "measure":
                continue
            label = f"{part.get('id')} bar {bar.get('number')}"
            position = extent = 0
            totals = Counter()
            spans = defaultdict(list)
            active_voice = None
            for obj in bar:
                if obj.tag == "attributes":
                    if obj.find("divisions") is not None:
                        divisions = Fraction(obj.findtext("divisions"))
                    time = obj.find("time")
                    if time is not None:
                        meter = sum(
                            4
                            * sum(map(int, a.text.split("+")))
                            * Fraction(1, int(b.text))
                            for a, b in zip(
                                time.findall("beats"),
                                time.findall("beat-type"),
                                strict=True,
                            )
                        )
                    continue
                if (
                    obj.tag not in ("note", "backup", "forward")
                    or obj.find("grace") is not None
                ):
                    continue
                require(divisions, f"{label} missing divisions")
                length = Fraction(obj.findtext("duration")) / divisions
                if obj.tag == "backup":
                    active_voice = None
                    position -= length
                    require(position >= 0, f"{label} backup before start")
                    continue
                # An unlabelled forward continues the current pass until a backup.
                default_voice = "1" if obj.tag == "note" else active_voice
                voice = obj.findtext("voice", default_voice)
                chord = obj.find("chord") is not None
                if not chord:
                    onset = position
                    position += length
                    active_voice = voice
                    if voice is not None:
                        spans[voice].append((onset, position))
                    if obj.tag == "note":
                        totals[voice] += length
                extent = max(extent, onset + length)
                pitch = obj.find("pitch")
                if pitch is None:
                    continue
                step = pitch.findtext("step")
                alter = Fraction(pitch.findtext("alter", "0"))
                octave = pitch.findtext("octave")
                key = (voice, step, alter, octave)
                types = {t.get("type") for t in obj.findall("tie")}
                if not types and key not in tie_ends:
                    continue
                accidental = {-1: "b", 0: "", 1: "#"}.get(alter, f"({alter})")
                location = f"{label} voice {voice} {step}{accidental}{octave}"
                start = bar_start + onset
                if "stop" in types:
                    require(key in tie_ends, f"{location} unmatched tie stop")
                    expected_end, _ = tie_ends.pop(key)
                    require(
                        start == expected_end,
                        f"{location} interrupted tie at quarter offset "
                        f"(expected {expected_end}, got {start})",
                    )
                elif key in tie_ends:
                    raise ValueError(f"{location} missing tie stop")
                if "start" in types:
                    tie_ends[key] = (start + length, location)
            if meter:
                require(
                    extent == meter
                    or (bar.get("implicit") == "yes" and 0 < extent < meter),
                    f"{label} spans {extent}, expected {meter}",
                )
                require(
                    max(totals.values(), default=0) <= meter, f"{label} overfull voice"
                )
                for voice in totals:
                    check_voice_coverage(label, voice, spans[voice], extent)
            # Use the actual pickup length, independent of cursor position after backups.
            bar_start += extent
        if tie_ends:
            end, origin = next(iter(tie_ends.values()))
            raise ValueError(f"{origin} missing tie stop at quarter offset {end}")
    return root


def check(path, layout):
    root = validate_xml(path)
    bars = len(root.findall("part")[0].findall("measure"))
    print("Schema, durations and ties OK.", bars, "written bars")
    if layout:
        tk = verovio.toolkit()
        tk.setOptions({"breaks": "encoded", "xmlIdChecksum": True})
        require(
            tk.loadData(et.tostring(root, encoding="unicode")), "Verovio import failed"
        )
        result = []
        for i in range(1, tk.getPageCount() + 1):
            svg = et.fromstring(tk.renderToSVG(i).encode())
            result.append(
                ",".join(
                    str(len(s.xpath('.//*[@class="measure"]')))
                    for s in svg.xpath('//*[@class="system"]')
                )
            )
        actual = "/".join(result)
        print("Rendered bars per system", actual)
        require(actual == layout, "Rendered layout differs from PDF map")
    score = m21.converter.parseData(
        et.tostring(root, encoding="unicode"), format="musicxml"
    )
    for p in score.parts:
        require(
            len(p.getElementsByClass(m21.stream.Measure)) == bars,
            "Reimport bar count mismatch",
        )
    return score


def audit(data):
    file = mido.MidiFile(file=io.BytesIO(data))
    active = set()
    ticks = notes = 0
    require(file.type in (0, 1), "Expected synchronous MIDI")
    for track in file.tracks:
        require(track[-1].type == "end_of_track", "Missing track end")
        print(
            track.name or "(unnamed)",
            sum(e.type == "note_on" and e.velocity > 0 for e in track),
            "attacks",
        )
    for e in mido.merge_tracks(file.tracks):
        ticks += e.time
        if e.type not in ("note_on", "note_off"):
            continue
        key = (e.channel, e.note)
        if e.type == "note_on" and e.velocity:
            require(
                key not in active,
                f"Overlapping MIDI attack: channel {e.channel}, pitch {e.note}, tick {ticks}",
            )
            active.add(key)
            notes += 1
        else:
            require(key in active, f"Unmatched release {key}")
            active.remove(key)
    require(notes and not active, f"Empty or hanging MIDI notes {active}")
    beats = Fraction(ticks, file.ticks_per_beat)
    print(notes, "notes", beats, "quarter notes", round(file.length, 3), "seconds")
    return beats


def realize_graces(played):
    """Give each on-beat grace a positive span in its own playback voice."""
    for part in played.parts:
        for measure in part.getElementsByClass(m21.stream.Measure):
            for container in [measure, *measure.voices]:
                events = list(container.notesAndRests)
                # Snapshot offsets before moving any events in the stream.
                groups = [
                    (at, list(items))
                    for at, items in groupby(events, key=lambda e: e.offset)
                ]
                for at, items in groups:
                    graces = [e for e in items if e.duration.isGrace and not e.isRest]
                    if not graces:
                        continue
                    anchors = [e for e in items if not e.duration.isGrace]
                    require(
                        anchors,
                        f"Bar {measure.number}: grace without an on-beat anchor at {at}",
                    )
                    # Use at most half the shortest anchor. Keep its end and the
                    # following beats fixed. A tie already sounding continues.
                    span = min(
                        Fraction(1, 8) * len(graces),
                        min(Fraction(e.quarterLength) for e in anchors) / 2,
                    )
                    step = span / len(graces)
                    require(
                        step * m21.defaults.ticksPerQuarter >= 1,
                        "Grace shorter than one MIDI tick",
                    )
                    for idx, grace in enumerate(graces):
                        grace.duration = m21.duration.Duration(step)
                        container.setElementOffset(grace, at + idx * step)
                    for note in anchors:
                        if note.tie and note.tie.type in ("continue", "stop"):
                            continue
                        note.quarterLength -= span
                        container.setElementOffset(note, at + span)


def performance_times(played, expected):
    """Collect sounding boundaries in quarters, excluding internal tie boundaries."""
    attacks, releases = [], []
    events = played.flatten().notesAndRests.stream()
    require(events.highestTime == expected, "Ending unexplained by notes or rests")
    for event in events.notes:
        for note in event.notes if event.isChord else (event,):
            if not note.tie or note.tie.type == "start":
                attacks.append(event.offset)
            if not note.tie or note.tie.type == "stop":
                releases.append(event.offset + event.quarterLength)
    return attacks, releases


def separate_channels(midi):
    """Keep same-program staves and voices independent, including handoffs."""
    # music21 shares channels by program. A new attack can precede another
    # staff's release at the same tick when a player merges the tracks.
    used = {m.channel for t in midi.tracks for m in t if hasattr(m, "channel")}
    free = iter(sorted(set(range(16)) - used - {9}))
    claimed = set()
    for track in midi.tracks:
        channels = {m.channel for m in track if m.type == "note_on" and m.velocity}
        channels.discard(9)  # General MIDI percussion
        remap = {}
        for channel in sorted(channels & claimed):
            spare = next(free, None)
            require(
                spare is not None, "No free MIDI channel for independent staff or voice"
            )
            remap[channel] = spare
        claimed.update(channels)
        for msg in track:
            if hasattr(msg, "channel") and msg.channel in remap:
                msg.channel = remap[msg.channel]


def finish_midi(data, planned, expected):
    """Verify note timing before extending track ends over written silence."""
    midi = mido.MidiFile(file=io.BytesIO(data))
    separate_channels(midi)
    unit = midi.ticks_per_beat
    end = round(expected * unit)
    attacks, releases = [], []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity:
                attacks.append(tick)
            elif msg.type in ("note_on", "note_off"):
                releases.append(tick)
        require(track[-1].type == "end_of_track", "Missing track end")
        require(tick <= end + 1, "MIDI extends beyond planned ending")
        track[-1].time += max(0, end - tick)

    for name, quarters, ticks in zip(
        ("attack", "release"), planned, (attacks, releases), strict=True
    ):
        require(
            len(quarters) == len(ticks),
            f"MIDI {name} count: expected {len(quarters)}, got {len(ticks)}",
        )
        # music21 rounds offsets and durations separately.
        for at, tick in zip(sorted(quarters), sorted(ticks), strict=True):
            require(
                abs(round(at * unit) - tick) <= 1,
                f"MIDI {name} expected at quarter {at}, got {Fraction(tick, unit)}",
            )
    return midi


def reconnect_ties(previous, following):
    """Keep only sound ties that actually meet across a playback jump."""

    def boundary(bar, outgoing):
        result = {}
        for event in bar.recurse().notes:
            if not event.tie:
                continue
            at = event.getOffsetInHierarchy(bar)
            if outgoing:
                if at + event.quarterLength != bar.highestTime:
                    continue
            elif at != 0:
                continue
            site = event.activeSite
            voice = str(site.id) if isinstance(site, m21.stream.Voice) else "1"
            for note in event.notes if event.isChord else (event,):
                if note.tie and note.tie.type != ("stop" if outgoing else "start"):
                    result[voice, note.pitch.nameWithOctave] = note
        return result

    starts = boundary(previous, True)
    stops = boundary(following, False)
    for notes, other, remaining in ((starts, stops, "stop"), (stops, starts, "start")):
        for key in notes.keys() - other.keys():
            note = notes[key]
            note.tie = m21.tie.Tie(remaining) if note.tie.type == "continue" else None


def playback_copy(source, route):
    played = deepcopy(source)
    # The MIDI translator expands repeats internally. Consume navigation once.
    for mark in list(
        played.recurse().getElementsByClass(
            (m21.repeat.RepeatMark, m21.spanner.RepeatBracket)
        )
    ):
        mark.activeSite.remove(mark)
    # Some scores print jumps only on the top staff. Apply its route to all parts.
    for part in played.parts:
        bars = list(part.getElementsByClass(m21.stream.Measure))
        part.remove(bars)
        previous = None
        for visit, index in enumerate(route):
            bar = deepcopy(bars[index])
            if visit and index != route[visit - 1] + 1:
                reconnect_ties(previous, bar)
            previous = bar
            part.append(bar)
    return played


def separate_voices(played):
    """Keep simultaneous voices independent during tie resolution and playback."""
    extras = []
    for part in list(played.parts):
        bars = list(part.getElementsByClass(m21.stream.Measure))
        if not any(len(bar.voices) > 1 for bar in bars):
            continue
        # Keep the original primary staff with its tempo marks and dynamics.
        # voicesToParts copies only a subset of measure-level directions.
        voices = list(part.voicesToParts(separateById=True).parts)
        extras.extend(row for row in voices[1:] if row.recurse().notes)
        primary = next(bar.voices[0].id for bar in bars if bar.voices)
        for bar in bars:
            for voice in list(bar.voices):
                if voice.id != primary:
                    bar.remove(voice)
    for row in extras:
        played.insert(0, row)


def resolve_ties(part):
    """Join individual chord tones before music21 can tie whole chords."""
    held = {}
    for event in list(part.recurse().notes):
        if not event.tie:
            continue
        container = event.activeSite
        offset = event.offset
        at = event.getOffsetInHierarchy(part)
        length = event.quarterLength
        container.remove(event)
        for note in event.notes if event.isChord else (event,):
            key = note.pitch.nameWithOctave
            tie = note.tie
            note.tie = None
            if tie and tie.type in ("stop", "continue"):
                require(key in held, f"Missing tie start for {key} at {at}")
                start, end = held.pop(key)
                require(end == at, f"Interrupted tie for {key} at {at}")
                start.quarterLength += length
            else:
                start = note
                start.quarterLength = length
                container.insert(offset, start)
            if tie and tie.type in ("start", "continue"):
                held[key] = start, at + length
    require(not held, f"Unfinished playback ties: {list(held)}")


def render_midi(played, expected, sections=None):
    """Render an owned playback copy. Musical labels are silent in MIDI."""
    for obj in list(played.recurse().getElementsByClass(m21.harmony.Harmony)):
        obj.activeSite.remove(obj)
    lengths = [p.highestTime for p in played.parts]
    require(
        lengths and all(v == expected for v in lengths),
        f"Expected {expected} quarters, expanded parts have {lengths}",
    )
    realize_graces(played)
    planned = performance_times(played, expected)
    separate_voices(played)
    for part in played.parts:
        resolve_ties(part)
    mf = m21.midi.translate.streamToMidiFile(played, addEndDelay=False)
    midi = finish_midi(mf.writestr(), planned, expected)
    add_sections(midi, sections or printed_sections(played))
    return midi


def export(score, target, expected, sections=None):
    from chord_midi import add_chord_track
    from timeline import build_timeline, playback_route

    timeline = None
    if score.recurse().getElementsByClass(m21.harmony.ChordSymbol):
        timeline = build_timeline(score)
        route = [visit.bar.index for visit in timeline.visits]
    else:
        route = playback_route(deepcopy(score.parts[0]))
    midi = render_midi(playback_copy(score, route), expected, sections)
    if timeline:
        add_chord_track(midi, timeline)
    output = io.BytesIO()
    midi.save(file=output)
    data = output.getvalue()
    audit(data)
    with target.open("xb") as dest:
        dest.write(data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="command", required=True)
    page = subs.add_parser("pages")
    page.add_argument("pdf", type=Path)
    page.add_argument("output", type=Path)
    page.add_argument("--dpi", type=int, default=180)
    page.add_argument("--pages", type=int, nargs="+")
    xml = subs.add_parser("check")
    xml.add_argument("xml", type=Path)
    xml.add_argument(
        "--layout", help="Comma-separated system bar counts, slash between pages"
    )
    xml.add_argument("--midi", type=Path)
    xml.add_argument(
        "--section", action="append", nargs=2, metavar=("QUARTER", "NAME"),
        help="Override printed sections with a performed quarter offset and name (repeatable)",
    )
    xml.add_argument(
        "--quarters", type=Fraction, help="Expected performed length including repeats"
    )
    xml.add_argument(
        "--accompaniment",
        choices=("bass", "drums", "both"),
        help="Create a separate arrangement beside the verified XML (requires --quarters)",
    )
    xml.add_argument(
        "--arrangement-format",
        choices=("musicxml", "midi", "both"),
        help="Arrangement output only (default: both). --midi still exports the transcription",
    )
    subs.add_parser("audit").add_argument("midi", type=Path)
    args = cli.parse_args()
    if args.command == "pages":
        pages(args.pdf, args.output, args.dpi, args.pages)
    elif args.command == "audit":
        audit(args.midi.read_bytes())
    else:
        if args.arrangement_format and not args.accompaniment:
            cli.error("--arrangement-format needs --accompaniment")
        if args.accompaniment and (not args.quarters or args.quarters <= 0):
            cli.error("--accompaniment needs a positive --quarters count")
        score = check(args.xml, args.layout)
        if args.midi:
            if not args.quarters:
                cli.error("--midi needs --quarters")
            export(score, args.midi, args.quarters, args.section)
        if args.accompaniment:
            from accompaniment import deliver

            deliver(
                args.xml,
                score,
                args.accompaniment,
                args.quarters,
                args.arrangement_format or "both",
                args.section,
            )


if __name__ == "__main__":
    main()
