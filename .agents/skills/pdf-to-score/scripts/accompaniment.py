"""Opt-in arrangement delivery for the verified PDF transcription."""

from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory

import score
from arrangement import SourcePart, arrange
from arrangement_midi import export_arrangement_midi
from arrangement_xml import export_arrangement
from bass import generate_bass
from drums import generate_drums
from timeline import build_timeline


def _inventory(root):
    sources = []
    existing = set()
    piano = None
    staff_index = 0
    for entry, part in zip(
        root.findall("part-list/score-part"), root.findall("part"), strict=True
    ):
        names = {
            " ".join(name.casefold().split())
            for name in entry.xpath(
                "part-name/text() | score-instrument/instrument-name/text()"
            )
        }
        programs = {int(n) for n in entry.xpath("midi-instrument/midi-program/text()")}
        if names & {
            "bass",
            "generated bass",
            "bass guitar",
            "electric bass",
            "acoustic bass",
            "double bass",
            "contrabass",
            "upright bass",
        } or programs & {*range(33, 41), 44}:
            existing.add("bass")
        if names & {
            "drums",
            "generated drums",
            "drum kit",
            "drumkit",
            "drum set",
            "drumset",
        }:
            existing.add("drums")
        channels = tuple(
            int(c) for c in entry.xpath("midi-instrument/midi-channel/text()")
        )
        staves = max(
            (int(n) for n in part.xpath("measure/attributes/staves/text()")), default=1
        )
        # music21 splits a MusicXML piano part into one PartStaff per staff.
        if piano is None and (
            any("piano" in n or n.strip(". ") == "pno" for n in names)
            or programs.intersection(range(1, 7))
        ):
            piano = staff_index + min(staves, 2) - 1
        staff_index += staves
        sources.append(SourcePart(entry.get("id"), staves, channels))
    return tuple(sources), existing, piano


def _targets(source, parts):
    title = source.stem.removesuffix(" - From PDF")
    names = " and ".join(p.label.removeprefix("Generated ") for p in parts)
    for number in count(1):
        suffix = "" if number == 1 else f" ({number})"
        stem = f"{title} - With {names}{suffix}"
        paths = {
            fmt: source.with_name(stem + ext)
            for fmt, ext in (("musicxml", ".musicxml"), ("midi", ".mid"))
        }
        if not any(p.exists() or p.is_symlink() for p in paths.values()):
            return paths


def deliver(source, verified, selection, quarters, output_format, sections=None):
    sources, existing, piano = _inventory(score.validate_xml(source))
    requested = {"bass", "drums"} if selection == "both" else {selection}
    for name in sorted(existing & requested):
        print(f"Skipped {name}: already present in source")
    requested -= existing
    if not requested:
        return
    timeline = build_timeline(verified)
    score.require(
        timeline.length == quarters,
        f"Expected {quarters} quarters, arrangement has {timeline.length}",
    )
    lines = {}
    for name, generator in (("bass", generate_bass), ("drums", generate_drums)):
        if name in requested:
            if name == "bass" and piano is not None:
                line = generator(timeline, verified.parts[piano])
            else:
                line = generator(timeline)
            lines[name] = line.events
            for warning in line.diagnostics:
                print(f"{name}: {warning}")
    plan = arrange(timeline, sources, **lines)
    targets = _targets(source, plan.parts)
    # Finish every requested export before publishing any arrangement file.
    with TemporaryDirectory(dir=source.parent) as folder:
        staged = {}
        for fmt, target in targets.items():
            if output_format not in ("both", fmt):
                continue
            path = Path(folder) / target.name
            if fmt == "musicxml":
                export_arrangement(source, path, plan)
            else:
                export_arrangement_midi(verified, path, plan, sections)
            staged[target] = path
        for target, path in staged.items():
            with target.open("xb") as out:
                out.write(path.read_bytes())
    print(
        "Arrangement:",
        ", ".join(p.label for p in plan.parts),
        f"({timeline.length} quarters)",
    )
    for target in staged:
        print(target)
