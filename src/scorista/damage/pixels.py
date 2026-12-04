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


@dataclass(frozen=True)
class FieldNoise:
    """Smooth additive noise: white noise low-passed to a correlation length of `scale` px,
    scaled to standard deviation `sigma` grey levels and clipped at three sigma. Before a
    Threshold it makes stroke edges ragged; with sigma below a sixth of the distance from the
    threshold to white (and to black) it flips no pixel far from an edge."""

    sigma: float
    scale: float


@dataclass(frozen=True)
class Spread:
    """Ink spread: grey-level dilation of the ink (radius > 0) or erosion (radius < 0) with one
    irregular structuring element, the disc of |radius| px with each offset other than the
    centre kept with probability `keep`."""

    radius: float
    keep: float = 1.0


@dataclass(frozen=True)
class Blots:
    """Small irregular blots of `value` (0: specks of ink, 255: holes). Specks fall anywhere,
    `per_mpx` per million pixels of the page; holes fall only inside ink at least 2 radius + 3
    px wide, `per_mpx` per million such ink pixels, so they never cut a stroke."""

    per_mpx: float
    radius: float
    value: int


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
    | FieldNoise
    | Spread
    | Blots
)


def _grey(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


def smooth_noise(rng, height, width, scale):
    """Unit-variance noise with Gaussian correlation of `scale` px, from a grid of half that
    spacing (FFT-filtered there, then bicubic upsampling), clipped at three sigma."""
    step = max(1, int(scale // 2))
    rows, cols = -(-height // step) + 2, -(-width // step) + 2
    white = rng.standard_normal((rows, cols), dtype=np.float32)
    fy = np.fft.fftfreq(rows)[:, None]
    fx = np.fft.rfftfreq(cols)[None, :]
    sigma = scale / step
    gain = np.exp(-2 * np.pi**2 * sigma**2 * (fx**2 + fy**2)).astype(np.float32)
    coarse = np.fft.irfft2(np.fft.rfft2(white) * gain, s=white.shape).astype(np.float32)
    coarse /= max(float(coarse.std()), 1e-12)
    fine = Image.fromarray(coarse, "F").resize((cols * step, rows * step), Image.BICUBIC)
    field = np.asarray(fine)[step : step + height, step : step + width]
    return np.clip(field / max(float(field.std()), 1e-12), -3, 3)


def structuring_element(radius, keep, rng):
    """(dy, dx) offsets of the irregular disc used by Spread."""
    r = int(np.floor(abs(radius)))
    dy, dx = np.mgrid[-r : r + 1, -r : r + 1]
    inside = (dy**2 + dx**2 <= radius**2) & (rng.random(dy.shape) < keep)
    inside[r, r] = True
    return np.column_stack((dy[inside], dx[inside]))


def _spread(pixels, radius, keep, rng):
    offsets = structuring_element(radius, keep, rng)
    r = int(np.floor(abs(radius)))
    if r == 0:
        return pixels
    padded = np.pad(pixels, r, constant_values=255)
    pick = np.minimum if radius > 0 else np.maximum
    h, w = pixels.shape
    out = pixels.copy()
    for dy, dx in offsets:
        pick(out, padded[r + dy : r + dy + h, r + dx : r + dx + w], out=out)
    return out


def _blots(image, per_mpx, radius, value, rng):
    pixels = np.asarray(image)
    if value >= 128:
        size = 2 * int(np.ceil(radius)) + 3
        interior = np.asarray(image.filter(ImageFilter.MaxFilter(size))) < 128
        candidates = np.flatnonzero(interior)
    else:
        candidates = np.arange(pixels.size)
    count = int(rng.poisson(per_mpx * len(candidates) / 1e6)) if len(candidates) else 0
    out = image.copy()
    draw = ImageDraw.Draw(out)
    for index in rng.choice(candidates, count) if count else ():
        y, x = divmod(int(index), image.width)
        # Two overlapping ellipses of random size make an irregular blot.
        for _ in range(2):
            rx, ry = rng.uniform(0.35, 1, 2) * radius
            ox, oy = rng.uniform(-0.4, 0.4, 2) * radius
            draw.ellipse((x + ox - rx, y + oy - ry, x + ox + rx, y + oy + ry), fill=value)
    return out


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
        case FieldNoise(sigma, scale) if sigma >= 0 and scale > 0:
            field = smooth_noise(rng, h, w, scale) * sigma
            return Image.fromarray(_grey(np.asarray(image) + field))
        case Spread(radius, keep) if 0 <= keep <= 1:
            return Image.fromarray(_spread(np.asarray(image), radius, keep, rng))
        case Blots(per_mpx, radius, value) if per_mpx >= 0 and radius > 0 and 0 <= value <= 255:
            return _blots(image, per_mpx, radius, value, rng)
        case _:
            raise ValueError(f"invalid photometric step: {step}")
