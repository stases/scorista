"""One map in page-edge coordinates: pixel (row, col) is centred at (col+.5, row+.5)."""

from dataclasses import dataclass
from math import ceil, cos, radians, sin

import numpy as np
from PIL import Image, ImageFilter


@dataclass(frozen=True)
class Rotate:
    degrees: float  # clockwise around the centre of the current canvas


@dataclass(frozen=True)
class Scale:
    target_staff_space: float  # vertical px per space
    aspect: float = 1.0  # additional horizontal scale


@dataclass(frozen=True)
class Bend:
    rise: float  # vertical displacement in pixels at either edge, zero at mid-page


@dataclass(frozen=True)
class Warp:
    """Smooth vertical displacement of the current canvas that bends each staff differently.

    With u = x / width and v = y / height, a point moves down by
    `radians(fan) * (v - 0.5) * (x - width / 2)`, so the line angle changes by `fan` degrees
    from the top edge to the bottom edge, plus, for mode k = 0, 1, ...,
    `cos(pi k v) * (bends[2k] * sin(pi u) + bends[2k + 1] * sin(2 pi u))` pixels: a bow and an
    S along each line whose sizes change slowly down the page.
    """

    fan: float
    bends: tuple[float, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "bends", tuple(float(b) for b in self.bends))
        if len(self.bends) % 2:
            raise ValueError("bends come in pairs (bow, S) per mode")


@dataclass(frozen=True)
class Perspective:
    x: float  # fractional change in homogeneous denominator from centre to right edge
    y: float  # likewise from centre to bottom


@dataclass(frozen=True)
class Translate:
    dx: float
    dy: float


@dataclass(frozen=True)
class Crop:
    """Remove these integer pixel margins from the final canvas."""

    left: int
    top: int
    right: int
    bottom: int


Spatial = Rotate | Scale | Bend | Warp | Perspective | Translate | Crop


@dataclass(frozen=True)
class _Parabola:
    width: int
    rise: float


@dataclass(frozen=True)
class _Field:
    width: int
    height: int
    warp: Warp
    inverse: bool = False

    def dy(self, x, y):
        u, v = x / self.width, y / self.height
        out = radians(self.warp.fan) * (v - 0.5) * (x - self.width / 2)
        bow, s = np.sin(np.pi * u), np.sin(2 * np.pi * u)
        for k in range(len(self.warp.bends) // 2):
            a, b = self.warp.bends[2 * k : 2 * k + 2]
            out = out + np.cos(np.pi * k * v) * (a * bow + b * s)
        return out

    def __call__(self, x, y):
        if not self.inverse:
            return x, y + self.dy(x, y)
        # x is unchanged, so the source row solves y' = y + dy(x, y); the slope of dy in y
        # is far below one for page-scale fields, and the fixed point converges geometrically.
        source = y
        for _ in range(8):
            source = y - self.dy(x, source)
        return x, source


def _shift(x, y):
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], dtype=float)


def _transform(ops, x, y):
    for op in ops:
        if isinstance(op, _Parabola):
            y = y + op.rise * (2 * x / op.width - 1) ** 2
        elif isinstance(op, _Field):
            x, y = op(x, y)
        else:
            den = op[2, 0] * x + op[2, 1] * y + op[2, 2]
            x, y = (
                (op[0, 0] * x + op[0, 1] * y + op[0, 2]) / den,
                (op[1, 0] * x + op[1, 1] * y + op[1, 2]) / den,
            )
    return x, y


@dataclass(frozen=True)
class Geometry:
    size: tuple[int, int]
    forward: tuple
    inverse: tuple
    scale_xy: tuple[float, float]

    def map_points(self, points):
        """Push N × 2 (x, y) points through the recipe, keeping off-page coordinates."""
        points = np.asarray(points, dtype=float)
        if points.ndim != 2 or points.shape[1] != 2:
            raise ValueError("points must have shape (N, 2)")
        return np.column_stack(_transform(self.forward, *points.T))

    def map_polyline(self, points):
        """Map a connected label, or drop it (None) if any part is cut.

        Densify straight segments to at most one source pixel before bending.
        A singleton is a point label. Repeat the first vertex to close an outline.
        """
        points = np.asarray(points, dtype=float)
        if points.ndim != 2 or points.shape[1] != 2 or not len(points):
            raise ValueError("expected at least one (x, y) vertex")
        segments = []
        for start, end in zip(points[:-1], points[1:], strict=True):
            count = max(1, ceil(np.linalg.norm(end - start)))
            segments.append(np.linspace(start, end, count, endpoint=False))
        segments.append(points[-1:])
        mapped = self.map_points(np.concatenate(segments))
        if (mapped < 0).any() or (mapped > self.size).any():
            return None
        return mapped

    def map_box(self, corners):
        """AABB of four cyclic corners' mapped outline. None for a cut or empty box."""
        corners = np.asarray(corners, dtype=float)
        if corners.shape != (4, 2):
            raise ValueError("expected four corners in perimeter order")
        outline = self.map_polyline(np.vstack((corners, corners[0])))
        if outline is None:
            return None
        lo, hi = outline.min(axis=0), outline.max(axis=0)
        if (lo >= hi).any():
            return None
        return (*lo.tolist(), *hi.tolist())

    def resample(self, image):
        if not self.inverse:
            return image.copy()
        # Band-limit the source before minification. This filter leaves its grid fixed.
        sigma = tuple(0.5 * max(0, 1 / s**2 - 1) ** 0.5 for s in self.scale_xy)
        if any(sigma):
            image = image.filter(ImageFilter.GaussianBlur(sigma))
        # One white border pixel supports bilinear interpolation at the page edge.
        source = np.pad(np.asarray(image), 1, constant_values=255)
        width, height = self.size
        output = np.empty((height, width), dtype=np.uint8)
        cols = np.arange(width, dtype=float) + 0.5
        for top in range(0, height, 96):
            rows = np.arange(top, min(top + 96, height), dtype=float)[:, None] + 0.5
            x, y = _transform(self.inverse, cols, rows)
            # Convert from page-edge coordinates to indices into the padded source.
            x = np.clip(x + 0.5, 0, source.shape[1] - 1)
            y = np.clip(y + 0.5, 0, source.shape[0] - 1)
            i, j = x.astype(np.intp), y.astype(np.intp)
            ii, jj = np.minimum(i + 1, source.shape[1] - 1), np.minimum(j + 1, source.shape[0] - 1)
            fx, fy = x - i, y - j
            upper = (1 - fx) * source[j, i] + fx * source[j, ii]
            lower = (1 - fx) * source[jj, i] + fx * source[jj, ii]
            output[top : top + len(rows)] = np.rint((1 - fy) * upper + fy * lower)
        return Image.fromarray(output)


def compile_geometry(size, staff_space, steps):
    """Compose on an unbounded page plane. Only the final canvas discards pixels."""
    width, height = size
    if min(size) < 1 or staff_space <= 0:
        raise ValueError("page dimensions and staff space must be positive")
    ops = []
    factors = np.ones(2)
    for index, step in enumerate(steps):
        cx, cy = width / 2, height / 2
        match step:
            case Bend(rise):
                ops.append(_Parabola(width, rise))
                continue
            case Warp():
                ops.append(_Field(width, height, step))
                continue
            case Rotate(degrees):
                a = radians(degrees)
                rotation = [[cos(a), -sin(a), 0], [sin(a), cos(a), 0], [0, 0, 1]]
                matrix = _shift(cx, cy) @ rotation @ _shift(-cx, -cy)
            case Scale(target, aspect):
                if min(target, aspect) <= 0:
                    raise ValueError("scale must be positive")
                sy = target / staff_space
                sx = sy * aspect
                matrix = np.diag([sx, sy, 1])
                width, height = max(1, round(width * sx)), max(1, round(height * sy))
                factors *= (sx, sy)
                staff_space = target
            case Perspective(x, y):
                if abs(x) + abs(y) > 0.1:
                    raise ValueError("perspective exceeds the small page-tilt range")
                tilt = [[1, 0, 0], [0, 1, 0], [x / cx, y / cy, 1]]
                matrix = _shift(cx, cy) @ tilt @ _shift(-cx, -cy)
            case Translate(dx, dy):
                matrix = _shift(dx, dy)
            case Crop(left, top, right, bottom):
                if index + 1 != len(steps) or min(left, top, right, bottom) < 0:
                    raise ValueError("crop margins must be nonnegative and crop must end geometry")
                width, height = width - left - right, height - top - bottom
                if min(width, height) < 1:
                    raise ValueError("crop removed the entire page")
                matrix = _shift(-left, -top)
            case _:
                raise ValueError(f"unknown geometric step: {step}")
        if ops and isinstance(ops[-1], np.ndarray):
            ops[-1] = matrix @ ops[-1]
        else:
            ops.append(matrix)

    def invert(op):
        if isinstance(op, _Parabola):
            return _Parabola(op.width, -op.rise)
        if isinstance(op, _Field):
            return _Field(op.width, op.height, op.warp, inverse=True)
        return np.linalg.inv(op)

    inverse = tuple(invert(op) for op in reversed(ops))
    return Geometry((width, height), tuple(ops), inverse, tuple(factors))
