"""The real validation scans (Haydn Op. 76 No. 2, Dvořák Op. 51) with their true counts.

Pages and staff spaces come from `$SCORISTA_DATA/real_pages/validation/pages.tsv`; the true
structure of a page from the MusicXML of its LEGATO page. Only the two validation works are
read: LEGATO entries are filtered through `works.tsv` before any file is opened, and every
file is checked against the allowed works and folders.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from scorista.layout.counts import musicxml_counts

WORKS = {"IMSLP28078": "Haydn_Op76No2", "IMSLP407265": "Dvorak_Op51"}
FOLDER = "real_pages/validation"
STAFF_SPACE = 9.0  # px; the scans are scaled to this for the model


class Refused(Exception):
    """A file outside the two validation works."""


def validation_pages(data: Path) -> list[dict]:
    """{name, image, staff_space, musicxml} of every validation page with a LEGATO page."""
    data = Path(data)
    legato = data / "legato_quartets"
    with open(legato / "works.tsv", newline="") as f:
        work_of = {r["filename"]: r["imslp_file_id"] for r in csv.DictReader(f, delimiter="\t")}
    entries = {}
    with open(legato / "pages.jsonl") as f:
        for line in f:
            e = json.loads(line)
            work = work_of.get(e["filename"])
            if work not in WORKS:
                continue
            if not e["filename"].startswith(f"{work}_{WORKS[work]} "):
                raise Refused(f"{e['filename']!r}: works index and file name disagree")
            entries[e["filename"]] = e
    out = []
    with open(data / FOLDER / "pages.tsv", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["imslp_file"] not in WORKS or r["work"] != WORKS[r["imslp_file"]]:
                raise Refused(f"pages.tsv names {r['imslp_file']} {r['work']}")
            if not r["legato_file"]:
                continue
            image = data / r["image"]
            if image.parent != data / FOLDER / r["work"]:
                raise Refused(f"{image} is not in {FOLDER}/{r['work']}")
            e = entries[r["legato_file"]]  # KeyError: a LEGATO page of another work
            out.append(
                {
                    "name": f"{r['work']}_p{int(r['pdf_page']):03d}",
                    "image": image,
                    "staff_space": float(r["staff_space_px"]),
                    "musicxml": legato / e["musicxml"],
                }
            )
    return out


def load(data: Path, staff_space: float = STAFF_SPACE) -> list[tuple[str, object, list]]:
    """[(name, grey uint8 page scaled to `staff_space`, true `page_counts` structure)]."""
    import cv2

    out = []
    for p in validation_pages(data):
        gray = cv2.imread(str(p["image"]), cv2.IMREAD_GRAYSCALE)
        f = staff_space / p["staff_space"]
        size = (round(gray.shape[1] * f), round(gray.shape[0] * f))
        small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
        out.append((p["name"], small, musicxml_counts(p["musicxml"])))
    return out
