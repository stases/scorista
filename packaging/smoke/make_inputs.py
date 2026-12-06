"""Make the smoke test's inputs next to this file.

    python make_inputs.py RENDERED_SCORE_FOLDER

page.png is the fixture page tests/data/fixtures/trio/pages/0001/page.png. pages.pdf holds
pages 1 and 2 of a score rendered by scorista.generator (the folder with pages/0001 and
pages/0002), each page one image at its own size, as a scan in a PDF would be.
title-and-music.pdf is a title page without music (the head of page 1 above its first staff,
on an empty page) followed by page 3. The smoke test uses OpenScore's Beethoven Op. 18 No. 2
(CC0), rendered set m1-quartets-v2. Needs pymupdf and Pillow. orchestra.png is not made here:
it is a copy of $SCORISTA_DATA/tmp/orch/rendered/a4/mozart_like11_aligned/clean/pages/0002/
page.png (Beethoven Op. 21 cut to 11 parts, OpenScore material rendered by the generator; two
systems of 11 staves with their bars at the same x).
"""

import json
import shutil
import sys
from pathlib import Path

import pymupdf
from PIL import Image

HERE = Path(__file__).resolve().parent


def pdf(pngs: list[Path], out: Path) -> None:
    doc = pymupdf.open()
    for png in pngs:
        pix = pymupdf.Pixmap(str(png))
        # 300 dpi, the resolution the generator renders at
        page = doc.new_page(width=pix.width * 72 / 300, height=pix.height * 72 / 300)
        page.insert_image(page.rect, filename=str(png))
    doc.save(out, garbage=4, deflate=True)


def title_page(folder: Path, out: Path) -> None:
    """The head of the page (title, composer, tempo) down to three staff spaces above its first
    staff, on an empty page of the same size."""
    layout = json.loads((folder / "layout.json").read_text())
    staff = layout["systems"][0]["staves"][0]
    top = min(y for line in staff["lines"] for _, y in line) - 3 * staff["staff_space"]
    page = Image.open(folder / "page.png").convert("L")
    blank = Image.new("L", page.size, 255)
    blank.paste(page.crop((0, 0, page.width, int(top))), (0, page.height // 4))
    blank.save(out)


def main(score: Path) -> None:
    shutil.copyfile(
        HERE.parents[1] / "tests/data/fixtures/trio/pages/0001/page.png", HERE / "page.png"
    )
    pages = score / "pages"
    pdf([pages / "0001" / "page.png", pages / "0002" / "page.png"], HERE / "pages.pdf")
    title = HERE / "title.png"
    title_page(pages / "0001", title)
    pdf([title, pages / "0003" / "page.png"], HERE / "title-and-music.pdf")
    title.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
