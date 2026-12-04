"""Stage file formats passed between pipeline stages, and their validators.

The specification is docs/formats.md. `schema` holds the field table of every file kind,
`geometry` the shared rules (derived boxes, anchors, staff lines, cell borders, cut
transforms), and `validate` the reader, writer and validators.
"""

from .geometry import LayoutIndex
from .schema import FILE_NAMES, IMAGE_NAME, VERSION
from .validate import (
    dump,
    dumps,
    load,
    load_stage_inputs,
    loads,
    png_info,
    relabel_marks,
    sort_marks,
    validate_file,
    validate_page_set,
    validate_score_set,
)

__all__ = [
    "FILE_NAMES",
    "IMAGE_NAME",
    "VERSION",
    "LayoutIndex",
    "dump",
    "dumps",
    "load",
    "load_stage_inputs",
    "loads",
    "png_info",
    "relabel_marks",
    "sort_marks",
    "validate_file",
    "validate_page_set",
    "validate_score_set",
]
