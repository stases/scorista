"""Per-symbol ink coverage on page one. Run directly with an output directory for overlays."""

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import ImageDraw

from scorista.damage import Blots, Recipe, apply_recipe, sample_recipe
from scorista.generator import render, svglabels
from scorista.generator.overlay import COLOURS, OTHER


def stress_page():
    path = Path(__file__).parents[1] / "data" / "stress.mei"
    tk = render.load(render.make_toolkit("Leipzig", {"xmlIdSeed": 1}), path)
    svg, zoom = render.render_page(tk, 1)
    page = svglabels.parse_page(svg, zoom)
    image = render.rasterise(page.svg(), zoom).convert("L")
    space = float(np.median([np.median(np.diff(s.line_ys)) for s in page.staves.values()]))
    return page, image, space


def corners(box):
    left, top, right, bottom = box
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def ink_share(pixels, box):
    # Fractional overlap counts e.g. a 0.8 px-wide stem, independent of whether
    # its two edges happen to straddle one pixel centre or two.
    x0, y0, x1, y1 = box
    xs = np.arange(int(x0), int(np.ceil(x1)))
    ys = np.arange(int(y0), int(np.ceil(y1)))
    dx = np.minimum(xs + 1, x1) - np.maximum(xs, x0)
    dy = np.minimum(ys + 1, y1) - np.maximum(ys, y0)
    ink = pixels[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1] < 190
    return (dy @ ink @ dx) / ((x1 - x0) * (y1 - y0))


def label_boxes(page):
    for system in page.systems:
        yield "system", system["id"], system["box"]
    for key, measure in page.measures.items():
        yield "measure", key, measure["box"]
    for staff in page.staves.values():
        yield "staff", staff.id, staff.line_box
    for label in page.labels:
        yield label.cls, label.id, label.box


def damage(stress, preset, seed):
    _, clean, space = stress
    recipe = sample_recipe(preset, clean.size, space, seed)
    return recipe, apply_recipe(clean, recipe, seed)


@pytest.fixture(scope="module")
def stress():
    return stress_page()


@pytest.mark.parametrize("preset", ["scan_low", "scan_full"])
@pytest.mark.parametrize("seed", [20, 0], ids=["near-aligned", "skewed"])
def test_page_ink(stress, preset, seed):
    page, image, _ = stress
    clean = np.asarray(image)
    recipe, output = damage(stress, preset, seed)
    pixels = np.asarray(output)
    losses, raw, cut = [], [], []
    for cls, key, original in label_boxes(page):
        vertices = corners(original)
        box = recipe.geometry.map_box(vertices)
        if box is None:
            cut.append(key)
            continue
        before = ink_share(clean, original)
        after = ink_share(pixels, box)
        raw.append(before - after)
        if seed == 0:
            # At 1.93 degrees the AABB of a one-pixel barline includes mostly
            # white triangles. Compare against the clean occupancy diluted by
            # this known extra area, keeping the raw comparison for reporting.
            outline = recipe.geometry.map_polyline(vertices + vertices[:1])
            x, y = outline.T
            area = abs(np.dot(x[:-1], y[1:]) - np.dot(y[:-1], x[1:])) / 2
            before *= area / ((box[2] - box[0]) * (box[3] - box[1]))
        losses.append((before - after, cls, key))
    if seed == 20:
        # A near-aligned scan still exercises every geometric step (0.09° skew).
        assert not cut
    assert len(losses) >= 0.95 * (len(losses) + len(cut))
    worst = max(losses)
    print(
        f"{preset}, seed {seed}: {len(losses)} boxes, {len(cut)} cut, "
        f"max raw loss {max(raw):.4f}, checked loss {worst[0]:.4f} ({worst[1:]})"
    )
    # Nine percentage points allow about one antialiased boundary pixel in a 3 x 4 px
    # symbol (eight with Pillow's box-approximated blur; the exact Gaussian now used has
    # slightly heavier tails). Apply this bound separately to every retained label.
    assert worst[0] <= 0.09, worst


def write_overlays(directory):
    directory.mkdir(parents=True, exist_ok=True)
    stress = stress_page()
    page, clean, space = stress
    colours = {
        **COLOURS,
        "system": (210, 145, 0),
        "measure": (0, 155, 190),
        "staff": (140, 171, 183),
    }

    def save(name, recipe, image):
        overlay = image.convert("RGB")
        draw = ImageDraw.Draw(overlay)
        for cls, _, original in label_boxes(page):
            box = recipe.geometry.map_box(corners(original))
            if box is not None:
                draw.rectangle(box, outline=colours.get(cls, OTHER))
        overlay.save(directory / f"{name}.png")

    save("stress-clean-boxes", Recipe(clean.size, space, ()), clean)
    for preset in ("scan_low", "scan_full"):
        for seed in (0, 20):
            recipe, image = damage(stress, preset, seed)
            save(f"stress-{preset}-seed{seed}-boxes", recipe, image)


@pytest.mark.parametrize("preset", ["engraved_full", "engraved_low"])
@pytest.mark.parametrize("seed", [0, 1])
def test_engraved_ink_inside_envelopes(stress, preset, seed):
    """On a rendered page, every damaged ink pixel other than specks lies in the envelope of a
    symbol label or of one staff line (system, measure and whole-staff boxes are left out, so
    a misplaced symbol cannot hide in them)."""
    page, clean, space = stress
    recipe = sample_recipe(preset, clean.size, space, seed)
    steps = tuple(s for s in recipe.steps if not (isinstance(s, Blots) and s.value < 128))
    recipe = Recipe(recipe.size, recipe.staff_space, steps)
    ink = np.asarray(apply_recipe(clean, recipe, seed)) < 128
    covered = np.zeros_like(ink)
    boxes = [label.box for label in page.labels]
    for staff in page.staves.values():
        half = (staff.line_box[3] - staff.line_box[1] - (staff.line_ys[-1] - staff.line_ys[0])) / 2
        boxes += [(staff.x0, y - half, staff.x1, y + half) for y in staff.line_ys]
    for original in boxes:
        label = recipe.map_label(corners(original))
        if label is None:
            continue
        x0, y0, x1, y1 = label["envelope"]
        covered[int(y0) : int(np.ceil(y1)), int(x0) : int(np.ceil(x1))] = True
    outside = int((ink & ~covered).sum())
    print(
        f"{preset} seed {seed}: margin {recipe.ink_margin:.2f} px, {outside} of {ink.sum()} outside"
    )
    assert outside == 0


if __name__ == "__main__":
    write_overlays(Path(sys.argv[1]))
