# Staff cuts

```python
from scorista.cells import CutParams, cut_page, export_dataset

params = CutParams(kinds=("strip",), max_width=1280, overlap=160)
cells = cut_page(page_folder, params)
dataset = export_dataset(page_folders, "reader-strips", vocabulary_file, params)
```

`cut_page` writes into the supplied page folder. By default it produces all four cut kinds, at 20 pixels per staff space, with eight staff spaces above and below and two extra on each side for `cell_margin`. Layout borders set the horizontal extent of a window. With unequal bar widths its inner barline is off centre. For every cut the vertical affine fit uses samples of all five lines within the span, including interpolated endpoints. The fitted slope removes staff tilt, and the fitted spacing sets the vertical scale. The horizontal sampling interval is the layout staff space divided by the requested staff space.

**Page output.** Each entry in `cut-labels.json` is keyed by its cut id and has `line_fit` with `rms_spaces` and `max_spaces`, measured vertically on the fitting samples. When symbols are available, the entry also has `targets` and `ignore` arrays. Each entry carries the original page object's `id`, its `cls` and an axis-aligned `box` in continuous cut pixels, clipped to the image. Targets carry their staff position. Ignore entries use the reserved class `__ignore__` and keep the original class as `source_cls`. Positive-area intersections count. A horizontally clipped owned mark requires a visible area fraction of at least `min_visible` (default 0.6). Barline ink intervals, groups and text from the layout contribute ignore boxes.

**Strip pieces.** Format v1 requires a `strip` in `cells.json` to span the full staff. When it exceeds `max_width`, its sidecar also describes each piece with `parent` (the strip id) and `piece` (dimensions, image, covered staff, parent cells and a locally fitted map). The pieces advance by `max_width - overlap` on the same horizontal pixel grid. The last piece ends at the strip's right edge and can be shorter. Export substitutes the pieces for their whole strip.

**Vocabulary.** Supply a UTF-8 JSON object with the `vocabulary` identifier used in the page symbols and a `classes` array, for example:

```json
{"vocabulary":"glyph-0","classes":[{"id":0,"name":"stem"},{"id":1,"name":"notehead.black"}]}
```

Ids must be consecutive from zero. The optional `cls` field maps a page class to a different training `name`. The output metadata preserves class rows and supplies the training contract's default `kind`, `type` and `position` for plain shape classes. An unknown target class fails the export.

**Training output.** The function publishes a new dataset under `$SCORISTA_DATA/derived/<name>`; `data_root` can override the data root. The label-set folder (default `classes`) holds the dataset YAML, metadata, PNGs, and YOLO text rows in target order, with normalized centre, width and height. For each image `images/<split>/<stem>.png`, `annotations/<split>/<stem>.json` records the page id, cut description including the affine map, optional parent id (null for whole cuts), line residuals, targets and ignores in the page-sidecar convention. A training loss or evaluator must consume the ignore boxes to mask these regions. The dataset-level report counts pages, training images, target boxes and ignore boxes by split, and images by cut kind. Page metadata assigns rendered training pages to train and validation pages to val. Null splits and sealed test pages are refused.
