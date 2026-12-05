"""The only way the scan-look scripts reach real pages: a manifest of the two validation works,
checked before every open.

`manifest(data)` reads `real_pages/validation/pages.tsv` and the LEGATO index
(`legato_quartets/works.tsv`, `pages.jsonl`) and returns one entry per (work, page) of
Haydn Op. 76 No. 2 (IMSLP28078) and Dvořák Op. 51 (IMSLP407265). It opens no image. Any row
of another work, any image path outside that work's validation folder, and any LEGATO page
whose work in `works.tsv` is not the same allowed work stops it with `SealedAccess`. The page's
MusicXML (`xml`) is the one its LEGATO index entry names, also inside `legato_quartets/pages`.

`read_real(path, pages, reader)` resolves the path (following links) and opens it only if it
is one of the manifest's files. `check_render(path, root)` admits only PNGs inside the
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


def manifest(data: Path) -> dict[tuple[str, int], RealPage]:
    data = Path(data).resolve()
    validation = data / "real_pages/validation"
    rows = list(csv.DictReader((validation / "pages.tsv").open(), delimiter="\t"))
    works = {
        r["filename"]: r["imslp_file_id"]
        for r in csv.DictReader((data / "legato_quartets/works.tsv").open(), delimiter="\t")
    }
    wanted = {r["legato_file"] for r in rows}
    legato = {}
    with (data / "legato_quartets/pages.jsonl").open() as f:
        for line in f:
            entry = json.loads(line)
            if entry["filename"] in wanted:
                legato[entry["filename"]] = (entry["image_imslp"], entry.get("musicxml"))
    out = {}
    for r in rows:
        imslp, work = r["imslp_file"], r["work"]
        if ALLOWED.get(imslp) != work:
            raise SealedAccess(f"pages.tsv names {imslp} {work}, not a validation work")
        page = int(r["pdf_page"])
        full = (data / r["image"]).resolve()
        if full != (validation / work / f"page-{page:03d}.png").resolve():
            raise SealedAccess(f"image path {r['image']} is not the validation page it claims")
        name = r["legato_file"]
        if works.get(name) != imslp or name not in legato:
            raise SealedAccess(f"LEGATO page {name} is not a page of {imslp}")
        image, musicxml = legato[name]
        low = (data / "legato_quartets" / image).resolve()
        xml = (data / "legato_quartets" / musicxml).resolve() if musicxml else None
        for f in (low, xml):
            if f is not None and not f.is_relative_to((data / "legato_quartets/pages").resolve()):
                raise SealedAccess(f"LEGATO file {f} lies outside legato_quartets/pages")
        out[(work, page)] = RealPage(work, page, full, low, float(r.get("scale_x") or 0), xml)
    return out


def allowed_files(pages: dict[tuple[str, int], RealPage]) -> set[Path]:
    files = {p.full for p in pages.values()} | {p.low for p in pages.values()}
    return files | {p.xml for p in pages.values() if p.xml is not None}


def read_real(path, pages, reader):
    """reader(path) for a manifest file, after resolving the path; SealedAccess otherwise."""
    resolved = Path(path).resolve()
    if resolved not in allowed_files(pages):
        raise SealedAccess(f"{path} is not a validation page in the manifest")
    return reader(str(resolved))


def check_render(path, root) -> Path:
    """The resolved path of a rendered PNG inside `root`; SealedAccess otherwise."""
    resolved, root = Path(path).resolve(), Path(root).resolve()
    if resolved.suffix != ".png" or not resolved.is_relative_to(root):
        raise SealedAccess(f"{path} is not a rendered page under {root}")
    return resolved


def check_cache(keys, pages) -> None:
    """Reject a cache of real-page measurements that names any file outside the manifest."""
    allowed = allowed_files(pages)
    stray = [k for k in keys if Path(k).resolve() not in allowed]
    if stray:
        raise SealedAccess(f"cache names {len(stray)} files outside the manifest, e.g. {stray[0]}")
