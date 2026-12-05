"""Look at, measure and time the second reader's training strips (strips_v2), without training.

    python -m scorista.reader.check_v2 sheets --set m1-quartets-v2 --out DIR [--n 48] [--ignored 12]
    python -m scorista.reader.check_v2 ink [--seeds 12] [--px-per-space 30]
    python -m scorista.reader.check_v2 throughput --set m1-quartets-v2 --workers 15 22 27

`sheets` draws the first training strips of epoch 0 (as the loader makes them) into contact
sheets of four strips each: `train_NN.png`, an equal share per preset of the mix (in the mix's
order), with every target box and a short class name (noteheads by type letter and staff
position, `b+3` for notehead.black_p+03); `ignored_NN.png` with the ignore regions filled red
and the targets thin grey; `dense_NN.png`, the densest 400 px of the strips with the most
targets, enlarged three times. `labels.json` holds per preset the ignore counts, the targets
without dark pixels, and each notehead's offset from the row of its class's position measured
on the strip's own (moved) staff lines at the notehead's x, with the count of noteheads whose
measured position differs from their class.

`ink` measures how far damaged ink reaches beyond the target boxes on the trio fixture
(`InkFixture`), per preset.

`throughput` times the training dataset (Ultralytics transforms and collation included) in a
torch DataLoader with each number of workers, for `--batches` batches of `--batch` strips.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from scorista.reader import strips_v2 as sv
from scorista.reader.diagnostics import GROUPS_V2, group_of

CROP_WIDTH = 400  # px of a strip in an enlarged crop
STEP = sv.PARAMS.staff_space / 2  # px per staff position
COLOURS = {
    "noteheads": (220, 0, 0),
    "stems": (0, 110, 220),
    "beams": (0, 150, 150),
    "flags": (150, 90, 0),
    "accidentals": (140, 0, 200),
    "clefs": (0, 140, 0),
    "rests": (230, 120, 0),
    "dots": (200, 0, 150),
    "curves": (90, 90, 255),
    "ledgers": (120, 120, 120),
    "time_signatures": (0, 100, 0),
    "hairpins": (160, 60, 60),
    "articulations_ornaments": (255, 0, 255),
    "other": (100, 100, 0),
}


def short(name: str) -> str:
    if name.startswith("notehead."):
        kind, _, pos = name.partition("_")
        letter = {"black": "b", "half": "h", "whole": "w", "doublewhole": "W"}.get(
            kind.split(".")[1], kind.split(".")[1][:2]
        )
        letter += "s" if kind.endswith(".small") else ""
        return letter + (pos[1:].lstrip("+0") or "0" if pos.startswith("p") else pos[:2])
    return name.replace("accidental.", "").replace("artic.", "")[:8]


def draw(strip: sv.Strip, caption: str, ignored: bool) -> Image.Image:
    im = Image.fromarray(strip.image).convert("RGB")
    d = ImageDraw.Draw(im, "RGBA")
    if ignored:
        for b in strip.ignore:
            d.rectangle(b, fill=(255, 0, 0, 70), outline=(255, 0, 0, 255))
        for _, b in strip.targets:
            d.rectangle(b, outline=(140, 140, 140, 255))
    else:
        for name, b in strip.targets:
            c = COLOURS[group_of(name, GROUPS_V2)]
            d.rectangle(b, outline=(*c, 255))
            if name not in ("stem", "beam", "ledger", "curve"):
                d.text((b[0], b[1] - 10), short(name), fill=(*c, 255))
    d.text((4, 2), caption, fill=(0, 0, 0, 255))
    return im


def sheet(images: list[Image.Image]) -> Image.Image:
    out = Image.new("RGB", (sv.INPUT_WIDTH, sum(i.height + 6 for i in images)), "white")
    y = 0
    for im in images:
        out.paste(im, (0, y))
        y += im.height + 6
    return out


def training_strips(set_folder: Path, n: int, workers: int):
    """The first `n` strips of training epoch 0, as the loader draws them."""
    from scorista.reader.train_v2 import BATCH, SEED, ReaderV2Task, strips_of

    task = ReaderV2Task()
    per_page = strips_of(sv.set_pages(set_folder, "train"), "train", workers)
    flat, pages, offset = [], [], 0
    for strips in per_page:
        pages.append(list(range(offset, offset + len(strips))))
        flat += strips
        offset += len(strips)
    order = sv.epoch_order([pages], [1.0], SEED, 0, BATCH)
    cache: dict = {}
    for slot, i in enumerate(order[:n]):
        ref = flat[i]
        rng = np.random.default_rng([SEED, 0, slot])
        preset = sv.draw_preset(rng, task.mix)
        if ref.page not in cache:
            cache = {**dict(list(cache.items())[-7:]), ref.page: sv.Page.load(ref.page)}
        yield slot, ref, preset, sv.make_strip(cache[ref.page], ref, preset, rng)


def line_position(lines: list[np.ndarray], x: float, y: float) -> float:
    """The staff position of (x, y) measured from the strip's own (moved) staff lines at x:
    0 on the middle line, one per half gap upwards."""
    ys = [float(np.interp(x, line[:, 0], line[:, 1])) for line in lines]
    return (ys[2] - y) / ((ys[4] - ys[0]) / 8)


def densest(s: sv.Strip, width: int = CROP_WIDTH) -> int:
    """The left edge of the `width` px window of a strip with the most target centres."""
    xs = np.array([(b[0] + b[2]) / 2 for _, b in s.targets])
    lefts = np.arange(0, sv.INPUT_WIDTH - width + 1, 16)
    return int(lefts[np.argmax([((xs >= x) & (xs < x + width)).sum() for x in lefts])])


def sheets(set_folder: Path, out: Path, n: int, n_ignored: int, scan: int, workers: int) -> dict:
    """Contact sheets of the first `scan` training strips: `n` with targets (an equal share
    per preset of the mix), `n_ignored` with ignore regions, `n_ignored` crops of the densest
    places enlarged three times; label statistics in labels.json."""
    out.mkdir(parents=True, exist_ok=True)
    per_preset = n // len(sv.MIX)
    shown, ignored, dense = defaultdict(list), [], []
    stats = defaultdict(Counter)
    offsets, wrong, lines = defaultdict(list), Counter(), defaultdict(list)
    yielded = 0
    for slot, ref, preset, s in training_strips(set_folder, scan, workers):
        yielded += 1
        caption = (
            f"slot {slot} {preset} {'/'.join(Path(ref.page).parts[-4:])} {ref.staff}:{ref.piece}"
        )
        stats[preset]["strips"] += 1
        stats[preset].update(s.counts)
        stats[preset]["redrawn"] += s.record["redraws"] > 0
        lines[preset].append(s.record["line"])
        for name, (x0, y0, x1, y1) in s.targets:
            ink = (s.image[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))] < 128).any()
            stats[preset]["targets_without_dark_pixels"] += not ink
            if name.startswith("notehead.") and "_p" in name:
                p = int(name.split("_p")[1])
                measured = line_position(s.lines, (x0 + x1) / 2, (y0 + y1) / 2)
                offsets[preset].append((measured - p) * STEP)
                wrong[preset] += round(measured) != p
        if len(shown[preset]) < per_preset:
            shown[preset].append(draw(s, caption, False))
        if len(ignored) < n_ignored and s.ignore:
            ignored.append(draw(s, caption + f" ignored {len(s.ignore)}", True))
        dense.append((len(s.targets), slot, caption, s))
        dense = sorted(dense, key=lambda t: (-t[0], t[1]))[:n_ignored]
    strips = [im for p in sv.MIX for im in shown[p]]
    for k in range(0, len(strips), 4):
        sheet(strips[k : k + 4]).save(out / f"train_{k // 4:02d}.png")
    for k in range(0, len(ignored), 4):
        sheet(ignored[k : k + 4]).save(out / f"ignored_{k // 4:02d}.png")
    for k, (_, _, caption, s) in enumerate(dense):
        x = densest(s)
        crop = draw(s, caption, False).crop((x, 0, x + CROP_WIDTH, sv.INPUT_HEIGHT))
        crop.resize((3 * crop.width, 3 * crop.height), Image.NEAREST).save(
            out / f"dense_{k:02d}.png"
        )
    report = {"strips_scanned": yielded, "per_preset": {}}
    for preset, c in stats.items():
        o = np.abs(np.array(offsets[preset]))
        report["per_preset"][preset] = {
            **c,
            "staff_line_spaces": {
                "median": float(np.nanmedian(lines[preset])) if c["strips"] else None,
                "p90": float(np.nanpercentile(lines[preset], 90)) if c["strips"] else None,
                "above_max": int(np.sum(np.array(lines[preset]) > sv.versions.MAX_LINE)),
            },
            "notehead_offset_from_mapped_lines_px": {
                "n": int(len(o)),
                "median": float(np.median(o)) if len(o) else None,
                "p99": float(np.percentile(o, 99)) if len(o) else None,
                "max": float(o.max()) if len(o) else None,
                "wrong_position": wrong[preset],
            },
        }
    (out / "labels.json").write_text(json.dumps(report, indent=1))
    return report


class InkFixture:
    """The trio fixture rendered by the generator, and copies of it with groups of marks taken
    out (hidden in the SVG and rasterised again), to attribute damaged ink to marks: the same
    draw on the page without a mark leaves exactly that mark's damaged ink as the difference.
    `px_per_space` renders the fixture at that resolution (None: as stored)."""

    def __init__(self, px_per_space: float | None = None):
        import runpy
        import tempfile

        from scorista.generator import pagesettings, render, svglabels, write

        root = Path(__file__).resolve().parents[3]
        cfg = runpy.run_path(str(root / "tests/formats/build_fixture.py"))
        settings = {**cfg["SETTINGS"], **({"px_per_space": px_per_space} if px_per_space else {})}
        with tempfile.TemporaryDirectory() as tmp:
            write.write_score(cfg["SCORE"], tmp, settings, None, score_id="fixture_trio")
            self.page = sv.Page.load(Path(tmp) / "pages/0001")
        rendered = pagesettings.render_score(cfg["SCORE"], settings)
        svg = svglabels.parse_page(rendered.svgs[0], rendered.zoom)

        def raster():
            image = render.rasterise(svg.svg(), rendered.zoom)
            return np.asarray(write.quantise(image).convert("L")).astype(np.int16)

        base = raster()
        if not np.array_equal(base, self.page.gray):
            raise RuntimeError("the re-rendered fixture differs from its stored page")
        prims = [
            (b, e)
            for lab in svg.labels
            for b, e in zip(lab.part_boxes, lab.elems, strict=False)
            if b
        ]
        marks = {m["id"]: m for m in self.page.symbols["marks"]}
        far = 2.6 * self.page.staff_space  # marks of one group lie this far apart

        def gap(a, b):
            return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3])

        elems, groups = {}, []
        for i, m in marks.items():
            dist, best = min(((np.max(np.abs(np.subtract(b, m["box"]))), e) for b, e in prims),
                             key=lambda t: t[0])  # fmt: skip
            if dist < 2:
                elems[i] = [best]
            else:
                lab = min(
                    (x for x in svg.labels if x.box),
                    key=lambda x: np.max(np.abs(np.subtract(x.box, m["box"]))),
                )
                if np.max(np.abs(np.subtract(lab.box, m["box"]))) > 4:
                    continue  # no drawing found for this mark: not measured
                elems[i] = lab.elems
            for g in groups:
                if all(gap(m["box"], marks[j]["box"]) > far for j in g):
                    g.append(i)
                    break
            else:
                groups.append([i])
        self.group_of, self.without = {}, []
        for k, ids in enumerate(groups):
            hidden = {e for i in ids for e in elems[i]}
            saved = {e: e.get("visibility") for e in hidden}
            for e in hidden:
                e.set("visibility", "hidden")
            gone = raster()
            for e, v in saved.items():
                e.attrib.pop("visibility") if v is None else e.set("visibility", v)
            gray = np.clip(self.page.gray + gone - base, 0, 255).astype(np.uint8)
            self.without.append(
                sv.Page(self.page.folder, gray, self.page.layout, self.page.symbols)
            )
            self.group_of.update(dict.fromkeys(ids, k))

    def refs(self) -> list[sv.StripRef]:
        layout = self.page.layout
        staves = [s["id"] for y in layout["systems"] for s in y["staves"]]
        return [
            sv.StripRef(self.page.folder, s, k)
            for s in staves
            for k in range(len(list(sv.iter_cuts(sv.staff_layout(layout, s), None, sv.PARAMS))))
        ]

    def measure(self, preset: str, seeds) -> dict:
        """For every target whose damaged ink can be attributed (dark pixels that the same
        draw without the mark leaves light, connected to the mark's box): by how much that
        ink reaches
        beyond its box (`beyond_1px`, `beyond_2px`: shares of boxes, `worst_px`) and by how
        much the box reaches beyond the ink (`oversize_px`: mean over boxes of the mean over
        the four sides)."""
        n = beyond1 = beyond2 = 0
        worst, over = 0.0, []
        for seed in seeds:
            for ref in self.refs():
                s = sv.make_strip(self.page, ref, preset, [5, seed])
                groups = {self.group_of[i] for i in s.ids if i in self.group_of}
                rest = {g: sv.make_strip(self.without[g], ref, preset, [5, seed]) for g in groups}
                for (_, (x0, y0, x1, y1)), i in zip(s.targets, s.ids, strict=True):
                    if i not in self.group_of:
                        continue
                    left, top = max(0, int(x0) - 20), max(0, int(y0) - 20)
                    win = np.s_[top : int(y1) + 21, left : int(x1) + 21]
                    a = s.image[win].astype(np.int16)
                    delta = rest[self.group_of[i]].image[win].astype(np.int16) - a
                    # the mark's ink: attributable dark pixels connected to its box (a change
                    # it causes elsewhere, as joint fill decided anew between other marks,
                    # is not its ink)
                    _, comp = cv2.connectedComponents(((a < 128) & (delta >= 48)).astype(np.uint8))
                    inner = comp[
                        int(y0) - top : math.ceil(y1) - top, int(x0) - left : math.ceil(x1) - left
                    ]
                    yy, xx = np.nonzero(np.isin(comp, inner[inner > 0]))
                    if not len(xx):
                        continue
                    xx, yy = xx + left + 0.5, yy + top + 0.5
                    reach = max(x0 - xx.min(), xx.max() - x1, y0 - yy.min(), yy.max() - y1)
                    n += 1
                    beyond1 += reach > 1
                    beyond2 += reach > 2
                    worst = max(worst, float(reach))
                    sides = [xx.min() - x0, x1 - xx.max(), yy.min() - y0, y1 - yy.max()]
                    over.append(float(np.mean(np.clip(sides, 0, None))))
        return {
            "boxes": n,
            "beyond_1px": beyond1 / max(n, 1),
            "beyond_2px": beyond2 / max(n, 1),
            "worst_px": worst,
            "oversize_px": float(np.mean(over)) if over else None,
        }


def enlarge_pages(k: float) -> None:
    """Make Page.load return every page enlarged k times (pixels, layout and marks), to time
    the loader at a higher render resolution than the set's."""
    import cv2

    from scorista.cells import map_stage_data

    load = sv.Page.load.__func__

    def enlarged(cls, folder):
        p = load(cls, folder)
        gray = cv2.resize(p.gray, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
        layout, symbols = map_stage_data(p.layout, p.symbols, lambda xy: np.asarray(xy) * k)
        return cls(p.folder, gray, layout, symbols)

    sv.Page.load = classmethod(enlarged)


def throughput(set_folder: Path, worker_counts: list[int], batches: int, batch: int) -> dict:
    import torch
    from ultralytics.cfg import get_cfg

    from scorista.reader.train_v2 import AUGMENT, ReaderV2Task, v2_classes

    task = ReaderV2Task(sets=[(set_folder.name, 1.0)])
    task.describe_data(set_folder)
    ns = v2_classes(task)
    hyp = get_cfg(overrides={**AUGMENT, "imgsz": sv.INPUT_WIDTH})
    data = {"names": dict(enumerate(sv.CLASSES)), "nc": len(sv.CLASSES), "channels": 3}
    out = {}
    for w in worker_counts:
        ds = ns.RenderedStrips(
            task.train, None, data=data, imgsz=sv.INPUT_WIDTH, batch_size=batch, augment=True,
            hyp=hyp, rect=True, cache=None, stride=32, pad=0.0, prefix="train: ",
        )  # fmt: skip
        sampler = torch.utils.data.BatchSampler(
            ns.MixSampler(lambda: 0, batch), batch, drop_last=True
        )
        loader = torch.utils.data.DataLoader(
            ds, batch_sampler=sampler, num_workers=w, collate_fn=ds.collate_fn, prefetch_factor=4
        )
        it = iter(loader)
        for _ in range(4 * w):  # start every worker and fill its texture cache
            next(it)
        t0 = time.perf_counter()
        for _ in range(batches):
            next(it)
        rate = batches * batch / (time.perf_counter() - t0)
        out[w] = {"strips_per_second": rate, "per_worker": rate / w}
        print(f"{w} workers: {rate:.1f} strips/s ({rate / w:.1f} per worker)", flush=True)
        del it, loader
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("sheets")
    a.add_argument("--set", default="m1-quartets-v2")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--n", type=int, default=48)
    a.add_argument("--ignored", type=int, default=12)
    a.add_argument("--scan", type=int, default=600, help="strips drawn for the label statistics")
    c = sub.add_parser("ink", help="how far damaged ink reaches beyond the target boxes")
    c.add_argument("--seeds", type=int, default=12)
    c.add_argument("--px-per-space", type=float, nargs="+", default=[None])
    b = sub.add_parser("throughput")
    b.add_argument("--set", default="m1-quartets-v2")
    b.add_argument("--workers", type=int, nargs="+", default=[1, 4, 8, 12])
    b.add_argument("--batches", type=int, default=40)
    b.add_argument("--batch", type=int, default=32)
    b.add_argument("--enlarge", type=float, default=1.0, help="enlarge every page this many times")
    args = ap.parse_args(argv)
    cpus = int(os.environ.get("SLURM_CPUS_PER_TASK", "4"))
    sv.widen_texture_cache()
    if args.cmd != "ink":
        folder = Path(os.environ["SCORISTA_DATA"]) / "rendered" / args.set
    if args.cmd == "ink":
        report = {}
        for px in args.px_per_space:
            fixture = InkFixture(px)
            report[str(px or "stored")] = {
                p: fixture.measure(p, range(1 if p == "clean" else args.seeds)) for p in sv.MIX
            }
            print(json.dumps(report[str(px or "stored")]), flush=True)
    elif args.cmd == "sheets":
        report = sheets(folder, args.out, args.n, args.ignored, args.scan, cpus)
    else:
        if args.enlarge != 1:
            enlarge_pages(args.enlarge)
        report = throughput(folder, args.workers, args.batches, args.batch)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
