"""Replay cached validation predictions, then score each proposed correction in isolation.

Run on a compute node. Reads only the two validation quartets through realguard. The
reference XML is opened after the proposals are made, never passed to the editor.
No project is written. Each part-bar is considered once on the unedited reading.
For paired comparisons, run with --export-only and the old package first. Use
a fresh, private scratch location, then pass that folder to --previous with the
new package. Only predictions and their queue positions go there. Never copy a reference score.
"""

import argparse
import json
import os
import sys
from collections import Counter
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import formats
from scorista.assemble import assemble_page
from scorista.checks import flags
from scorista.edits import operations, store
from scorista.edits.document import Snapshot
from scorista.edits.replay import Assemblies
from scorista.eval import compare_musicxml
from scorista.export import musicxml
from scorista.pipeline.staves import ink_mask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline_check"))
from flag_study import aligned  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "score"))
from checks import xsd_problems  # noqa: E402


def snapshot(folder, page, pages):
    layout, symbols = (
        formats.load(realguard.pinned(folder / f"{n}.json")) for n in ("layout", "symbols")
    )
    events = assemble_page(layout, symbols)
    findings = flags(layout, symbols, events)
    inputs = {
        "0001": dict(
            layout=layout, symbols=symbols, events=events, text=None, flags={"flags": findings}
        )
    }

    @cache
    def pixels(_pid):
        image = realguard.read_real(page.full, pages, lambda f: Image.open(f).convert("L"))
        return image, ink_mask(np.asarray(image))

    log = dict(
        revision=0,
        settings={"instrument_rows": "ask"},
        transactions=[],
        undone=[],
        receipts=[],
        cursor=None,
    )
    return Snapshot(None, "Validation", log, inputs, inputs, Assemblies(), pixels, lambda *_: None)


def candidates(view):
    # The beta has no proposals. This import stays local so its export can also be measured.
    from scorista.edits.suggestions import suggestions

    for (part, bar), cells in view.cells_by_bar.items():
        if not any(c["reasons"] for c in cells):
            continue
        for option in suggestions(view, cells):
            body = dict(request="probe", base_revision=0, label=option["label"], ops=option["ops"])
            operations.validate("commands", body)
            changed, _, result = store.plan(view, "commands", body)
            if not result["transaction"]:
                raise ValueError(f"{part} bar {bar}: proposal had no effect")
            yield part, bar, option, musicxml(changed.stitched())


def review_queue(view):
    """Output coordinates only. These can be saved before any reference is opened."""
    order = {p["id"]: i for i, p in enumerate(view.parts)}
    return {
        (order[part], bar)
        for (part, bar), cells in view.cells_by_bar.items()
        if any(c["reasons"] for c in cells)
    }


def errors(reference, output):
    """The exported part-bars with note errors. A missing bar has no cell to flag."""
    count = 0
    located = set()
    for _, pg, i, j, result in aligned(reference, output):
        if i is None or result is not None and result.exact_notes:
            continue
        count += 1
        if pg is not None and j is not None:
            located.add((pg, j))
    return count, located


def newly_inexact(report):
    """Previously note-and-signature-exact bars which have a sign difference."""
    legacy = {(m["part"], m["bar"]) for m in report["mismatches"]}
    return {(m["part"], m["bar"]) for m in report["notation"]["mismatches"]} - legacy


def measure(data, predictions, previous=None, export_only=None):
    pages = realguard.manifest(data)
    if export_only:
        realguard.pinned(export_only).mkdir(mode=0o700)
    counts, trials = Counter(), []
    for key, page in sorted(pages.items()):
        if page.xml is None:
            continue
        name = f"{page.work}_p{page.page:03d}"
        view = snapshot(predictions / name, page, pages)
        original = musicxml(view.stitched())
        counts["pages"] += 1
        counts["cells"] += len(view.cells)
        counts["in_queue"] += sum(bool(c["reasons"]) for c in view.cells)
        if issues := xsd_problems(original):
            raise ValueError(f"{name} produced invalid MusicXML: {issues[:3]}")
        counts["valid_xml_pages"] += 1
        queued = review_queue(view)
        proposed = [] if export_only else list(candidates(view))
        reference = realguard.read_real(page.xml, pages, lambda p: Path(p).read_bytes())
        wrong, places = errors(reference, original)
        counts["wrong_notes"] += wrong
        counts["in_queue_wrong_notes"] += len(places & queued)
        if export_only:
            (export_only / f"{name}.musicxml").write_text(original)
            (export_only / f"{name}.queue.json").write_text(json.dumps(sorted(queued)))
            continue
        before = compare_musicxml(reference, original)
        if previous:
            prev = realguard.pinned(previous / f"{name}.musicxml").read_text()
            old = compare_musicxml(reference, prev)
            diff = compare_musicxml(prev, original)
            counts["previous_exact_with_notation"] += old["notation"]["exact_bars"]
            counts["previous_exact"] += old["bars"]["exact"]
            counts["previous_exact_notes"] += old["bars"]["exact_notes"]
            counts["previous_tremolo"] += old["notation"]["tremolo"]["got"]
            counts["previous_fermata"] += old["notation"]["fermata"]["got"]
            counts["identical_xml_pages"] += prev == original
            counts["unchanged_notes_pages"] += (
                diff["bars"]["exact_notes"] == diff["bars"]["expected"] == diff["bars"]["got"]
                and not diff["bars"]["moved"]
            )
            counts["unchanged_legacy_pages"] += not diff["differences"]
            if not diff["differences"]:
                old_queue = realguard.pinned(previous / f"{name}.queue.json")
                prior = {tuple(c) for c in json.loads(old_queue.read_text())}
                counts["additional_errors_flagged"] += len((queued - prior) & places)
                counts["errors_no_longer_flagged"] += len((prior - queued) & places)
                counts["bars_regaining_signs"] += len(newly_inexact(old) - newly_inexact(before))
                counts["bars_losing_sign_agreement"] += len(
                    newly_inexact(before) - newly_inexact(old)
                )
            change = before["notation"]["exact_bars"] - old["notation"]["exact_bars"]
            counts["more_sign_exact_pages"] += change > 0
            counts["fewer_sign_exact_pages"] += change < 0
        counts["bars"] += before["bars"]["expected"]
        counts["exact"] += before["bars"]["exact"]
        counts["exact_notes"] += before["bars"]["exact_notes"]
        counts["exact_with_notation"] += before["notation"]["exact_bars"]
        for field in ("expected", "got", "found"):
            counts[f"notes_{field}"] += before["notes"][field]
            for kind in ("tremolo", "fermata"):
                counts[f"{kind}_{field}"] += before["notation"][kind][field]
        for part, bar, option, edited in proposed:
            if issues := xsd_problems(edited):
                raise ValueError(f"{name} has invalid MusicXML after correction: {issues[:3]}")
            after = compare_musicxml(reference, edited)
            delta = after["bars"]["exact_notes"] - before["bars"]["exact_notes"]
            notes = after["notes"]["found"] - before["notes"]["found"]
            counts["proposals"] += 1
            counts["more_note_exact"] += delta > 0
            counts["fewer_note_exact"] += delta < 0
            counts["more_notes_matched"] += notes > 0
            counts["fewer_notes_matched"] += notes < 0
            trials.append(
                dict(
                    work=key[0],
                    page=key[1],
                    part=part,
                    bar=bar,
                    suggestion=option["label"],
                    delta_note_exact=delta,
                    delta_notes_found=notes,
                )
            )
    return dict(counts=counts, trials=trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="Cached per-page layout and symbol folders")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--previous", type=Path, help="Compare the same pages with earlier exports")
    mode.add_argument("--export-only", type=Path, help="Write predictions to a new scratch folder")
    args = parser.parse_args()
    data = Path(os.environ["SCORISTA_DATA"])
    print(json.dumps(measure(data, args.predictions, args.previous, args.export_only), indent=2))
