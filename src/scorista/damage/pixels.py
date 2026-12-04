"""Grayscale scan effects. Intensities, except additive noise sigma, are in [0, 1]."""

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps


@dataclass(frozen=True)
class GaussianBlur:
    sigma: float  # pixels


@dataclass(frozen=True)
class MotionBlur:
    strength: float  # fraction spread to the two neighbouring horizontal pixels


@dataclass(frozen=True)
class Noise:
    sigma: float  # grey levels on the 0..255 scale


@dataclass(frozen=True)
class JPEG:
    quality: int


@dataclass(frozen=True)
class Exposure:
    contrast: float = 1
    brightness: float = 0  # additive, as a fraction of white
    gamma: float = 1


@dataclass(frozen=True)
class Paper:
    tone: float  # white level away from the shadow
    shade: float  # fractional peak darkening at the binding


@dataclass(frozen=True)
class Threshold:
    level: int  # grey level on the 0..255 scale


@dataclass(frozen=True)
class ThinStrokes:
    spots_per_megapixel: float
    radius: int  # spot radius in pixels


@dataclass(frozen=True)
class BleedThrough:
    opacity: float


@dataclass(frozen=True)
class Speckle:
    fraction: float  # fraction of output pixels receiving a dark fleck


Photometric = (
    GaussianBlur
    | MotionBlur
    | Noise
    | JPEG
    | Exposure
    | Paper
    | Threshold
    | ThinStrokes
    | BleedThrough
    | Speckle
)


def _grey(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def apply_step(image, step, rng, back_page):
    w, h = image.size
    match step:
        case GaussianBlur(sigma) if sigma >= 0:
            return image.filter(ImageFilter.GaussianBlur(sigma))
        case MotionBlur(s) if 0 <= s <= 1:
            kernel = (0, 0, 0, s / 2, 1 - s, s / 2, 0, 0, 0)
            return image.filter(ImageFilter.Kernel((3, 3), kernel, scale=1))
        case Noise(sigma) if sigma >= 0:
            noise = rng.standard_normal((h, w), dtype=np.float32) * sigma
            return Image.fromarray(_grey(np.asarray(image) + noise))
        case JPEG(quality) if 1 <= quality <= 100:
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality)
            with Image.open(buffer) as decoded:
                return decoded.copy()
        case Exposure(contrast, brightness, gamma) if contrast >= 0 and gamma > 0:
            curve = np.arange(256) / 255
            curve = (curve**gamma - 0.5) * contrast + 0.5 + brightness
            return image.point(_grey(255 * curve).tolist())
        case Paper(tone, shade) if 0 <= tone <= 1 and 0 <= shade <= 1:
            x = np.linspace(0, 1, w, dtype=np.float32)
            y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
            field = tone * (1 - shade * (0.8 * (1 - x) ** 3 + 0.2 * y**2))
            return Image.fromarray(_grey(np.asarray(image) * field))
        case Threshold(level) if 0 <= level <= 255:
            return image.point([0 if x < level else 255 for x in range(256)])
        case ThinStrokes(rate, radius) if rate >= 0 and radius >= 1:
            mask = Image.new("1", image.size)
            draw = ImageDraw.Draw(mask)
            for x, y in rng.integers((w, h), size=(round(rate * w * h / 1e6), 2)):
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=1)
            # Erode dark foreground by expanding its light neighbours within the spots.
            return Image.composite(image.filter(ImageFilter.MaxFilter(3)), image, mask)
        case BleedThrough(opacity) if 0 <= opacity <= 1:
            if back_page is None:
                raise ValueError("BleedThrough needs the reverse-side image as back_page")
            reverse = ImageOps.mirror(back_page.convert("L")).resize(image.size)
            paper = Image.blend(Image.new("L", image.size, 255), reverse, opacity)
            return ImageChops.multiply(image, paper)
        case Speckle(fraction) if 0 <= fraction <= 1:
            pixels = np.array(image)
            count = round(w * h * fraction)
            indices = rng.choice(w * h, count, replace=False)
            pixels.flat[indices] = np.minimum(pixels.flat[indices], rng.integers(16, 144, count))
            return Image.fromarray(pixels)
        case _:
            raise ValueError(f"invalid photometric step: {step}")
