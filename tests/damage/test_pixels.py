import json

import numpy as np
import pytest
from PIL import Image

from scorista.damage import (
    JPEG,
    BleedThrough,
    Exposure,
    GaussianBlur,
    MotionBlur,
    Noise,
    Paper,
    Recipe,
    Speckle,
    ThinStrokes,
    Threshold,
    apply_recipe,
    sample_recipe,
)


def pattern():
    pixels = np.full((73, 99), 255, dtype=np.uint8)
    pixels[5::7, 5:85] = 18
    pixels[::2, 10:30] = 113
    return Image.fromarray(pixels)


@pytest.mark.parametrize(
    "step",
    [
        GaussianBlur(1),
        MotionBlur(0.4),
        Noise(8),
        JPEG(38),
        Exposure(1.12, -0.02, 1.13),
        Paper(0.92, 0.12),
        Threshold(180),
        ThinStrokes(15000, 4),
        BleedThrough(0.08),
        Speckle(0.03),
    ],
)
def test_photometry(step):
    image = pattern()
    recipe = Recipe(image.size, 9, (step,))
    points = np.array([[0, 0], [25.2, 31.7], image.size])
    np.testing.assert_array_equal(recipe.geometry.map_points(points), points)
    out = np.asarray(apply_recipe(image, recipe, 123, back_page=image))
    assert out.dtype == np.uint8 and out.shape == (image.height, image.width)
    assert np.any(out != np.asarray(image))
    if isinstance(step, Threshold):
        assert set(np.unique(out)) == {0, 255}
    if isinstance(step, ThinStrokes):
        assert np.all(out >= np.asarray(image))


def test_bleed_is_mirrored():
    back = Image.new("L", (11, 7), 255)
    back.putpixel((1, 3), 0)
    white = Image.new("L", back.size, 255)
    recipe = Recipe(white.size, 9, (BleedThrough(0.1),))
    with pytest.raises(ValueError, match="back_page"):
        apply_recipe(white, recipe, 0)
    out = np.asarray(apply_recipe(white, recipe, 0, back_page=back))
    assert 220 < out[3, 9] < 240
    assert (out < 255).sum() == 1


@pytest.mark.parametrize(("preset", "limits"), [("scan_low", (7, 10)), ("scan_full", (18, 33))])
def test_replay(preset, limits):
    image = pattern()
    recipe = sample_recipe(preset, image.size, 12, np.random.default_rng(42), bleed_through=True)
    assert recipe == sample_recipe(preset, image.size, 12, 42, bleed_through=True)
    duplicate = Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))
    assert duplicate == recipe
    assert limits[0] <= 12 * recipe.geometry.scale_xy[1] <= limits[1]
    result = apply_recipe(image, recipe, np.random.default_rng(345), back_page=image)
    assert result.tobytes() == apply_recipe(image, duplicate, 345, back_page=image).tobytes()
    assert result.tobytes() != apply_recipe(image, duplicate, 346, back_page=image).tobytes()
