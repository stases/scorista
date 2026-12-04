"""DeepScoresV2 dense pages to staff strips with two YOLO label sets.

Every staff box becomes one or more strips: the page is rescaled so that one staff space
(staff box height / 4) is 20 px, the staff plus 8 staff spaces above and below is cut out
(400 px high, staff lines on rows 160 to 240), and long staves are cut into windows of at
most 1280 px, each window starting 1120 px after the previous one, so neighbouring windows
share exactly 160 px (the last window is narrower when the staff ends). Each window carries two
label sets on the same image: ``classes`` (the DeepScores classes) and ``positions``
(noteheads merged into types and labelled with their staff position, or as ink of a
neighbouring staff).

Version 1 (``deepscores_strips_v1``) differs from version 0 in the windows (v0 spread
full-width windows over the staff, with 167 to 1,184 px of overlap), in notehead ownership (a
staff owns a notehead only if the notehead's centre lies within the staff's horizontal span),
and in failing instead of dropping labels whose class occurs only in validation. Datasets are
never replaced: the converter refuses an existing destination.

    python -m scorista.reader.deepscores_strips convert --workers 16  # refuses an existing dataset
    python -m scorista.reader.deepscores_strips overlays --out "$SCORISTA_LOGS/overlays"
"""

from __future__ import annotations

import argparse
import fcntl
import json
import math
import multiprocessing
import os
import random
import re
import shutil
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

STAFF_SPACE = 20  # px per staff space in a strip
MARGIN_SPACES = 8  # staff spaces kept above and below the staff
STAFF_TOP_ROW = MARGIN_SPACES * STAFF_SPACE  # 160
STAFF_BOTTOM_ROW = STAFF_TOP_ROW + 4 * STAFF_SPACE  # 240
STRIP_HEIGHT = STAFF_BOTTOM_ROW + MARGIN_SPACES * STAFF_SPACE  # 400
MAX_WIDTH = 1280
OVERLAP = 160
MIN_KEPT_AREA = 0.3
CLAMP = 12
VAL_FRACTION = 0.1
SEED = 0
NAME = "deepscores_strips_v1"
# Staff boxes under 16 px high are the single-line (percussion) staves of the source pages
# (1 px high); boxes more than 25% off their page's median height span other ink.
MIN_STAFF_HEIGHT = 16
MAX_HEIGHT_DEVIATION = 0.25

PIECE_RE = re.compile(r"^lg-(\d+)-aug-")
NOTEHEAD_RE = re.compile(r"^notehead(.+?)(OnLine|InSpace)(Small)?$")


# ---------------------------------------------------------------- pure geometry


def parse_comments(comments: str) -> dict[str, str]:
    """'instance:#00006d;duration:8;rel_position:2;' -> {'instance': '#00006d', ...}."""
    out = {}
    for part in comments.split(";"):
        if part:
            key, _, value = part.partition(":")
            out[key] = value
    return out


def piece_id(filename: str) -> str:
    match = PIECE_RE.match(filename)
    if match is None:
        raise ValueError(f"no piece id in file name {filename!r}")
    return match.group(1)


def split_pieces(pieces, fraction: float = VAL_FRACTION, seed: int = SEED) -> set[str]:
    """The held-out (val) pieces: a fixed-seed sample of the sorted distinct pieces."""
    ordered = sorted(set(pieces))
    n_val = max(1, round(len(ordered) * fraction))
    return set(random.Random(seed).sample(ordered, n_val))


def notehead_type(name: str) -> str | None:
    """'noteheadBlackOnLine' -> 'black', 'noteheadHalfInSpaceSmall' -> 'halfSmall'."""
    match = NOTEHEAD_RE.match(name)
    if match is None:
        return None
    base = match.group(1)
    return base[0].lower() + base[1:] + (match.group(3) or "")


def type_prefix(ntype: str) -> str:
    return "notehead" + ntype[0].upper() + ntype[1:]


def position_class_name(ntype: str, kind: str, position: int | None = None) -> str:
    """Class name in the positions label set for a notehead of the given type and kind."""
    prefix = type_prefix(ntype)
    if kind == "notehead":
        return f"{prefix}_p{position:+03d}"
    suffix = {
        "notehead_below": "below",
        "notehead_above": "above",
        "notehead_other_staff": "otherStaff",
    }[kind]
    return f"{prefix}_{suffix}"


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def geometric_position(staff_box, box) -> int:
    """Staff position of a box centre: staff centre minus box centre, in half staff spaces."""
    half_space = (staff_box[3] - staff_box[1]) / 8
    staff_cy = (staff_box[1] + staff_box[3]) / 2
    cy = (box[1] + box[3]) / 2
    return round_half_up((staff_cy - cy) / half_space)


def notehead_kind(owned: bool, rel_position: int) -> str:
    if not owned:
        return "notehead_other_staff"
    if rel_position < -CLAMP:
        return "notehead_below"
    if rel_position > CLAMP:
        return "notehead_above"
    return "notehead"


@dataclass(frozen=True)
class StaffMap:
    """Page coordinates to strip coordinates for one staff box."""

    x0: float
    y0: float
    scale: float
    width: int  # strip width before windowing

    @classmethod
    def from_staff_box(cls, box) -> StaffMap:
        x0, y0, x1, y1 = box
        if y1 <= y0 or x1 <= x0:
            raise ValueError(f"degenerate staff box {box}")
        scale = 4 * STAFF_SPACE / (y1 - y0)
        m = cls(x0, y0, scale, max(1, round((x1 - x0) * scale)))
        top, bottom = m.to_strip(box)[1], m.to_strip(box)[3]
        assert abs(top - STAFF_TOP_ROW) < 1e-6 and abs(bottom - STAFF_BOTTOM_ROW) < 1e-6, box
        return m

    def to_strip(self, box) -> tuple[float, float, float, float]:
        s = self.scale
        return (
            (box[0] - self.x0) * s,
            (box[1] - self.y0) * s + STAFF_TOP_ROW,
            (box[2] - self.x0) * s,
            (box[3] - self.y0) * s + STAFF_TOP_ROW,
        )

    def source_box(self) -> tuple[float, float, float, float]:
        """The page region that the strip shows."""
        s = self.scale
        y_top = self.y0 - STAFF_TOP_ROW / s
        return (self.x0, y_top, self.x0 + self.width / s, y_top + STRIP_HEIGHT / s)


def windows(
    width: int, max_width: int = MAX_WIDTH, overlap: int = OVERLAP
) -> list[tuple[int, int]]:
    """(left edge, width) of the windows covering [0, width).

    Windows start at 0 and every `max_width - overlap` px after that, as long as the previous
    window ends before the strip does; each is `max_width` wide or ends at the strip's end. So
    neighbouring windows share exactly `overlap` px. Width 1281 gives [0, 1280) and [1120, 1281).
    """
    offsets = [0]
    while offsets[-1] + max_width < width:
        offsets.append(offsets[-1] + max_width - overlap)
    return [(off, min(max_width, width - off)) for off in offsets]


def clip_box(box, width: float, height: float):
    """Clip a box to [0, width] x [0, height]; returns (clipped box, kept area fraction).

    The clipped box is None if it is under 1 px in either direction.
    """
    x0, y0 = max(box[0], 0.0), max(box[1], 0.0)
    x1, y1 = min(box[2], width), min(box[3], height)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None, 0.0
    area = (box[2] - box[0]) * (box[3] - box[1])
    return (x0, y0, x1, y1), (x1 - x0) * (y1 - y0) / area


def in_span(staff_box, box) -> bool:
    """Whether the box centre lies within the staff's horizontal extent (ends included)."""
    cx = (box[0] + box[2]) / 2
    return staff_box[0] <= cx <= staff_box[2]


def owners(noteheads, staves) -> dict[str, list[int]]:
    """{notehead id: indices of the staves that own it}.

    A staff owns a notehead if the notehead's centre lies within the staff's horizontal span and
    the position computed from geometry against that staff equals the source's rel_position.
    `noteheads` are (ann_id, name, box, rel_position) tuples.
    """
    out: dict[str, list[int]] = {s[0]: [] for s in noteheads}
    for si, staff in enumerate(staves):
        for ann_id, _, box, rel in noteheads:
            if in_span(staff, box) and geometric_position(staff, box) == rel:
                out[ann_id].append(si)
    return out


def unowned_cause(box, rel: int, skipped_staves) -> str:
    """Why a notehead on a used page has no owner among the used staves.

    `owner_staff_skipped`: a skipped staff box (single line, or height off the page median)
    would own it; `no_matching_staff`: no staff box of the page does.
    """
    for staff in skipped_staves:
        if staff[3] > staff[1] and in_span(staff, box) and geometric_position(staff, box) == rel:
            return "owner_staff_skipped"
    return "no_matching_staff"


def check_vocabulary(names: dict[str, dict[str, set]], counts: dict[str, dict[str, Counter]]):
    """Failures for classes that occur in validation but not in training, per label set.

    `names[label_set][split]` is the set of class names, `counts[label_set][split]` their label
    counts. A validation-only class would have no class id, so its references would vanish.
    """
    failures = []
    for label_set, splits in names.items():
        for n in sorted(splits["val"] - splits["train"]):
            failures.append(
                f"class only in validation: {label_set} {n} ({counts[label_set]['val'][n]} labels)"
            )
    return failures


def centre_in(box, width: float, height: float) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return 0 <= cx < width and 0 <= cy < height


def yolo_line(class_id: int, box, width: float, height: float) -> str:
    cx, cy = (box[0] + box[2]) / 2 / width, (box[1] + box[3]) / 2 / height
    w, h = (box[2] - box[0]) / width, (box[3] - box[1]) / height
    return f"{class_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


# ---------------------------------------------------------------- one page


def render_strip(page: Image.Image, m: StaffMap) -> Image.Image:
    """The full-width strip of one staff, padded with white beyond the page."""
    bx0, by0, bx1, by1 = m.source_box()
    ix0, iy0 = math.floor(bx0) - 1, math.floor(by0) - 1
    ix1, iy1 = math.ceil(bx1) + 1, math.ceil(by1) + 1
    canvas = Image.new("L", (ix1 - ix0, iy1 - iy0), 255)
    px0, py0 = max(ix0, 0), max(iy0, 0)
    px1, py1 = min(ix1, page.width), min(iy1, page.height)
    if px1 > px0 and py1 > py0:
        canvas.paste(page.crop((px0, py0, px1, py1)), (px0 - ix0, py0 - iy0))
    return canvas.resize(
        (m.width, STRIP_HEIGHT),
        Image.Resampling.BICUBIC,
        box=(bx0 - ix0, by0 - iy0, bx1 - ix0, by1 - iy0),
    )


def usable_staves(boxes, counts: Counter | None = None) -> tuple[list, list]:
    """(used, skipped) staff boxes of one page: zero-height boxes are dropped, single-line
    boxes and boxes more than 25% off the page's median height are skipped; used boxes are
    sorted top to bottom."""
    counts = Counter() if counts is None else counts
    staves, skipped = [], []
    for box in boxes:
        if box[3] <= box[1]:
            counts["staves_skipped_zero_height"] += 1
        elif box[3] - box[1] < MIN_STAFF_HEIGHT:
            counts["staves_skipped_single_line"] += 1
            skipped.append(box)
        else:
            staves.append(box)
    if staves:
        median = statistics.median(b[3] - b[1] for b in staves)
        kept = [b for b in staves if abs((b[3] - b[1]) / median - 1) <= MAX_HEIGHT_DEVIATION]
        counts["staves_skipped_height_off_page_median"] += len(staves) - len(kept)
        skipped += [b for b in staves if b not in kept]
        staves = kept
    staves.sort(key=lambda b: (b[1], b[0]))
    return staves, skipped


def convert_page(task: dict, min_kept_area: float = MIN_KEPT_AREA) -> dict:
    """Cut one page into strips, write their images, and return their labels and counts."""
    counts: Counter = Counter()
    drops: Counter = Counter()
    page = Image.open(task["image"]).convert("L")
    if page.size != (task["width"], task["height"]):
        counts["page_size_mismatch"] += 1
    staves, skipped = usable_staves(task["staves"], counts)
    counts["staves_used"] += len(staves)
    symbols = task["symbols"]  # (ann_id, name, box, rel_position or None)
    noteheads = [s for s in symbols if s[3] is not None]
    owner = owners(noteheads, staves)

    stem = task["filename"].removesuffix(".png")
    out_dir = Path(task["out_dir"])
    strips = []
    labelled_other: set[str] = set()
    for si, staff in enumerate(staves):
        m = StaffMap.from_staff_box(staff)
        counts["staff_space_px_" + str(round((staff[3] - staff[1]) / 4))] += 1
        full = render_strip(page, m)
        strip_symbols = [(s, m.to_strip(s[2])) for s in symbols]
        for wi, (off, ww) in enumerate(windows(m.width)):
            labels = []
            for (ann_id, name, _, rel), sbox in strip_symbols:
                wbox = (sbox[0] - off, sbox[1], sbox[2] - off, sbox[3])
                if not centre_in(wbox, ww, STRIP_HEIGHT):
                    continue
                clipped, kept = clip_box(wbox, ww, STRIP_HEIGHT)
                if clipped is None:
                    drops["under_1px"] += 1
                    continue
                if kept < min_kept_area:
                    drops["kept_area_below_30pct"] += 1
                    continue
                if rel is None:
                    labels.append((name, name, "other", clipped))
                    continue
                kind = notehead_kind(si in owner[ann_id], rel)
                if kind == "notehead_other_staff":
                    labelled_other.add(ann_id)
                labels.append(
                    (name, position_class_name(notehead_type(name), kind, rel), kind, clipped)
                )
            strip = f"{stem}__s{si:02d}_w{wi:02d}"
            full.crop((off, 0, off + ww, STRIP_HEIGHT)).save(out_dir / f"{strip}.png")
            strips.append({"name": strip, "width": ww, "offset": off, "labels": labels})

    n_owners = Counter(len(v) for v in owner.values())
    counts["noteheads"] += len(noteheads)
    counts["noteheads_owned_by_one_staff"] += n_owners.get(1, 0)
    counts["noteheads_owned_by_several_staves"] += sum(c for k, c in n_owners.items() if k > 1)
    for ann_id, _, box, rel in noteheads:
        if not owner[ann_id]:
            counts["noteheads_owned_by_no_staff"] += 1
            seen = "labelled_other_staff" if ann_id in labelled_other else "in_no_strip"
            counts[f"noteheads_unowned_{unowned_cause(box, rel, skipped)}_{seen}"] += 1
    return {
        "filename": task["filename"],
        "split": task["split"],
        "strips": strips,
        "counts": counts,
        "drops": drops,
        "several": [f"{task['filename']}:{a}" for a, v in owner.items() if len(v) > 1],
    }


# ---------------------------------------------------------------- whole dataset


def load_pages(source: Path) -> tuple[list[dict], dict[str, int], Counter]:
    """Pages of both official splits with their staff boxes and symbols (deepscores set)."""
    pages: list[dict] = []
    order: dict[str, int] = {}
    counts: Counter = Counter()
    seen: set[str] = set()
    for official in ("train", "test"):
        with open(source / f"deepscores_{official}.json") as f:
            data = json.load(f)
        cats = {
            k: v["name"]
            for k, v in data["categories"].items()
            if v["annotation_set"] == "deepscores"
        }
        for k, name in cats.items():
            order.setdefault(name, int(k))
        anns = data["annotations"]
        for image in data["images"]:
            counts["pages_total"] += 1
            filename = image["filename"]
            if filename in seen:
                counts["pages_skipped_duplicate_file_name"] += 1
                continue
            seen.add(filename)
            staves, symbols = [], []
            for ann_id in image["ann_ids"]:
                ann = anns[ann_id]
                (cat,) = [c for c in ann["cat_id"] if c in cats]
                name = cats[cat]
                box = tuple(float(v) for v in ann["a_bbox"])
                if box[0] < 0 or box[1] < 0 or box[2] > image["width"] or box[3] > image["height"]:
                    counts["annotations_beyond_page"] += 1
                if name == "staff":
                    staves.append(box)
                    continue
                rel = parse_comments(ann["comments"]).get("rel_position")
                if notehead_type(name) is not None:
                    if rel is None:
                        raise ValueError(f"notehead {ann_id} without rel_position")
                    rel = int(rel)
                else:
                    rel = None
                symbols.append((ann_id, name, box, rel))
            pages.append(
                {
                    "filename": filename,
                    "official": official,
                    "width": image["width"],
                    "height": image["height"],
                    "staves": staves,
                    "symbols": symbols,
                }
            )
        del data, anns
    return pages, order, counts


def position_class_order(names, ds_order: dict[str, int]) -> list[str]:
    """Other classes in DeepScores order, then per notehead type: p-12..p+12, below, above,
    otherStaff."""
    others = sorted((n for n in names if "_" not in n), key=lambda n: ds_order[n])
    types = sorted(
        {n.split("_")[0] for n in names if "_" in n},
        key=lambda p: min(v for k, v in ds_order.items() if notehead_type(k) == prefix_type(p)),
    )
    ranked = []
    for prefix in types:
        ranked += [f"{prefix}_p{p:+03d}" for p in range(-CLAMP, CLAMP + 1)]
        ranked += [f"{prefix}_below", f"{prefix}_above", f"{prefix}_otherStaff"]
    return others + [n for n in ranked if n in names]


def prefix_type(prefix: str) -> str:
    """'noteheadHalfSmall' -> 'halfSmall' (inverse of type_prefix)."""
    base = prefix.removeprefix("notehead")
    return base[0].lower() + base[1:]


def kind_of(name: str) -> tuple[str, str | None, int | None]:
    """(kind, type, position) of a positions-set class name."""
    if "_" not in name:
        return "other", None, None
    prefix, suffix = name.split("_")
    ntype = prefix_type(prefix)
    if suffix.startswith("p"):
        return "notehead", ntype, int(suffix[1:])
    kind = {
        "below": "notehead_below",
        "above": "notehead_above",
        "otherStaff": "notehead_other_staff",
    }[suffix]
    return kind, ntype, None


def write_data_yaml(path: Path, dataset_dir: Path, names: list[str]) -> None:
    lines = [
        f"path: {json.dumps(str(dataset_dir))}",
        "train: images/train",
        "val: images/val",
        "names:",
    ]
    lines += [f"  {i}: {json.dumps(n)}" for i, n in enumerate(names)]
    path.write_text("\n".join(lines) + "\n")


def convert(args) -> None:
    """Build into a temporary sibling folder and publish it with one rename.

    An existing destination is never replaced: a new conversion gets a new version name. A lock
    file next to the destination keeps two builders of the same name apart.
    """
    t0 = time.time()
    source, out = Path(args.source), Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = open(out.parent / f".{out.name}.lock", "w")  # held until the process exits
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"another conversion into {out} is running")
    if out.exists():
        sys.exit(f"{out} exists; datasets are never replaced, give the new one a new name")
    tmp = out.parent / f".{out.name}.tmp-{os.getpid()}"
    try:
        report = build(source, tmp, out, args.workers)
        report["seconds"] = round(time.time() - t0, 1)
        (tmp / "REPORT.json").write_text(json.dumps(report, indent=1) + "\n")
        if out.exists():  # cannot happen while the lock is held; checked again before the rename
            raise SystemExit(f"{out} appeared during the conversion; leaving it untouched")
        tmp.rename(out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in ("labels_per_class", "val_pieces")},
            indent=1,
        )
    )
    print(f"wrote {out} in {report['seconds']} s")


def build(source: Path, tmp: Path, final: Path, workers: int) -> dict:
    pages, ds_order, page_counts = load_pages(source)
    print(f"loaded {len(pages)} pages in both official splits", flush=True)
    val_pieces = split_pieces(piece_id(p["filename"]) for p in pages)
    tasks = []
    for split in ("train", "val"):
        for sub in ("classes", "positions"):
            for kind in ("images", "labels"):
                (tmp / sub / kind / split).mkdir(parents=True)
    skipped: Counter = Counter()
    skipped_noteheads: Counter = Counter()  # noteheads on skipped pages, by reason
    for p in pages:
        split = "val" if piece_id(p["filename"]) in val_pieces else "train"
        image = source / "images" / p["filename"]
        reason = None
        if not p["staves"]:
            reason = "no_staff_box"
            if any(s[3] is not None for s in p["symbols"]):
                skipped["no_staff_box_but_noteheads"] += 1
        elif not any(b[3] > b[1] for b in p["staves"]):
            reason = "only_zero_height_staves"
        elif not image.exists():
            reason = "image_missing"
        if reason is not None:
            skipped[reason] += 1
            skipped_noteheads[reason] += sum(s[3] is not None for s in p["symbols"])
            continue
        tasks.append(
            {
                **p,
                "split": split,
                "image": str(image),
                "out_dir": str(tmp / "classes" / "images" / split),
            }
        )
    del pages

    results = []
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        for i, r in enumerate(pool.imap_unordered(convert_page, tasks, chunksize=2)):
            results.append(r)
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(tasks)} pages", flush=True)

    counts: Counter = Counter()
    drops: dict[str, Counter] = {"train": Counter(), "val": Counter()}
    several = []
    for r in results:
        counts.update(r["counts"])
        drops[r["split"]].update(r["drops"])
        several += r["several"]

    names = {"classes": defaultdict(set), "positions": defaultdict(set)}
    for r in results:
        for s in r["strips"]:
            for cls, pos, _, _ in s["labels"]:
                names["classes"][r["split"]].add(cls)
                names["positions"][r["split"]].add(pos)
    label_counts = {k: {s: Counter() for s in ("train", "val")} for k in names}
    for r in results:
        for s in r["strips"]:
            for cls, pos, _, _ in s["labels"]:
                label_counts["classes"][r["split"]][cls] += 1
                label_counts["positions"][r["split"]][pos] += 1
    vocabulary_failures = check_vocabulary(names, label_counts)
    if vocabulary_failures:
        raise SystemExit("\n".join(vocabulary_failures))
    ordered = {
        "classes": sorted(names["classes"]["train"], key=lambda n: ds_order[n]),
        "positions": position_class_order(names["positions"]["train"], ds_order),
    }
    ids = {k: {n: i for i, n in enumerate(v)} for k, v in ordered.items()}

    per_class = {k: {"train": Counter(), "val": Counter()} for k in ordered}
    kinds = {"train": Counter(), "val": Counter()}
    strips_per_split, staves_per_split = Counter(), Counter()
    failures = []
    for r in results:
        split = r["split"]
        for s in r["strips"]:
            strips_per_split[split] += 1
            staves_per_split[split] += s["name"].endswith("_w00")
            lines = {"classes": [], "positions": []}
            for cls, pos, kind, box in s["labels"]:
                for label_set, name in (("classes", cls), ("positions", pos)):
                    if not (
                        box[0] >= -1e-6
                        and box[1] >= -1e-6
                        and box[2] <= s["width"] + 1e-6
                        and box[3] <= STRIP_HEIGHT + 1e-6
                    ):
                        failures.append(f"label box outside image: {s['name']} {name} {box}")
                    lines[label_set].append(
                        yolo_line(ids[label_set][name], box, s["width"], STRIP_HEIGHT)
                    )
                    per_class[label_set][split][name] += 1
                    if label_set == "positions":
                        kinds[split][kind] += 1
            image = tmp / "classes" / "images" / split / f"{s['name']}.png"
            os.link(image, tmp / "positions" / "images" / split / image.name)
            for label_set in ("classes", "positions"):
                text = "\n".join(lines[label_set]) + ("\n" if lines[label_set] else "")
                (tmp / label_set / "labels" / split / f"{s['name']}.txt").write_text(text)

    for label_set, names_ in ordered.items():
        for n in names_:
            if per_class[label_set]["train"][n] == 0:
                failures.append(f"class with zero labels in train: {label_set} {n}")
        for split in ("train", "val"):
            for label in (tmp / label_set / "labels" / split).iterdir():
                if not (tmp / label_set / "images" / split / f"{label.stem}.png").exists():
                    failures.append(f"label file without its image: {label}")
    if several:
        failures.append(f"noteheads owned by several staves: {several[:10]}")
    # pieces with at least one emitted strip
    emitted = [r for r in results if r["strips"]]
    train_pieces = {piece_id(r["filename"]) for r in emitted if r["split"] == "train"}
    val_used = {piece_id(r["filename"]) for r in emitted if r["split"] == "val"}
    if train_pieces & val_used:
        failures.append(f"pieces on both sides: {sorted(train_pieces & val_used)[:10]}")

    for label_set in ordered:
        write_data_yaml(tmp / label_set / "data.yaml", final / label_set, ordered[label_set])
    meta = []
    for i, n in enumerate(ordered["positions"]):
        kind, ntype, position = kind_of(n)
        meta.append({"id": i, "name": n, "kind": kind, "type": ntype, "position": position})
    (tmp / "positions" / "meta.json").write_text(json.dumps({"classes": meta}, indent=1) + "\n")

    space_hist = {
        k.removeprefix("staff_space_px_"): v
        for k, v in sorted(counts.items(), key=lambda kv: kv[0])
        if k.startswith("staff_space_px_")
    }
    nh = {k: v for k, v in sorted(counts.items()) if k.startswith("noteheads")}
    overlaps = []  # px shared by neighbouring windows of one staff
    for r in results:
        by_staff = defaultdict(list)
        for s in r["strips"]:
            by_staff[s["name"].rsplit("_w", 1)[0]].append((s["offset"], s["width"]))
        for wins in by_staff.values():
            wins.sort()
            overlaps += [a[0] + a[1] - b[0] for a, b in zip(wins, wins[1:], strict=False)]
    window_widths = Counter(
        "full" if s["width"] == MAX_WIDTH else "narrower" for r in results for s in r["strips"]
    )
    report = {
        "dataset": NAME,
        "source": "$SCORISTA_DATA/deepscores_v2_dense/ds2_dense (official train and test pooled)",
        "pages": {
            "total_in_json": page_counts["pages_total"],
            "used": len(results),
            "used_per_split": dict(Counter(r["split"] for r in results)),
            "used_but_no_usable_staff": sum(not r["strips"] for r in results),
            "skipped": {
                "duplicate_file_name": page_counts["pages_skipped_duplicate_file_name"],
                **skipped,
            },
            "page_size_mismatch": counts["page_size_mismatch"],
            "annotations_beyond_page": page_counts["annotations_beyond_page"],
        },
        "staves": {
            "used": counts["staves_used"],
            "skipped_zero_height": counts["staves_skipped_zero_height"],
            "skipped_single_line": counts["staves_skipped_single_line"],
            "skipped_height_off_page_median": counts["staves_skipped_height_off_page_median"],
            "used_per_split": dict(staves_per_split),
            "staff_space_px_histogram": space_hist,
        },
        "strips_per_split": dict(strips_per_split),
        "classes_per_label_set": {k: len(v) for k, v in ordered.items()},
        "labels_total": {k: {s: sum(c[s].values()) for s in c} for k, c in per_class.items()},
        "positions_kinds_per_split": {s: dict(c) for s, c in kinds.items()},
        "noteheads_on_used_pages": nh,
        "noteheads_on_skipped_pages": dict(skipped_noteheads),
        "window_overlap_px": (
            {
                "pairs": len(overlaps),
                "min": min(overlaps),
                "median": statistics.median(overlaps),
                "max": max(overlaps),
            }
            if overlaps
            else {"pairs": 0}
        ),
        "window_widths": dict(window_widths),
        "noteheads_owned_by_several_staves_ids": several[:50],
        "dropped_labels": {s: dict(c) for s, c in drops.items()},
        "labels_per_class": {
            k: {s: dict(c[s].most_common()) for s in c} for k, c in per_class.items()
        },
        "pieces_with_strips": {"train": len(train_pieces), "val": len(val_used)},
        "val_pieces": sorted(val_pieces),
        "parameters": {
            "staff_space_px": STAFF_SPACE,
            "margin_staff_spaces": MARGIN_SPACES,
            "strip_height": STRIP_HEIGHT,
            "staff_rows": [STAFF_TOP_ROW, STAFF_BOTTOM_ROW],
            "max_width": MAX_WIDTH,
            "overlap": OVERLAP,
            "min_kept_area": MIN_KEPT_AREA,
            "min_staff_height_source_px": MIN_STAFF_HEIGHT,
            "max_staff_height_deviation_from_page_median": MAX_HEIGHT_DEVIATION,
            "position_clamp": CLAMP,
            "val_fraction": VAL_FRACTION,
            "seed": SEED,
            "resample": "bicubic",
            "box": "a_bbox (deepscores annotation set)",
            "label_rule": "box centre inside the window, clipped to it",
            "windows": "start every max_width - overlap px; last one ends at the staff",
            "ownership": "centre within the staff's horizontal span and geometric "
            "position equal to rel_position",
        },
        "failures": failures,
    }
    if failures:
        print(json.dumps(report, indent=1))
        raise SystemExit(f"{len(failures)} failed checks, first: {failures[:5]}")
    return report


# ---------------------------------------------------------------- overlays

COLOURS = {
    "notehead": (220, 0, 0),
    "notehead_below": (255, 140, 0),
    "notehead_above": (255, 140, 0),
    "notehead_other_staff": (200, 0, 200),
    "other": (0, 90, 230),
}


def read_labels(path: Path) -> list[tuple[int, float, float, float, float]]:
    out = []
    for line in path.read_text().splitlines():
        c, *v = line.split()
        out.append((int(c), *map(float, v)))
    return out


def overlays(args) -> None:
    root = Path(args.dataset) / "positions"
    meta = json.loads((root / "meta.json").read_text())["classes"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    for split in ("train", "val"):
        files = sorted((root / "labels" / split).iterdir())
        last_staff: dict[str, int] = defaultdict(int)
        for f in files:
            page, s = f.stem.split("__s")
            last_staff[page] = max(last_staff[page], int(s[:2]))
        tags = defaultdict(list)
        for f in files:
            labels = read_labels(f)
            kinds = [meta[c]["kind"] for c, *_ in labels]
            names = [meta[c]["name"] for c, *_ in labels]
            page, s = f.stem.split("__s")
            far = any(
                k == "notehead" and abs(meta[c]["position"]) >= 6
                for (c, *_), k in zip(labels, kinds, strict=True)
            )
            if far and "ledgerLine" in names:
                tags["ledger"].append(f)
            xs = sorted(x for (c, x, *_), k in zip(labels, kinds, strict=True) if k == "notehead")
            chord = any(b - a < 0.002 for a, b in zip(xs, xs[1:], strict=False))
            if "beam" in names and chord:
                tags["chordbeam"].append(f)
            if int(s[:2]) in (0, last_staff[page]):
                tags["edge"].append(f)
            if "notehead_other_staff" in kinds:
                tags["otherstaff"].append(f)
            tags["any"].append(f)
        chosen = []
        for tag, n in (("ledger", 2), ("chordbeam", 2), ("edge", 1), ("otherstaff", 1), ("any", 2)):
            pool = [f for f in tags[tag] if f not in [c for _, c in chosen]]
            chosen += [(tag, f) for f in rng.sample(pool, min(n, len(pool)))]
        for k, (tag, f) in enumerate(chosen):
            image = Image.open(root / "images" / split / f"{f.stem}.png").convert("RGB")
            prefix = f"{split}_{k:02d}_{tag}_{f.stem}"
            image.save(out / f"{prefix}_plain.png")
            w, h = image.size
            big = image.resize((2 * w, 2 * h), Image.Resampling.NEAREST)
            draw = ImageDraw.Draw(big)
            for row in range(STAFF_TOP_ROW, STAFF_BOTTOM_ROW + 1, STAFF_SPACE):
                draw.line([(0, 2 * row), (12, 2 * row)], fill=(0, 170, 0), width=2)
            for c, cx, cy, bw, bh in read_labels(f):
                colour = COLOURS[meta[c]["kind"]]
                x0, y0 = 2 * (cx - bw / 2) * w, 2 * (cy - bh / 2) * h
                x1, y1 = 2 * (cx + bw / 2) * w, 2 * (cy + bh / 2) * h
                draw.rectangle([x0, y0, x1, y1], outline=colour, width=1)
                name = meta[c]["name"].removeprefix("notehead")
                draw.text((x0, max(0, y0 - 14)), name, fill=colour, font=font)
            big.save(out / f"{prefix}_boxes.png")
            print(out / f"{prefix}_boxes.png")


def main(argv=None) -> None:
    data = os.environ.get("SCORISTA_DATA")
    if not data:
        sys.exit("export SCORISTA_DATA")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("convert", help="build the strip dataset")
    c.add_argument("--source", default=f"{data}/deepscores_v2_dense/ds2_dense")
    c.add_argument("--out", default=f"{data}/derived/{NAME}")
    c.add_argument("--workers", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", "1")))
    o = sub.add_parser("overlays", help="draw labelled strips for a visual check")
    o.add_argument("--dataset", default=f"{data}/derived/{NAME}")
    o.add_argument("--out", required=True)
    o.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    {"convert": convert, "overlays": overlays}[args.command](args)


if __name__ == "__main__":
    main()
