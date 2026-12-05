"""Write a score folder of stage files (docs/formats.md) from a score and page settings.

    python -m scorista.generator.write SCORE --out DIR --seed N [--pages 1 2 ...]

The command line makes the score's MEI with fixed ids (`source.prepare`, written to
`DIR/source.mei` unless SCORE already is one), samples page settings from the seed
(`pagesettings.sample`), and writes the score folder `DIR/s<seed>`: score.json and, per page,
page.png, page.json, layout.json, symbols.json, text.json, truth.json and events.json. The split
is looked up in splits/quartets.tsv by the score id (the file name without suffix). It prints
a JSON summary: pages, marks by class, events, named exceptions and gaps.

`write_score` writes into a temporary sibling folder, validates it with
`formats.validate_score_set`, and renames it into place only when it is valid.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib.metadata
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from lxml import etree

from scorista import __version__, formats

from . import layout, pagesettings, render, source, stage, svglabels, warp

GREY_LEVELS = 32
SPLITS_FILE = Path(__file__).parents[3] / "splits" / "quartets.tsv"
NEVER_RENDERED = ("real_test_sealed", "excluded")


class WriteError(RuntimeError):
    """The score could not be written as valid stage files."""


def check_split(split: str | None, allow_real_validation: bool = False) -> None:
    """Refuse a score the generator must never render: the sealed test and excluded scores
    always, the real validation works unless explicitly allowed (docs/decisions.md)."""
    if split in NEVER_RENDERED:
        raise PermissionError(f"a score of split {split!r} is never rendered")
    if split == "real_validation" and not allow_real_validation:
        raise PermissionError("a real_validation score is rendered only when explicitly allowed")


def corpus_checksums(data: Path | None = None) -> dict:
    """SHA-256 -> path (under openscore/) of every corpus file, from the pinned SHA256SUMS."""
    data = Path(data or os.environ.get("SCORISTA_DATA", ""))
    sums = data / "openscore" / "SHA256SUMS"
    if not sums.is_file():
        raise PermissionError(f"{sums} is not readable: the input cannot be checked")
    out = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, path = line.split("  ", 1)
        out.setdefault(digest, path)
    return out


def split_of_file(path: Path, data: Path | None = None) -> tuple:
    """(score id, split) of a score file by its bytes: a corpus file is known by its pinned
    SHA-256 whatever its name; a file whose name is a corpus id but whose bytes are not that
    score's is refused; any other file has no split."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    sums = corpus_checksums(data)
    stem = Path(path).name.split(".")[0]
    if digest in sums:
        sid = Path(sums[digest]).name.split(".")[0]
        return sid, split_of(sid)
    if split_of(stem) is not None:
        raise PermissionError(f"{path}: not the bytes of corpus score {stem}")
    return stem, None


def split_of(score_id: str, path: Path = SPLITS_FILE) -> str | None:
    """The split of a score id in the split file; None for a score outside it."""
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        cols = line.split("\t")
        if cols[0] == score_id:
            return cols[1]
    return None


def measure_systems(svgs: list) -> dict:
    """MEI measure id -> number of its system, counted over all pages in reading order."""
    out, k = {}, 0
    for svg in svgs:
        root = etree.fromstring(svg.encode())
        for g in root.iter(f"{{{svglabels.SVG_NS}}}g"):
            if (g.get("class") or "").split() == ["system"]:
                for m in g.iter(f"{{{svglabels.SVG_NS}}}g"):
                    if (m.get("class") or "").split() == ["measure"]:
                        out[m.get("id")] = k
                k += 1
    return out


def quantise(image, levels: int = GREY_LEVELS):
    step = 255 / (levels - 1)
    return image.convert("L").point(lambda v: round(round(v / step) * step))


def render_record(rendered, settings: dict) -> dict:
    return {
        "generator": {"name": "scorista.generator", "version": __version__},
        "renderer": {"name": "verovio", "version": rendered.tk.getVersion()},
        "rasteriser": {"name": "resvg_py", "version": importlib.metadata.version("resvg_py")},
        "music_font": settings["font"],
        "text_font": (settings.get("engraving") or {}).get("text_face")
        or render.resvg_fonts().get("serif_family", "resvg default serif"),
        "options": {
            "verovio": {**render.VRV_OPTIONS, **pagesettings.vrv_options(settings)},
            "page_settings": settings,
        },
        "zoom": rendered.zoom,
        "grey_levels": GREY_LEVELS,
        "seed": settings["seed"],
        "damage": None,
    }


def score_file(score: source.Score, score_id: str) -> dict:
    """score.json: every part and bar of the score with its events and changes."""
    counter = Counter()

    def new_id(prefix):
        counter[prefix] += 1
        return f"{prefix}{counter[prefix]}"

    measures, bars = [], []
    for bar in score.bars:
        for k, number in enumerate(bar.numbers()):
            bars.append({"index": bar.index + k, "number": number})
            for pid, _, n in score.parts:
                sb = bar.staves[n]
                events = sb.events
                if bar.count > 1:  # a multi-bar rest: a whole-bar rest in each of its bars
                    rest = sb.events[0]
                    events = [dataclasses.replace(rest, duration=rest.duration / bar.count)]
                measures.append(
                    {
                        "part": pid,
                        "bar": bar.index + k,
                        "changes": sb.changes if k == 0 else [],
                        "events": [stage.event_json(e, new_id) for e in events],
                    }
                )
    return {
        "format": "scorista-score",
        "version": formats.VERSION,
        "score": score_id,
        "kind": stage.GT,
        "producer": stage.PRODUCER,
        "edited_by": [],
        "parts": [{"id": pid, "name": name} for pid, name, _ in score.parts],
        "bars": bars,
        "measures": measures,
    }


def write_score(
    score_path,
    out_dir,
    settings: dict,
    split: str | None,
    score_id: str | None = None,
    pages: list | None = None,
    variant: str | None = None,
    damage: tuple | None = None,
    allow_real_validation: bool = False,
) -> dict:
    """Render the score at `score_path` (an MEI with an `xml:id` on every element, as
    `source.prepare` writes it) under `settings` (`pagesettings.sample`) and write the score
    folder `out_dir`. `pages` selects page numbers (all by default). Page ids are
    `<score id>/<variant>/<page>` (`<score id>/<page>` without a variant). With `damage`, a
    (preset, seed) pair, every page is damaged (`warp.apply`, the recipe in page.json) and the
    folder holds only the damaged pages; the clean ones are another variant. Returns a
    summary."""
    check_split(split, allow_real_validation)
    t0 = time.process_time()
    score_path, out_dir = Path(score_path), Path(out_dir)
    data = score_path.read_bytes()
    root = etree.fromstring(data)
    if not source.has_all_ids(root):
        raise WriteError(f"{score_path}: not every element has an xml:id; use source.prepare")
    score_id = score_id or score_path.stem
    score = source.walk(data, source.companion(score_path, root))
    rendered = pagesettings.render_score(score_path, settings)
    settings = rendered.settings
    mei = etree.fromstring(rendered.tk.getMEI().encode())
    ctx = stage.Context(
        score=score,
        mei=mei,
        source_ids={el.get(source.XMLID) for el in root.iter() if el.get(source.XMLID)},
        measure_system=measure_systems(rendered.svgs),
        font=settings["font"],
    )
    record = render_record(rendered, settings)
    numbers = pages or list(range(1, len(rendered.svgs) + 1))
    if not set(numbers) <= set(range(1, len(rendered.svgs) + 1)):
        raise ValueError(f"pages {numbers}: the score has {len(rendered.svgs)} pages")
    tmp = out_dir.with_name(f".{out_dir.name}.tmp-{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    summary = {
        "score": score_id,
        "variant": variant,
        "split": split,
        "settings": settings,
        "pages": len(numbers),
        "pages_in_score": len(rendered.svgs),
        "marks": Counter(),
        "events_page": 0,
        "events_score": 0,
        "events_counted": score.counted["events"],
        "notes_counted": score.counted["notes"],
        "exceptions": Counter(score.exceptions),
        "gaps": dict(score.gaps),
    }
    try:
        for number in numbers:
            page_id = "/".join(p for p in (score_id, variant, f"{number:04d}") if p)
            svg = rendered.svgs[number - 1]
            page = svglabels.parse_page(svg, rendered.zoom)
            if page.unlabelled:
                raise WriteError(
                    f"{page_id}: drawn primitives without a label: {page.unlabelled[:5]}"
                )
            lay = layout.page_layout(page, rendered.tk.getMEI(), settings)
            builder = stage.PageBuilder(page, lay, rendered.zoom, ctx, page_id)
            files = builder.build()
            summary["exceptions"].update(builder.exceptions)
            image = quantise(render.rasterise(page.svg(), rendered.zoom))
            page_json = {
                "format": "scorista-page",
                "version": formats.VERSION,
                "id": page_id,
                "width": page.width,
                "height": page.height,
                "source": "render",
                "score": {
                    "id": score_id,
                    "file": score_path.name,
                    "sha256": hashlib.sha256(data).hexdigest(),
                },
                "page_number": number,
                "split": split,
                "render": record,
            }
            if damage:
                preset, seed = damage
                seed = warp.damage_seed(seed, preset, number)
                recipe = warp.sample(files, image, preset, seed)
                files, page_json, image = warp.apply(
                    files, page_json, image, recipe, seed, summary["exceptions"], preset
                )
            folder = tmp / "pages" / f"{number:04d}"
            folder.mkdir(parents=True)
            image.save(folder / formats.IMAGE_NAME, optimize=True)
            formats.dump(page_json, folder / "page.json")
            for fmt, obj in files.items():
                formats.dump(obj, folder / formats.FILE_NAMES[fmt])
            summary["marks"].update(m["cls"] for m in files["scorista-symbols"]["marks"])
            summary["events_page"] += sum(
                len(c["events"]) for c in files["scorista-events"]["cells"]
            )
        score_json = score_file(score, score_id)
        summary["events_score"] = sum(len(m["events"]) for m in score_json["measures"])
        formats.dump(score_json, tmp / "score.json")
        problems = formats.validate_score_set(tmp)
        if problems:
            raise WriteError(f"{out_dir}: {len(problems)} problems:\n" + "\n".join(problems[:30]))
        old = out_dir.with_name(f".{out_dir.name}.old-{os.getpid()}")
        if out_dir.exists():  # the old folder stays in place until the new one is
            out_dir.rename(old)
        tmp.rename(out_dir)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    summary["seconds"] = round(time.process_time() - t0, 2)
    summary["bytes"] = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
    summary["marks"] = dict(sorted(summary["marks"].items()))
    summary["exceptions"] = dict(summary["exceptions"])
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("score", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="the score's folder")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--pages", type=int, nargs="+")
    ap.add_argument("--real-validation", action="store_true", help="allow a real_validation score")
    args = ap.parse_args(argv)
    if args.out.resolve().is_relative_to(SPLITS_FILE.parents[1].resolve()):
        raise PermissionError(f"{args.out}: rendered data never goes into the repository")
    score_id, split = split_of_file(args.score)
    check_split(split, args.real_validation)
    args.out.mkdir(parents=True, exist_ok=True)
    src = source.prepare(args.score, args.out / "source.mei")
    summary = write_score(
        src,
        args.out / f"s{args.seed}",
        pagesettings.sample(args.seed),
        split,
        score_id=score_id,
        pages=args.pages,
        variant=f"s{args.seed}",
        allow_real_validation=args.real_validation,
    )
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
