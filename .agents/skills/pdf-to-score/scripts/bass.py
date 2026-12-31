"""Generate a single written electric bass part from the verified timeline."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from arrangement import Event
from music21.pitch import Pitch
from piano_bass import piano_events
from timeline import Bar, State, Timeline, Visit


@dataclass(frozen=True)
class BassLine:
    events: tuple[Event, ...]
    diagnostics: tuple[str, ...]


def _pulse(meter):
    # Simple duple, triple and quadruple time, plus compound eighth meters.
    beats, unit = meter
    if meter in ((2, 2), (2, 4), (3, 4), (4, 4)):
        return Fraction(4, unit) * (2 if beats == 4 else 1)
    if unit == 8 and beats in (6, 9, 12):
        return Fraction(3, 2)
    return None


def _pitch(state: State) -> int | None:
    chord = state.harmony
    if state.stop or chord.status != "chord":
        return None
    # Fixed register keeps a repeated bar independent of its approach.
    name = chord.bass or chord.root
    return 28 + (Pitch(name).pitchClass - 28) % 12


def _bar_events(bar: Bar, visits: list[Visit], diagnostics: list[str]):
    def silence(reason):
        diagnostics.append(f"bar {bar.label}: {reason}")
        return (Event(bar.index, Fraction(0), bar.length),)

    if not visits:
        return silence("not visited in playback")
    meters = {s.state.meter for v in visits for s in v.spans}
    if len(meters) != 1:
        return silence("meter changes within bar")
    meter = meters.pop()
    pulse = _pulse(meter)
    if pulse is None:
        return silence(f"unsupported meter {meter[0]}/{meter[1]}")

    # The pickup occupies the end of a full bar. A chord change interrupts
    # the pulse without moving the next strong beat.
    points = {Fraction(0), bar.length}
    beat = (-bar.padding_left) % pulse
    while beat < bar.length:
        points.add(beat)
        beat += pulse
    points.update(c.offset for c in bar.changes if c.kind == "harmony")
    for visit in visits:
        for previous, current in pairwise(visit.spans):
            if current.state.stop != previous.state.stop:
                points.add(current.offset)

    events = []
    for start, end in pairwise(sorted(points)):
        pitches = {
            _pitch(
                next(
                    s.state
                    for s in visit.spans
                    if s.offset <= start < s.offset + s.length
                )
            )
            for visit in visits
        }
        if len(pitches) > 1:
            number = 1 + (bar.padding_left + start) * meter[1] / 4
            diagnostics.append(
                f"bar {bar.label} beat {number}: conflicting bass across visits"
            )
            pitch = None
        else:
            pitch = pitches.pop()
        if pitch is None and events and events[-1].rest:
            start = events.pop().onset
        events.append(Event(bar.index, start, end - start, pitch=pitch))
    return events


def generate_bass(timeline: Timeline, piano_staff=None) -> BassLine:
    """Return written events for arrange(bass=...) and any skipped passages."""
    visits = defaultdict(list)
    for visit in timeline.visits:
        visits[visit.bar.index].append(visit)
    if piano_staff is not None:
        warnings = []
        notes = piano_events(piano_staff, timeline, visits, warnings)
        return BassLine(notes, tuple(dict.fromkeys(warnings)))
    diagnostics = list(timeline.diagnostics)
    events = []
    for bar in timeline.bars:
        events.extend(_bar_events(bar, visits[bar.index], diagnostics))
    return BassLine(tuple(events), tuple(diagnostics))
