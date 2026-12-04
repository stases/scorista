"""Download the prototype's test scores that are not committed (licence unclear).

    python tests/generator/fetch_scores.py [DEST]

DEST defaults to $SCORISTA_DATA/test_scores/label_extraction.  Sources are pinned
to a commit or tag and every file is checked against its SHA-256.
"""

import hashlib
import io
import os
import subprocess
import sys
import zipfile
from pathlib import Path

VEROVIO_ORG = (
    "https://raw.githubusercontent.com/rism-digital/verovio.org/"
    "d2da5e50270ff1aacf223a8180add56458b64ac1/examples/musicxml/"
)
REPO = Path(__file__).resolve().parents[2]
MUSIC21 = "https://raw.githubusercontent.com/cuthbertLab/music21/v10.5.2/music21/corpus/"
# name -> (url, member inside a zip or None, sha256)
SCORES = {
    "Accidentals.xml": (
        VEROVIO_ORG + "Accidentals.xml",
        None,
        "af9b4d6964f5a9341904d3f18b09913d07e038f0e052a7018fa0ada2609d90e4",
    ),
    "Notations.xml": (
        VEROVIO_ORG + "Notations.xml",
        None,
        "72154b92a324b81aff813b6328ac8bbadf5c5fc487fbb666bba9fe7ee8b9df1d",
    ),
    "Bach_Invention_No_1_BVW.772.xml": (
        VEROVIO_ORG + "Bach_Invention_No_1_BVW.772.xml",
        None,
        "6e6a927048ef844ae2f555875d258fcab1c62add89633b43785e61713d7a4ee7",
    ),
    "schoenberg_op19_2.xml": (
        MUSIC21 + "schoenberg/opus19/movement2.mxl",
        "movement2.xml",
        "5ba55ffaca9c7ffbd1f88d5d253337c46f69316af19ed83e5219b780d3914d26",
    ),
    "mazurka06-2.krn": (
        MUSIC21 + "chopin/mazurka06-2.krn",
        None,
        "4606771ad674b91c29356d1538d91ac7fa1b704e4974c1ded9517cc9dd3379d3",
    ),
}


def default_dest() -> Path:
    return Path(os.environ["SCORISTA_DATA"]) / "test_scores" / "label_extraction"


def main(dest: Path) -> None:
    if dest.resolve().is_relative_to(REPO):
        raise SystemExit(f"{dest} is inside the repository; data lives outside it")
    dest.mkdir(parents=True, exist_ok=True)
    for name, (url, member, sha) in SCORES.items():
        data = subprocess.run(["curl", "-sSfL", url], check=True, capture_output=True).stdout
        if member is not None:
            data = zipfile.ZipFile(io.BytesIO(data)).read(member)
        if hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit(f"checksum mismatch for {name} from {url}")
        (dest / name).write_bytes(data)
        print(f"{dest / name}  {sha}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else default_dest())
