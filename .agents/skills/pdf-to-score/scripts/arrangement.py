"""Immutable generated parts on the written bars of an accompaniment timeline."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction

from timeline import Timeline


class Instrument(StrEnum):
    BASS = "electric-bass"
    DRUMS = "drum-kit"


class Hit(StrEnum):
    KICK = "kick"
    SNARE = "snare"
    HI_HAT = "closed-hi-hat"


@dataclass(frozen=True)
class Event:
    """One note, group of simultaneous hits, or explicit rest in a written bar."""

    bar: int
    onset: Fraction
    duration: Fraction
    voice: int = 1
    pitch: int | None = None
    hits: tuple[Hit, ...] = ()
    tie_in: bool = False
    tie_out: bool = False

    @property
    def rest(self):
        return self.pitch is None and not self.hits


@dataclass(frozen=True)
class SourcePart:
    """Only the source resources needed to assign new staves and channels."""

    id: str
    staves: int = 1
    channels: tuple[int, ...] = ()


@dataclass(frozen=True)
class GeneratedPart:
    id: str
    label: str
    instrument: Instrument
    staff: int
    channel: int
    events: tuple[Event, ...]
    role = "accompaniment"


@dataclass(frozen=True)
class Arrangement:
    timeline: Timeline
    parts: tuple[GeneratedPart, ...]


def _validate_event(event, instrument, location):
    if not all(type(t) in (int, Fraction) for t in (event.onset, event.duration)):
        raise ValueError(f"{location}: use exact quarter units")
    if event.duration <= 0 or event.onset < 0:
        raise ValueError(f"{location}: invalid onset or duration")
    if type(event.voice) is not int or event.voice < 1:
        raise ValueError(f"{location}: invalid voice")
    if not isinstance(event.hits, tuple):
        raise TypeError(f"{location}: hits must be a tuple")
    if instrument == Instrument.BASS:
        if event.voice != 1 or event.hits:
            raise ValueError(f"{location}: bass requires one pitched voice")
        if event.pitch is not None and (
            type(event.pitch) is not int or not 28 <= event.pitch <= 67
        ):
            raise ValueError(f"{location}: sounding bass pitch outside E1-G4")
    else:
        if event.pitch is not None or not all(isinstance(h, Hit) for h in event.hits):
            raise ValueError(f"{location}: expected unpitched drum hits")
    if (event.tie_in or event.tie_out) and event.pitch is None:
        raise ValueError(f"{location}: only bass notes can be tied")


def _check_ties(sequence, by_bar, label):
    pending = None
    for bar in sequence:
        for event in by_bar[bar.index][1]:
            location = f"{label} bar {bar.label} at {event.onset}"
            if pending is not None:
                pitch, origin = pending
                if not event.tie_in or event.pitch != pitch:
                    raise ValueError(f"{location}: interrupted tie from {origin}")
            elif event.tie_in:
                raise ValueError(f"{location}: unmatched tie stop")
            pending = (event.pitch, location) if event.tie_out else None
    if pending is not None:
        raise ValueError(f"{pending[1]}: missing tie stop")


def _validate_part(timeline, part):
    by_bar = [{} for _ in timeline.bars]
    voices = {1}
    hit_ends = {}
    for event in part.events:
        if type(event.bar) is not int or not 0 <= event.bar < len(by_bar):
            raise ValueError(f"{part.label}: unknown bar index {event.bar}")
        bar = timeline.bars[event.bar]
        location = f"{part.label} bar {bar.label} voice {event.voice} at {event.onset}"
        _validate_event(event, part.instrument, location)
        if event.onset + event.duration > bar.length:
            raise ValueError(f"{location}: exceeds bar length {bar.length}")
        for hit in event.hits:
            key = event.bar, hit
            if event.onset < hit_ends.get(key, 0):
                raise ValueError(f"{location}: duplicate or overlapping {hit}")
            hit_ends[key] = event.onset + event.duration
        voices.add(event.voice)
        by_bar[event.bar].setdefault(event.voice, []).append(event)

    # Generated voices include explicit rests, even before their first attack.
    for bar, groups in zip(timeline.bars, by_bar, strict=True):
        for voice in sorted(voices):
            location = f"{part.label} bar {bar.label} voice {voice}"
            cursor = Fraction(0)
            for event in groups.get(voice, ()):
                if event.onset < cursor:
                    raise ValueError(f"{location}: overlap at {event.onset}")
                if event.onset > cursor:
                    raise ValueError(f"{location}: gap at {cursor}")
                cursor += event.duration
            if cursor != bar.length:
                raise ValueError(f"{location}: missing {bar.length - cursor} quarters")
    if part.instrument == Instrument.BASS:
        _check_ties(timeline.bars, by_bar, part.label)
        _check_ties((v.bar for v in timeline.visits), by_bar, f"{part.label} playback")


def arrange(
    timeline: Timeline,
    source: tuple[SourcePart, ...],
    *,
    bass: Iterable[Event] | None = None,
    drums: Iterable[Event] | None = None,
) -> Arrangement:
    """Reserve source assignments and validate the selected written event streams."""
    for part in source:
        if type(part.staves) is not int or part.staves < 1:
            raise ValueError(f"{part.id}: expected a positive staff count")
        if any(type(c) is not int or not 1 <= c <= 16 for c in part.channels):
            raise ValueError(f"{part.id}: expected channels 1-16")
    used = {channel for part in source for channel in part.channels}
    ids = {part.id for part in source}
    staff = 1 + sum(part.staves for part in source)
    parts = []
    for instrument, name, events in (
        (Instrument.BASS, "Bass", bass),
        (Instrument.DRUMS, "Drums", drums),
    ):
        if events is None:
            continue
        part_id = f"Generated{name}"
        if part_id in ids:
            raise ValueError(f"Source already uses part ID {part_id}")
        if instrument == Instrument.DRUMS:
            if 10 in used:
                raise ValueError("Drum channel 10 already in use")
            channel = 10
        else:
            channel = next((n for n in range(1, 17) if n != 10 and n not in used), None)
            if channel is None:
                raise ValueError("No free melodic channel for bass")
        ordered = tuple(sorted(events, key=lambda e: (e.bar, e.onset, e.voice)))
        part = GeneratedPart(
            part_id, f"Generated {name}", instrument, staff, channel, ordered
        )
        _validate_part(timeline, part)
        parts.append(part)
        staff += 1
    return Arrangement(timeline, tuple(parts))
