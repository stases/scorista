"""One-cell counterfactuals, with the baseline MusicXML reference alignment held fixed."""

from __future__ import annotations

import argparse
import json
import os
import random
from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
from measure import MODELS, gray_image, name, realguard, run_folder, sample_ms
from rhythm import apply_durations, suggest

from scorista import infer
from scorista.assemble import assemble_page
from scorista.eval import musicxml as mx
from scorista.export import musicxml
from scorista.formats.geometry import LayoutIndex
from scorista.formats.validate import sort_marks
from scorista.pipeline.layout import all_ids
from scorista.pipeline.marks import open_sides
from scorista.pipeline.read import read_staves
from scorista.pipeline.staves import ink_mask
from scorista.reader import predict as rp
from scorista.stitch.build import Page, _Builder


def export_page(stages):
    builder = _Builder([Page(0, *stages)], "document")
    score = builder.run()
    # Use the stitcher's actual cell -> part and measure assignment, including split systems.
    layout = stages[0]
    addresses = {}
    for c in layout["cells"]:
        j, count = builder.cell_bar[(0, c["id"])]
        row = builder.staff_part[(0, c["staff"])]
        pid = builder.score_part[row]
        addresses[c["id"]] = (pid, j, count)
    return mx.parse(musicxml(score)), addresses


def aligned_cells(reference, baseline, addresses):
    pairs = mx._pair_parts(reference, baseline, [])
    alignment = mx.align(
        mx._columns(reference, [p for p, _ in pairs]), mx._columns(baseline, [q for _, q in pairs])
    )
    cells = defaultdict(list)
    for cid, (pid, j, count) in addresses.items():
        if count == 1:
            cells[pid, j].append(cid)
    rows = []
    for i, j in alignment:
        if i is None or j is None:
            continue
        for p, q in pairs:
            a = reference["parts"][p]
            b = baseline["parts"][q]
            targets = cells[b["id"], j]
            if len(targets) != 1 or i >= len(a["bars"]) or j >= len(b["bars"]):
                continue
            ok = mx._compare_bar(a["bars"][i], b["bars"][j], i == j == 0).exact
            rows.append(dict(cid=targets[0], p=p, q=q, i=i, j=j, ok=ok))
    return rows


class StripReader:
    def __init__(self, models, threshold, span=None):
        self.models, self.threshold, self.span = models, threshold, span

    def read(self, image, staves):
        if self.span:
            (staff,) = staves
            # Keep original line samples and staff scale. Only the horizontal extent changes.
            staves = [
                replace(staff, x0=max(staff.x0, self.span[0]), x1=min(staff.x1, self.span[1]))
            ]
        return rp.read_page(
            image, staves, self.models.detect_windows, self.models.reader_classes, self.threshold
        )


def cell_proposal(symbols, fresh, cid, idx, sid):
    keep = [m for m in symbols["marks"] if m["cell"] != cid]
    new = [dict(m) for m in fresh if m["cell"] == cid]
    # Cropping removes the rest of the staff from the open-curve heuristic. Supply its heads
    # again. Keep other cells, including their curves, byte-for-byte unchanged.
    heads = [m for m in keep if m["staff"] == sid and m["cls"].startswith("notehead.")]
    for m in new:
        m["open"] = []
    open_sides(heads + new, idx)
    return sort_marks({**symbols, "marks": keep + new})


def signature(marks):
    return sorted(
        json.dumps({k: v for k, v in m.items() if k != "id"}, sort_keys=True) for m in marks
    )


def weak_options(fresh, cid):
    """Individually selectable extra detections, in descending score order."""
    return sorted(
        (m for m in fresh if m["cell"] == cid and m["score"] < 0.1),
        key=lambda m: (-m["score"], m["box"], m["cls"]),
    )


def correct(row, reference, parsed, addresses, new_addresses):
    cid, i = row["cid"], row["i"]
    pid, j, _ = new_addresses[cid]
    found = next((p for p in parsed["parts"] if p["id"] == pid), None)
    a = reference["parts"][row["p"]]["bars"][i]
    return bool(
        new_addresses[cid] == addresses[cid]
        and found
        and j < len(found["bars"])
        and mx._compare_bar(a, found["bars"][j], i == j == 0).exact
    )


def duration_trials(stages, addresses, pool, reference):
    layout, events, _, symbols = stages
    confidence = {m["id"]: m["score"] for m in symbols["marks"]}
    entries = {e["cell"]: e for e in events["cells"]}
    by_cell = {r["cid"]: r for r in pool}
    rows, meters = [], {}
    for cid in sorted(addresses, key=lambda c: addresses[c][:2]):
        pid, j, count = addresses[cid]
        entry = entries[cid]
        for sign in entry["signs"]:
            if sign["kind"] == "time":
                v = sign["value"]
                meters[pid] = Fraction(v["beats"], v["beat_type"]) if sign["onset"] == "0" else None
        if cid not in by_cell or count != 1 or not meters.get(pid):
            continue
        ms, options = sample_ms(suggest, entry, meters[pid], confidence)
        if not options:
            continue
        override = {**entry, "events": apply_durations(entry["events"], options[0])}
        changed = {**events, "cells": [override if e is entry else e for e in events["cells"]]}
        parsed, new_addresses = export_page((layout, changed, None, symbols))
        row = by_cell[cid]
        rows.append(
            dict(
                cid=cid,
                before=row["ok"],
                after=correct(row, reference, parsed, addresses, new_addresses),
                ms=ms,
                candidates=len(options),
                edits=len(options[0]),
            )
        )
    return rows


def one_page(image, reference, stages, models, seed, individual=False):
    layout, _, _, symbols = stages
    baseline, addresses = export_page(stages)
    pool = aligned_cells(reference, baseline, addresses)
    rng = random.Random(seed)
    selected = []
    for ok in (False, True):
        group = [r for r in pool if r["ok"] == ok]
        selected += rng.sample(group, min(4, len(group)))
    idx = LayoutIndex(layout)
    used = all_ids(layout) | {m["id"] for m in symbols["marks"]}
    ink = ink_mask(np.asarray(image))
    rows = []
    cache = {}
    for row in selected:
        cid = row["cid"]
        sid = idx.cells[cid]["staff"]
        original = signature([m for m in symbols["marks"] if m["cell"] == cid])
        x0, x1 = idx.cell_x_range(cid)
        ctx = 4 * idx.staves[sid]["staff_space"]
        methods = (
            ("staff", 0.1, None),
            ("crop4", 0.1, (x0 - ctx, x1 + ctx)),
            ("low", 0.03, None),
        )
        for label, threshold, span in (("weak1", 0.03, None),) if individual else methods:
            key = (label, sid, span)
            if key not in cache:
                adapter = StripReader(models, threshold, span)
                cache[key] = sample_ms(
                    read_staves, image, ink, layout, [sid], adapter, used.copy(), random.Random(919)
                )
            ms, fresh = cache[key]
            if individual:
                chosen = weak_options(fresh, cid)[:1]
                fresh = [m for m in symbols["marks"] if m["cell"] == cid] + chosen
            proposal = cell_proposal(symbols, fresh, cid, idx, sid)
            target = [m for m in proposal["marks"] if m["cell"] == cid]
            changed = original != signature(target)
            after = row["ok"]
            collateral = 0
            if changed:
                events = assemble_page(layout, proposal)
                parsed, new_addresses = export_page((layout, events, None, proposal))
                after = correct(row, reference, parsed, addresses, new_addresses)
                collateral = sum(
                    1
                    for other in pool
                    if other["cid"] != cid
                    and other["ok"]
                    and not correct(other, reference, parsed, addresses, new_addresses)
                )
            rows.append(
                {
                    **row,
                    "method": label,
                    "after": after,
                    "changed": changed,
                    "collateral": collateral,
                    "ms": ms,
                    "weak": sum(m["score"] < 0.1 for m in target),
                }
            )
    return {
        "rhythm": [] if individual else duration_trials(stages, addresses, pool, reference),
        "aligned": len(pool),
        "exact": sum(r["ok"] for r in pool),
        "reference": sum(len(p["bars"]) for p in reference["parts"]),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", type=int, choices=(0, 1))
    parser.add_argument("run")
    parser.add_argument(
        "--individual", action="store_true", help="evaluate the highest weak addition alone"
    )
    args = parser.parse_args()
    data = Path(os.environ["SCORISTA_DATA"])
    root = run_folder(data, args.run)
    out = root / ("individual" if args.individual else "trials")
    out.mkdir(exist_ok=True)
    models = infer.load(data / "models" / MODELS, provider="cpu", threads=8)
    pages = realguard.manifest(data)
    for k, p in enumerate(sorted(pages.values(), key=lambda p: (p.work, p.page))):
        if k % 2 != args.shard:
            continue
        key = name(p)
        dest = out / (key + ".json")
        if dest.exists():
            continue
        stages = json.loads((root / (key + ".json")).read_text())["stages"]
        image = realguard.read_real(p.full, pages, gray_image)
        reference = realguard.read_real(p.xml, pages, lambda f: mx.parse(Path(f)))
        report = one_page(image, reference, stages, models, key, args.individual)
        temp = dest.with_suffix(".partial")
        temp.write_text(json.dumps(report))
        temp.rename(dest)
        print(key, report["aligned"], report["exact"], len(report["rows"]), flush=True)


if __name__ == "__main__":
    main()
