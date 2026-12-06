"""Work-held-out threshold selection and per-reason recall/workload curves.

Start at the preview baseline. At each step add the threshold with the most
new wrong reference bars per new review. Ties prefer larger gains. Require at
least five new hits on the tuning work. Apply its complete path unchanged to
the other work. Rejected-candidate and instrument-oracle signals are audit only.
"""

import argparse
import csv
import json
from itertools import product
from pathlib import Path

BASE = {"bar_duration", "empty", "overlap"}
WORKS = ("Haydn_Op76No2", "Dvorak_Op51")
# Maximum workload used when choosing a setting on the tuning work.
BUDGETS = (0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.65, 0.80, 1)
CONFIDENCES = (
    0.20,
    0.35,
    0.50,
    0.65,
    0.80,
    0.85,
    0.88,
    0.90,
    0.905,
    0.91,
    0.915,
    0.92,
    0.925,
    0.93,
    0.935,
    0.94,
    0.945,
    0.95,
    0.97,
    0.99,
)


STRUCTURAL = (
    "flag_repaired",
    "flag_no_stem",
    "flag_no_head",
    "onset_votes",
    "orphan_accidental",
    "orphan_stem",
)
CONFIDENCE = ("weak_notehead", "weak_beam")
EXPLORE = (
    *STRUCTURAL,
    *CONFIDENCE,
    "flag_unattached",
    "head_offset",
    "short_run",
    "isolated_key",
    "key_pattern",
    "weak_dot",
    "weak_stem",
    "weak_rest",
    "weak_accidental",
    "weak_clef",
    "weak_flag",
)
# Evidence bins for every baseline miss. These are symptoms and may coexist.
AUDIT = {
    "onset_votes": 1,
    "short_run": 1,
    "weak_notehead": 0.50,
    "weak_beam": 0.65,
    "head_offset": 0.65,
    "key_pattern": 1,
    "isolated_key": 1,
    "orphan_accidental": 1,
    "orphan_stem": 1,
    "beam_and_flag": 1,
    "beam_width": 1.5,
    "unresolved_tie": 1,
    "pitch_spike": 7,
    "below_quartet_range": 1,
    "repeated_pattern": 1,
    **{"flag_" + k: 1 for k in ("repaired", "no_stem", "no_head")},
    **{"candidate_" + k: 0.02 for k in ("notehead", "accidental", "rest", "beam", "flag", "dot")},
}


def cutoffs(name):
    if name.startswith("weak_"):
        return [round(1 - c, 4) for c in CONFIDENCES]
    if name.startswith("candidate_"):
        return [0.02, 0.04, 0.06, 0.08]
    if name == "beam_width":
        return [0.65, 0.80, 1, 1.25, 1.5, 2]
    if name == "head_offset":
        return [0.20, 0.35, 0.50, 0.65, 0.80, 1, 1.5]
    if name == "pitch_spike":
        return [3, 5, 7, 9]
    return [1]


def masks(rows, selected):
    """Sets of row indices. Missing bars can be wrong but never flagged."""
    groups = {"base": set(), "got": set(), "wrong": set(), "strict": set(), "ref": set()}
    choices = {(k, t): set() for k in selected for t in cutoffs(k)}
    for i, r in enumerate(rows):
        if BASE.intersection(r["flags"]):
            groups["base"].add(i)
        if r["got_bar"] is not None:
            groups["got"].add(i)
        if r["bar"] is not None:
            groups["ref"].add(i)
            if r["wrong"]:
                groups["wrong"].add(i)
            if r["kinds"]:
                groups["strict"].add(i)
        for k in selected:
            val = r["signals"].get(k, 0)
            for t in cutoffs(k):
                if val >= t:
                    choices[k, t].add(i)
    return groups, choices


def path(groups, choices):
    flags = groups["base"].copy()
    steps = [(None, flags.copy())]
    while True:
        candidates = []
        for key, hits in choices.items():
            extra = hits - flags
            gain = len(extra & groups["wrong"])
            if gain >= 5:
                candidates.append((gain / len(extra), gain, key))
        if not candidates:
            return steps
        _, _, best = max(candidates)
        flags |= choices[best]
        steps.append((best, flags.copy()))


def stats(groups, flags):
    return dict(
        reference=len(groups["ref"]),
        exported=len(groups["got"]),
        wrong=len(groups["wrong"]),
        caught=len(flags & groups["wrong"]),
        marked=len(flags),
        strict=len(groups["strict"]),
        caught_strict=len(flags & groups["strict"]),
        recall=len(flags & groups["wrong"]) / len(groups["wrong"]) if groups["wrong"] else None,
        flagged_share=len(flags) / len(groups["got"]) if groups["got"] else None,
        strict_recall=len(flags & groups["strict"]) / len(groups["strict"])
        if groups["strict"]
        else None,
    )


def write_csv(dest, rows, fields=None):
    with dest.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def tuned_scores(groups, choices, price):
    """Tune two confidence cutoffs. Break ties in favor of fewer marked bars."""
    fixed = groups["base"].union(*(choices[k, 1] for k in STRUCTURAL))
    trials = []
    for h, b in product(*[[None, *cutoffs(k)] for k in CONFIDENCE]):
        rules = {k: v for k, v in zip(CONFIDENCE, (h, b), strict=True) if v is not None}
        flagged = fixed.union(*(choices[item] for item in rules.items()))
        hits = len(flagged & groups["wrong"])
        if price == "95%":
            if hits >= 0.95 * len(groups["wrong"]):
                trials.append((-len(flagged), hits, rules))
        else:
            trials.append((hits - price * len(flagged), -len(flagged), rules))
    return max(trials, key=lambda x: x[:2])[2] if trials else None


def verify(folder):
    """Match the recommended operating point to the checks the preview actually receives."""
    from scorista.checks import REVIEW_SCORES

    new = {"weak_notehead", "weak_beam", "staff_onset", "unused_note_mark"}
    shown = BASE | {"no_stem", "no_head", "repaired"} | new
    for dataset in ("real", "render"):
        filename = dataset + "-pages.json"
        if (folder / filename).read_bytes() != (folder / "verify" / filename).read_bytes():
            raise ValueError(f"{dataset}: exported MusicXML or exact-bar counts changed")
        with (
            (folder / (dataset + ".jsonl")).open() as before,
            (folder / "verify" / (dataset + ".jsonl")).open() as after,
        ):
            for a, b in zip(before, after, strict=True):
                row, result = json.loads(a), json.loads(b)
                for k in ("page", "part", "bar", "got_bar", "cells", "wrong", "kinds"):
                    if row[k] != result[k]:
                        raise ValueError(f"{dataset}: part-bar alignment or notes changed")
                evidence = row["signals"]
                expected = (
                    bool((shown - new).intersection(row["flags"]))
                    or evidence.get("onset_votes")
                    or evidence.get("orphan_stem")
                    or evidence.get("orphan_accidental")
                    or any(
                        evidence.get("weak_" + k, 0) >= round(1 - v, 4)
                        for k, v in REVIEW_SCORES.items()
                    )
                )
                flags = set(result["flags"])
                if set(row["flags"]) - new != flags - new or bool(expected) != bool(shown & flags):
                    raise ValueError(
                        f"{row['page']} part {row['part']} bar {row['bar']}: flags differ"
                    )


def run(folder):
    all_rows = [
        json.loads(line)
        for name in ("real", "render")
        for line in (folder / f"{name}.jsonl").read_text().splitlines()
    ]
    near = {
        v["page"]: v["signals"]
        for line in (folder / "near.jsonl").read_text().splitlines()
        if (v := json.loads(line))
    }
    signals = set()
    for r in all_rows:
        if r["work"] != "render":
            for cid in r["cells"]:
                for k, v in near[r["page"]].get(cid, {}).items():
                    r["signals"][k] = max(v, r["signals"].get(k, 0))
        if any(k in r["signals"] for k in ("orphan_stem", "orphan_accidental")):
            r["signals"]["unused_note_mark"] = 1
        for kind in r["flags"]:
            r["signals"]["flag_" + kind] = 1
        signals.update(r["signals"])
    silent = []
    for r in all_rows:
        if (
            r["work"] == "render"
            or r["bar"] is None
            or not r["wrong"]
            or BASE.intersection(r["flags"])
        ):
            continue
        cues = [k for k, t in AUDIT.items() if r["signals"].get(k, 0) >= t]
        if not r["cells"]:
            cues.insert(0, "no_cell")
        silent.append(
            {k: r[k] for k in ("work", "page", "part", "bar", "got_bar")}
            | {k: r.get(k) for k in ("sheet", "tile", "crop")}
            | {"differences": ",".join(r["kinds"]), "cues": ",".join(cues) or "none"}
        )
    write_csv(
        folder / "silent.csv",
        silent,
        ("work", "page", "part", "bar", "got_bar", "sheet", "tile", "crop", "differences", "cues"),
    )
    # An absent signal still has a zero-hit curve. Rejected candidates were run on scans only.
    signals.update("flag_" + k for k in BASE)
    signals.update(AUDIT)
    signals.update(EXPLORE)
    datasets = {}
    curves = []
    for work in (*WORKS, "real", "render"):
        rows = [r for r in all_rows if r["work"] == work or work == "real" and r["work"] in WORKS]
        groups, choices = masks(rows, signals)
        datasets[work] = (groups, choices)
        for (k, t), hits in sorted(choices.items()):
            if work == "render" and k.startswith("candidate_"):
                continue
            for baseline in (False, True):
                fs = (groups["base"] | hits) if baseline else hits
                curves.append(
                    dict(work=work, reason=k, threshold=t, baseline=baseline, **stats(groups, fs))
                )
        curves.append(
            dict(
                work=work,
                reason="baseline",
                threshold=0,
                baseline=True,
                **stats(groups, groups["base"]),
            )
        )
    write_csv(folder / "per-reason.csv", curves)
    folds = []
    for train, test in (WORKS, WORKS[::-1]):
        g, choices = datasets[train]
        steps = path(g, {k: v for k, v in choices.items() if k[0] in EXPLORE})
        for budget in BUDGETS:
            n = max(
                (i for i, (_, s) in enumerate(steps) if len(s) <= budget * len(g["got"])), default=0
            )
            rules = dict(k for k, _ in steps[1 : n + 1])
            for work in (train, test, "render"):
                data, cs = datasets[work]
                hits = data["base"].union(*(cs[(k, t)] for k, t in rules.items()))
                folds.append(
                    dict(
                        tuned=train,
                        budget=budget,
                        tested=work,
                        rules=json.dumps(rules, sort_keys=True),
                        **stats(data, hits),
                    )
                )
    write_csv(folder / "folds.csv", folds)
    settings = []
    for train, test in (WORKS, WORKS[::-1]):
        for price in (0, 0.05, 0.1, 0.2, 0.25, 0.5, 0.75, 1, "95%"):
            rules = tuned_scores(*datasets[train], price)
            if rules is None:
                continue  # no thresholds reached the requested recall on this work
            for work in (train, test, "real", "render"):
                g, cs = datasets[work]
                flags = g["base"].union(
                    *(cs[k, 1] for k in STRUCTURAL), *(cs[item] for item in rules.items())
                )
                settings.append(
                    dict(
                        tuned=train,
                        tested=work,
                        price=price,
                        rules=json.dumps(rules, sort_keys=True),
                        **stats(g, flags),
                    )
                )
    write_csv(folder / "settings.csv", settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    run(args.folder)
    if (args.folder / "verify").is_dir():
        verify(args.folder)
