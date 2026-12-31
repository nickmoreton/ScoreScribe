"""One written drum groove driven by the shared accompaniment timeline."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from arrangement import Event, Hit
from timeline import Bar, Timeline, Visit


@dataclass(frozen=True)
class DrumLine:
    events: tuple[Event, ...]
    diagnostics: tuple[str, ...]


# Each character is one closed hi-hat subdivision. K and S add an accent.
_PATTERNS = {
    (2, 2): "K.S.",
    (2, 4): "K.S.",
    (3, 4): "K.S.S.",
    (4, 4): "K.S.K.S.",
    (6, 8): "K..S..",
    (9, 8): "K..S..S..",
    (12, 8): "K..S..K..S..",
}


def _sections(bar: Bar):
    return {c.offset for c in bar.changes if c.kind == "section"}


def _bar_events(
    bar: Bar, visits: list[Visit], fill_at_end: bool, diagnostics: list[str]
):
    def silence(reason):
        diagnostics.append(f"bar {bar.label}: {reason}")
        return (Event(bar.index, Fraction(0), bar.length),)

    if not visits:
        return silence("not visited in playback")
    meters = {s.state.meter for v in visits for s in v.spans}
    if len(meters) != 1:
        return silence("meter changes within bar")
    meter = meters.pop()
    pattern = _PATTERNS.get(meter)
    if pattern is None:
        return silence(f"unsupported meter {meter[0]}/{meter[1]}")

    step = Fraction(4 * meter[0], meter[1] * len(pattern))
    accents = {}
    for i, symbol in enumerate(pattern):
        offset = i * step - bar.padding_left
        if 0 <= offset < bar.length:
            accents[offset] = symbol
    sections = _sections(bar)
    if fill_at_end:
        sections.add(bar.length)
    for boundary in sections:
        if accents.get(boundary - step) == ".":
            accents[boundary - step] = "S"

    # A written hit must be playable on every visit. Split at stop boundaries
    # so even a fractional final rest cuts off the preceding hit exactly.
    points = {Fraction(0), bar.length, *accents}
    for visit in visits:
        for previous, current in pairwise(visit.spans):
            if current.state.stop != previous.state.stop:
                points.add(current.offset)

    events = []
    conflict = False
    for start, end in pairwise(sorted(points)):
        stops = {
            next(
                s.state.stop
                for s in visit.spans
                if s.offset <= start < s.offset + s.length
            )
            for visit in visits
        }
        if len(stops) > 1 and not conflict:
            diagnostics.append(
                f"bar {bar.label} at {start}: conflicting stops across visits"
            )
        conflict = len(stops) > 1
        hits = ()
        if start in accents and not any(stops):
            symbol = accents[start]
            hits = (Hit.HI_HAT,)
            if symbol != ".":
                hits = (Hit.KICK if symbol == "K" else Hit.SNARE, Hit.HI_HAT)
        if not hits and events and events[-1].rest:
            start = events.pop().onset
        events.append(Event(bar.index, start, end - start, hits=hits))
    return events


def generate_drums(timeline: Timeline) -> DrumLine:
    """Return one set of written kit events for drums alone or with bass."""
    visits = defaultdict(list)
    fills = defaultdict(list)
    for i, visit in enumerate(timeline.visits):
        index = visit.bar.index
        visits[index].append(visit)
        fills[index].append(
            i + 1 < len(timeline.visits) and 0 in _sections(timeline.visits[i + 1].bar)
        )
    events, diagnostics = [], []
    for bar in timeline.bars:
        events.extend(
            _bar_events(bar, visits[bar.index], all(fills[bar.index]), diagnostics)
        )
    return DrumLine(tuple(events), tuple(diagnostics))
