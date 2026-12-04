import numpy as np
import pytest
from PIL import Image, ImageDraw

from scorista.damage import Bend, Crop, Perspective, Recipe, Rotate, Scale, Translate, apply_recipe

SIZE = (321, 241)
STEPS = (
    Rotate(2.7),
    Scale(8.7, 1.09),
    Bend(9),
    Perspective(0.026, -0.02),
    Translate(2.32, -1.8),
    Crop(6, 3, 5, 7),
)


@pytest.mark.parametrize(
    "steps",
    [(s,) for s in STEPS] + [STEPS],
    ids=["rotate", "scale", "bend", "perspective", "translate", "crop", "all"],
)
def test_disc_centroids(steps):
    # Nine isolated, radius-four discs. Locate each ink component in a disjoint
    # third of the output, independently of the predicted label coordinates.
    image = Image.new("L", SIZE, 255)
    draw = ImageDraw.Draw(image)
    points = []
    for y in (40, 120, 200):
        for x in (45, 160, 275):
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=0)
            points.append((x + 0.5, y + 0.5))
    recipe = Recipe(SIZE, 14, steps)
    ink = 255 - np.asarray(apply_recipe(image, recipe, 1))
    centroids = []
    for rows in np.array_split(np.arange(ink.shape[0]), 3):
        for cols in np.array_split(np.arange(ink.shape[1]), 3):
            mass = ink[np.ix_(rows, cols)]
            centroids.append(
                (
                    np.average(cols + 0.5, weights=mass.sum(axis=0)),
                    np.average(rows + 0.5, weights=mass.sum(axis=1)),
                )
            )
    error = np.linalg.norm(recipe.geometry.map_points(points) - centroids, axis=1).max()
    print(f"disc centroid max: {error:.4f} px")
    assert error <= 0.5


@pytest.mark.parametrize(
    "steps", [(STEPS[0],), (STEPS[2],), (STEPS[0], STEPS[2])], ids=["rotate", "bend", "rotate-bend"]
)
def test_thin_line(steps):
    image = Image.new("L", SIZE, 255)
    ImageDraw.Draw(image).line((14, 120, 307, 120), fill=0)
    recipe = Recipe(SIZE, 14, steps)
    line = recipe.geometry.map_polyline([(14.5, 120.5), (307.5, 120.5)])
    ink = 255 - np.asarray(apply_recipe(image, recipe, 1))
    # Every output column along the segment, including the columns of the two end marks.
    cols = np.arange(int(line[0, 0]), int(line[-1, 0]) + 1)
    centres = ((np.arange(ink.shape[0]) + 0.5) @ ink[:, cols]) / ink[:, cols].sum(axis=0)
    error = np.max(np.abs(centres - np.interp(cols + 0.5, *line.T)))
    print(f"line max: {error:.4f} px")
    assert error <= 0.5


def test_cut_and_curved_boxes():
    recipe = Recipe((100, 100), 12, (Bend(10), Translate(-7, 0), Crop(3, 0, 2, 0)))
    # Mid-edge extrema: the top edge reaches y=30 only at x=50.
    inside = [(20, 30), (80, 30), (80, 50), (20, 50)]
    assert recipe.geometry.map_box(inside) == pytest.approx((10, 30, 70, 53.6))
    assert recipe.geometry.map_box(np.array(inside) - (15, 0)) is None
    assert recipe.geometry.map_box(np.array(inside) + (100, 0)) is None
    # A translated point keeps its actual off-page location.
    assert recipe.geometry.map_points([(5, 90)])[0, 0] == -5

    assert recipe.geometry.map_polyline([(5, 90)]) is None
    assert recipe.geometry.map_polyline([(20, 95), (99, 95)]) is None


def test_reverse_shifts_recover_every_pixel():
    # Resampling after either fractional shift would blur this checkerboard,
    # and clipping to an intermediate canvas would also lose its left edge.
    grid = np.indices((19, 23)).sum(axis=0) % 2
    image = Image.fromarray((grid * 255).astype(np.uint8))
    recipe = Recipe(image.size, 8, (Translate(-3.25, 0.5), Translate(3.25, -0.5)))
    assert apply_recipe(image, recipe, 0).tobytes() == image.tobytes()
