"""A separate block-chord region for Logic Pro chord analysis."""

import mido


def add_chord_track(midi, timeline):
    """Hold each written symbol across bar lines until a change or silence."""
    unit = midi.ticks_per_beat
    events = []
    held = ()
    for visit in timeline.visits:
        changes = {c.offset for c in visit.bar.changes if c.kind == "harmony"}
        for span in visit.spans:
            pitches = () if span.state.stop else span.state.harmony.pitches
            if pitches == held and span.offset not in changes:
                continue
            tick = round((visit.start + span.offset) * unit)
            if held and tick <= events[-1][0]:
                raise ValueError("Chord shorter than one MIDI tick")
            events.extend((tick, "note_off", p) for p in held)
            events.extend((tick, "note_on", p) for p in pitches)
            held = pitches
    if not events:
        return
    end = round(timeline.length * unit)
    if held and end <= events[-1][0]:
        raise ValueError("Chord shorter than one MIDI tick")
    events.extend((end, "note_off", p) for p in held)

    used = {m.channel for t in midi.tracks for m in t if hasattr(m, "channel")}
    free = sorted(set(range(16)) - used - {9})
    if not free:
        raise ValueError("No free melodic channel for Chords")
    channel = free[0]
    track = midi.add_track("Chords")
    track.append(mido.Message("program_change", channel=channel, program=0))
    previous = 0
    for tick, kind, pitch in events:
        track.append(
            mido.Message(
                kind, channel=channel, note=pitch,
                velocity=40 if kind == "note_on" else 0, time=tick - previous,
            )
        )
        previous = tick
    track.append(mido.MetaMessage("end_of_track", time=end - previous))
