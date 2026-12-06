"""The only way the scan-look scripts reach real pages: a manifest of the two validation works,
checked before every open.

`manifest(data)` reads `real_pages/validation/pages.tsv` and the LEGATO index
(`legato_quartets/works.tsv`, `pages.jsonl`) and returns one entry per (work, page) of
Haydn Op. 76 No. 2 (IMSLP28078) and Dvořák Op. 51 (IMSLP407265). It opens no image. Any row
of another work, any image path outside that work's validation folder, and any LEGATO page
whose work in `works.tsv` is not the same allowed work stops it with `SealedAccess`. The page's
MusicXML (`xml`) is the one its LEGATO index entry names, also inside `legato_quartets/pages`.

`read_real(path, pages, reader)` rejects links and opens the path only if it is one of the
manifest's files (images and MusicXML). `check_render(path, root)` admits only PNGs inside the
derived render folder. `check_cache(keys, pages)` rejects a measurement cache that names any
real file outside the manifest. None of these is an `assert`, so `python -O` keeps them.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

ALLOWED = {"IMSLP28078": "Haydn_Op76No2", "IMSLP407265": "Dvorak_Op51"}
RENDERS = "derived/scan_look_m1/pages"  # under SCORISTA_DATA


class SealedAccess(Exception):
    """A path or index row outside the two validation works."""


@dataclass(frozen=True)
class RealPage:
    work: str
    page: int
    full: Path  # the full-resolution page (resolved)
    low: Path  # its LEGATO page, 1024 px wide (resolved)
    scale: float  # full-page px per LEGATO px
    xml: Path | None = None  # its LEGATO MusicXML (resolved), when the index names one


def pinned(path: Path) -> Path:
    """Check each component in order, without following a link into another tree."""
    path = Path(path).absolute()
    if ".." in path.parts:
        raise SealedAccess(f"parent traversal in {path}")
    for parent in reversed(path.parents):
        if parent.is_symlink():
            raise SealedAccess(f"linked directory: {parent}")
    if path.is_symlink():
        raise SealedAccess(f"linked file: {path}")
    if path.is_file() and path.stat().st_nlink != 1:
        raise SealedAccess(f"file has another name: {path}")
    return path


def manifest(data: Path) -> dict[tuple[str, int], RealPage]:
    data = Path(data).absolute()
    validation = data / "real_pages/validation"
    leg = data / "legato_quartets"
    with pinned(validation / "pages.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    with pinned(leg / "works.tsv").open() as f:
        works = {
            r["filename"]: (i, r["imslp_file_id"])
            for i, r in enumerate(csv.DictReader(f, delimiter="\t"))
        }
    wanted = {r["legato_file"] for r in rows}
    legato = {}
    with pinned(leg / "pages.jsonl").open() as f:
        for i, line in enumerate(f):
            entry = json.loads(line)
            if entry["filename"] in wanted:
                legato[entry["filename"]] = (i, entry)
    out = {}
    for r in rows:
        imslp, work = r["imslp_file"], r["work"]
        if ALLOWED.get(imslp) != work:
            raise SealedAccess(f"pages.tsv names {imslp} {work}, not a validation work")
        page = int(r["pdf_page"])
        full = validation / work / f"page-{page:03d}.png"
        if data / r["image"] != full or (work, page) in out:
            raise SealedAccess(f"invalid or duplicate validation page {r['image']}")
        name = r["legato_file"]
        if name != f"{imslp}_{work} {page}" or name not in legato:
            raise SealedAccess(f"wrong LEGATO page for {work} {page}: {name}")
        i, entry = legato[name]
        if works.get(name) != (i, imslp):
            raise SealedAccess(f"LEGATO index mismatch for {name}")
        # The exporter numbers the page directories in the order of both indexes.
        folder = Path("pages") / f"{i:06d}"
        image = Path(entry["image_imslp"])
        if image not in (folder / "image_imslp.png", folder / "image_imslp.jpeg"):
            raise SealedAccess(f"wrong scan for {name}: {image}")
        xml = entry.get("musicxml")
        if xml is not None and Path(xml) != folder / "score.musicxml":
            raise SealedAccess(f"wrong MusicXML for {name}: {xml}")
        out[(work, page)] = RealPage(
            work,
            page,
            pinned(full),
            pinned(leg / image),
            float(r.get("scale_x") or 0),
            pinned(leg / xml) if xml is not None else None,
        )
    return out


def allowed_images(pages: dict[tuple[str, int], RealPage]) -> set[Path]:
    return {p.full for p in pages.values()} | {p.low for p in pages.values()}


def read_real(path, pages, reader):
    """Open one full or low-resolution validation image, or a validation page's MusicXML."""
    resolved = Path(path).absolute()
    xmls = {p.xml for p in pages.values() if p.xml is not None}
    if resolved not in allowed_images(pages) | xmls:
        raise SealedAccess(f"{path} is not a validation page in the manifest")
    return reader(str(pinned(resolved)))


def check_render(path, root) -> Path:
    """The resolved path of a rendered PNG inside `root`; SealedAccess otherwise."""
    resolved, root = Path(path).absolute(), Path(root).absolute()
    if resolved.suffix != ".png" or not resolved.is_relative_to(root):
        raise SealedAccess(f"{path} is not a rendered page under {root}")
    return pinned(resolved)


def check_cache(keys, pages) -> None:
    """Reject a cache of real-page measurements that names any file outside the manifest."""
    allowed = allowed_images(pages)
    for key in keys:
        path = Path(key).absolute()
        if path not in allowed:
            raise SealedAccess(f"cache names a file outside the manifest: {path}")
        pinned(path)
