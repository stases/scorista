"""Publish a YOLO dataset from page folders. The input pages are read-only."""

import hashlib
import json
import os
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from scorista import formats
from scorista.formats.schema import SYMBOLS

from .cutter import DEFAULT_PARAMS, _Coverage, _inputs, _render, _samples, _split_parent
from .labels import IGNORE

SPLITS = {"render_train": "train", "render_validation": "val", "real_validation": "val"}


def _classes(vocab):
    rows = sorted(vocab["classes"], key=lambda r: r["id"])
    if not rows or any(type(r["id"]) is not int or r["id"] != i for i, r in enumerate(rows)):
        raise ValueError("vocabulary ids must be consecutive integers from zero")
    classes = []
    ids = {}
    names = set()
    for r in rows:
        name = r["name"]
        source = r.get("cls", name)
        key = (source, r.get("position"))
        if not name or name in names or key in ids or IGNORE in (name, source):
            raise ValueError(f"duplicate, empty or reserved vocabulary class: {r}")
        names.add(name)
        ids[key] = r["id"]
        classes.append({"kind": "other", "type": None, "position": None, **r})
    return classes, ids


def _write_labels(dest, stem, cut, labels, ids, page):
    lines = []
    for mark in labels["targets"]:
        source = mark["cls"]
        class_id = ids.get((source, mark["position"]), ids.get((source, None)))
        if class_id is None:
            raise ValueError(f"{page}: no vocabulary id for {mark['cls']}")
        x0, y0, x1, y1 = mark["box"]
        w, h = cut["width"], cut["height"]
        coords = ((x0 + x1) / (2 * w), (y0 + y1) / (2 * h), (x1 - x0) / w, (y1 - y0) / h)
        lines.append(f"{class_id} " + " ".join(f"{n:.12g}" for n in coords) + "\n")
    (dest / f"{stem}.txt").write_text("".join(lines), encoding="utf-8")


def _prepare_label_set(dest, vocab, params):
    classes, ids = _classes(vocab)
    for split in ("train", "val"):
        for sub in ("images", "labels", "annotations"):
            (dest / sub / split).mkdir(parents=True)
    spec = "path: null\ntrain: images/train\nval: images/val\nnames:\n"
    spec += "".join(f"  {r['id']}: {json.dumps(r['name'])}\n" for r in classes)
    (dest / "data.yaml").write_text(spec, encoding="utf-8")
    formats.dump({**vocab, "classes": classes, "parameters": asdict(params)}, dest / "meta.json")
    return ids


def export_dataset(
    pages,
    name,
    vocabulary=None,
    params=DEFAULT_PARAMS,
    *,
    label_set="classes",
    label_sets=None,
    max_width=None,
    data_root=None,
):
    """Publish one or more named vocabularies together. Width limits apply to emitted images."""
    if label_sets is None:
        if vocabulary is None:
            raise ValueError("a vocabulary or label_sets mapping is required")
        label_sets = {label_set: vocabulary}
    elif vocabulary is not None or not label_sets or label_set != "classes":
        raise ValueError("supply either a single vocabulary or a nonempty label_sets mapping")
    for part in (name, *label_sets):
        if not part or part in (".", "..") or Path(part).name != part:
            raise ValueError("name and label_set must be single directory names")
    if max_width is None:
        max_width = params.max_width
    if max_width is not None and (type(max_width) is not int or max_width < 1):
        raise ValueError("export max_width must be a positive integer")
    derived = Path(data_root if data_root is not None else os.environ["SCORISTA_DATA"]) / "derived"
    final = derived / name
    if os.path.lexists(final):
        raise FileExistsError(final)
    vocabs = {key: formats.load(path) for key, path in label_sets.items()}
    derived.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{name}-", dir=derived) as temp:
        dataset = Path(temp) / name
        sets = {
            dataset / key: _prepare_label_set(dataset / key, vocab, params)
            for key, vocab in vocabs.items()
        }
        first = next(iter(sets))
        missing = Counter(dict.fromkeys(params.kinds, 0))
        clipped = Counter()
        seen = set()
        totals = {
            split: Counter(pages=0, images=0, targets=0, ignore=0) for split in ("train", "val")
        }
        kinds = Counter()
        for folder in pages:
            folder = Path(folder)
            page = formats.load(folder / "page.json")
            split = SPLITS.get(page["split"])
            if split is None:
                raise ValueError(f"{page['id']}: cannot export split {page['split']!r}")
            pid = page["id"]
            if pid in seen:
                raise ValueError(f"duplicate page id {pid}")
            seen.add(pid)
            files = _inputs(folder)
            if SYMBOLS not in files or any(
                files[SYMBOLS]["vocabulary"] != v["vocabulary"] for v in vocabs.values()
            ):
                raise ValueError(f"{pid}: missing symbols or mismatched vocabulary")
            totals[split]["pages"] += 1
            prefix = hashlib.sha256(pid.encode()).hexdigest()
            coverage = _Coverage(files[SYMBOLS], params)
            with Image.open(folder / formats.IMAGE_NAME) as image:
                for cut, residual, parent, labels in _samples(files, params, coverage):
                    if _split_parent(cut, params):
                        continue
                    if max_width is not None and cut["width"] > max_width:
                        raise ValueError(
                            f"{pid}: {cut['kind']} cut {cut['id']} is {cut['width']} px wide, "
                            f"exceeding export maximum {max_width} px"
                        )
                    stem = f"{prefix}-{cut['id']}"
                    png = Path("images") / split / f"{stem}.png"
                    ann = Path("annotations") / split / f"{stem}.json"
                    _render(image, cut).save(first / png)
                    formats.dump(
                        {
                            "page": pid,
                            "cut": {**cut, "image": png.as_posix()},
                            "parent": parent,
                            "line_fit": residual,
                            **labels,
                        },
                        first / ann,
                    )
                    for dest, ids in sets.items():
                        if dest != first:
                            (dest / png).hardlink_to(first / png)
                            (dest / ann).hardlink_to(first / ann)
                        _write_labels(dest / "labels" / split, stem, cut, labels, ids, pid)
                    totals[split].update(
                        images=1, targets=len(labels["targets"]), ignore=len(labels["ignore"])
                    )
                    kinds[cut["kind"]] += 1
            counts = coverage.counts()
            missing.update(counts["owned_without_target"])
            clipped.update(counts["vertically_clipped_by_margin"])
        formats.dump(
            {
                "splits": totals,
                "images_by_kind": dict(sorted(kinds.items())),
                "owned_without_target": missing,
                "vertically_clipped_by_margin": clipped,
            },
            dataset / "REPORT.json",
        )
        # A concurrent publisher's completed (nonempty) directory cannot be replaced by rename.
        if os.path.lexists(final):
            raise FileExistsError(final)
        dataset.rename(final)
    return final
