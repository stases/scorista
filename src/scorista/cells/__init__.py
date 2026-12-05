"""Cut a page into normalised reader inputs and export detector training data."""

from .cutter import CutParams, cut_page, cut_sample, iter_cuts, strip_span
from .export import export_dataset
from .mapping import map_stage_data

__all__ = [
    "CutParams",
    "cut_page",
    "cut_sample",
    "export_dataset",
    "iter_cuts",
    "map_stage_data",
    "strip_span",
]
