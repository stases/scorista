"""The round trip over a rendered set: run stages on ground truth and compare with the source.

    python -m scorista.eval.round_trip SET_DIR --mode MODE [--split SPLIT] [--scores ID ...]
        [--stand-in identity|corrupt] [--predictions RUN_DIR] [--damage delete=R,shift=R,...]
        [--seed S] [--omr-ned] [--workers W] [--out DIR]

Modes, each measuring one part of the path from marks to MusicXML (docs/eval.md):

- `events-to-musicxml`: truth layout, events (with the links to their marks, `linked`), text
  and symbols of every page through `stitch.build_score` and `export.musicxml`, against the
  source MusicXML (the score task);
- `marks-to-events`: truth layout and symbols of every page through `assemble.assemble_page`,
  against the truth events of the page with the positions, printed accidentals and drawn
  articulations of their marks (`compare.with_marks`), notes matched on staff position (the
  assembly task);
- `marks-to-musicxml`: truth layout and symbols through assembly, score and export, against
  the source MusicXML (both);
- `predicted-to-musicxml`: as `marks-to-musicxml` with predicted symbols (`--predictions`).

`stitch.build_score` gets one (layout, events, text, symbols) per page: the plan names the
first three, the stitcher of the score task also reads the marks.

`--predictions RUN_DIR` holds `<score>/<variant>/pages/<page>/symbols.json`, a run folder of
docs/formats.md section 3; a page without one is read as a page without marks and named in
the score's problems. When the page folder also holds a predicted layout.json (the full
pipeline: `scripts/pipeline_check/predict_rendered.py --layout predicted`), that layout is
used and the page's text is left out (its transcriptions name the truth layout's blocks);
bars are then matched only by `compare_musicxml`'s alignment.

`--damage` damages the symbols of every page with
`mark_damage.damage_marks` (seed from `--seed` and the page) before assembly; when
`scorista.checks.flags` exists, the report adds how often a damaged cell, and an undamaged one,
is flagged.

`--stand-in` replaces every stage of the mode, for proving the runner before the stages
exist: `identity` passes the truth through (truth events as the assembly's output, the
source MusicXML as the export), `corrupt` does the same and then injects one error of every
kind of `inject.EVENT_ERRORS` per page or `inject.ERRORS` per score, and the report lists the
injected counts next to the found ones. Without `--stand-in` a missing stage stops the run.

Writes `report.json`, `report.md` and `mismatches.jsonl` (every difference with score, page,
bar, part or cell) into `--out`, by default
`$SCORISTA_DATA/derived/round_trip/<set>/<split>/<mode>[-<stand-in>][-damage]`.
"""

from __future__ import annotations

import argparse
import copy
import importlib
import json
import multiprocessing
import os
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

from scorista import formats

from . import inject
from .compare import check_events, compare_events, prf, with_marks
from .mark_damage import damage_marks, damaged_cells
from .musicxml import compare_musicxml
from .musicxml_events import read_mxl

MODES = ("events-to-musicxml", "marks-to-events", "marks-to-musicxml", "predicted-to-musicxml")
SPLITS = Path(__file__).parents[3] / "splits" / "quartets.tsv"
EXAMPLES = 12
LINKED = ("notehead", "accidental", "rest", "stem", "flag", "dot", "artic", "beam")


def split_of(table: Path = SPLITS) -> dict:
    rows = [line.split("\t") for line in table.read_text(encoding="utf-8").splitlines()[1:]]
    return {r[0]: r[1] for r in rows}


def _stage(module: str, name: str):
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError):
        return None


def stages(mode: str, stand_in: str | None) -> dict:
    """The functions the mode runs; stops when one is missing and no stand-in is asked for."""
    if stand_in:
        return {}
    need = {
        "assemble": ("scorista.assemble", "assemble_page"),
        "build": ("scorista.stitch", "build_score"),
        "export": ("scorista.export", "musicxml"),
    }
    names = {
        "events-to-musicxml": ("build", "export"),
        "marks-to-events": ("assemble",),
    }.get(mode, ("assemble", "build", "export"))
    out = {k: _stage(*need[k]) for k in names}
    missing = [".".join(need[k]) for k, f in out.items() if f is None]
    if missing:
        raise SystemExit(f"not available yet: {', '.join(missing)}; use --stand-in")
    out["flags"] = _stage("scorista.checks", "flags")
    return out


def score_variants(set_dir: Path, split: str, scores: list | None) -> tuple[list, list]:
    """The rendered variants of the split's scores (or of `scores`) in the set, and the
    scores of the split that the set holds no complete variant of. Raises SystemExit when a
    requested score has none: its truth is not there to measure against."""
    table = split_of()
    wanted = scores or sorted(s for s, sp in table.items() if sp == split)
    out, absent = [], []
    for sid in wanted:
        if table.get(sid) != split:
            raise SystemExit(f"score {sid} is not in split {split}")
        folder = set_dir / sid
        found = sorted(
            v for v in (folder.iterdir() if folder.is_dir() else []) if (v / "score.json").exists()
        )
        if not found:
            absent.append(sid)
        out += found
    if scores and absent:
        raise SystemExit(f"no rendered variant with score.json for {', '.join(absent)}")
    return out, absent


def run_variant(job) -> dict:
    """Run and compare one rendered variant of a score; returns its row, its mismatches and
    its damage and injection counts."""
    variant, args = job
    sid = variant.parent.name
    t0 = time.time()
    fns = stages(args.mode, args.stand_in)
    pages = sorted(p for p in (variant / "pages").iterdir() if p.is_dir())
    row = {"score": sid, "variant": variant.name, "pages": len(pages), "problems": []}
    injected, damage = Counter(), Counter()
    mismatches = []
    page_inputs, cell_info, bar_pages = [], {}, defaultdict(list)
    for page in pages:
        layout = formats.load(page / "layout.json")
        for c in layout["cells"]:
            parts = {st["id"]: st["part"] for s in layout["systems"] for st in s["staves"]}
            cell_info[(page.name, c["id"])] = (parts[c["staff"]], c["bar"])
            for k in range(c["bar"]["count"]):
                if page.name not in bar_pages[c["bar"]["index"] + k]:
                    bar_pages[c["bar"]["index"] + k].append(page.name)
        page_inputs.append((page, layout))

    events_out = []
    for page, layout in page_inputs:
        if args.mode == "events-to-musicxml":
            symbols = formats.load(page / "symbols.json")
            truth = formats.load(page / "truth.json")
            events = linked(formats.load(page / "events.json"), symbols, truth)
            events_out.append((page, layout, events, symbols))
            continue
        symbols = _symbols(page, variant, args, row)
        layout = _layout(page, variant, args, layout)
        if args.damage:
            seed = f"{args.seed}/{sid}/{variant.name}/{page.name}"
            size = formats.load(page / "page.json")
            symbols, log = damage_marks(
                symbols, layout, **args.damage, seed=seed, size=(size["width"], size["height"])
            )
            damaged = damaged_cells(log)
            damage["marks"] += len(symbols["marks"]) + sum(e["op"] == "delete" for e in log)
            damage.update(e["op"] for e in log)
            damage["cells"] += len(layout["cells"])
            damage["damaged cells"] += len(damaged)
        truth = formats.load(page / "events.json")
        if args.mode == "marks-to-events":
            marked, undrawn = with_marks(
                truth, formats.load(page / "symbols.json"), formats.load(page / "truth.json")
            )
            row["articulations without a glyph"] = row.get("articulations without a glyph", 0)
            row["articulations without a glyph"] += undrawn
        if args.stand_in:
            got = truth
            if args.mode == "marks-to-events":
                got = marked
                if args.stand_in == "corrupt":
                    got = _corrupt_events(marked, f"{args.seed}/{sid}/{page.name}", injected)
        else:
            try:
                got = fns["assemble"](layout, symbols)
                bad = check_events(got)
                if bad:
                    raise ValueError(f"unreadable events: {'; '.join(bad[:3])}")
            except Exception as e:  # a failed stage is scored as empty output, never skipped
                _failed(row, f"assembly of page {page.name}", e)
                got = {**truth, "kind": "prediction", "cells": []}
            if args.damage and fns.get("flags"):
                flagged = {f["cell"] for f in fns["flags"](layout, symbols, got)}
                damage["flagged damaged cells"] += len(flagged & damaged)
                damage["flagged undamaged cells"] += len(flagged - damaged)
                kinds = defaultdict(set)  # cell -> (damage, family) of its damaged marks
                for e in log:
                    for c in {e["cell"], e.get("new_cell")} - {None}:
                        kinds[c].add(f"{e['op']} {e['cls'].split('.')[0]}")
                for c, ks in kinds.items():
                    if len(ks) == 1:  # one kind of damage only: its own fire rate
                        damage[f"only {next(iter(ks))}"] += 1
                        damage[f"only {next(iter(ks))} flagged"] += c in flagged
        events_out.append((page, layout, got, symbols))
        if args.mode == "marks-to-events":
            rep = compare_events(marked, got, by_position=True)
            _add_events(row, rep)
            for m in rep["mismatches"]:
                part, bar = cell_info.get((page.name, m["cell"]), (None, {}))
                mismatches.append(
                    {"score": sid, "page": page.name, "part": part, "bar": bar.get("index")}
                    | {"number": bar.get("number")}
                    | m
                )
            row["problems"] += [f"page {page.name}: {p}" for p in rep["problems"]]
            row["fields not compared"] = sorted(
                set(row.get("fields not compared", [])) | set(rep["fields_not_compared"])
            )

    if args.mode != "marks-to-events":
        source = variant.parent / f"{sid}.mxl"
        if args.stand_in:
            root = read_mxl(source)
            if args.stand_in == "corrupt":
                root = _corrupt_musicxml(root, f"{args.seed}/{sid}", injected)
            got_xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
        else:
            pages_in = [
                (layout, events, _text(page, layout), symbols)
                for page, layout, events, symbols in events_out
            ]
            try:
                got_xml = fns["export"](fns["build"](pages_in))
            except Exception as e:  # scored as an empty score
                _failed(row, "stitching and export", e)
                got_xml = b""
        rep = compare_musicxml(source, got_xml)
        _add_musicxml(row, rep)
        for m in rep["mismatches"]:
            pages_of = bar_pages.get(m["bar"], [])
            mismatches.append({"score": sid, "page": pages_of[0] if pages_of else None} | m)
        if args.omr_ned:
            unreadable = any(p.startswith("cannot read") for p in rep["problems"]["got"])
            row["omr_ned"] = _omr_ned(source, b"" if unreadable else got_xml)
        n_bars = len(formats.load(variant / "score.json")["bars"])
        n_xml = max((len(p.findall("measure")) for p in read_mxl(source).iter("part")), default=0)
        if n_bars != n_xml:
            row["problems"].append(f"score.json has {n_bars} bars, the source {n_xml} measures")
    row["seconds"] = round(time.time() - t0, 1)
    row["differences"] = dict(Counter(m["kind"] for m in mismatches))
    return {"row": row, "mismatches": mismatches, "injected": injected, "damage": damage}


def _failed(row, stage, e):
    row["problems"].append(f"{stage} failed: {type(e).__name__}: {e}")
    row["failures"] = row.get("failures", 0) + 1


def _layout(page, variant, args, layout):
    """The predicted layout of a page when the run folder holds one (the full pipeline), else
    the truth layout."""
    if args.mode != "predicted-to-musicxml":
        return layout
    path = args.predictions / variant.parent.name / variant.name / "pages" / page.name
    return formats.load(path / "layout.json") if (path / "layout.json").exists() else layout


def _text(page, layout):
    """The truth transcriptions, which name the truth layout's text blocks: None with a
    predicted layout."""
    if layout["kind"] == "prediction":
        return None
    return formats.load(page / "text.json")


def _symbols(page, variant, args, row):
    if args.mode != "predicted-to-musicxml":
        return formats.load(page / "symbols.json")
    path = args.predictions / variant.parent.name / variant.name / "pages" / page.name
    if not (path / "symbols.json").exists():
        row["problems"].append(
            f"page {page.name}: no predicted symbols; read as a page without marks"
        )
        return {**formats.load(page / "symbols.json"), "kind": "prediction", "marks": []}
    return formats.load(path / "symbols.json")


def _corrupt_events(events, seed, injected):
    """One error of every kind, each in a cell of its own."""
    avoid = set()
    for kind, f in inject.EVENT_ERRORS.items():
        try:
            events, want, where = f(events, random.Random(f"{seed}/{kind}"), avoid)
        except inject.NoPlace:
            continue
        injected.update(want)
        avoid.add(where["cell"])
    return events


def _corrupt_musicxml(root, seed, injected):
    """One error of every kind, each away from the bars of the others (bars removed or added
    last, since they move the bars after them)."""
    avoid = set()
    for kind, f in inject.ERRORS.items():
        try:
            root, want, where = f(root, random.Random(f"{seed}/{kind}"), frozenset(avoid))
        except inject.NoPlace:
            continue
        injected.update(want)
        avoid.update(range(where["bar"] - 2, where["bar"] + 3))
    return root


def _add_events(row, rep):
    for k in ("expected", "got", "found"):
        row[f"notes_{k}"] = row.get(f"notes_{k}", 0) + rep["notes"][k]
    row["cells"] = row.get("cells", 0) + rep["cells"]["expected"]
    row["cells_exact"] = row.get("cells_exact", 0) + rep["cells"]["exact"]


def _add_musicxml(row, rep):
    for k in ("expected", "got", "found"):
        row[f"notes_{k}"] = rep["notes"][k]
    row["bars"] = rep["bars"]["expected"]
    row["bars_exact"] = rep["bars"]["exact"]
    row["bars_exact_notes"] = rep["bars"]["exact_notes"]
    row["bars_single_voice"] = rep["bars"]["single_voice"]
    row["bars_single_voice_exact"] = rep["bars"]["single_voice_exact"]
    row["bars_same_index_exact"] = rep["bars"]["same_index_exact"]
    row["bars_moved"] = rep["bars"]["moved"]
    row["problems"] += [f"source: {p}" for p in rep["problems"]["expected"]]
    row["problems"] += [f"export: {p}" for p in rep["problems"]["got"]]


def linked(events: dict, symbols: dict, truth: dict) -> dict:
    """Ground-truth events as a perfect assembler hands them to the stitcher: hidden events
    dropped, and the marks truth.json links to each event and note listed in `marks` (on the
    note for noteheads, on the event for the other families of LINKED), the field the
    stitcher of m2/score reads. Pitches are kept."""
    family = {m["id"]: m["cls"].split(".")[0] for m in symbols["marks"]}
    links: dict = {}
    for mid, row in truth["marks"].items():
        if family[mid] in LINKED:
            for target in row["events"]:
                links.setdefault(target, []).append(mid)
    out = copy.deepcopy(events)
    for cell in out["cells"]:
        cell["events"] = [e for e in cell["events"] if e["visible"]]
        for e in cell["events"]:
            e["marks"] = [m for m in links.get(e["id"], []) if family[m] != "notehead"]
            for n in e["notes"]:
                n["marks"] = links.get(n["id"], [])
    return out


def _omr_ned(source: Path, got_xml) -> dict:
    """musicdiff in a subprocess of the eval environment (`.venv-eval`), with its run time;
    an empty output (a failed stage) is OMR-NED 1 by definition, not run."""
    if not got_xml:
        return {"omr_ed": None, "omr_ned": 1.0, "seconds": 0.0}
    python = Path(__file__).parents[3] / ".venv-eval" / "bin" / "python"
    with tempfile.TemporaryDirectory() as tmp:
        got = Path(tmp) / "got.musicxml"
        got.write_bytes(got_xml if isinstance(got_xml, bytes) else got_xml.encode())
        code = (
            "import json, sys; from pathlib import Path; "
            "from scorista.eval.selfcheck import omr_ned; "
            "print(json.dumps(omr_ned(Path(sys.argv[1]), Path(sys.argv[2]))))"
        )
        t = time.time()
        res = subprocess.run(
            [str(python), "-c", code, str(got), str(source)], capture_output=True, text=True
        )
        if res.returncode:
            return {"error": res.stderr.strip().splitlines()[-1:]}
        out = json.loads(res.stdout.strip().splitlines()[-1])
    return out | {"seconds": round(time.time() - t, 1)}


def summarise(results: list, args) -> dict:
    rows = [r["row"] for r in results]
    mismatches = [m for r in results for m in r["mismatches"]]
    total = Counter()
    for row in rows:
        total.update({k: v for k, v in row.items() if isinstance(v, int)})
    totals = {"notes": prf(total["notes_found"], total["notes_expected"], total["notes_got"])}
    totals["stage_failures"] = total["failures"]
    if args.mode == "marks-to-events":
        totals["cells"] = {"expected": total["cells"], "exact": total["cells_exact"]}
        totals["cells"]["exact_share"] = total["cells_exact"] / max(1, total["cells"])
        totals["articulations_without_glyph"] = total["articulations without a glyph"]
    else:
        totals["bars"] = {
            "expected": total["bars"],
            "exact": total["bars_exact"],
            "exact_notes": total["bars_exact_notes"],
            "single_voice": total["bars_single_voice"],
            "single_voice_exact": total["bars_single_voice_exact"],
            "same_index_exact": total["bars_same_index_exact"],
            "moved": total["bars_moved"],
        }
        totals["bars"]["single_voice_exact_share"] = total["bars_single_voice_exact"] / max(
            1, total["bars_single_voice"]
        )
        totals["bars"]["exact_share"] = total["bars_exact"] / max(1, total["bars"])
        totals["bars"]["exact_notes_share"] = total["bars_exact_notes"] / max(1, total["bars"])
        neds = [r["omr_ned"] for r in rows if "omr_ned" in r and "omr_ned" in r["omr_ned"]]
        if any("omr_ned" in r for r in rows):
            totals["omr_ned_scores"] = len(neds)
            totals["omr_ned_errors"] = sum("error" in r.get("omr_ned", {}) for r in rows)
        if neds:
            totals["omr_ned_mean"] = sum(n["omr_ned"] for n in neds) / len(neds)
            totals["omr_ned_seconds"] = sum(n["seconds"] for n in neds)
    kinds = Counter(m["kind"] for m in mismatches)
    categories = {}
    for kind, n in kinds.most_common():
        mine = [m for m in mismatches if m["kind"] == kind]
        by_score = defaultdict(list)
        for m in mine:
            by_score[m["score"]].append(m)
        examples = []
        while len(examples) < min(EXAMPLES, len(mine)):  # spread over scores
            for ms in by_score.values():
                if ms and len(examples) < EXAMPLES:
                    examples.append(ms.pop(0))
        categories[kind] = {"count": n, "scores": len(by_score), "examples": examples}
    injected, damage = Counter(), Counter()
    for r in results:  # update keeps counts of zero, as in "flagged damaged cells: 0"
        injected.update(r["injected"])
        damage.update(r["damage"])
    out = {
        "set": args.set.name,
        "split": args.split,
        "mode": args.mode,
        "stand_in": args.stand_in,
        "damage_rates": args.damage,
        "commit": _commit(),
        "date": time.strftime("%Y-%m-%d %H:%M"),
        "scores": len(rows),
        "pages": sum(r["pages"] for r in rows),
        "totals": totals,
        "differences": dict(kinds.most_common()),
        "fields_not_compared": sorted({f for r in rows for f in r.get("fields not compared", [])}),
        "categories": categories,
        "per_score": rows,
    }
    if injected:
        out["injected"] = dict(injected)
    if damage:
        out["damage"] = dict(damage)
        if damage["damaged cells"] and "flagged damaged cells" in damage:
            out["damage"]["fire_rate"] = damage["flagged damaged cells"] / damage["damaged cells"]
            undamaged = damage["cells"] - damage["damaged cells"]
            out["damage"]["false_alarm_rate"] = damage["flagged undamaged cells"] / max(
                1, undamaged
            )
    return out


def _commit() -> str:
    res = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return res.stdout.strip()


def markdown(rep: dict) -> str:
    t = rep["totals"]
    lines = [
        f"# Round trip: {rep['mode']} on {rep['set']} ({rep['split']})",
        "",
        f"{rep['scores']} scores, {rep['pages']} pages; commit {rep['commit']}, {rep['date']}."
        + (
            f" Not rendered, so not measured: {', '.join(rep['not_rendered'])}."
            if rep.get("not_rendered")
            else ""
        )
        + (f" Stand-in: {rep['stand_in']}." if rep["stand_in"] else "")
        + (f" Damage: {rep['damage_rates']}." if rep["damage_rates"] else ""),
        "",
        "| measure | value |",
        "|---|---|",
        f"| notes expected / found / extra | {t['notes']['expected']} / {t['notes']['found']} / "
        f"{t['notes']['got'] - t['notes']['found']} |",
        f"| note precision, recall, F1 | {t['notes']['precision']:.4f}, "
        f"{t['notes']['recall']:.4f}, {t['notes']['f1']:.4f} |",
    ]
    if "articulations_without_glyph" in t:
        lines.append(
            "| articulations of the truth without a glyph on the page (not expected) | "
            f"{t['articulations_without_glyph']} |"
        )
    if "cells" in t:
        lines.append(
            f"| cells exact | {t['cells']['exact']} of {t['cells']['expected']} "
            f"({t['cells']['exact_share']:.2%}) |"
        )
    else:
        b = t["bars"]
        n = b["expected"]
        lines.append(f"| bars exact | {b['exact']} of {n} ({b['exact_share']:.2%}) |")
        lines.append(
            f"| bars exact on notes | {b['exact_notes']} of {n} ({b['exact_notes_share']:.2%}) |"
        )
        lines.append(
            f"| bars of one voice exact | {b['single_voice_exact']} of {b['single_voice']} "
            f"({b['single_voice_exact_share']:.2%}) |"
        )
        lines.append(
            f"| bars exact compared at the same index, without alignment | "
            f"{b['same_index_exact']} of {n} ({b['same_index_exact'] / max(1, n):.2%}); "
            f"the alignment moved {b['moved']} bar columns |"
        )
        if "omr_ned_mean" in t:
            lines.append(
                f"| OMR-NED (musicdiff), mean over {t['omr_ned_scores']} scores "
                f"({t['omr_ned_errors']} failed in musicdiff) | {t['omr_ned_mean']:.4f} |"
            )
    lines.append(f"| stage failures (scored as empty output) | {t['stage_failures']} |")
    if rep["fields_not_compared"]:
        lines += ["", "Fields of the output not compared: " + ", ".join(rep["fields_not_compared"])]
    if "injected" in rep:
        lines += ["", "| kind | injected | found |", "|---|---|---|"]
        for k in sorted(set(rep["injected"]) | set(rep["differences"])):
            lines.append(f"| {k} | {rep['injected'].get(k, 0)} | {rep['differences'].get(k, 0)} |")
    if "damage" in rep:
        d = rep["damage"]
        plain = {k: v for k, v in d.items() if not k.startswith("only ")}
        lines += ["", "Damage: " + ", ".join(f"{k} {v}" for k, v in plain.items())]
        alone = sorted(
            (k.removeprefix("only "), v, d.get(f"{k} flagged", 0))
            for k, v in d.items()
            if k.startswith("only ") and not k.endswith(" flagged")
        )
        if alone:
            lines += ["", "Cells with one kind of damage only:", ""]
            lines += ["| damage, family | cells | flagged |", "|---|---|---|"]
            for kind, n, f in sorted(alone, key=lambda x: -x[1]):
                lines.append(f"| {kind} | {n} | {f / n:.0%} |")
    lines += ["", "## Differences by kind", "", "| kind | count | scores |", "|---|---|---|"]
    for k, c in rep["categories"].items():
        lines.append(f"| {k} | {c['count']} | {c['scores']} |")
    lines += ["", "## Per score", ""]
    lines += [
        "| score | pages | notes F1 | exact | top differences | problems |",
        "|---|---|---|---|---|---|",
    ]
    for r in rep["per_score"]:
        f1 = prf(r.get("notes_found", 0), r.get("notes_expected", 0), r.get("notes_got", 0))["f1"]
        if "cells" in r:
            exact = f"{r['cells_exact']}/{r['cells']} cells"
        else:
            exact = f"{r.get('bars_exact', 0)}/{r.get('bars', 0)} bars"
        top = ", ".join(f"{k} {v}" for k, v in Counter(r["differences"]).most_common(4))
        lines.append(
            f"| {r['score']} | {r['pages']} | {f1:.4f} | {exact} | {top} | {len(r['problems'])} |"
        )
    lines += ["", "## Examples", ""]
    for k, c in rep["categories"].items():
        lines += [f"### {k} ({c['count']})", ""]
        for m in c["examples"]:
            where = f"{m['score']} page {m.get('page')} bar {m.get('bar')} (no. {m.get('number')})"
            where += f" part {m.get('part_id') or m.get('part')}"
            if m.get("cell"):
                where += f" cell {m['cell']}"
            lines.append(f"- {where}: expected `{m['expected']}`, got `{m['got']}`")
        lines.append("")
    return "\n".join(lines) + "\n"


class _Serial:
    """In-process stand-in for a pool of one worker."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def imap(self, f, jobs):
        return map(f, jobs)


def parse_damage(text: str) -> dict:
    out = {}
    for item in text.split(","):
        k, v = item.split("=")
        if k not in ("delete", "shift", "relabel"):
            raise argparse.ArgumentTypeError(f"unknown damage {k!r}")
        out[k] = float(v)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("set", type=Path)
    ap.add_argument("--mode", choices=MODES, required=True)
    ap.add_argument("--split", default="render_validation")
    ap.add_argument("--scores", nargs="*")
    ap.add_argument("--stand-in", choices=("identity", "corrupt"))
    ap.add_argument("--predictions", type=Path)
    ap.add_argument("--damage", type=parse_damage)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--omr-ned", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if (args.mode == "predicted-to-musicxml") != (args.predictions is not None):
        ap.error("--predictions goes with mode predicted-to-musicxml, and only with it")
    if args.damage and args.stand_in:
        ap.error("--damage needs a real assembly; the stand-ins do not read marks")
    stages(args.mode, args.stand_in)  # stop early when a stage is missing
    variants, absent = score_variants(args.set, args.split, args.scores)
    if not variants:
        ap.error(f"no rendered variants of split {args.split} in {args.set}")
    jobs = [(v, args) for v in variants]
    results = []
    with multiprocessing.Pool(args.workers) if args.workers > 1 else _Serial() as pool:
        for r in pool.imap(run_variant, jobs):
            row = r["row"]
            print(
                f"{row['score']}: {row['seconds']} s, differences {row['differences']}", flush=True
            )
            results.append(r)
    rep = summarise(results, args)
    rep["not_rendered"] = absent
    name = (
        args.mode
        + (f"-{args.stand_in}" if args.stand_in else "")
        + ("-damage" if args.damage else "")
    )
    out = args.out or (
        Path(os.environ["SCORISTA_DATA"])
        / "derived"
        / "round_trip"
        / args.set.name
        / args.split
        / name
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=str) + "\n")
    (out / "report.md").write_text(markdown(rep))
    with open(out / "mismatches.jsonl", "w") as f:
        for r in results:
            for m in r["mismatches"]:
                f.write(json.dumps(m, default=str) + "\n")
    print(markdown(rep).split("## Per score")[0])
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
