# Staff cuts

```python
from scorista.cells import CutParams, cut_page, export_dataset

params = CutParams(kinds=("strip",), max_width=1280, overlap=160)
cells = cut_page(page_folder, params)
dataset = export_dataset(page_folders, "reader-strips", vocabulary_file, params)
```

`cut_page` writes into the supplied page folder. By default it produces all four cut kinds, at 20 pixels per staff space, with eight staff spaces above and below and two extra on each side for `cell_margin`. Layout borders set the horizontal extent of a window. With unequal bar widths its inner barline is off centre. For every cut the vertical affine fit uses samples of all five lines within the span, including interpolated endpoints. The fitted slope removes staff tilt, and the fitted spacing sets the vertical scale. The horizontal sampling interval is the layout staff space divided by the requested staff space.

**Page output.** Each entry in `cut-labels.json` is keyed by its cut id and has `line_fit` with `rms_spaces` and `max_spaces`, measured vertically on the fitting samples. The value of `line_fit` is null if any line has fewer than three actual samples inside the cut. Interpolated endpoints do not count toward three. A low residual on sparsely sampled layout lines cannot establish that the image is straight between samples. Both residuals and the cut-to-page matrix are rounded to six decimal places before use. When symbols are available, the entry also has `targets` and `ignore` arrays. Each entry carries the original page object's `id`, its `cls` and an axis-aligned `box` in continuous cut pixels, clipped to the image. Targets carry their staff position. Ignore entries use the reserved class `__ignore__` and keep the original class as `source_cls`. Positive-area intersections count. An owned mark clipped at any edge requires a visible box area fraction of at least `min_visible` (default 0.6). Strips also own leading and trailing marks assigned to their staff, including courtesy clefs. Barline ink intervals, groups and text from the layout contribute ignore boxes.

**Strip pieces.** Format v1 requires a `strip` in `cells.json` to span the full staff. When it exceeds `max_width`, its sidecar also describes each piece with `parent` (the strip id) and `piece` (dimensions, image, covered staff, parent cells and a locally fitted map). Each pair overlaps by `overlap` pixels on the same horizontal grid, except that the final piece starts farther left when needed to cover at least half the maximum width (rounded up). Its right edge stays at the end of the strip. Earlier overlaps keep their exact size. Export substitutes the pieces for their whole strip.

**Vocabulary.** Supply a UTF-8 JSON object with the `vocabulary` identifier used in the page symbols and a `classes` array, for example:

```json
{"vocabulary":"glyph-0","classes":[{"id":0,"name":"stem"},{"id":1,"name":"notehead.black"}]}
```

Ids must be consecutive from zero. The optional `cls` field maps a page class to a different training `name`. The output metadata preserves class rows and supplies the training contract's default `kind`, `type` and `position` for plain shape classes. A row with an integer `position` matches that source class at that staff position. A row with no position or a null position is the fallback. An unknown target class fails the export.

Pass several vocabularies with `export_dataset(pages, name, params=params, label_sets={"classes": shapes_file, "positions": positions_file})`. All label sets share the same source vocabulary identifier. Each set gets its own YOLO labels and metadata. The images and annotation sidecars are hard-linked across sets. Publication happens after every set succeeds. The export's `max_width` keyword limits every emitted image, defaulting to `params.max_width` when supplied. Strip splitting uses `params.max_width`; an oversized cell, margin cell, window or emitted strip piece raises an error giving the page, cut id and width.

**Training output.** The function publishes a new dataset under `$SCORISTA_DATA/derived/<name>`; `data_root` can override the data root. The label-set folder (default `classes`) holds the dataset YAML, metadata, PNGs, and YOLO text rows in target order, with normalized centre, width and height. For each image `images/<split>/<stem>.png`, `annotations/<split>/<stem>.json` records the page id, cut description including the affine map, optional parent id (null for whole cuts), line residuals, targets and ignores in the page-sidecar convention. A training loss or evaluator must consume the ignore boxes to mask these regions. The dataset-level report counts pages, training images, target boxes and ignore boxes by split, and images by cut kind. Page metadata assigns rendered training pages to train and validation pages to val. Null splits and sealed test pages are refused.

**Coverage counts.** With symbols, the page sidecar includes `owned_without_target` by requested cut kind and `vertically_clipped_by_margin` keyed by the vertical margin in staff spaces. The dataset report sums each count across pages once across all label sets. Each mark counts once per kind if it never appears as a target. Cell-based kinds count marks assigned to a cell. Strips count all staff-owned marks. The vertical count includes each distinct owned mark whose box falls partly or entirely above or below an eligible cut within its horizontal span. A split strip is measured on its emitted pieces. Repeated appearances across overlapping cuts contribute only once to the vertical count.

**In-memory cuts.** Store training pages clean. Apply the damage recipe to the image and pass the same forward point map to the cutter for each sampled training view. Fixed validation views can use a baked recipe and seed.

```python
layout, symbols = map_stage_data(clean_layout, clean_symbols, recipe.geometry.map_points)
cut = next(iter_cuts(layout, symbols, params))
image, labels = cut_sample(damaged_image, layout, symbols, cut, min_visible=params.min_visible)
```

All three functions are exported by `scorista.cells`. The loader can select any descriptor from the iterator. It returns strip pieces in place of oversized whole strips. `labels` uses the same target and ignore arrays as the page sidecar. The mapped dictionaries are transient loader inputs. They preserve staff and cell assignments, sample the five staff lines at roughly 1.5 source staff spaces, and retain a box per mapped barline stroke in `stroke_boxes`. Boxes follow sampled outlines in the damaged view. The v1 straight segments and cubic controls approximate nonlinear deformation.
