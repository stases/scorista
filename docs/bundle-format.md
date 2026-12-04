# Bundle format, versions 0 and 1

A bundle is a folder that the viewer app opens. It holds page images and, for each page, the labels to draw on it: systems, cells (one staff in one bar) and symbols. Version 0, specified first, holds one set of labels per page. Version 1 ("Version 1" at the end) holds the true labels, the models' predictions, or both, compared. The app reads both versions.

This format is provisional. Milestone M1 defines the stage file formats (`src/scorista/formats/`); the bundle will then be derived from those files, and its format will change. Version 0 exists so that the viewer can be built and judged before then.

`python -m scorista.viewer.bundle` writes bundles in this format (see "Writing a bundle"), and `validate_bundle()` in the same module checks a folder against the parts of this specification that can be checked from the files alone (see "What is checked and what is guaranteed").

## Folder

```
<bundle>/
  bundle.json
  pages/0001.png   pages/0001.json
  pages/0002.png   pages/0002.json
  ...
```

`bundle.json` lists the pages and gives the paths of their files. A reader takes the paths from `bundle.json` and does not rely on the file names. The exporter names the files after the page's number in the whole score, zero-padded to four digits, so a bundle of pages 5 to 6 holds `pages/0005.png` and `pages/0006.png`.

## Conventions

- Every JSON file is encoded in UTF-8. Every key listed below is required, and no other keys are allowed.
- Coordinates are in pixels of the page image, continuous, with the origin at the top left corner of the image, x to the right and y downwards. The left edge of the image is x = 0 and its right edge x = width.
- A box is an array of four numbers `[x0, y0, x1, y1]` with `0 <= x0 <= x1 <= width` and `0 <= y0 <= y1 <= height`.
- "Number" means a JSON number other than `true` or `false`, integer or not. "Integer" means a JSON number written without a fraction or exponent (so `2480`, not `2480.0`); `true` and `false` are not integers. The exporter writes coordinates with one decimal place.
- Arrays keep the order described for them; readers may rely on it.

## bundle.json

| Key | Type | Meaning |
|---|---|---|
| `format` | string | Always `"scorista-bundle"`. |
| `version` | integer | Always `0`. A reader refuses any other value. |
| `title` | string | Title to show. The exporter writes the composer and the title from the score's metadata, joined by a comma, or the score's file name without its extension when the score has neither. |
| `source` | string | Where the pages come from. The exporter writes the score's file name, followed by a comma and the score's rights or availability statement when it has one. |
| `kind` | string | `"ground-truth"` for labels from the generator, `"prediction"` for labels from the pipeline. Nothing writes `"prediction"` yet. |
| `page_count_total` | integer | Number of pages of the whole score as laid out for this bundle. At least the number of entries in `pages`. |
| `pages` | array of page entries | The pages in the bundle, in score order, each page at most once. At least one. |

A page entry:

| Key | Type | Meaning |
|---|---|---|
| `image` | string | Path of the page image, relative to the bundle folder, with `/` as the only separator. It may not start with `/`, may not have `..` as a component, and must name a regular file inside the bundle folder (also after following symbolic links). |
| `labels` | string | Path of the page's labels file, under the same rules. |
| `width` | integer | Width of the page image in pixels, at least 1. |
| `height` | integer | Height of the page image in pixels, at least 1. |

No two paths in `bundle.json` reach the same file, however they are spelled.

## Page image

A PNG file, 8-bit greyscale (PNG colour type 0, bit depth 8), with the size given by its entry. Paper is white (255) and ink black. The exporter renders A4 pages 2480 pixels wide (300 dpi; 3507 pixels high) and keeps 32 grey levels evenly spaced from 0 to 255, which only changes anti-aliased edge pixels and keeps the files small.

## Labels file

| Key | Type | Meaning |
|---|---|---|
| `width` | integer | Equal to the page entry's `width`. |
| `height` | integer | Equal to the page entry's `height`. |
| `staff_space` | number | Typical distance between two adjacent staff lines on the page, in pixels, greater than 0. The exporter writes the median over the page's cells, rounded to 0.01 pixel. |
| `systems` | array of systems | The systems on the page, top to bottom. |
| `cells` | array of cells | Every five-line staff in every bar on the page, ordered by system, then part, then left to right. |
| `symbols` | array of symbols | Every drawn mark on the page, in the order they occur in the renderer's drawing. |

Within one labels file, the `id` of every cell and every symbol is unique: no id occurs twice, whether on two symbols, two cells, or a cell and a symbol. Later editing features address marks by these ids.

A page in version 0 has at least one five-line staff, from which `staff_space` is taken. The exporter refuses a page without one (for example a page of percussion staves only) with an error that says so.

### System

| Key | Type | Meaning |
|---|---|---|
| `box` | box | The extent of the staff lines of all the system's staves, including the lines' thickness: from where the lines start to where they end, and from the top line of the top staff to the bottom line of the bottom staff. |

A system is identified by its index in `systems`, counted from 0.

### Cell

A cell is one staff in one bar.

| Key | Type | Meaning |
|---|---|---|
| `id` | string | Non-empty. The exporter uses Verovio's id of the staff in that bar. |
| `part` | integer | Staff number in the score, counted from 1 at the top (MEI `staff/@n`), at least 1. For string quartets this is the instrument. |
| `part_name` | string | The staff's name as the score gives it: MEI `staffDef/label` (from the MusicXML part name); for a part on several staves, such as a piano, the label of its staff group, so that both staves carry the part's name; `"Staff <n>"` when the score names neither. |
| `bar` | string | The bar number as the score gives it (MEI `measure/@n`), or `""` for a bar without a number. A string, because bar numbers can be irregular. |
| `system` | integer | Index into `systems`. The cell's box lies inside that system's box. |
| `box` | box | `[x0, y_top_line, x1, y_bottom_line]`: from the start to the end of the staff lines in this bar, and from the centre of the top line to the centre of the bottom line. The box spans the five lines only. |
| `line_ys` | array of 5 numbers | y of the centres of the five staff lines, strictly increasing (top to bottom). `line_ys[0]` equals `box[1]` and `line_ys[4]` equals `box[3]`. |

When the viewer draws or crops a cell, it adds a margin of 1.75 staff spaces above and below the box, for ledger lines, articulations and dynamics. Staves with other than five lines are not cells; their symbols have `cell` null.

### Symbol

| Key | Type | Meaning |
|---|---|---|
| `id` | string | Non-empty. See "Ids" below. |
| `cls` | string | Non-empty class name, see below. |
| `box` | box | The extent of the mark's ink, computed from the vector drawing. On the test scores of `research/13` 99.3 % of sampled boxes were within 1 pixel of the rendered ink on all four edges; this is a measured rate, not a bound for every symbol. |
| `cell` | string or null | `id` of the cell for the staff and bar the score attaches the mark to, or null when the score attaches it to a bar or a system rather than to one staff (barlines, slurs, ties, hairpins, dynamics, directions and tempo marks, bar numbers, the system's brace or bracket and its start line) or when that staff has other than five lines. Lyric syllables are attached to their staff and have its cell. |
| `position` | integer or null | Staff position of a notehead measured from the staff lines; see "Staff positions". Null for every symbol that is not a notehead. |
| `position_from_pitch` | integer or null | The same quantity computed from the written pitch and the clef in force. Null for every symbol that is not a notehead. |

Class names are the generator's (`scorista.generator.svglabels`): `notehead`, `rest`, `accidental`, `keyAccidental`, `keySig`, `clef`, `timeSig`, `barline`, `stem`, `beam`, `flag`, `tremolo`, `dot`, `tie`, `slur`, `ledgerLine`, and `other:<name>` for every other mark, where `<name>` is the renderer's element name, for example `other:artic`, `other:dynam`, `other:dir`, `other:tempo`, `other:hairpin`, `other:tupletNum`, `other:label`, `other:mNum`, `other:grpSym` and `other:systemStartLine`. A reader accepts any class name. A `keySig` box encloses its `keyAccidental` symbols, each of which is also a symbol of its own. A `dot` is an augmentation dot; staccato dots are `other:artic`. A `beam` covers all beam lines of one beam group.

A tie or slur broken across system breaks is one symbol per system. Marks that the score sets invisible are not symbols, since they leave no ink; a visible beam over invisible notes is a `beam` symbol without noteheads or stems under it.

### Staff positions

A staff position is an integer: 0 on the middle staff line, +1 for each step from a line to the next space or from a space to the next line upwards, continuing through ledger lines. Even positions are on a line, odd positions in a space. The bottom line is -4, the top line +4, the first ledger line above the staff +6 and the first below -6.

- Treble clef: E4 on the bottom line is -4, B4 on the middle line 0, F5 on the top line +4.
- Alto clef: C4 on the middle line is 0.
- Bass clef: D3 on the middle line is 0.

`position` is measured from the drawing: the distance from the centre of the notehead's box to the bottom line of the staff the note is drawn on, in half staff spaces, rounded, minus 4. `position_from_pitch` is computed from the written pitch and the clef in force at the note on the staff it is drawn on, including clef changes inside a bar and octave clefs; under an octave line (8va) the written pitch is used. For a note drawn on another staff than the one it belongs to (cross-staff notes, as in piano music), both refer to the staff it is drawn on, while `cell` names the staff it belongs to.

On a correct label the two agree. A disagreement is a finding that the viewer must make visible. The two are computed independently, and on a notehead each is null in these cases only:

- `position` is null when the staff the note is drawn on has other than five lines, or when a cross-staff note's destination staff is not drawn in the same bar.
- `position_from_pitch` is null when the note has no written pitch, or when no clef with a pitch reference (G, F or C) is in force on the staff it is drawn on, for example under a percussion clef.

A bundle carries no pitches or clefs, so a reader cannot tell from the bundle alone which of these cases applies.

### Ids

An id is unique within its labels file. Most ids are the score's own: Verovio's xml:ids, which it assigns on import from a fixed seed, so that exporting the same score with the same font and exporter in the same rendering environment gives the same ids. Some marks have no id of their own in the renderer's drawing, and the exporter derives one: `<note id>-head` for a notehead, `<staff id>-ledger<k>` for a ledger line, `<system id>-startline` for a system's start line, and for a tie or slur broken across system breaks `<id>` for its first segment, `<id>-cont` for the second and `<id>-cont-2`, `<id>-cont-3`, ... for the following ones. A derived id that the score already uses for another element, or that an earlier mark on the page already has, gets the first free suffix `-2`, `-3`, .... Ids are not stable across fonts, layout options or exporter versions.

## What is checked and what is guaranteed

`scorista.viewer.bundle.validate_bundle(folder)` returns a list of problems, empty for a valid bundle. It never raises on bad input. It checks:

- that `bundle.json` and every labels file are UTF-8 JSON with exactly the keys above, of the types above (strings, integers, numbers, boxes, null where allowed);
- the fixed values `format`, `version` and `kind`, and `page_count_total` against the number of entries;
- that every path is relative, `/`-separated and without `..`, resolves to a regular file inside the bundle, and that no two paths reach the same file;
- that every image decodes completely as an 8-bit greyscale PNG of the size in its entry, and that each labels file states the same size;
- that every box lies inside its page, every cell's system index exists and the cell's box lies inside that system's box, `line_ys` are five strictly increasing numbers whose first and last equal the box's top and bottom, and `staff_space` is positive;
- that every `cell` reference names a cell on the same page, that ids are unique within the page, and that positions are integers or null and set only on noteheads.

The following are guarantees of the writer that the validator does not check, because the files alone cannot show them: that pages are in score order and each page appears once; the order of systems, cells and symbols; that every drawn mark has a symbol and every box sits on its ink; that `cell` names the staff the score attaches a mark to; the values of `position` and `position_from_pitch` and the cases in which they are null; that `part`, `part_name` and `bar` match the score; and that ids are reproducible.

## Writing a bundle

```
uv run --locked python -m scorista.viewer.bundle SCORE --out DIR [--pages 1-3] [--font Leland]
```

Under `srun` on the cluster, run `.venv/bin/python` after `uv sync --locked` instead of `uv run`, which waits forever there after the export ends (see step 5 of [app-install.md](app-install.md)).

`SCORE` is MusicXML (`.musicxml`, `.xml`), compressed MusicXML (`.mxl`) or MEI, in UTF-8; Verovio reads the file. A score whose text is in another encoding is refused, because Verovio passes such text through unconverted. `--pages` takes one page `N` or a range `N-M`; without it all pages are written. `--font` must be one of Verovio's music fonts (Bravura, Gootville, Leipzig, Leland, Petaluma); an unknown name is an error.

The command renders the chosen pages with the generator, writes the bundle into a temporary folder next to `DIR`, validates it there, and only then renames it to `DIR`. `DIR` must not exist or be an empty folder, both at the start and at the end of the export; a failed export leaves nothing behind. The export fails, rather than writing an incomplete ground truth, when the generator reports drawn marks it could not label, and when a page has no five-line staff. On success it prints, per page, the number of cells, symbols, noteheads and position disagreements, and exits with status 0; on any failure it prints the reason and exits with status 1. `write_bundle()` does the same when called from Python, raising instead of returning a bundle that does not validate.

The page layout is fixed: A4, staff spacing (Verovio `spacingStaff`) 8, which puts four systems of a string quartet on a page.

The same score, font and exporter give byte-identical bundles in the same rendering environment (the pinned Verovio and resvg versions, and the same serif font for text, which `scorista.generator.render` picks once per process). Across machines with other fonts installed, text boxes and text pixels may differ.

The exporter needs the project's `generator` dependency group (`pyproject.toml`) and nothing else.

## Version 1

Version 1 carries two layers of labels per page: `truth` (the correct labels, where they exist) and `prediction` (the output of the layout detector and the symbol reader). Each layer has symbols and layout boxes. When a page has both layers, the writer matches them and stores, for every item, its match and its status. Everything of version 0 not named here holds unchanged; in particular the conventions, the page image and the system and cell entries.

`scorista.viewer.bundle.write_bundle_v1()` writes version 1, and `validate_bundle()` checks both versions. `python -m scorista.viewer.samples` builds the app's three samples with it (see [app-install.md](app-install.md)).

### bundle.json

The keys of version 0, except `kind`, and:

| Key | Type | Meaning |
|---|---|---|
| `version` | integer | `1`. |
| `layers` | array of strings | The layers every page has: `["truth"]`, `["prediction"]` or `["truth", "prediction"]`, in this order. |
| `models` | object or null | With a prediction layer: `reader` and `layout`, the names of the symbol reader's and the layout detector's checkpoints (each a string, or null when that model did not run), and `score_min`, the lowest score of a prediction kept in the bundle (0 to 1). Null without a prediction layer. |
| `truth_covers` | array of strings or null | With a truth layer: what the truth covers, as layout classes and `"symbols"`. A predicted item of a class the truth does not cover is not compared. Null without a truth layer. |

A page entry has, besides the keys of version 0, `reference`: the path of another picture of the same page, or null. It is an 8-bit greyscale PNG of any size, shown instead of the page image and without labels; the scan samples use it for the clean engraving of the same music. It is a picture, not truth: no label refers to it.

### Labels file

The keys of version 0, except `symbols`, and four layers, each a list when its layer is in `layers` and null otherwise: `truth` and `prediction` (symbols), `layout_truth` and `layout_prediction` (layout boxes). `cells` may be empty. The writer takes systems and cells from the truth when there is one; on pages without truth they come from the predictions (see `scorista.viewer.samples`).

A true symbol has the keys of a version 0 symbol plus `match` and `status`. A predicted symbol has `id`, `cls`, `box`, `cell`, `position`, `score` (0 to 1), `match` and `status`. In both layers `position` may be set on noteheads only, which in version 1 are `notehead` and the DeepScoresV2 notehead types such as `noteheadBlack` or `noteheadHalfSmall`; for a prediction it is the staff position read from the reader's class. A layout box has `id`, `cls` (one of `system`, `staff`, `bar`, `barline`, `bracket`, `brace`, `text_title`, `text_composer`, `text_tempo`, `text_instrument`, `text_expression`, `text_lyric`, `text_bar_number`, `text_other`, as in `scorista.layout.labels`), `box`, `score` (null in the truth, 0 to 1 in the prediction), `match` and `status`. Ids are unique across all lists of a page.

### Match status

On a page with one layer, `match` and `status` are null. With both layers, the writer matches symbols with symbols and layout boxes with layout boxes (`scorista.viewer.compare`):

1. Each class is mapped to a comparison class. A class without one is `not-comparable` and takes no part in the matching. For symbols of the same vocabulary (DeepScoresV2 truth and prediction) the comparison class is the class itself, restricted to the classes the reader can output. For our generator's classes, the map is `GENERATOR_CLASSES` and `DEEPSCORES_PATTERNS` of `scorista.viewer.compare`: noteheads, rests, accidentals, key accidentals, clefs, stems, beams, flags, augmentation dots, ties, slurs, ledger lines, tremolos, articulations, fermatas, hairpins, tuplet numbers, trills, turns and mordents are compared; barlines (no DeepScoresV2 class), time and key signatures (one box for the whole sign against one box per digit or accidental), dynamics (one box per word against one per letter), text, bar numbers, brackets and system start lines are not. Layout boxes are compared by class, among the classes in `truth_covers`.
2. Predictions are visited by descending score (ties by id). Each takes, among the true items not taken yet whose box overlaps its own with IoU at least 0.5, first one of the same comparison class and the same position (equal integers, or both null), then one of the same class and another position, then one of another class; between equals the higher IoU, then the earlier true item.
3. The pair's status is `correct`, `wrong-position` (same class, another staff position; noteheads only) or `wrong-class`, stored on both, each with the other's id in `match`. A prediction left alone is `extra`, a true item left alone `missed`.

Because each prediction's choice depends only on predictions with higher scores, the matching of the predictions at or above any threshold is the part of this matching that involves them. The app filters by score without matching again: a true item whose prediction scores below the threshold counts as missed.

The validator checks the statuses allowed per layer (`missed` only in the truth, `extra` only in the prediction), that a paired status has a match, that matches pair a true and a predicted item both ways with the same status, and the other keys and types above.
