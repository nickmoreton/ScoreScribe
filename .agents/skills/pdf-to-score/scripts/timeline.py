"""Shared accompaniment timing from a verified music21 score, in quarters."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from fractions import Fraction

import music21 as m21


@dataclass(frozen=True)
class Harmony:
    status: str  # chord, none, missing or unsupported
    root: str | None = None
    quality: str | None = None
    bass: str | None = None
    # The bass generator supports fewer qualities than music21 can voice.
    pitches: tuple[int, ...] = ()


@dataclass(frozen=True)
class Change:
    offset: Fraction
    kind: str
    value: None | Harmony | str | int | Fraction | bool | tuple[int, int]


@dataclass(frozen=True)
class Bar:
    index: int
    label: str
    start: Fraction
    length: Fraction
    padding_left: Fraction
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class State:
    harmony: Harmony = Harmony("missing")
    meter: tuple[int, int] | None = None
    fifths: int | None = None
    mode: str | None = None
    tempo: Fraction | None = None
    section: str | None = None
    stop: bool = False


@dataclass(frozen=True)
class Span:
    offset: Fraction
    length: Fraction
    state: State


@dataclass(frozen=True)
class Visit:
    bar: Bar
    start: Fraction
    spans: tuple[Span, ...]


@dataclass(frozen=True)
class Timeline:
    bars: tuple[Bar, ...]
    visits: tuple[Visit, ...]
    diagnostics: tuple[str, ...]

    @property
    def length(self):
        last = self.visits[-1]
        return last.start + last.bar.length


QUALITIES = {
    "major",
    "minor",
    "diminished",
    "augmented",
    "dominant-seventh",
    "major-seventh",
    "minor-seventh",
    "half-diminished-seventh",
    "diminished-seventh",
    "suspended-second",
    "suspended-fourth",
}


def _harmony(symbol):
    if isinstance(symbol, m21.harmony.NoChord):
        return Harmony("none")
    if not isinstance(symbol, m21.harmony.ChordSymbol) or not symbol.pitches:
        return Harmony("unsupported")
    root, bass = symbol.root(), symbol.bass()
    supported = (
        symbol.chordKind in QUALITIES
        and not symbol.getChordStepModifications()
        and all(p.alter in (-2, -1, 0, 1, 2) for p in (root, bass))
    )
    return Harmony(
        "chord" if supported else "unsupported",
        root.name,
        symbol.chordKind,
        bass.name,
        tuple(sorted({p.midi for p in symbol.pitches}))
        if all(p.ps == p.midi for p in symbol.pitches)
        else (),
    )


def _changes(obj):
    if isinstance(obj, m21.harmony.Harmony):
        yield "harmony", _harmony(obj)
    elif isinstance(obj, m21.meter.TimeSignature):
        yield "meter", (obj.numerator, obj.denominator)
    elif isinstance(obj, m21.key.KeySignature):
        yield "fifths", obj.sharps
        yield "mode", getattr(obj, "mode", None)
    elif isinstance(obj, m21.tempo.MetronomeMark) and obj.number is not None:
        yield "tempo", Fraction(str(obj.number)) * Fraction(obj.referent.quarterLength)
    elif isinstance(obj, m21.expressions.RehearsalMark):
        yield "section", obj.content
    elif isinstance(obj, m21.expressions.TextExpression):
        word = obj.content.strip().casefold()
        if word in ("break", "resume"):
            yield "stop", word == "break"


def _read_bar(index, measures, start):
    first = measures[0]
    label = first.measureNumberWithSuffix()
    length = Fraction(first.highestTime)
    if not length or any(bar.highestTime != length for bar in measures):
        raise ValueError(f"bar {label}: empty or inconsistent part lengths")
    events = {}
    last_sound = Fraction(0)
    for bar in measures:
        for obj in bar.recurse():
            if isinstance(obj, m21.note.NotRest) and not isinstance(
                obj, m21.harmony.Harmony
            ):
                end = Fraction(obj.getOffsetInHierarchy(bar)) + Fraction(
                    obj.quarterLength
                )
                last_sound = max(last_sound, end)
            for kind, value in _changes(obj):
                offset = Fraction(obj.getOffsetInHierarchy(bar))
                if not 0 <= offset <= length:
                    raise ValueError(f"bar {label}: {kind} outside measure at {offset}")
                key = offset, kind
                if key in events and events[key] != value:
                    if kind != "harmony":
                        raise ValueError(f"bar {label}: conflicting {kind} at {offset}")
                    value = Harmony("unsupported")
                events[key] = value
    changes = tuple(Change(t, k, events[t, k]) for t, k in sorted(events))
    return Bar(
        index, label, start, length, Fraction(first.paddingLeft), changes
    ), last_sound


def playback_route(part):
    """Expand an owned top staff, retaining only the chosen ending on each pass."""
    for index, bar in enumerate(part.getElementsByClass(m21.stream.Measure)):
        bar.editorial.sourceIndex = index

    # With a D.S./D.C., music21 can expand the backward repeats but walk
    # straight through consecutive alternative endings on the final pass.
    # At such a junction the later ending replaces the whole preceding one.
    endings = {}
    for bracket in part.recurse().getElementsByClass(m21.spanner.RepeatBracket):
        if bracket.numberRange and len(bracket):
            first = bracket.getFirst().editorial.sourceIndex
            last = bracket.getLast().editorial.sourceIndex
            endings[first] = (list(range(first, last + 1)), bracket.numberRange)

    route = []
    previous = None
    for bar in part.expandRepeats().getElementsByClass(m21.stream.Measure):
        index = bar.editorial.sourceIndex
        if index in endings:
            current, numbers = endings[index]
            if previous:
                prior, passes = previous
                if (
                    prior[-1] + 1 == index
                    and max(passes) < min(numbers)
                    and route[-len(prior) :] == prior
                ):
                    del route[-len(prior) :]
            previous = current, numbers
        route.append(index)
    return route


def build_timeline(score: m21.stream.Score) -> Timeline:
    """Follow the first part's navigation. Never tag or expand the caller's score."""
    parts = list(deepcopy(score).parts)
    rows = [list(p.getElementsByClass(m21.stream.Measure)) for p in parts]
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("Expected aligned, non-empty parts")
    bars, ends, contexts = [], [], []
    context = State()
    written = Fraction(0)
    for index, measures in enumerate(zip(*rows)):
        bar, end = _read_bar(index, measures, written)
        # Meter, key and directions belong to their written location.
        # Harmony alone carries from the last performed visit.
        contexts.append(context)
        for change in bar.changes:
            if change.kind != "harmony":
                context = replace(context, **{change.kind: change.value})
        bars.append(bar)
        ends.append(end)
        written += bar.length

    route = playback_route(parts[0])
    if not route:
        raise ValueError("Empty playback route")
    # Only trailing silence across all parts is an implicit full-band stop.
    final = next((i for i in reversed(range(len(route))) if ends[route[i]]), None)
    visits, diagnostics = [], []
    state = State()
    played = Fraction(0)
    for i, index in enumerate(route):
        bar = bars[index]
        state = replace(contexts[index], harmony=state.harmony)
        updates = defaultdict(dict)
        for change in bar.changes:
            updates[change.offset][change.kind] = change.value
        tail = bar.length
        if final is None or i > final:
            tail = Fraction(0)
        elif i == final:
            tail = ends[index]
        spans = []
        points = sorted(set(updates) | {Fraction(0), tail, bar.length})
        for j, offset in enumerate(points):
            changes = updates[offset]
            state = replace(state, **changes)
            if offset == bar.length:
                continue
            if state.meter is None:
                raise ValueError(f"bar {bar.label}: missing meter")
            active = replace(state, stop=True) if offset >= tail else state
            spans.append(Span(offset, points[j + 1] - offset, active))
            status = state.harmony.status
            if (
                not active.stop
                and status in ("missing", "unsupported")
                and (not offset or "harmony" in changes or "stop" in changes)
            ):
                beat = 1 + (bar.padding_left + offset) * state.meter[1] / 4
                diagnostics.append(f"bar {bar.label} beat {beat}: {status} harmony")
        visits.append(Visit(bar, played, tuple(spans)))
        played += bar.length
    return Timeline(tuple(bars), tuple(visits), tuple(dict.fromkeys(diagnostics)))
