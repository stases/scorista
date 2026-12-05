"""Make the smoke test's inputs: page.png and pages.pdf next to this file.

    python make_inputs.py RENDERED_SCORE_FOLDER

page.png is the fixture page tests/data/fixtures/trio/pages/0001/page.png. pages.pdf holds
pages 1 and 2 of a score rendered by scorista.generator (the folder with pages/0001 and
pages/0002), each page one image at its own size, as a scan in a PDF would be. The smoke test
uses pages 1 and 2 of OpenScore's Beethoven Op. 18 No. 2 (CC0), rendered set m1-quartets-v2.
Needs pymupdf.
"""

import shutil
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent


def main(score: Path) -> None:
    shutil.copyfile(HERE.parents[1] / "tests/data/fixtures/trio/pages/0001/page.png", HERE / "page.png")
    doc = pymupdf.open()
    for n in ("0001", "0002"):
        png = score / "pages" / n / "page.png"
        pix = pymupdf.Pixmap(str(png))
        # 300 dpi, the resolution the generator renders at
        page = doc.new_page(width=pix.width * 72 / 300, height=pix.height * 72 / 300)
        page.insert_image(page.rect, filename=str(png))
    doc.save(HERE / "pages.pdf", garbage=4, deflate=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
