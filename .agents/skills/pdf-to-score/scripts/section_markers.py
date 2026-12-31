"""Name MIDI sections on the expanded playback timeline."""

import re
from fractions import Fraction

import mido
from music21 import expressions

HEADING = re.compile(
    r"(?:(?:first|second|third|final|last) +)?"
    r"(?:intro(?:duction)?|verse|pre[- ]?chorus|chorus|refrain|bridge|interlude|"
    r"instrumental|solo|breakdown|outro|ending|coda|tag|theme|section|reprise)"
    r"(?: +(?:[A-Z]|[0-9]+|[IVX]+|reprise))*",
    re.IGNORECASE,
)
BAR = re.compile(
    r"(?:(?:daw|score) *)?(?:bars?|measures?|m{1,2}\.?)? *#? *[0-9]+.*", re.IGNORECASE
)


def printed_sections(played):
    """Prefer named directions over rehearsal letters duplicated across staves."""
    sections = {}
    marks = (expressions.RehearsalMark, expressions.TextExpression)
    for obj in played.recurse().getElementsByClass(marks):
        name = " ".join(str(obj.content or "").split()).strip(" :.")
        if not name or BAR.fullmatch(name):
            continue
        at = obj.getOffsetInHierarchy(played)
        if HEADING.fullmatch(name):
            sections[at] = name
        elif isinstance(obj, expressions.RehearsalMark):
            sections.setdefault(at, f"Section {name}" if len(name) == 1 else name)
    return (sections or {0: "Start"}).items()


def add_sections(midi, entries):
    """Merge one marker per section without changing conductor or note timing."""
    # A tempo track can finish well before the final notes.
    end = max(sum(msg.time for msg in track) for track in midi.tracks)
    markers = {}
    for quarter, name in entries:
        position = Fraction(quarter)
        tick = round(position * midi.ticks_per_beat)
        name = name.strip()
        if position < 0 or tick >= end or tick in markers:
            raise ValueError(f"Invalid or duplicate section position: {quarter}")
        if not name or BAR.fullmatch(name):
            raise ValueError(f"Expected a section name, got {name!r}")
        # music21 writes UTF-8 bytes, which mido reads and saves as Latin-1.
        markers[tick] = name.encode("utf-8").decode("latin1")
    track = mido.MidiTrack()
    previous = 0
    for tick, name in sorted(markers.items()):
        track.append(mido.MetaMessage("marker", text=name, time=tick - previous))
        previous = tick
    midi.tracks[0] = mido.merge_tracks([midi.tracks[0], track])
