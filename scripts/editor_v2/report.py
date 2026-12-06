"""Summarize paired validation trials. Refuse incomplete or differently sampled comparisons."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from statistics import median, quantiles

from measure import MODELS, name, realguard, rendered_sample, run_folder


def quant(values):
    return [round(median(values), 3), round(quantiles(values, n=100, method="inclusive")[94], 3)]


def read(path):
    return json.loads(path.read_text())


def hits(rows, k):
    return sum(r["expected"] in [v[0] for v in r["ranked"][:k]] for r in rows)


def main():
    data = Path(os.environ["SCORISTA_DATA"])
    root = run_folder(data, sys.argv[1])
    pages = sorted(name(p) for p in realguard.manifest(data).values())
    renders = sorted(rendered_sample(data))
    manifest = read(data / "models" / MODELS / "manifest.json")
    print("model sha256", {k: manifest[k]["sha256"] for k in ("layout", "reader")})
    for label, keys in [("real", pages), ("render", renders)]:
        stats = [read(root / (key + ".json"))["stats"] for key in keys]
        print(
            label,
            len(stats),
            {
                k: quant([s[k] for s in stats])
                for k in ("staff_ms", "cell_ms", "page_ms", "full_ms")
            },
            "peak MiB",
            max(s["rss_mib"] for s in stats),
        )
    trials = [read(root / "trials" / (key + ".json")) for key in pages]
    individuals = [read(root / "individual" / (key + ".json")) for key in pages]
    print("cohort", {k: sum(t[k] for t in trials) for k in ("reference", "aligned", "exact")})
    for k in ("staff", "crop4", "low", "weak1"):
        rows = [r for t in trials + individuals for r in t["rows"] if r["method"] == k]
        for trial, optional in zip(trials, individuals, strict=True):
            matches = [(r["cid"], r["ok"]) for r in trial["rows"] if r["method"] == "staff"]
            other = (
                optional["rows"] if k == "weak1" else [r for r in trial["rows"] if r["method"] == k]
            )
            if matches != [(r["cid"], r["ok"]) for r in other]:
                raise ValueError(f"{k}: cohorts differ")
        print(
            k,
            dict(
                wrong=sum(not r["ok"] for r in rows),
                right=sum(r["ok"] for r in rows),
                fixed=sum(not r["ok"] and r["after"] for r in rows),
                broken=sum(r["ok"] and not r["after"] for r in rows),
                collateral=sum(r["collateral"] for r in rows),
                changed=sum(r["changed"] for r in rows),
                weak=sum(r["weak"] for r in rows),
                ms=quant([r["ms"] for r in rows]),
            ),
        )
    rhythms = [r for t in trials for r in t["rhythm"]]
    print(
        "rhythm",
        len(rhythms),
        dict(
            one=sum(r["edits"] == 1 for r in rhythms),
            two=sum(r["edits"] == 2 for r in rhythms),
            wrong=sum(not r["before"] for r in rhythms),
            fixed=sum(not r["before"] and r["after"] for r in rhythms),
            broken=sum(r["before"] and not r["after"] for r in rhythms),
            ms=quant([r["ms"] for r in rhythms]) if len(rhythms) > 1 else None,
        ),
    )
    classes = read(root / "class-probe.json")
    for tight in (True, False):
        rows = [r for r in classes if r["tight"] == tight]
        for group in ("all", "notehead", "rest", "stroke", "other"):
            mine = [r for r in rows if group == "all" or r["group"] == group]

            print(
                "class",
                tight,
                group,
                len(mine),
                sum(bool(r["ranked"]) for r in mine),
                hits(mine, 1),
                hits(mine, 3),
                quant([r["ms"] for r in mine]),
            )
        heads = [r for r in rows if r["group"] == "notehead"]
        print("snapped heads", sum(r["snap"] == r["position"] for r in heads), len(heads))
    exports = read(root / "export-times.json")
    if all(r["mode"] != "download" for r in exports):
        exports += read(root / "download-times.json")
    if len({r["sha256"] for r in exports}) != 1:
        raise ValueError("the export bytes differ")
    print("export", exports)
    print("working memory", read(root / "working-memory.json"))
    edits = read(root / "edit-times.json")
    for op in sorted({r["op"] for r in edits}):
        rows = [r for r in edits if r["op"] == op]
        print(
            op,
            len(rows),
            quant([r["ms"] for r in rows]),
            "changed cells",
            sorted({r["changed"] for r in rows}),
            "staves reread",
            sorted({len(r["reread"]) for r in rows}),
        )


if __name__ == "__main__":
    main()
