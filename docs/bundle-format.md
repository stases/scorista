# Bundle format, version 0

A bundle is a folder that the viewer app opens. It holds page images and, for each page, the labels to draw on it: systems, cells (one staff in one bar) and symbols.

This format is provisional. Milestone M1 defines the stage file formats (`src/scorista/formats/`); the bundle will then be derived from those files, and its format will change. Version 0 exists so that the viewer can be built and judged before then.

`python -m scorista.viewer.bundle` writes bundles in this format (see the last section), and `validate_bundle()` in the same module checks a folder against this specification.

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

- Every JSON file is UTF-8. Every key listed below is required, and no other keys are allowed.
- Coordinates are in pixels of the page image, continuous, with the origin at the top left corner of the image, x to the right and y downwards. The left edge of the image is x = 0 and its right edge x = width.
- A box is an array of four numbers `[x0, y0, x1, y1]` with `0 <= x0 <= x1 <= width` and `0 <= y0 <= y1 <= height`.
- "Number" means a JSON number, integer or not; "integer" means a JSON number without a fraction. The exporter writes coordinates with one decimal place.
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
| `pages` | array of page entries | The pages in the bundle, in score order. At least one. |

A page entry:

| Key | Type | Meaning |
|---|---|---|
| `image` | string | Path of the page image, relative to the bundle folder, with `/` as separator. It may not start with `/` or contain `..`. |
| `labels` | string | Path of the page's labels file, under the same rules. |
| `width` | integer | Width of the page image in pixels, at least 1. |
| `height` | integer | Height of the page image in pixels, at least 1. |

No two entries share an image or a labels path.

## Page image

A PNG file, 8-bit greyscale (PNG colour type 0, bit depth 8), with the size given by its entry. Paper is white (255) and ink black. The exporter renders A4 pages 2480 pixels wide (300 dpi, 3509 pixels high) and keeps 32 grey levels evenly spaced from 0 to 255, which only changes anti-aliased edge pixels and keeps the files small.

## Labels file

| Key | Type | Meaning |
|---|---|---|
| `width` | integer | Equal to the page entry's `width`. |
| `height` | integer | Equal to the page entry's `height`. |
| `staff_space` | number | Typical distance between two adjacent staff lines on the page, in pixels, greater than 0. The exporter writes the median over the page's cells. |
| `systems` | array of systems | The systems on the page, top to bottom. |
| `cells` | array of cells | Every five-line staff in every bar on the page, ordered by system, then part, then left to right. |
| `symbols` | array of symbols | Every drawn mark on the page, in the order they occur in the renderer's drawing. |

Within one labels file, the `id` of every cell and every symbol is unique: no id occurs twice, whether on two symbols, two cells, or a cell and a symbol. Later editing features address marks by these ids.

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
| `part` | integer | Staff number in the score, counted from 1 at the top (MEI `staff/@n`). For string quartets this is the instrument. |
| `part_name` | string | The staff's name as the score gives it (MEI `staffDef/label`, from the MusicXML part name), or `"Staff <n>"` when the score names none. |
| `bar` | string | The bar number as the score gives it (MEI `measure/@n`). A string, because bar numbers can be irregular. |
| `system` | integer | Index into `systems`. |
| `box` | box | `[x0, y_top_line, x1, y_bottom_line]`: from the start to the end of the staff lines in this bar, and from the centre of the top line to the centre of the bottom line. The box spans the five lines only. |
| `line_ys` | array of 5 numbers | y of the centres of the five staff lines, top to bottom. `line_ys[0]` equals `box[1]` and `line_ys[4]` equals `box[3]`. |

When the viewer draws or crops a cell, it adds a margin of 1.75 staff spaces above and below the box, for ledger lines, articulations and dynamics. Staves with other than five lines are not cells; their symbols have `cell` null.

### Symbol

| Key | Type | Meaning |
|---|---|---|
| `id` | string | Non-empty. See "Ids" below. |
| `cls` | string | Non-empty class name, see below. |
| `box` | box | The extent of the mark's ink, computed from the vector drawing (within about 1 pixel of the rendered ink; `research/13`). |
| `cell` | string or null | `id` of the cell whose staff and bar the mark belongs to in the score, or null for marks that the score attaches to a bar or system rather than to one staff: barlines, slurs, ties, hairpins, dynamics and other text, bar numbers, the system's brace or bracket and its start line. |
| `position` | integer or null | Staff position of a notehead measured from the staff lines; null for every symbol that is not a notehead. |
| `position_from_pitch` | integer or null | The same quantity computed from the written pitch and the clef in force; null for every symbol that is not a notehead. |

Class names are the generator's (`scorista.generator.svglabels`): `notehead`, `rest`, `accidental`, `keyAccidental`, `keySig`, `clef`, `timeSig`, `barline`, `stem`, `beam`, `flag`, `tremolo`, `dot`, `tie`, `slur`, `ledgerLine`, and `other:<name>` for every other mark, where `<name>` is the renderer's element name, for example `other:artic`, `other:dynam`, `other:dir`, `other:tempo`, `other:hairpin`, `other:tupletNum`, `other:label`, `other:mNum`, `other:grpSym` and `other:systemStartLine`. A reader accepts any class name. A `keySig` box encloses its `keyAccidental` symbols, each of which is also a symbol of its own. A `dot` is an augmentation dot; staccato dots are `other:artic`. A `beam` covers all beam lines of one beam group.

A tie or slur broken across a system break is two symbols, one per system. Marks that the score sets invisible are not symbols: they leave no ink.

### Staff positions

A staff position is an integer: 0 on the middle staff line, +1 for each step from a line to the next space or from a space to the next line upwards, continuing through ledger lines. Even positions are on a line, odd positions in a space. The bottom line is -4, the top line +4, the first ledger line above the staff +6 and the first below -6.

- Treble clef: E4 on the bottom line is -4, B4 on the middle line 0, F5 on the top line +4.
- Alto clef: C4 on the middle line is 0.
- Bass clef: D3 on the middle line is 0.

`position` is measured from the drawing: the distance from the centre of the notehead's box to the bottom staff line of its cell, in half staff spaces, rounded, minus 4. `position_from_pitch` is computed from the written pitch and the clef in force at the note, including clef changes inside a bar and octave clefs; under an octave line (8va) the written pitch is used. For a note drawn on another staff than the one it belongs to (cross-staff notes, as in piano music), both are taken against the staff it is drawn on, while `cell` names the staff it belongs to.

On a correct label the two agree. A disagreement is a finding that the viewer must make visible. Either is null when it cannot be computed: `position` when the notehead's staff has no five lines, `position_from_pitch` when the note has no pitch or its clef has no pitch reference (for example a percussion clef).

### Ids

An id is unique within its labels file. The exporter takes ids from Verovio, which numbers the score's elements on import from a fixed seed, so exporting the same score with the same font and exporter gives the same ids. Some marks have no id of their own in the renderer's drawing, and the exporter derives one: `<note id>-head` for a notehead, `<staff id>-ledger<k>` for a ledger line, `<system id>-startline` for a system's start line and `<tie or slur id>-cont` for the second half of a tie or slur broken across a system break. Ids are not stable across fonts, layout options or exporter versions.

## Validation

`scorista.viewer.bundle.validate_bundle(folder)` returns a list of problems, empty for a valid bundle. It checks everything above that can be checked from the files alone: the keys and their types, the fixed values, that every box lies inside its page, that every `cell` reference names a cell on the same page and every `system` index a system, that ids are unique, that positions are integers and set only on noteheads, that the files exist inside the bundle, and that every image is an 8-bit greyscale PNG of the stated size. It does not check that boxes sit on the ink, nor that `position` and `position_from_pitch` agree.

## Writing a bundle

```
python -m scorista.viewer.bundle SCORE --out DIR [--pages 1-3] [--font Leland]
```

`SCORE` is MusicXML (`.musicxml`, `.xml`), compressed MusicXML (`.mxl`) or MEI. The command renders the chosen pages (a page or a range; all pages by default) with the generator in the chosen Verovio music font, writes them to `DIR`, which must not exist or be empty, validates the result and prints counts per page: cells, symbols, noteheads and position disagreements. It exits with status 1 when the bundle does not validate.

The page layout is fixed: Verovio `scale` 55 and `spacingStaff` 8 on an A4 page, chosen so that a string quartet page is legible. These are parameters of `write_bundle()` with these defaults and are not exposed on the command line.

The exporter needs the generator's dependencies (`requirements-generator.txt`) and nothing else.
