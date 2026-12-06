"""Pool the paired counts, retaining every guarded page and every failed page in its denominator."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

STAGES = ("before", "rotation", "windows", "grouping", "repeats", "percussion")
KEYS = ("pages", "pages_exact", "systems", "systems_exact", "rows", "bars_exact")


def table(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def exact_rows(stage, truth):
    pred = stage.get("fitted", [])
    if len(pred) != len(truth):
        return set()
    return {
        (i + 1, j + 1)
        for i, (p, t) in enumerate(zip(pred, truth, strict=True))
        if len(p) == len(t)
        for j, (count, wanted) in enumerate(zip(p, t, strict=True))
        if count == wanted
    }


def layouts(folder):
    grouped = defaultdict(Counter)
    decreases = defaultdict(list)
    real = {}
    seen = set()
    for path in sorted(folder.glob("*/*.json.gz")):
        with gzip.open(path, "rt") as f:
            r = json.load(f)
        key = (r["view"], r["name"])
        if key in seen:
            raise ValueError(f"duplicate {key}")
        seen.add(key)
        page = {
            "page": r["name"],
            "expected_systems": len(r["truth"]),
            "expected_staff_rows": sum(map(len, r["truth"])),
        }
        previous = r["before"].get("bars_exact", 0)
        for stage in STAGES:
            a = r[stage]
            exact = a.get("bars_exact", 0)
            if exact < previous:
                decreases[r["kind"], r["view"], stage].append(f"{r['name']} {previous}→{exact}")
            previous = exact
            totals = grouped[r["kind"], r["view"], stage]
            totals.update({k: a.get(k, 0) for k in KEYS})
            totals["fit_errors"] += bool(a.get("error"))
            totals["straightened_pages"] += bool(stage != "before" and r["degrees"])
            totals["flagged_pages"] += bool(a.get("flags"))
            fewer = sum(map(len, a.get("fitted", []))) < sum(map(len, r["truth"]))
            totals["pages_with_fewer_staves"] += fewer
            totals["fewer_staves_no_warning"] += bool(
                fewer and not a.get("flags") and not a.get("error")
            )
            totals["one_line_flags"] += sum(
                f.startswith("one-line staff at") for f in a.get("flags", [])
            )
            if r.get("short_indices") and stage in ("repeats", "percussion"):
                totals["unsupported_rows"] += len(r["short_indices"])
                for key in ("peer_rows", "peer_exact", "unsupported_flagged"):
                    totals[key] += a[key]
            for k in ("pages_exact", "systems_exact", "bars_exact"):
                page[f"{stage}_{k}"] = a.get(k, 0)
        if r["kind"] == "real":
            # Also name a lost row when gains elsewhere on the page conceal it.
            lost = []
            for old, new in zip(STAGES, STAGES[1:], strict=False):
                missing = exact_rows(r[old], r["truth"]) - exact_rows(r[new], r["truth"])
                for system, staff in sorted(missing):
                    lost.append(f"{new} system {system} staff {staff}")
            page["lost_exact_rows"] = ", ".join(lost)
            page["layout_validation"] = " | ".join(r[STAGES[-1]].get("geometry_errors", []))
            real[r["name"]] = page
    if len(seen) != 1270 or len(real) != 70:
        raise ValueError("incomplete layout measurements")
    rows = [
        dict(
            kind=kind,
            view=view,
            stage=stage,
            **grouped[kind, view, stage],
            decreased_bar_counts=", ".join(decreases[kind, view, stage]),
        )
        for kind, view in sorted({k[:2] for k in grouped})
        for stage in STAGES
    ]
    for row in rows:
        for key in ("unsupported_rows", "unsupported_flagged", "peer_rows", "peer_exact"):
            row.setdefault(key, "")
    return rows, real


def musicxml(before, after, real):
    pooled = []
    cohorts = []
    for arm, folder in (("before", before), ("after", after)):
        measured = json.loads((folder / "scores.json").read_text())
        pages = json.loads((folder / "real/report.json").read_text())["pages"]
        if len(measured) != 45 or {p["page"] for p in pages} != set(real) or len(pages) != 70:
            raise ValueError("incomplete MusicXML panel")
        cohorts.append({(r["kind"], r["score"], r["pages"]) for r in measured})
        for row in pages:
            name = row["page"]
            real[name][arm + "_notes_f1"] = row["notes"]["f1"]
            real[name][arm + "_exact_part_bars"] = row["bars"]["exact"]
            real[name]["expected_part_bars"] = row["bars"]["expected"]
        for kind in ("quartet", "song", "orchestra", "real"):
            group = pages if kind == "real" else [s for s in measured if s["kind"] == kind]
            n = {key: sum(r["notes"][key] for r in group) for key in ("found", "expected", "got")}
            pooled.append(
                dict(
                    kind=kind,
                    arm=arm,
                    pages=sum(r.get("pages", 1) for r in group),
                    notes_found=n["found"],
                    notes_expected=n["expected"],
                    notes_got=n["got"],
                    notes_f1=2 * n["found"] / (n["expected"] + n["got"]),
                    exact_part_bars=sum(r["bars"]["exact"] for r in group),
                    expected_part_bars=sum(r["bars"]["expected"] for r in group),
                )
            )
    if cohorts[0] != cohorts[1]:
        raise ValueError("rendered cohort differs between arms")
    for p in real.values():
        loss = ["individual staff row"] if p["lost_exact_rows"] else []
        for prev, stage in zip(STAGES, STAGES[1:], strict=False):
            for k in ("pages_exact", "systems_exact", "bars_exact"):
                if p[f"{stage}_{k}"] < p[f"{prev}_{k}"]:
                    loss.append(f"{stage} {k}")
        for k in ("notes_f1", "exact_part_bars"):
            if p[f"after_{k}"] < p[f"before_{k}"]:
                loss.append(k)
        p["decreased"] = ", ".join(loss)
    return pooled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("counts", "before", "after", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rows, real = layouts(args.counts)
    pooled = musicxml(args.before, args.after, real)
    table(args.out / "run2-repair-counts.tsv", rows)
    table(args.out / "run2-repair-musicxml.tsv", pooled)
    table(args.out / "run2-repair-real.tsv", sorted(real.values(), key=lambda p: p["page"]))


if __name__ == "__main__":
    main()
