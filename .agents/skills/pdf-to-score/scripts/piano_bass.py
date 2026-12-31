"""Select one bass line from the verified piano staff in written time."""

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import groupby, pairwise
from statistics import median

import music21 as m21
from arrangement import Event


@dataclass(frozen=True)
class Attack:
    event: Event
    chord: bool
    voice: str


def _attacks(measure, bar, warnings, previous_voice):
    notes = []
    for obj in measure.recurse().notes:
        if isinstance(obj, m21.harmony.Harmony) or not obj.quarterLength:
            continue
        chord = isinstance(obj, m21.chord.Chord)
        note = min(obj.notes, key=lambda n: n.pitch.midi) if chord else obj
        if not isinstance(note, m21.note.Note):
            continue
        tie = note.tie.type if note.tie else None
        event = Event(
            bar.index,
            Fraction(obj.getOffsetInHierarchy(measure)),
            Fraction(obj.quarterLength),
            pitch=note.pitch.midi,
            tie_in=tie in ("stop", "continue"),
            tie_out=tie in ("start", "continue"),
        )
        voice = obj.activeSite
        voice_id = str(voice.id) if isinstance(voice, m21.stream.Voice) else ""
        notes.append(Attack(event, chord, voice_id))

    # A separate lower voice keeps its own rests even when the upper voice moves.
    voices = {}
    for a in notes:
        voices.setdefault(a.voice, []).append(a.event.pitch)
    # A voice with a full measure of rests contributes no attacks.
    if (
        previous_voice
        and previous_voice not in voices
        and any(str(v.id) == previous_voice for v in measure.voices)
    ):
        return [], previous_voice
    if len(voices) > 1:
        low = min(voices, key=lambda v: (median(voices[v]), min(voices[v])))
        if any(min(ps) <= max(voices[low]) for v, ps in voices.items() if v != low):
            warnings.append(
                f"bar {bar.label}: overlapping registers, followed voice {low}"
            )
        notes = [a for a in notes if a.voice == low]
        previous_voice = low
    return sorted(notes, key=lambda a: (a.event.onset, a.event.pitch)), previous_voice


def _broken_chord(cell):
    """Allow a third above the anchor if the figure also reaches a fifth."""
    intervals = [n.event.pitch - cell[0].event.pitch for n in cell[1:]]
    return min(intervals) >= 5 or (min(intervals) >= 3 and max(intervals) >= 7)


def _anchors(notes, bars, warnings):
    """Recognize recurring low-high figures without filtering stepwise runs."""
    skip = set()
    for i, a in enumerate(notes):
        if i in skip or a.event.tie_in or a.event.tie_out:
            continue
        # A repeated rhythmic cell with a leap up and a return to the low
        # register is stronger evidence than a single isolated large leap.
        for size in (2, 3, 4, 6, 8):
            if i + 2 * size > len(notes):
                break
            pair = notes[i : i + 2 * size]
            if any(n.event.tie_in or n.event.tie_out for n in pair):
                continue
            if any(
                bars[x.event.bar].start + x.event.onset + x.event.duration
                != bars[y.event.bar].start + y.event.onset
                for x, y in pairwise(pair)
            ):
                continue
            first, second = pair[:size], pair[size:]

            # A low pickup can resemble an anchor. Never discard the next
            # bar's downbeat as an upper tone of the preceding figure.
            if any(cell[0].event.bar != cell[-1].event.bar for cell in (first, second)):
                continue
            if not (_broken_chord(first) and _broken_chord(second)):
                continue
            if first[-1].event.pitch - second[0].event.pitch < 3:
                continue
            if any(
                x.event.duration != y.event.duration
                or x.chord != y.chord
                or abs(x.event.pitch - y.event.pitch) > 7
                for x, y in zip(first, second)
            ):
                continue
            for start in (i, i + size):
                skip.update(range(start + 1, start + size))
                if not all(n.chord for n in notes[start + 1 : start + size]):
                    label = bars[notes[start].event.bar].label
                    warnings.append(
                        f"bar {label}: kept low anchors of a repeated figure, check for a bass run"
                    )
            break

    for i, a in enumerate(notes):
        if i in skip:
            continue
        event = a.event
        if a.chord and not (event.tie_in or event.tie_out):
            adjacent = [
                j
                for j in (i - 1, i + 1)
                if 0 <= j < len(notes)
                and not notes[j].chord
                and notes[j].event.bar == event.bar
            ]
            if any(event.pitch >= notes[j].event.pitch + 5 for j in adjacent):
                warnings.append(
                    f"bar {bars[event.bar].label}: skipped a higher chord, check the bass rest"
                )
                continue
        yield event


def _register(phrase):
    """Keep the preferred shift for the whole phrase whenever possible."""
    low = min(e.pitch for e in phrase)
    high = max(e.pitch for e in phrase)
    shift = -12
    while low + shift < 28:
        shift += 12
    while high + shift > 67 and low + shift >= 40:
        shift -= 12
    for event in phrase:
        while event.pitch + shift < 28:
            shift += 12
        while event.pitch + shift > 67:
            shift -= 12
        yield replace(event, pitch=event.pitch + shift)


def _phrases(events, bars):
    phrase = []
    end = None
    for e in events:
        start = bars[e.bar].start + e.onset
        if phrase and start - end >= 2:
            yield from _register(phrase)
            phrase = []
        phrase.append(e)
        end = start + e.duration
    if phrase:
        yield from _register(phrase)


def _audible(event, visits, bar, warnings):
    start, end = event.onset, event.onset + event.duration
    if not visits:
        warnings.append(f"bar {bar.label}: not visited in playback")
        return
    stops = [
        (s.offset, s.offset + s.length)
        for v in visits
        for s in v.spans
        if s.state.stop or s.state.harmony.status == "none"
    ]
    for left, right in sorted(set(stops)):
        if right <= start or left >= end:
            continue
        if len(visits) > 1 and any(
            not s.state.stop
            and s.state.harmony.status != "none"
            and s.offset < min(end, right)
            and s.offset + s.length > max(start, left)
            for v in visits
            for s in v.spans
        ):
            warnings.append(
                f"bar {bar.label}: conflicting silence across visits, used rest"
            )
        if left > start:
            yield replace(
                event,
                onset=start,
                duration=left - start,
                tie_out=False,
                tie_in=event.tie_in and start == event.onset,
            )
        start = max(start, right)
    if start < end:
        yield replace(
            event,
            onset=start,
            duration=end - start,
            tie_in=event.tie_in and start == event.onset,
        )


def piano_events(staff, timeline, visits, warnings):
    bars = timeline.bars
    measures = staff.getElementsByClass(m21.stream.Measure)
    notes = []
    voice = None
    for bar, measure in zip(bars, measures, strict=True):
        attacks, voice = _attacks(measure, bar, warnings, voice)
        notes.extend(attacks)
    selected = _anchors(notes, bars, warnings)
    sounding = (
        piece
        for e in selected
        for piece in _audible(e, visits[e.bar], bars[e.bar], warnings)
    )
    groups = {
        i: list(g) for i, g in groupby(_phrases(sounding, bars), key=lambda e: e.bar)
    }
    result = []
    for bar in bars:
        cursor = Fraction(0)
        for e in groups.get(bar.index, []):
            if e.onset < cursor:
                warnings.append(
                    f"bar {bar.label}: kept the sustained bass through an overlapping attack"
                )
                continue
            if e.onset > cursor:
                result.append(Event(bar.index, cursor, e.onset - cursor))
            result.append(e)
            cursor = e.onset + e.duration
        if cursor < bar.length:
            result.append(Event(bar.index, cursor, bar.length - cursor))

    # Filtering or a playback jump can remove one end of a written tie.
    route = [v.bar.index for v in timeline.visits]
    jumps = {i for i, j in zip(route, route[1:] + [None]) if j != i + 1}
    entries = {j for i, j in zip([None] + route, route) if i != j - 1}
    for i, e in enumerate(result):
        if e.tie_out:
            nxt = result[i + 1] if i + 1 < len(result) else None
            if (
                not nxt
                or not nxt.tie_in
                or nxt.pitch != e.pitch
                or (nxt.bar != e.bar and (e.bar in jumps or nxt.bar in entries))
            ):
                result[i] = replace(e, tie_out=False)
                warnings.append(
                    f"bar {bars[e.bar].label}: interrupted bass tie, check playback"
                )
        if e.tie_in and (not i or not result[i - 1].tie_out):
            result[i] = replace(result[i], tie_in=False)
    return tuple(result)
