"""Normalised staff cuts. See README.md for page sidecars and strip-piece conventions."""

from collections.abc import Iterator
from dataclasses import asdict, dataclass
from math import ceil, isfinite
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import __version__, formats
from scorista.formats import geometry as geo
from scorista.formats.schema import CELLS, CUT_KINDS, LAYOUT, PAGE, SYMBOLS

from .labels import annotations, page_objects


@dataclass(frozen=True)
class CutParams:
    kinds: tuple[str, ...] = CUT_KINDS
    staff_space: float = 20
    vertical_margin: float = 8
    horizontal_margin: float = 2
    min_visible: float = 0.6
    max_width: int | None = None
    overlap: int = 160

    def __post_init__(self):
        if (
            not self.kinds
            or set(self.kinds) - set(CUT_KINDS)
            or len(set(self.kinds)) != len(self.kinds)
        ):
            raise ValueError(f"kinds must be distinct members of {CUT_KINDS}")
        scales = (self.staff_space, self.vertical_margin, self.horizontal_margin)
        if not all(map(isfinite, scales)) or min(scales) < 0 or self.staff_space == 0:
            raise ValueError("staff_space must be positive and margins nonnegative")
        if not 0 <= self.min_visible <= 1:
            raise ValueError("min_visible must be between 0 and 1")
        if type(self.overlap) is not int or self.overlap < 0:
            raise ValueError("overlap must be a nonnegative integer")
        if self.max_width is not None and (
            type(self.max_width) is not int or self.max_width <= self.overlap
        ):
            raise ValueError("max_width must be an integer greater than overlap")


DEFAULT_PARAMS = CutParams()


def _spans(idx, staff, params):
    sid = staff["id"]
    row = idx.staff_cells[sid]
    for kind in params.kinds:
        if kind == "strip":
            yield kind, row, *geo.staff_x_range(staff)
        else:
            count = 2 if kind == "window" else 1
            pad = params.horizontal_margin * staff["staff_space"] if kind == "cell_margin" else 0
            for i in range(len(row) - count + 1):
                cells = row[i : i + count]
                yield (
                    kind,
                    cells,
                    idx.cell_x_range(cells[0])[0] - pad,
                    idx.cell_x_range(cells[-1])[1] + pad,
                )


def _fit(staff, left, right, params):
    """Fit page y = intercept + slope*(page x - left) + gap*line_index."""
    lines = staff["lines"]
    # Include the interpolated cut endpoints and all enclosed vertices. Context beyond
    # either end of the printed staff contributes no fictitious samples to the regression.
    lo, hi = geo.staff_x_range(staff)
    x0, x1 = max(lo, left), min(hi, right)
    if x0 >= x1:  # a piece wholly in the extrapolated end of a predicted staff
        x0, x1 = left, right
    xs = [x0, *(x for x, _ in lines[0] if x0 < x < x1), x1]
    ys = np.array([[geo.line_y(line, x) for x in xs] for line in lines]).ravel()
    design = np.column_stack(
        (np.ones(len(ys)), np.tile(np.array(xs) - left, 5), np.repeat(np.arange(-2, 3), len(xs)))
    )
    coeff = np.linalg.lstsq(design, ys, rcond=None)[0]
    middle, slope, gap = coeff
    if gap <= 0:
        raise ValueError(f"nonpositive fitted staff space on {staff['id']}")
    error = (ys - design @ coeff) / gap
    sx, sy = staff["staff_space"] / params.staff_space, gap / params.staff_space
    matrix = [[sx, 0.0, left], [slope * sx, sy, middle - (params.vertical_margin + 2) * gap]]
    return matrix, {"rms_spaces": np.sqrt(np.mean(error**2)), "max_spaces": max(abs(error))}


def _cuts(idx, params, used_ids) -> Iterator[tuple[dict, dict, str | None]]:
    height = max(1, ceil((2 * params.vertical_margin + 4) * params.staff_space))
    counter = 0
    for staff in idx.staves.values():
        sx = staff["staff_space"] / params.staff_space
        for kind, cells, left, right in _spans(idx, staff, params):
            counter += 1
            while f"x{counter}" in used_ids:
                counter += 1
            key = f"x{counter}"
            width = max(1, round((right - left) / sx))
            matrix, residual = _fit(staff, left, right, params)
            cut = dict(
                id=key,
                kind=kind,
                staff=staff["id"],
                cells=cells,
                width=width,
                height=height,
                to_page=matrix,
                image=f"cuts/{key}.png",
            )
            yield cut, residual, None
            if kind != "strip" or params.max_width is None or width <= params.max_width:
                continue
            start = 0
            while start < width:
                end = min(start + params.max_width, width)
                matrix, residual = _fit(staff, left + start * sx, left + end * sx, params)
                piece_id = f"{key}-u{start}"
                yield (
                    {
                        **cut,
                        "id": piece_id,
                        "width": end - start,
                        "to_page": matrix,
                        "image": f"cuts/{piece_id}.png",
                    },
                    residual,
                    key,
                )
                if end == width:
                    break
                start = end - params.overlap


def _inputs(folder):
    files = formats.load_stage_inputs(folder, "cutter")
    layout = files[LAYOUT]
    for fmt in (LAYOUT, SYMBOLS):
        if fmt in files and (
            files[fmt]["format"] != fmt
            or files[fmt]["version"] != formats.VERSION
            or files[fmt]["page"] != layout["page"]
        ):
            raise ValueError(f"incompatible {fmt} on {layout['page']}")
    if PAGE in files and files[PAGE]["id"] != layout["page"]:
        raise ValueError("page and layout ids differ")
    return files


def _samples(files, params):
    layout = files[LAYOUT]
    idx = formats.LayoutIndex(layout)
    objects = list(page_objects(files[SYMBOLS], idx)) if SYMBOLS in files else None
    used = set().union(
        idx.systems, idx.staves, idx.barlines, idx.groups, idx.cells, idx.text_blocks
    )
    if objects is not None:
        used.update(obj["id"] for obj in objects)
    for cut, residual, parent in _cuts(idx, params, used):
        labels = annotations(objects, cut, params.min_visible) if objects is not None else None
        yield cut, residual, parent, labels


def _render(image, cut):
    matrix = cut["to_page"]
    return image.transform(
        (cut["width"], cut["height"]),
        Image.Transform.AFFINE,
        (*matrix[0], *matrix[1]),
        Image.Resampling.BILINEAR,
        fillcolor="white",
    )


def cut_page(folder, params=DEFAULT_PARAMS):
    """Write cells.json, images and cut-labels.json into a page folder. Return cells.json."""
    folder = Path(folder)
    files = _inputs(folder)
    layout = files[LAYOUT]
    cells = dict(
        format=CELLS,
        version=formats.VERSION,
        page=layout["page"],
        kind=layout["kind"],
        producer=dict(kind="rule", name="scorista.cells", version=__version__),
        edited_by=[],
        cuts=[],
    )
    sidecar = dict(page=layout["page"], parameters=asdict(params), cuts={})
    (folder / "cuts").mkdir(exist_ok=True)
    with Image.open(folder / formats.IMAGE_NAME) as image:
        for cut, residual, parent, labels in _samples(files, params):
            _render(image, cut).save(folder / cut["image"])
            record = {"line_fit": residual}
            if labels is not None:
                record.update(labels)
            if parent is None:
                cells["cuts"].append(cut)
            else:
                record.update(parent=parent, piece=cut)
            sidecar["cuts"][cut["id"]] = record
    formats.dump(sidecar, folder / "cut-labels.json")
    formats.dump(cells, folder / "cells.json")
    return cells
