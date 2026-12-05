"""Grayscale scan effects. Intensities, except additive noise sigma, are in [0, 1]."""

import functools
import io
from dataclasses import dataclass
from statistics import NormalDist

import cv2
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
    """Smooth additive noise (`field_noise`): white noise low-passed with a Gaussian of
    `scale` px, scaled to standard deviation `sigma` grey levels and clipped at three sigma.
    Before a Threshold it makes stroke edges ragged; with three sigma below the distance from
    the threshold to white (and to black) it flips no pixel far from an edge."""

    sigma: float
    scale: float


@dataclass(frozen=True)
class Spread:
    """Ink spread: grey-level dilation of the ink (radius > 0) or erosion (radius < 0) with one
    irregular structuring element, the disc of |radius| px with each offset other than the
    centre kept with probability `keep`; with patch < 1 only where a slow noise field (scale
    `patch_scale` px) lies in its lowest `patch` quantile, so strokes thicken or thin along
    their length."""

    radius: float
    keep: float = 1.0
    patch: float = 1.0  # share of the page where it acts, in patches of a slow noise field
    patch_scale: float = 0.0  # correlation length of those patches, px


@dataclass(frozen=True)
class Blots:
    """Small irregular blots of `value` (0: specks of ink, 255: holes), each two overlapping
    ellipses; `per_mpx` per million pixels, placed per 128 px tile (`blot_list`). A hole is
    kept only where the ink around it is at least 2 ceil(radius) + 3 px wide, so holes never
    cut a stroke; specks fall anywhere."""

    per_mpx: float
    radius: float
    value: int


@dataclass(frozen=True)
class RegionalInk:
    """Uneven inking across the page, before the print threshold: ink darkness (255 - grey)
    multiplied by exp(sigma z), z a smooth field of unit standard deviation clipped at three
    (`smooth_noise`, correlation `scale` px). Paper stays white and nothing gets darker than
    black, so at the threshold a pale region loses thin strokes and edges and a heavy one
    swells, but no pixel turns dark that was white."""

    sigma: float
    scale: float


@dataclass(frozen=True)
class JointFill:
    """Ink squeezed into the corners where strokes of two kinds meet: a closing with the disc of
    `radius` px, kept only within `radius` (along each axis) of two kinds among horizontal strokes,
    vertical strokes (lines 1.2 staff spaces long inside the ink) and blobs (a disc 0.22 spaces
    in radius inside the ink, not part of a stroke), and only in a `keep` share of the page, in
    patches of a smooth field (scale `patch_scale` px). Added ink lies within `radius` of ink;
    two strokes of one kind (stacked beams, a beam over a staff line) are not joined unless a
    stroke of another kind is near, and no ink is added within `radius` of the box of a dot (a
    detached component at most DOT staff spaces across), so dots stay detached."""

    radius: float
    keep: float
    patch_scale: float
    staff_space: float  # of the image it acts on, px


@dataclass(frozen=True)
class EdgeBumps:
    """Bumpy stroke edges: every edge moves out (or in) by sigma z px, z a smooth field of unit
    standard deviation clipped at three (correlation `scale` px), through the distance to the
    edge; the result is bilevel. Added ink lies less than 3 sigma from ink. Edges move by whole
    pixels, so below 1/3 px of sigma (0.01-0.025 staff spaces: under 13-33 px per space) the step
    changes nothing; above about 6 px it refuses."""

    sigma: float
    scale: float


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
    | RegionalInk
    | JointFill
    | EdgeBumps
)


def _grey(values):
    return np.clip(np.rint(values), 0, 255).astype(np.uint8)


# --- Steps that work on uint8 arrays and on any region of a page -------------------------
# GaussianBlur, Threshold, Exposure and the keyed steps (FieldNoise, Spread, Blots, RegionalInk,
# JointFill, EdgeBumps) take their randomness from an integer key and the absolute pixel
# position, never from a sequential draw, so a region of a page comes out exactly as the same
# region of the whole page. Both apply_recipe (the reference) and fast.apply_fast use these
# functions.

KEYED = (FieldNoise, Spread, Blots, RegionalInk, JointFill, EdgeBumps)
_MIX1, _MIX2, _GOLDEN = 0xBF58476D1CE4E5B9, 0x94D049BB133111EB, 0x9E3779B97F4A7C15
_TEXTURE = 2048  # period of the white-noise texture behind FieldNoise, pixels
_TILE = 128  # Blots are placed per tile of this size


def _mix(z):
    """splitmix64 finaliser on uint64 arrays."""
    z = (z ^ (z >> np.uint64(30))) * np.uint64(_MIX1)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(_MIX2)
    return z ^ (z >> np.uint64(31))


def hash_uniform(key, *ints):
    """Uniform numbers in [0, 1) that depend only on the key and the integer arguments."""
    with np.errstate(over="ignore"):
        z = np.full(np.broadcast(*ints).shape if ints else (), key, np.uint64)
        for i, a in enumerate(ints):
            a = np.asarray(a).astype(np.int64).astype(np.uint64)
            z = _mix(z ^ (a * np.uint64(_GOLDEN) + np.uint64(i + 1)))
        return (z >> np.uint64(11)).astype(np.float64) / float(1 << 53)


def gaussian_kernel(sigma):
    """The 1-D Gaussian used everywhere: radius ceil(4 sigma), normalised to sum 1."""
    if sigma <= 0:
        return np.ones(1)
    r = int(np.ceil(4 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    return k / k.sum()


def blur_u8(pixels, sigma_x, sigma_y=None):
    """Separable Gaussian blur of a uint8 array, edge pixels repeated beyond the border."""
    sigma_y = sigma_x if sigma_y is None else sigma_y
    if sigma_x <= 0 and sigma_y <= 0:
        return pixels
    kx, ky = gaussian_kernel(sigma_x), gaussian_kernel(sigma_y)
    return cv2.sepFilter2D(pixels, -1, kx, ky, borderType=cv2.BORDER_REPLICATE)


NOISE_UNIT = 40  # FieldNoise textures store unit-variance noise times this, as int8
SCALE_STEP = 0.25  # FieldNoise scales are rounded to this many px (one texture each)


@functools.lru_cache(maxsize=32)
def _texture(scale):
    """A periodic texture of unit-variance noise with Gaussian correlation `scale` px, in
    units of 1 / NOISE_UNIT, clipped at three sigma, stored as uint8 codes (value + 128):
    white noise blurred with wrap-around."""
    white = np.random.default_rng(20261204).standard_normal((_TEXTURE, _TEXTURE))
    white = white.astype(np.float32)
    k = gaussian_kernel(scale)
    r = len(k) // 2
    padded = np.pad(white, r, mode="wrap")
    field = cv2.sepFilter2D(padded, -1, k, k)[r : r + _TEXTURE, r : r + _TEXTURE]
    field /= field.std()
    field = np.clip(np.rint(field * NOISE_UNIT), -3 * NOISE_UNIT, 3 * NOISE_UNIT)
    return (field + 128).astype(np.uint8)  # code = value + 128


def _wrap(array, start, length, axis):
    n = array.shape[axis]
    parts, pos = [], start % n
    while length > 0:
        take = min(length, n - pos)
        parts.append(array[pos : pos + take] if axis == 0 else array[:, pos : pos + take])
        length -= take
        pos = 0
    return parts[0] if len(parts) == 1 else np.concatenate(parts, axis=axis)


def field_noise(key, x0, y0, width, height, scale):
    """Noise codes (value + 128, value in units of 1 / NOISE_UNIT of the standard deviation,
    clipped at three) at pixels [y0, y0 + height) x [x0, x0 + width): the periodic texture of
    `scale` (rounded to SCALE_STEP px), shifted by the key. It depends only on the key and the
    absolute position, so any region of a page gets the same values."""
    scale = max(SCALE_STEP, round(scale / SCALE_STEP) * SCALE_STEP)
    ox, oy = (int(u * _TEXTURE) for u in hash_uniform(key, [1, 2]))
    rows = _wrap(_texture(scale), y0 + oy, height, 0)
    return np.ascontiguousarray(_wrap(rows, x0 + ox, width, 1))


def smooth_noise(key, x0, y0, width, height, scale):
    """The field of `field_noise` in standard deviations (float32, clipped at three) at pixels
    [y0, y0 + height) x [x0, x0 + width), for any correlation `scale` px: at 4 px and above it
    is read every f-th pixel (f the power of two that brings scale / f under 4) and interpolated
    linearly, so a large scale needs neither a large kernel nor a texture of its own. It depends
    only on the key and the absolute position."""
    f = 1
    while scale / f >= 4:
        f *= 2
    if f == 1:
        codes = field_noise(key, x0, y0, width, height, scale)
        return (codes.astype(np.float32) - 128) / NOISE_UNIT
    # grid node j stands for the centre of pixels [j f, (j + 1) f), where cv2.resize puts it
    gx0, gy0 = x0 // f - 1, y0 // f - 1
    gw, gh = (x0 + width - 1) // f + 2 - gx0, (y0 + height - 1) // f + 2 - gy0
    grid = (field_noise(key, gx0, gy0, gw, gh, scale / f).astype(np.float32) - 128) / NOISE_UNIT
    fine = cv2.resize(grid, (gw * f, gh * f), interpolation=cv2.INTER_LINEAR)
    ox, oy = x0 - gx0 * f, y0 - gy0 * f
    return fine[oy : oy + height, ox : ox + width]


def noise_offsets(key, x0, y0, width, height, scale, sigma):
    """FieldNoise in grey levels (int16, rounded) for that window."""
    lut = np.rint((np.arange(256) - 128) * sigma / NOISE_UNIT).astype(np.int16)
    return cv2.LUT(field_noise(key, x0, y0, width, height, scale), lut)


def structuring_element(radius, keep, key):
    """The irregular disc of Spread as a uint8 kernel (centre always set)."""
    r = int(np.floor(abs(radius)))
    dy, dx = np.mgrid[-r : r + 1, -r : r + 1]
    rng = np.random.default_rng(key)
    kernel = (dy**2 + dx**2 <= radius**2) & (rng.random(dy.shape) < keep)
    kernel[r, r] = True
    return kernel.astype(np.uint8)


def blot_list(key, per_mpx, radius, x0, y0, x1, y1):
    """Blots whose tiles meet [x0, x1) x [y0, y1): rows of (x, y) and two ellipses
    (cx, cy, rx, ry) each, in absolute pixel coordinates (a Poisson number per tile)."""
    lam = per_mpx * _TILE**2 / 1e6
    tx = np.arange(int(np.floor(x0 / _TILE)), int(np.floor((x1 - 1) / _TILE)) + 1)
    ty = np.arange(int(np.floor(y0 / _TILE)), int(np.floor((y1 - 1) / _TILE)) + 1)
    tx, ty = (a.ravel() for a in np.meshgrid(tx, ty))
    u = hash_uniform(key, tx, ty, 0)
    # Poisson counts by inversion of the cumulative distribution
    count = np.zeros(len(u), int)
    term = cdf = np.exp(-lam)
    for n in range(1, int(lam + 10 * np.sqrt(lam) + 10)):
        count += u >= cdf
        term *= lam / n
        cdf += term
    tx, ty = np.repeat(tx, count), np.repeat(ty, count)
    j = np.concatenate([np.arange(c) for c in count]) + 1 if count.sum() else np.zeros(0, int)
    v = [hash_uniform(key, tx, ty, j, f) for f in range(10)]
    x, y = (tx + v[0]) * _TILE, (ty + v[1]) * _TILE
    out = [x, y]
    for e in range(2):
        rx, ry = (0.35 + 0.65 * v[2 + 4 * e]) * radius, (0.35 + 0.65 * v[3 + 4 * e]) * radius
        ox, oy = (0.8 * v[4 + 4 * e] - 0.4) * radius, (0.8 * v[5 + 4 * e] - 0.4) * radius
        out += [x + ox, y + oy, rx, ry]
    return np.column_stack(out) if len(x) else np.zeros((0, 10))


def _blots(pixels, step, key, origin):
    ox, oy = origin
    h, w = pixels.shape
    found = blot_list(key, step.per_mpx, step.radius, ox, oy, ox + w, oy + h)
    out = pixels.copy()
    half = int(np.ceil(step.radius)) + 1
    for row in found:
        x, y = int(np.floor(row[0])) - ox, int(np.floor(row[1])) - oy
        if not (0 <= x < w and 0 <= y < h):
            continue
        if step.value >= 128:  # holes only inside ink at least 2 radius + 3 px wide
            window = pixels[max(0, y - half) : y + half + 1, max(0, x - half) : x + half + 1]
            if window.max() >= 128 or y < half or x < half or y + half >= h or x + half >= w:
                continue
        for cx, cy, rx, ry in (row[2:6], row[6:10]):
            centre = (round((cx - ox) * 16), round((cy - oy) * 16))
            axes = (round(rx * 16), round(ry * 16))
            cv2.ellipse(out, centre, axes, 0, 0, 360, int(step.value), -1, cv2.LINE_8, 4)
    return out


DOT = 0.6  # staff spaces; JointFill never joins a component this small to another


def _joint_fill(pixels, step, key, origin):
    ink = compare(pixels, 128, cv2.CMP_LT)  # 255 on ink
    line = 2 * round(0.6 * step.staff_space) + 1
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, line), np.uint8))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((line, 1), np.uint8))
    blob = cv2.morphologyEx(ink, cv2.MORPH_OPEN, structuring_element(0.22 * step.staff_space, 1, 0))
    # a beam or a thick barline is a stroke, not also a blob: else it would meet itself
    blob &= ~(horizontal | vertical)
    # where two kinds meet: within radius of both along each axis (a square, faster than a
    # disc); the closing with the disc alone bounds where ink is added
    square = np.ones((2 * int(step.radius) + 1,) * 2, np.uint8)
    h, v, b = (cv2.dilate(k, square) for k in (horizontal, vertical, blob))
    disc = structuring_element(step.radius, 1, 0)
    add = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, disc) & ((h & v) | (h & b) | (v & b))
    # a dot (a detached component at most DOT staff spaces across) stays detached: no ink is
    # added within the radius of its box
    stats = cv2.connectedComponentsWithStats(ink, connectivity=8)[2][1:]
    m = int(np.ceil(step.radius))
    for x, y, w, h in stats[np.maximum(stats[:, 2], stats[:, 3]) <= DOT * step.staff_space, :4]:
        add[max(0, y - m) : y + h + m, max(0, x - m) : x + w + m] = 0
    if step.keep < 1:
        rows, cols = pixels.shape
        z = smooth_noise(key, origin[0], origin[1], cols, rows, step.patch_scale)
        add[z >= NormalDist().inv_cdf(max(step.keep, 1e-6))] = 0
    out = pixels.copy()
    out[add > 0] = 0
    return out


def _edge_bumps(pixels, step, key, origin):
    ink = compare(pixels, 128, cv2.CMP_LT) // 255  # 1 on ink
    # A paper pixel turns to ink when its distance to ink is below the shift, an ink pixel to
    # paper when its distance to paper is at most minus the shift. Only distances up to 3 sigma
    # matter, and few occur between pixel centres (levels, ascending). A pixel at distance
    # levels[j] (0-based) lies in the dilations by the k - j discs of radius levels[j] and up,
    # and the shift passes levels[j] exactly when it passes j + 1 levels: the test is
    # dilations + levels passed > k, with no distance transform.
    r = int(3 * step.sigma)
    dy, dx = np.mgrid[-r : r + 1, -r : r + 1]
    offsets = np.hypot(dx, dy)
    levels = np.unique(offsets[(offsets > 0) & (offsets <= 3 * step.sigma)])
    k = len(levels)
    if k == 0:  # 3 sigma under one pixel: no edge can move
        return 255 * (1 - ink)
    if 2 * k > 255:  # the uint8 counts below would overflow (sigma above about 6 px)
        raise ValueError(f"EdgeBumps sigma {step.sigma} px is too large ({k} distance levels)")
    h, w = pixels.shape
    shift = step.sigma * smooth_noise(key, origin[0], origin[1], w, h, step.scale)
    paper = 1 - ink
    from_ink, from_paper = np.zeros_like(ink), np.zeros_like(ink)
    out_past, in_past = np.zeros_like(ink), np.zeros_like(ink)
    for d in levels:
        disc = (offsets <= d).astype(np.uint8)
        from_ink += cv2.dilate(ink, disc)
        from_paper += cv2.dilate(paper, disc)
        out_past += shift > d
        in_past += shift <= -d
    grow = paper & (from_ink + out_past > k)
    cut = ink & (from_paper + in_past > k)
    return (255 * (1 - ((ink & ~cut) | grow))).astype(np.uint8)


_NUMPY_CMP = {cv2.CMP_LT: np.less, cv2.CMP_LE: np.less_equal, cv2.CMP_GE: np.greater_equal}


def compare(a, value, op):
    """cv2.compare of an array with a number (255 where true). OpenCV reads a 1 x 1 array as a
    scalar and would return 4 x 1, so that case goes through numpy."""
    if a.size == 1:
        return np.where(_NUMPY_CMP[op](a, value), 255, 0).astype(np.uint8)
    return cv2.compare(a, float(value), op)


def threshold_u8(pixels, level):
    """0 where pixels < level, else 255."""
    return compare(pixels, level, cv2.CMP_GE)


def noise_threshold(pixels, noise, threshold, key, origin):
    """FieldNoise followed by Threshold in one pass; equal to the two steps in turn."""
    h, w = pixels.shape
    off = np.rint((np.arange(256) - 128) * noise.sigma / NOISE_UNIT)
    limit = threshold.level - off  # black where pixel < limit
    if limit.min() < 1 or limit.max() > 255:  # outside uint8: take the exact two-step route
        offsets = noise_offsets(key, origin[0], origin[1], w, h, noise.scale, noise.sigma)
        noisy = cv2.add(pixels, offsets, dtype=cv2.CV_16S)
        return compare(noisy, threshold.level, cv2.CMP_GE)
    codes = field_noise(key, origin[0], origin[1], w, h, noise.scale)
    return cv2.compare(pixels, cv2.LUT(codes, limit.astype(np.uint8)), cv2.CMP_GE)


def support(step):
    """Pixels beyond a region that a region step reads to compute that region exactly."""
    match step:
        case GaussianBlur(sigma):
            return len(gaussian_kernel(sigma)) // 2
        case Spread(radius, _):
            return int(np.floor(abs(radius)))
        case Blots(_, radius, _):
            return int(np.ceil(2.5 * radius)) + 2
        case JointFill(radius, _, _, staff_space):
            # openings read up to a stroke length (or a blob diameter), then a dilation; a dot
            # within the radius is seen whole (and a cut stroke is not taken for one) with
            # DOT spaces more
            r = int(np.ceil(radius))
            reach = max(2 * round(0.6 * staff_space), 2 * int(0.22 * staff_space), r)
            return max(reach, int(np.ceil(DOT * staff_space)) + r + 1) + r
        case EdgeBumps(sigma, _):
            return int(np.ceil(3 * sigma)) + 1
    return 0


def region_step(pixels, step, key, origin=(0, 0)):
    """Apply a region step to a uint8 array whose pixel [0, 0] sits at `origin` (x, y)."""
    match step:
        case GaussianBlur(sigma) if sigma >= 0:
            return blur_u8(pixels, sigma)
        case Threshold(level) if 0 <= level <= 255:
            return threshold_u8(pixels, level)
        case Exposure(contrast, brightness, gamma) if contrast >= 0 and gamma > 0:
            curve = (np.arange(256) / 255) ** gamma
            return _grey(255 * ((curve - 0.5) * contrast + 0.5 + brightness))[pixels]
        case FieldNoise(sigma, scale) if sigma >= 0 and scale > 0:
            h, w = pixels.shape
            offsets = noise_offsets(key, origin[0], origin[1], w, h, scale, sigma)
            noisy = cv2.add(pixels, offsets, dtype=cv2.CV_16S)
            return np.clip(noisy, 0, 255).astype(np.uint8)
        case Spread(radius, keep, patch, patch_scale) if 0 <= keep <= 1 and 0 <= patch <= 1:
            if int(np.floor(abs(radius))) == 0 or patch == 0:
                return pixels
            kernel = structuring_element(radius, keep, key)
            op = cv2.erode if radius > 0 else cv2.dilate  # ink is dark: erode spreads it
            spread = op(pixels, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=255)
            if patch >= 1:
                return spread
            h, w = pixels.shape
            sub = int(hash_uniform(key, [3])[0] * 2**62)
            codes = field_noise(sub, origin[0], origin[1], w, h, max(patch_scale, 1.0))
            limit = 128 + NOISE_UNIT * NormalDist().inv_cdf(min(max(patch, 1e-6), 1 - 1e-6))
            out = pixels.copy()
            cv2.copyTo(spread, compare(codes, limit, cv2.CMP_LT), out)
            return out
        case Blots(per_mpx, radius, value) if per_mpx >= 0 and radius > 0 and 0 <= value <= 255:
            return _blots(pixels, step, key, origin)
        case RegionalInk(sigma, scale) if sigma >= 0 and scale > 0:
            h, w = pixels.shape
            gain = np.exp(sigma * smooth_noise(key, origin[0], origin[1], w, h, scale))
            return 255 - cv2.multiply(255 - pixels, gain, dtype=cv2.CV_8U)
        case JointFill(radius, keep, patch_scale, staff_space) if (
            radius > 0 and 0 <= keep <= 1 and patch_scale > 0 and staff_space > 0
        ):
            return _joint_fill(pixels, step, key, origin)
        case EdgeBumps(sigma, scale) if sigma >= 0 and scale > 0:
            return _edge_bumps(pixels, step, key, origin)
    raise ValueError(f"invalid region step: {step}")


REGION_STEPS = (GaussianBlur, Threshold, Exposure, *KEYED)


def apply_step(image, step, rng, back_page):
    """The reference application of one photometric step to a whole page."""
    w, h = image.size
    if isinstance(step, REGION_STEPS):
        key = int(rng.integers(0, 2**63)) if isinstance(step, KEYED) else 0
        return Image.fromarray(region_step(np.asarray(image), step, key))
    match step:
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
        case Paper(tone, shade) if 0 <= tone <= 1 and 0 <= shade <= 1:
            x = np.linspace(0, 1, w, dtype=np.float32)
            y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
            field = tone * (1 - shade * (0.8 * (1 - x) ** 3 + 0.2 * y**2))
            return Image.fromarray(_grey(np.asarray(image) * field))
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
