# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "pymupdf==1.28.2",
#     "numpy==2.5.5",
#     "opencv-python-headless==5.1.0.95",
#     "pillow==13.0.0",
# ]
# ///
"""Full-resolution pages of the scanned quartet works, matched to their LEGATO pages.

For each allowed work: every PDF page is written as a lossless greyscale PNG decoded from the
page's embedded scan image, every LEGATO page is matched to the PDF pages of its work by content,
the affine map from LEGATO page pixels to full page pixels is fitted with its residuals, and staff
space, skew and bend of the staff lines are measured on the full page.

Outputs, under $SCORISTA_DATA/real_pages/<part>/ (<part> is validation or sealed_test):
  <work>/page-NNN.png       NNN = 1-based PDF page number
  pages.tsv                 one row per PDF page
  correspondence/<work>.tsv coarse match score of every LEGATO page against every PDF page
  run.json, SHA256SUMS

The works must be named explicitly (IMSLP file IDs). Sealed test works are refused unless
--sealed-run is given, which is for the separately approved run only: it accepts only sealed works,
makes no pictures and prints only counts.

  python real_pages.py --works IMSLP28078 IMSLP407265 --look <dir>
"""

import argparse
import os
import sys
from pathlib import Path

from allowlist import Refused, resolve


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--works", nargs="+", required=True, help="IMSLP file IDs of the works")
    p.add_argument("--sealed-run", action="store_true", help="the approved run on sealed works")
    p.add_argument("--data", type=Path, default=os.environ.get("SCORISTA_DATA"))
    p.add_argument("--look", type=Path, help="folder for side-by-side pictures (validation only)")
    p.add_argument("--jobs", type=int, default=1)
    args = p.parse_args(argv)
    try:
        allowed = resolve(args.works, args.sealed_run)
        if args.sealed_run and args.look:
            raise Refused("a sealed run makes no pictures")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    if args.data is None:
        p.error("set SCORISTA_DATA or pass --data")
    # Heavy imports only after the works are checked.
    from pipeline import run

    return run(allowed, args.data, args.look, args.jobs, quiet=args.sealed_run)


if __name__ == "__main__":
    sys.exit(main())
