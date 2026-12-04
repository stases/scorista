"""Labels through a rotation of the page: barline crossings, ink spans and staff lines lie on the
rotated ink, staff by staff, and the result validates."""

from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import damage, formats
from scorista.formats import geometry as geo
from scorista.generator import warp

FIXTURE = Path(__file__).parents[1] / "data" / "fixtures" / "trio" / "pages" / "0001"
KINDS = ("layout", "symbols", "text", "truth", "events")


def rotated(tmp_path, degrees=1.5):
    files = {f"scorista-{k}": formats.load(FIXTURE / f"{k}.json") for k in KINDS}
    page = formats.load(FIXTURE / "page.json")
    image = Image.open(FIXTURE / "page.png")
    space = files["scorista-layout"]["systems"][0]["staves"][0]["staff_space"]
    recipe = damage.Recipe(image.size, space, (damage.Rotate(degrees),))
    files, page, out = warp.apply(files, page, image, recipe, 0, Counter(), "rotate")
    folder = tmp_path / "0001"
    folder.mkdir()
    out.save(folder / "page.png")
    formats.dump(page, folder / "page.json")
    for obj in files.values():
        formats.dump(obj, folder / formats.FILE_NAMES[obj["format"]])
    return folder, files["scorista-layout"], np.asarray(out)


def dark_near(grey, x, y, r=1) -> bool:
    x, y = round(x), round(y)
    return bool((grey[y - r : y + r + 1, x - r : x + r + 1] < 128).any())


def test_rotated_page_validates(tmp_path):
    folder, _, _ = rotated(tmp_path)
    assert formats.validate_page_set(folder) == []


def test_barlines_follow_the_rotated_ink(tmp_path):
    """Each staff's crossing lies on the slanted barline: at the staff's top, middle and bottom
    line the printed barline is dark within a pixel of the crossing's path."""
    _, layout, grey = rotated(tmp_path)
    idx = formats.LayoutIndex(layout)
    checked = 0
    for system in layout["systems"]:
        for b in system["barlines"]:
            if b["kind"] in ("start", "invisible"):
                continue
            for c in b["crossings"]:
                lines = idx.staves[c["staff"]]["lines"]
                for k in (0, 2, 4):
                    y = geo.line_y(lines[k], c["x"])
                    # the barline's slant from the middle line (1.5 degrees)
                    x = c["x"] - (y - geo.line_y(lines[2], c["x"])) * np.tan(np.radians(1.5))
                    assert dark_near(grey, x, y, r=2), (b["id"], c["staff"], k)
                    checked += 1
    assert checked > 50


def test_staff_lines_follow_the_rotated_ink(tmp_path):
    _, layout, grey = rotated(tmp_path)
    for system in layout["systems"]:
        for st in system["staves"]:
            for line in st["lines"]:
                for x, _ in line[:-1]:  # just right of each sample
                    assert dark_near(grey, x + 3, geo.line_y(line, x + 3)), (st["id"], x)
