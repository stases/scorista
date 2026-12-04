"""Which scanned works a run may touch.

The seven LEGATO quartet works fall into two parts (docs/decisions.md): two validation works and
five sealed test works. Every script in this folder takes the works it may process as an explicit
list and checks every file against it before opening it. Sealed works are refused unless the run
is marked as the separately approved sealed run, and a sealed run accepts only sealed works.

Standard library only, so that the tests run in the project environment.
"""

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

VALIDATION = "validation"
SEALED = "sealed_test"

# IMSLP file ID -> (work name used in legato_quartets/works.tsv, part of the split)
WORKS = {
    "IMSLP28078": ("Haydn_Op76No2", VALIDATION),
    "IMSLP407265": ("Dvorak_Op51", VALIDATION),
    "IMSLP17231": ("Elgar_Op83", SEALED),
    "IMSLP79337": ("RichardStrauss_Op2", SEALED),
    "IMSLP04047": ("Schubert_DeathAndTheMaiden", SEALED),
    "IMSLP04755": ("Beethoven_Op18No1", SEALED),
    "IMSLP04771": ("Beethoven_GrosseFuge", SEALED),
}

LEGATO_NAME = re.compile(r"^(IMSLP\d+)_(\S+) (\d+)$")


class Refused(Exception):
    """A work or file outside the allowed list."""


@dataclass(frozen=True)
class Allowed:
    split: str
    works: tuple[str, ...]  # IMSLP file IDs

    def name(self, work_id: str) -> str:
        self.check_work(work_id)
        return WORKS[work_id][0]

    def check_work(self, work_id: str) -> None:
        if work_id not in self.works:
            raise Refused(f"{work_id} is not in the allowed list {list(self.works)}")

    def check_legato(self, filename: str, work_of: dict[str, str]) -> tuple[str, int]:
        """Return (IMSLP file ID, page number) of an allowed LEGATO page, else refuse.

        Both the works index and the file name must name the same allowed work."""
        m = LEGATO_NAME.match(filename)
        if not m:
            raise Refused(f"unexpected LEGATO file name {filename!r}")
        work_id, name, page = m.group(1), m.group(2), int(m.group(3))
        self.check_work(work_id)
        if work_of.get(filename) != work_id or WORKS[work_id][0] != name:
            raise Refused(f"{filename!r}: works index and file name disagree")
        return work_id, page

    def check_pdf(self, path: Path, scans: Path, work_id: str) -> Path:
        """The PDF of an allowed work must sit in the folder of its part and carry its ID."""
        self.check_work(work_id)
        path = Path(path).resolve()
        folder = (Path(scans) / self.split).resolve()
        if path.parent != folder:
            raise Refused(f"{path} is not in {folder}")
        if not path.name.startswith(f"{work_id}-") or path.suffix.lower() != ".pdf":
            raise Refused(f"{path.name} is not a PDF of {work_id}")
        return path


def resolve(works: list[str], sealed_run: bool) -> Allowed:
    """Check the works named on the command line; raise Refused for anything not allowed."""
    if not works:
        raise Refused("name the works to process explicitly")
    unknown = [w for w in works if w not in WORKS]
    if unknown:
        raise Refused(f"unknown works {unknown}; known: {sorted(WORKS)}")
    splits = {WORKS[w][1] for w in works}
    if len(splits) > 1:
        raise Refused("validation and sealed works cannot be mixed in one run")
    split = splits.pop()
    if split == SEALED and not sealed_run:
        raise Refused(
            f"{sorted(works)} belong to the sealed test set; they are processed only in the "
            "separately approved sealed run (--sealed-run)"
        )
    if split != SEALED and sealed_run:
        raise Refused("--sealed-run accepts only sealed works")
    return Allowed(split, tuple(dict.fromkeys(works)))


def find_pdf(allowed: Allowed, scans: Path, work_id: str) -> Path:
    """The one PDF named '<IMSLP file ID>-*.pdf' in the folder of the run's part."""
    allowed.check_work(work_id)
    hits = sorted((Path(scans) / allowed.split).glob(f"{work_id}-*.pdf"))
    if len(hits) != 1:
        raise Refused(f"expected one PDF for {work_id}, found {len(hits)}")
    return allowed.check_pdf(hits[0], scans, work_id)


def legato_pages(allowed: Allowed, legato: Path) -> dict[str, list[dict]]:
    """LEGATO page entries of the allowed works, by work, sorted by page number.

    Only the two index files are read; no page of another work is ever opened."""
    with open(Path(legato) / "works.tsv", newline="") as f:
        work_of = {r["filename"]: r["imslp_file_id"] for r in csv.DictReader(f, delimiter="\t")}
    out: dict[str, list[dict]] = {w: [] for w in allowed.works}
    with open(Path(legato) / "pages.jsonl") as f:
        for line in f:
            e = json.loads(line)
            if work_of.get(e["filename"]) not in allowed.works:
                continue
            work_id, page = allowed.check_legato(e["filename"], work_of)
            out[work_id].append({**e, "page": page})
    for pages in out.values():
        pages.sort(key=lambda e: e["page"])
    return out
