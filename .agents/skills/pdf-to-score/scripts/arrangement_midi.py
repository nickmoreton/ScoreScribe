"""Render generated parts against the same performed route as the source."""

from collections import defaultdict
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import mido
import music21 as m21
import score
from arrangement import Arrangement, Hit, Instrument
from timeline import build_timeline

# MIDI channels, programs and percussion notes are zero-based here.
BASS_PROGRAM = 33
DRUM_CHANNEL = 9
KIT = {Hit.KICK: 36, Hit.SNARE: 38, Hit.HI_HAT: 42}


def _source_midi(source, timeline):
    if build_timeline(source) != timeline:
        raise ValueError("Source and arrangement timelines differ")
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
        for visit in timeline.visits:
            part.insert(visit.start, deepcopy(bars[visit.bar.index]))
    data = score.render_midi(played, timeline.length)
    return mido.MidiFile(file=BytesIO(data))


def _absolute(track):
    tick = 0
    for message in track:
        tick += message.time
        yield tick, message


def _track(messages):
    track = mido.MidiTrack()
    previous = 0
    for tick, message in sorted(messages, key=lambda pair: pair[0]):
        track.append(message.copy(time=tick - previous))
        previous = tick
    return track


def _conductor(midi, timeline):
    # Restore meter and tempo at repeat returns even without a new printed mark.
    replace = {"time_signature"}
    if any(s.state.tempo is not None for v in timeline.visits for s in v.spans):
        replace.add("set_tempo")
    changes = []
    previous_meter = previous_tempo = None
    for visit in timeline.visits:
        for span in visit.spans:
            tick = round((visit.start + span.offset) * midi.ticks_per_beat)
            meter = span.state.meter
            tempo = span.state.tempo or 120
            if meter != previous_meter:
                changes.append(
                    (
                        tick,
                        mido.MetaMessage(
                            "time_signature", numerator=meter[0], denominator=meter[1]
                        ),
                    )
                )
            if "set_tempo" in replace and tempo != previous_tempo:
                changes.append(
                    (tick, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo)))
                )
            previous_meter, previous_tempo = meter, tempo
    changes.extend(
        (t, m) for t, m in _absolute(midi.tracks[0]) if m.type not in replace
    )
    midi.tracks[0] = _track(changes)


def _channel(part, used):
    if part.instrument == Instrument.DRUMS:
        if DRUM_CHANNEL in used:
            raise ValueError("Source already uses drum channel 10")
        return DRUM_CHANNEL
    # music21 may have assigned channels that were absent in the source XML.
    for channel in (part.channel - 1, *range(16)):
        if channel != DRUM_CHANNEL and channel not in used:
            return channel
    raise ValueError("No free melodic channel for bass")


def _generated_track(part, timeline, channel, unit):
    by_bar = defaultdict(list)
    for event in part.events:
        if not event.rest:
            by_bar[event.bar].append(event)
    messages = [(0, mido.MetaMessage("track_name", name=part.label))]
    if part.instrument == Instrument.BASS:
        messages.append(
            (0, mido.Message("program_change", channel=channel, program=BASS_PROGRAM))
        )
    for visit in timeline.visits:
        for event in by_bar[visit.bar.index]:
            start = visit.start + event.onset
            on = round(start * unit)
            off = round((start + event.duration) * unit)
            if off <= on:
                raise ValueError(
                    f"{part.label} bar {visit.bar.label}: event shorter than one tick"
                )
            notes = (
                [event.pitch]
                if event.pitch is not None
                else [KIT[h] for h in event.hits]
            )
            for note in notes:
                if not event.tie_in:
                    messages.append(
                        (
                            on,
                            mido.Message(
                                "note_on", channel=channel, note=note, velocity=88
                            ),
                        )
                    )
                if not event.tie_out:
                    messages.append(
                        (
                            off,
                            mido.Message(
                                "note_off", channel=channel, note=note, velocity=0
                            ),
                        )
                    )
    messages.append((round(timeline.length * unit), mido.MetaMessage("end_of_track")))
    return _track(messages)


def _verify(data, planned, length):
    saved = mido.MidiFile(file=BytesIO(data))
    score.require(
        saved.type == 1 and saved.ticks_per_beat == planned.ticks_per_beat,
        "Unexpected MIDI format or resolution",
    )
    score.require(len(saved.tracks) == len(planned.tracks), "MIDI track count changed")
    end = round(length * saved.ticks_per_beat)
    for actual, expected in zip(saved.tracks, planned.tracks, strict=True):
        score.require(
            actual == expected, f"MIDI events differ for {expected.name or 'conductor'}"
        )
        score.require(
            sum(m.time for m in actual) == end,
            f"Wrong end tick for {expected.name or 'conductor'}",
        )
    score.audit(data)


def export_arrangement_midi(
    source: m21.stream.Score, target: Path, arrangement: Arrangement
):
    """Write a new type-1 MIDI file only after checking the serialized performance."""
    timeline = arrangement.timeline
    midi = _source_midi(source, timeline)
    _conductor(midi, timeline)
    used = {m.channel for track in midi.tracks for m in track if hasattr(m, "channel")}
    for part in arrangement.parts:
        channel = _channel(part, used)
        used.add(channel)
        midi.tracks.append(
            _generated_track(part, timeline, channel, midi.ticks_per_beat)
        )
    with TemporaryDirectory() as folder:
        path = Path(folder) / "arrangement.mid"
        midi.save(path)
        data = path.read_bytes()
        _verify(data, midi, timeline.length)
    with target.open("xb") as output:
        output.write(data)
