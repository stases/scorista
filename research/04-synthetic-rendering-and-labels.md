# 04 - Synthetic rendering, ground-truth extraction and degradation for OMR

Date of research: 2026-12-04. Method: web pages were opened with WebFetch/WebSearch, and Verovio 6.4.1 (pip wheel `verovio`), CairoSVG 2.9.1, Augraphy 8.2.6 and Albumentations 2.0.8 were installed and run locally on macOS (arm64, Python 3.13). Claims marked **[run]** were verified by executing code in this session. Claims marked **[doc]** come from a page I opened (URL given). Claims marked **[UNVERIFIED]** I could not confirm. MuseScore and LilyPond are not installed on this machine (no brew, no /Applications entry), so nothing about them was executed.

Caveat on tooling: WebFetch summarises pages with a small model, so quoted strings below are the summariser's quotes of the page. Where an exact flag matters (for example MuseScore job format) re-check against the page before coding. Several musescore.org forum URLs returned HTTP 403 to my fetcher; for those I only have search-result snippets and say so.

---

## 1. Verovio

### 1.1 Toolkit, version, install
- `pip install verovio` gave toolkit version `6.4.1-fbe8f46` **[run]**. Python API is lowerCamelCase: `tk = verovio.toolkit()`, `tk.setOptions({...})`, `tk.loadFile(path)` / `tk.loadData(str)`, `tk.renderToSVG(page)`, `tk.getMEI()`, `tk.getPageCount()`, `tk.getAvailableOptions()` **[run]**.
- Method list with descriptions, from https://book.verovio.org/toolkit-reference/toolkit-methods.html **[doc]**: `getElementsAtTime(millisec)` "Return array of IDs of elements being currently played."; `getTimesForElement(xmlId)` "Return a JSON object string with the following key values for a given note."; `getElementAttr(xmlId)` "Return element attributes as a JSON string."; `getMIDIValuesForElement`; `getNotatedIdForElement`; `getExpansionIdsForElement`; `select`; `redoLayout`; `renderToSVG(pageNo=1, xmlDeclaration=false)`; `setOptions`; `getAvailableOptions`; `loadData`; `renderToMIDI`; `getMEI(jsonOptions)`; `edit` ("experimental code not to rely on").
- Run results **[run]**:
  - `tk.getElementAttr(id)` returns a Python dict, e.g. `{'dur': '4', 'dur.ppq': '1', 'oct': '4', 'pname': 'c'}`.
  - `tk.getTimesForElement(id)` returns `{'qfracDuration': [[0, 1]], 'qfracOff': [[0, 1]], 'qfracOn': [[0, 1]], 'qfracTiedDuration': ..., 'tstampOff': [0], 'tstampOn': [0]}`.
  - `tk.getElementsAtTime(1200)` returns `{'chords': [], 'measure': '<id>', 'notes': [], 'page': 1, 'rests': ['mxn9']}`.
  - These time functions are useful for labelling onset beat, but they are not needed for boxes.

### 1.2 SVG options relevant to ground truth
Verified by dumping `tk.getAvailableOptions()` **[run]** (descriptions are Verovio's own) and by https://book.verovio.org/toolkit-reference/toolkit-options.html **[doc]**:

| option | default | note |
|---|---|---|
| `svgBoundingBoxes` | false | "Include bounding boxes in SVG output" |
| `svgContentBoundingBoxes` | false | "Include content bounding boxes in SVG output". Alone, with 6.4.1 it produced no bbox groups in my test; I did not find out what else it needs. Introduced in 5.7.0 per CHANGELOG (https://github.com/rism-digital/verovio/blob/develop/CHANGELOG.md **[doc]**) |
| `svgViewBox` | false | viewBox on svg root |
| `svgHtml5` | false | "Write data-id and data-class attributes" |
| `svgAdditionalAttribute` | [] | "note@pname" adds `data-pname`. I used `["note@pname","note@oct","note@dur"]` and got `data-pname`, `data-oct`, `data-dur` **[run]**. `note@dur` appeared only on notes that have `@dur` set explicitly in the MEI (n3/n4/n5 inherited, see 1.4) |
| `svgFormatRaw`, `svgRemoveXlink`, `svgCss` | | formatting |
| `font` | "Leipzig" | music font |
| `fontFallback` | "Leipzig" | values Leipzig, Bravura |
| `fontLoadAll`, `fontAddCustom` | | custom font from zip |
| `xmlIdSeed` | random | makes generated ids reproducible. I used `1` |
| `scale` (1-1000, def 100), `pageWidth` (100-100000, def 2100), `pageHeight` (def 2970), `adjustPageHeight`, `breaks` (none/auto/line/smart/encoded), `breaksSmartSb`, `breaksNoWidow`, `scaleToPageSize`, `spacingStaff` (def 12), `spacingSystem` (def 4), `spacingLinear` (def 0.25), `spacingNonLinear` (def 0.6), `spacingBraceGroup`, `spacingBracketGroup`, `staffLineWidth` (def 0.15), `stemWidth` (def 0.2), `barLineWidth` (def 0.3), `lyricSize`, `systemMaxPerPage`, `header`/`footer`, `transposeToSoundingPitch` | | layout variety knobs |

I ran a render with `scale=60, spacingStaff=20, spacingLinear=0.4, staffLineWidth=0.25, stemWidth=0.3, pageWidth=1000, pageHeight=1400` and it loaded and paged without error **[run]**.

### 1.3 SVG structure (observed, `svgBoundingBoxes` + `svgViewBox`) **[run]**
Structure of a 2-staff piano example rendered from MusicXML:

```
<svg viewBox="0 0 1400 460">                      outer, in "page" units
  <defs> <g id="E050-<seed>"><path .../></g> ... </defs>     glyph library, id = SMuFL codepoint
  <svg class="definition-scale" viewBox="0 0 14000 4600">    inner: 10x units
    <g class="page-margin" transform="translate(500, 500)">
      <g class="mdiv pageMilestone"> <g class="score pageMilestone">
      <g id=.. class="system"> <g class="system bounding-box"/>   (EMPTY)
        <g class="label"> ... <g class="grpSym"> (brace)
        <g class="measure"> <g class="measure bounding-box"/>     (EMPTY)
          <g class="staff"> <g class="staff bounding-box"><rect x y width height .../></g>
             <path d="M992 540 L5369 540" stroke-width="13"/> x5      the five staff lines
             <g class="clef"> <g class="keySig"><g class="keyAccid"> <g class="meterSig">
             <g class="ledgerLines below"><path d="M2548 1440 L2870 1440"/>...  (no id, no bbox)
             <g class="layer"> <g class="note" data-pname data-oct ...>
                 <g class="note bounding-box"><rect .../></g>
                 <g class="notehead"><use xlink:href="#E0A4-<seed>" transform="translate(2596, 1440) scale(0.72, 0.72)"/></g>
                 <g class="stem"><g class="stem bounding-box"><rect/></g><path d="M2813 1412 L2813 810"/></g>
                 <g class="accid"> .. <g class="dots"> .. <g class="flag">?  <g class="beam">
             <g class="rest"> <g class="barLine">
```
Findings:
- Every graphic group has `id` and `class`. Classes seen: `system`, `measure`, `staff`, `layer`, `note`, `notehead`, `stem`, `beam`, `rest`, `accid`, `keyAccid`, `keySig`, `clef`, `meterSig`, `dots`, `barLine`, `ledgerLines`, `label`, `grpSym`, `pgHead`, `pageMilestone`, `systemMilestone` **[run]**. I did not render flags, tuplets, slurs, ties, dynamics, articulations; I expect the same pattern but this is **[UNVERIFIED]**.
- With `svgBoundingBoxes`, every group that has an id gets a sibling child `<g id="bbox-<id>" class="<cls> bounding-box"><rect x y width height fill="transparent"/></g>`. Coordinates are in the inner 10x units and relative to the `page-margin` translate (500,500). To get image pixels: `px = (v + 500) / 10 * (output_width / viewBox_width)`. I checked this by drawing all boxes on a CairoSVG render at 2800 px width; they sit exactly on the glyphs (clefs, key sig, time sig, noteheads, stems, beam, dots, accidentals, rest) **[run]**.
- Gaps: `system` and `measure` bbox groups are empty; `staff` bbox exists but is the content bbox (it extended well below the 5 lines, e.g. y 534..1631 for lines at 540..1260), so do not use it as the staff box. `notehead` has neither id nor bbox, but `note`'s bbox is the notehead glyph box in 6.4.1 (226x191 for a quarter notehead at scale 100), stems/accids/dots/beams have their own boxes. Ledger lines and staff lines are plain `<path>` with no id.
- Implicit key-signature accidentals (`accid` groups with zero width, e.g. `[4044, 900, 4044, 900]`) appear as zero-size boxes; filter `w < 1`.
- Glyph identity: every glyph is a `<use xlink:href="#E0A4-seed" transform="translate(x, y) scale(...)">`; the hex is the SMuFL codepoint (the defs of my test file contained E050, E262, E084, E0A4, E4E5, E0A3; I only know E050 = gClef and E0A4 = noteheadBlack for certain from the rendering, the rest is SMuFL knowledge not checked against the spec). Class names for the detector can be derived from codepoint via the SMuFL `glyphnames.json` (I did not fetch it; spec-level knowledge, mark **[UNVERIFIED]** for each specific code other than E050 and E0A4 which I saw in the output).
- Notehead position y: the `translate(x, y)` of the notehead `<use>` is the glyph baseline, which for a notehead is the vertical centre. For C4 below a treble staff it was `1440`, which equals the first ledger line y.

### 1.4 id mapping to the source
- From MusicXML, Verovio converts to MEI internally and assigns random `xml:id`s unless `xmlIdSeed` is set (MuseScore discussion also says so: https://github.com/orgs/musescore/discussions/16606 **[doc]**).
- **Important, verified empirically [run]:** if the MusicXML `<note>` carries an `id` attribute (valid in MusicXML 4.0 and accepted in 3.1 files), Verovio 6.4.1 keeps it as the MEI `xml:id`, and the SVG group id equals it. Test: `<note id="mxn5">` became `<note xml:id="mxn5" ...>` in `tk.getMEI()` and `<g id="mxn5" class="note">` in SVG; rests too (`<rest xml:id="mxn9">`). I did not find this documented in the CHANGELOG (the summariser found nothing about it), so it is an observed behaviour: pin the Verovio version and keep a regression test. Chord members each need their own id; accidentals, dots and stems get generated ids, but they are children of the note group in the SVG, so the parent note id gives the link.
- Measures get generated ids, not MusicXML `number`; the MEI `measure@n` is the measure number. In my example `<measure xml:id=.. n="1">`. To map measure boxes to source, walk the SVG `measure` groups in order, or read `n` from `tk.getMEI()` by matching ids.
- MEI `staffDef xml:id="P1" n="1"`: the MusicXML part id leaks into the staffDef id; staves in the SVG are `class="staff"` groups whose `n` is in the MEI, not in the SVG. Use document order within the system.
- Verovio `getNotatedIdForElement` / `getExpansionIdsForElement` matter only with repeats/expansions (a `<expansion plist=...>` element was inserted into my MEI even without repeats).

### 1.5 Staff position per notehead (verified method) **[run]**
Per `staff` group take its 5 direct-child `<path d="M x y L x2 y">` elements as staff lines. spacing `sp = (y_bottom - y_top)/4`, and then:

`pos = round((y_bottom_line - y_notehead_centre) / (sp/2))`

where notehead centre = vertical middle of the `note` bbox rect. `pos` 0 = bottom line, 1 = first space, 2 = second line, ..., 8 = top line, -1 = space below, -2 = first ledger line below, 9+ = above. In my 2-staff example I compared geometric `pos` with the expected value computed from pitch and clef (bottom line E4 for treble, G2 for bass): all 9 notes matched (C6 = 12, A5 = 10, G4 = 2, B4 = 4, C4 = -2, E2 bass = -2, C2 bass = -4, D4 whole = -1, B3 bass = 9). Because this is purely geometric it stays correct for clef changes, 8va clefs and transposing clefs as long as you use the clef at that x position, and it is independent of what the encoder wrote. Cross-check against pitch to detect Verovio bugs.

Clef: the `clef` group contains a `<use>` with codepoint E050 (G), (F = E062, C = E05C by SMuFL; those two **[UNVERIFIED]** against output). For mid-system clef changes pick the last clef on that staff with `x` less than the note's x.

Ledger line count (derived): `max(0, (|pos| - 8)//2)` above, or `|pos|//2` below for pos<=-2 (a note at pos -2 sits on ledger line 1).

### 1.6 Measure, staff, system boxes
Because `measure` and `system` bboxes are empty, compute:
- staff box: x from first staff line path `M x1 y L x2 y` (x1..x2 inside that measure's staff group), y from top line minus about 0.5*sp to bottom line plus 0.5*sp (or include content bbox for the "with ledgers" variant).
- measure box: x-range = the staff-line x-range of that measure; y-range = union of its staves (all staves of the system) extended by the content boxes of the glyphs in it.
- system box: union of its measures plus the brace/label.
This matches the approach other groups took: a Verovio-based benchmark derives per-measure boxes from the SVG hierarchy ("A related paper describes a splitter script that uses the same SVG hierarchy to find per-measure bounding boxes", seen in search result for https://rua.ua.es/dspace/bitstream/10045/130002/1/Challenging-sources-a-new-dataset-for-OMR.pdf - I did not open the PDF, so the details are **[UNVERIFIED]**).

### 1.7 Fonts
Installed wheel ships `data/Bravura, Gootville, Leipzig, Leland, Petaluma` **[run]** (directory listing). I rendered the same MusicXML with each `font` value and all rendered 9 notes without error **[run]**. An unknown name logs `[Warning] Font 'Nope' could not be loaded`, `[Error] Failed to load font and glyph bounding boxes` and silently falls back **[run]**. CHANGELOG: Leland added in 3.2.0 ("Embedding of Leland font from MuseScore"), Petaluma in 2.1.0 ("Embedding of Petaluma font (1.055) from Steinberg") **[doc]**. Custom fonts: option `fontAddCustom` (zip) **[doc]**; I did not test it. Camera-PrIMuS used Leipzig, Bravura and Gootville for variety (https://arxiv.org/pdf/2212.00378 search summary, **not opened**), and Transcoda samples "Leipzig, Bravura, Gootville, Leland, or Petaluma" per example (https://arxiv.org/html/2605.10835 **[doc]**).

### 1.8 MusicXML import
- Two importers: "The first one directly converts MusicXML into MEI" (default); the second goes through Humdrum, only if built with Humdrum support. Compressed MXL: "It only loads basic single-file MusicXML MXL files containing the index file." Unsupported MEI elements "are ignored and not preserved in MEI output, with a console warning." Source: https://book.verovio.org/toolkit-reference/input-formats.html **[doc]**.
- CHANGELOG shows continuous work (6.4.0 "Fixes in the MusicXML importer", 6.3.0, 6.1.0 `@vgrp`/fingering/symbol, 6.0.0 expansion generation + articulations + clef changes, 5.4.0 multi-measure rests) **[doc]**.
- Known weaknesses: I could not find a list. What I observed: the importer emitted an `<expansion>` even for a simple score; sheet-level text (title) is only drawn if the MusicXML has credit/work-title. A warning of the form `[Warning] Unsupported '<ossia>' within <measure>` was reported by a search summary (**[UNVERIFIED]**, not in a page I opened). Practical mitigation: always read `tk.getLog()` after load and discard samples with `[Error]`; prefer the corpus in kern (via Humdrum importer, used for GrandStaff) or MEI for the cleanest rendering, and treat MusicXML from Finale/Sibelius/MuseScore exports as noisier.

### 1.9 Why Verovio first
GrandStaff/PrIMuS/FP-GrandStaff and Transcoda all use it; fonts, spacing and thickness are programmatic; wheels install with pip; ids and boxes are native. The cost: noteheads have no own id and boxes are the note-level, not per-primitive boxes (but dots/accid/stem/flag are separate).

---

## 2. MuseScore (3/4)

None of this was executed (no MuseScore on this machine).

- CLI is documented at https://handbook.musescore.org/appendix/command-line-usage **[doc]**: `-o / --export-to file`, `-j / --job file.json` ("Process a conversion job"), `-r / --image-resolution DPI` (default 300), `-T / --trim-image margin` ("Trim exported PNG and SVG images to remove whitespace"), `-F / --factory-settings`, `-S / --style`, `-P / --export-score-parts`, `--score-meta` ("Export score metadata to JSON document and print it to stdout"), `--score-parts`, `--score-media` ("Export all media (except MP3) for a given score as a single JSON document to stdout"). Output formats listed for jobs: flac, metajson, mid, midi, mlog, mp3, **mpos** (measure positions, XML), mscx, mscz, musicxml, mxl, ogg, pdf, png (one file per page), **spos** (segment positions, XML), svg, wav, xml. Job file: a JSON array of objects with key `in` and at least one of `plugin` or `out`; example `[{"in": "Score.mscz", "out": ["Score.pdf", "Score.musicxml"]}]`. The page does not mention headless operation.
- `.mpos`/`.spos`: worked in MuseScore 3 (`-o file.mpos`); a forum report says in MuseScore 4.0.0 "the command runs without error but produces no files" (https://musescore.org/en/node/339006, only seen via search-result summary because the page returned HTTP 403 to me). Whether a later 4.x restored it: **[UNVERIFIED]**. Another thread (https://musescore.org/en/node/311950, also 403) proposes new `mposx`/`sposx` formats because x/y/sx/sy units in mpos/spos include an "ndpi factor"; units therefore need calibration against the PNG. Even in MS3 these files give measure and segment positions only, not per-glyph boxes, so they cannot replace Verovio for labels.
- Plugin route: the MuseScore 4.7 plugin API documents `EngravingItem.bbox` ("Bounding box of this element", readonly Rect, "in spatium units"), `pagePos` (Point, "Position of this element in page coordinates, in spatium units"), `pos`/`canvasPos` (since 4.6), `staff`, `parent` (https://musescore.github.io/snapshots/4.7/Engraving.EngravingItem.html **[doc]**). A forum report from 4.5.1 says `pagePos.x` always returned the same value for SLUR_SEGMENT (https://musescore.org/en/node/377095, via search summary only). The job file can run a `plugin`, so a plugin that dumps `bbox`+`pagePos` per element to JSON is feasible in principle; whether plugins run headless in MS4 CLI: **[UNVERIFIED]**.
- SVG export: older forum threads say a type-name `class` attribute was added to exported SVG elements (PR #2286, https://musescore.org/en/node/19248 and /node/185321 via search summary) but I found no MuseScore 4 confirmation, and the 4.4 report says elements are scaled 3.75x with px units (https://musescore.org/en/node/375629, summary only). Treat SVG semantic info as **[UNVERIFIED]**. OLiMPiC used MuseScore 3.6.2 for PNG + SVG and used the SVG only to find the piano brace and slice systems (https://arxiv.org/html/2403.13763v1 **[doc]**), which suggests the SVG lacks per-glyph labels they could use.
- Fonts: https://handbook.musescore.org/appendix/music-fonts lists Leland (default, since 3.6), Bravura, Petaluma, Emmentaler (default before 3.6), MuseJazz "among others" **[doc]**. Gonville: I saw it only in forum text (not on the page I opened). Fallback to Bravura for missing glyphs per the handbook search summary.
- Headless: a Docker image `nikbucher/mscore` sets offscreen mode and pins 4.4.4 (Docker Hub, via search summary). Manpages show `QT_QPA_PLATFORM=offscreen` use for older versions; Xvfb is the older route (https://musescore.org/node/8970). macOS: a forum report says offscreen plugin missing in a 4.2.1 macOS build and crashes on svg/png output when run from python (https://musescore.org/en/node/363021, 403 to me, summary only). So Linux in Docker is the safe way; macOS **[UNVERIFIED]**.
- MEI: MuseScore has MEI export/import with random `@xml:id`s, seedable by root `mei@xml:id` ("The MEI IDs are randomly generated"), some elements have no id (`accid`, `beam`, `graceGrp`, `syl`) (https://music-encoding.org/musescore-doc/docs/structure/xml-ids.html **[doc]**).
- Verdict: use MuseScore only as an additional look (Leland/MuseJazz-style engraving) if you can get a plugin dumping boxes working; budget a spike. Otherwise it is a worse source of labels than Verovio and LilyPond.

---

## 3. LilyPond

Not installed here; nothing executed.

- SVG backend: `lilypond -dbackend=svg file.ly` (one file per page), and `-dpoint-and-click` to emit source links in the SVG (https://s-d-m.github.io/lilydumper/matching_a_note_to_where_it_appears.html **[doc]**; that page actually documents the Lilyplayer tool, not "lilydumper").
- Per-grob attributes, from https://lilypond.org/doc/v2.25/Documentation/notation/alternative-output-formats (SVG Output) **[doc]**:
  ```
  \once \override NoteHead.output-attributes =
  #'((id . 123)
     (class . "this that")
     (data-whatever . something))
  ```
  produces a `<g>` with those attributes around the grob's SVG elements. The property can also be set to a procedure taking the grob (mailing-list posts, search summary), the PostScript backend ignores it.
- Bounding boxes: LilyPond does not write them. The documented workaround (Lilyplayer page) overrides `NoteHead.stencil` with a Scheme function that measures the notehead x-width and y-height and appends them to the id as `#x-width=...#y-height=...#origin=file.ly:line:column`, and the `<g transform="translate(x, y)">` gives position **[doc]**. A 2021 lilypond-user thread says LilyPond does not know the true stencil extent and recommends measuring from rendered output (search summary, not opened). I found no ready-made grob-bbox dumper. A custom engraver/`after-line-breaking` callback calling `ly:grob-extent` and `ly:grob-relative-coordinate` is my suggestion, not verified.
- Staff position: LilyPond has it natively as the `staff-position` grob property of NoteHead (I know it from the notation reference but did not open the page: **[UNVERIFIED]**); it is the most direct source of "line/space index" and does not depend on geometry.
- DeepScores V1 is the precedent: "The rendering of MusicXML with accompanying ground truth ... is done by a custom software using the SVG back-end of the open-source music engraving software LilyPond. The rendered SVG files not only contain all the musical symbols, but also additional tags that allow for identifying what musical symbol each SVG path belongs to", five music fonts, PNG via CairoSVG (Elezi thesis, section 5.4.3, text extracted from https://arxiv.org/pdf/2006.11706 **[doc]**). DeepScoresV2 additionally has "onset beat for all symbols and line position for noteheads" (DoReMi paper, section II, https://arxiv.org/pdf/2107.07786 **[doc]**).
- `musicxml2ly`: only dated evidence (2008-2021 mailing-list/bug threads, via a search summary): offset bugs, duplicated markups, Sibelius lyric-number crash (ValueError), poor results for non-Finale exporters. A community fork's enhancements were imported in 2019. I found no current quality assessment. Recommendation: do not use musicxml2ly in the main path; if LilyPond is used, generate `.ly` from your own symbolic source (kern/MEI/own model), or use it behind a filter that rejects scores where re-export to MusicXML differs from the input.
- Fonts: LilyPond ships Emmentaler, plus Beethoven, Bravura, Gonville etc. as alternative fonts: **[UNVERIFIED]** (not opened).

---

## 4. Other engravers and ready-made generators

| tool | what I verified | usable for us |
|---|---|---|
| **abcm2ps / abc2svg** | man pages: `-g` one SVG per tune, `-v` one per page (`Outnnn.svg`), `beginsvg/endsvg` injects SVG lines. No evidence of per-note ids or bboxes | No (ABC source is too limited anyway: Verovio's ABC import does not support tuplets or multi-voice, per https://book.verovio.org/toolkit-reference/input-formats.html) |
| **GUIDO engine** | C++ mapping API in https://guido.grame.fr/dox/api/group__Mapping.html: `GuidoGetPageMap`, `GuidoGetSystemMap`, `GuidoGetStaffMap`, `GuidoGetVoiceMap`, `GuidoGetTime`, `GuidoGetPoint`, element selectors `kGuidoBar`, `kGuidoEvent`, ...; element types `kNote`, `kRest`, `kClef`, `kMeter`, ... Struct `GuidoElementInfos` fields not visible on the page | Possible but gives event-level rects, not glyph-level; low priority |
| **DeepScoresV2** (Tuggener et al., ICPR 2020) | 255,385 images, 151M instances, 135 classes, CC BY 4.0, formats: non-oriented and oriented boxes, semantic and instance segmentation, loader `obb_anns` (https://zenodo.org/record/4012193 **[doc]**; https://github.com/yvan674/obb_anns shows the OBB schema `a_bbox`, `o_bbox`, `cat_id`, `comments`, `area`, `img_id`; the field storing line position was not on the page) | The dataset (not the generator; the generator is not released as far as I found) is directly usable for pre-training / sanity checks. Its generator design is the template: LilyPond SVG + tags + 5 fonts |
| **DoReMi** (QMUL + Steinberg Dorico team, 2021) | ~6432 images, 911,771 objects, 94 classes, MUSCIMA++-compatible, MIDI/MEI/MusicXML/PNG, Dorico event ids; Faster R-CNN baseline mAP 57.5-64.9% (Table II) (https://arxiv.org/pdf/2107.07786, text extracted from PDF **[doc]**) | Dataset only. Dorico is proprietary, so the pipeline cannot be copied |
| **OLiMPiC / LMX** (Mayer, Pecina, 2024) | OpenScore Lieder -> MuseScore 3.6.2 -> MusicXML + PNG/SVG; 17,945 synthetic systems, scanned dev/test from IMSLP: 1,438 dev + 1,493 test systems; LMX = linearised MusicXML (https://arxiv.org/html/2403.13763v1 **[doc]**) | Source of MusicXML + test data; training images are not box-labelled |
| **Smashcima** (Jiří Mayer, Apache-2.0, v1.1.2 on PyPI 2025-04-09) | "accepts just MusicXML as input"; outputs images plus "segmentation masks, classification labels, bounding boxes, and more", "the positions of all the visual elements of music notation"; handwriting glyphs from MUSCIMA++ writers; synthesised paper backgrounds; postprocessing tutorial (https://pypi.org/project/smashcima/ and https://github.com/OMR-Research/Smashcima **[doc]**). Not SMuFL/typeset. I did not install it | Best option for **handwritten** style; box format and per-note links unverified |
| **MusiXTeX / SMuFL custom renderer** | SMuFL font metadata `glyphBBoxes` gives per-glyph `bBoxSW`/`bBoxNE` (https://www.w3.org/2021/03/smufl14/specification/glyphbboxes.html, via search summary). I found no existing Python MusicXML renderer producing boxes | Not worth building; Verovio already does it |
| **MusiCorpus** (arXiv 2605.18436, May 2026) | Real handwritten data, 1,309 pages, 881,392 annotated symbols, MuNG graphs, YOLOv12 mAP@50 0.99 notehead (OmniOMR) / 0.87 (Dolores) on 640x640 patches; no synthetic pipeline (**[doc]**, first 100k chars only) | Useful as real test/fine-tune data for handwritten; license CC BY-NC-SA 4.0 |

---

## 5. Degradation and augmentation

### 5.1 Libraries (all checked)
- **Augraphy 8.2.6** (MIT, https://github.com/sparkfish/augraphy **[doc]**): ink phase / paper phase / post phase pipeline. Augmentations I confirmed `hasattr(augraphy, name)` for **[run]**: Geometric, Folding, PageBorder, BookBinding, BleedThrough, ShadowCast, LightingGradient, Jpeg, Moire, DirtyDrum, BadPhotoCopy, InkBleed, SubtleNoise, Letterpress, Brightness, Gamma, LowInkRandomLines, NoiseTexturize, DepthSimulatedBlur, Faxify, PatternGenerator, DirtyScreen, DotMatrix. Docs split them into pixel-level (image only: BadPhotoCopy, BleedThrough, Brightness, DirtyDrum, InkBleed, Jpeg, LightingGradient, Letterpress, Moire, NoiseTexturize, ShadowCast, SubtleNoise, ...) and spatial-level (BookBinding, Folding, Geometric, PageBorder: support mask/keypoints/bounding boxes "under certain criteria") per https://augraphy.readthedocs.io/en/latest/doc/source/list_of_augmentations.html **[doc]**. `AugraphyPipeline(...)` takes `bounding_boxes=` in the constructor, boxes as `[x1,y1,x2,y2]` lists, and `pipeline.augment(img)` returns a dict with key `"output"` **[run]** (signature read from the installed source).
  - **Gotcha [run]:** with a non-empty `paper_phase` Augraphy re-composites the ink onto a generated paper with `overlay_alpha=0.3` by default. My first test with default overlay made the music almost invisible; `overlay_alpha=1.0` fixed it.
  - Working recipe [run]: `AugraphyPipeline(ink_phase=[InkBleed(p=.5), Letterpress(p=.3)], paper_phase=[NoiseTexturize(p=.7)], post_phase=[ShadowCast(p=.5), LightingGradient(p=.5), BleedThrough(p=.4), Jpeg(quality_range=(20,60),p=1), Brightness(p=.5)], overlay_alpha=1.0)`; it produced a paper-textured, shadowed, bleed-through page.
- **Albumentations 2.0.8**: `A.Compose([A.Perspective(scale=(0.02,0.06), keep_size=True), A.Rotate(limit=3)], bbox_params=A.BboxParams(format='pascal_voc', label_fields=['labels']))` transformed a note box correctly with the page (verified visually) **[run]**. Boxes become the axis-aligned bound of the warped box; for tiny noteheads that is fine. For exactness warp the box corners yourself with the same homography (cv2) and keep oriented boxes.
- **ocrodeg** (NVlabs, https://github.com/NVlabs/ocrodeg **[doc]**): `random_transform`, `transform_image`, `bounded_gaussian_noise`, `distort_with_noise` ("Very small and noisy random distortions also model ink spread"), `noise_distort1d` (paper curl at larger magnitude), `binary_blur`, `printlike_multiscale`, `printlike_fibrous`, `make_fibrous_image`. It has no box propagation; apply the displacement field to box corners yourself.
- **DocCreator**: the GitHub URL I tried (doc-analysis/DocCreator) returned 404; **[UNVERIFIED]** features (bleed-through, ink degradation, 3D deformation) beyond name-level knowledge. Skip; Augraphy covers it.
- Geometric order: render clean -> (1) ink/paper/pixel effects -> (2) geometry (perspective, curl, rotation) with box transform -> (3) camera effects (blur, exposure, noise, JPEG) last, because those happen in the camera.

### 5.2 Evidence from OMR papers
- **OLiMPiC** (Mayer and Pecina 2024; https://arxiv.org/html/2403.13763v1 **[doc]**): synthetic-only training; augmentations, each with 50% chance: horizontal shift up to 8 px, rotation up to 1 degree, vertical shift up to 4 px, dilation/erosion, pixel negation on edge-like pixels (up to 20%), full-image negation (up to 1%), contrast, brightness. Table 3: scanned test SER 59.90% without augmentation vs 17.72% with; synthetic test SER 11.29% vs 12.04%. So simple geometric + morphology + photometric jitter closed most of the gap for a sequence model.
- **Transcoda** (arXiv 2605.10835, https://arxiv.org/html/2605.10835 **[doc]**): Verovio 6.0.1 via Python, fonts Leipzig/Bravura/Gootville/Leland/Petaluma sampled per example; randomised scale [52,84], page width `1050*U(1.8,2.4)`, margins 1.5-5% of width, system spacing [3,10], staff spacing [4,20], min measure width [6,18]; 1-6 systems per page, 1485x1050 output; geometric distortion with OpenCV (affine, perspective, stretching; discard out-of-bounds), paper compositing with textures, lighting gradients, colour casts, then Augraphy (ink bleed, mottling, dirty rollers, shadow casting, JPEG). Ablation on real Polish scans (OMR-NED, greedy reference 65.76): without asymmetric augmentation 78.99, without visual degradation 76.95, without score concatenation 80.10 (higher is worse in their table as quoted; the relative increase is what matters: every removal hurt by 11-14 points). The numeric parameters of the geometry and Augraphy stages are not given in the paper.
- **SMT++** (arXiv 2405.12105v4, https://arxiv.org/html/2405.12105v4 **[doc]**): Verovio-rendered pages with 61 texture samples, random title/author, varying staff-line spacing, note font size and padding; training augmentation: random perspective, elastic distortions, contrast, Gaussian blur, random inversion. Real fine-tuning with "fewer than 100 fine-tuning samples" (Mozarteum 101 pages, Polish 117 pages, 5-fold): SER 38.9 -> 14.1 (Mozarteum) and 65.4 -> 25.8 (Polish).
- **Smashcima paper** (arXiv 2606.09479, https://arxiv.org/html/2606.09479v1 **[doc]**): 59 authentic training systems vs ~44k / 16k synthetic systems; SER on real test 88.0 (OLiMPiC-trained) -> 41.3 after fine-tuning; synthetic re-training + fine-tune ~34.5; replay of born-digital data best at 33.2; std ~4.2 SER so small differences are noise; authentic glyphs helped only before fine-tuning.
- **Tuggener et al., TISMIR 2024 "Real world music object recognition"** (via search summary only; the PDF fetch timed out): ScoreAug, synthetic DeepScoresV2 data combined with perturbations drawn from real scans, raised detection mAP on a 14-page real-world set (RealScores, annotations follow DeepScoresV2 classes) from 36.0% to 73.3%; adversarial domain adaptation alone gave 48.9%. Details of the perturbations **[UNVERIFIED]**. This is the only detection (not seq2seq) paper I found on the synthetic-to-real gap, so it is the closest to our design.
- **Camera-PrIMuS** (via search summary; paper not opened): Verovio render, then GraphicsMagick filters for irregular lighting, rotation, blur. Exact parameters **[UNVERIFIED]**.
- **DoReMi baseline** is typeset only; no real-photo evaluation.
- Not found: any paper that evaluates a YOLO/DETR-family detector with staff-position classes on photographed scores, and no paper comparing augmentations in an ablation for detection. So the augmentation list below is a best guess supported by the seq2seq ablations above and ScoreAug's headline result.

---

## 6. Recommended generator design

**Renderers**
1. **Verovio (primary, ~70-80% of data).** Reasons: all five fonts, programmatic layout variation, ids from source retained, pip install, boxes native. Pin the version (6.4.1 tested) and run a regression test on the id passthrough.
2. **LilyPond (secondary, ~20%).** Different engraving logic (spacing, beaming, slurs), Emmentaler look. Generate from your own source (kern/MEI converted, or write `.ly` from your internal model), not through `musicxml2ly`. Use `output-attributes` on NoteHead/Rest/Accidental/Clef/etc. (id = source note id, class = grob name), `-dbackend=svg`, and a stencil/engraver hook for width/height. Prototype first; the size of this job is unverified.
3. **MuseScore**: optional, spike one week for a plugin dumping `bbox`+`pagePos`; drop if not working. Do not rely on `.mpos/.spos` in 4.x.
4. **Smashcima** for a handwritten subset, if handwriting is in scope.

**Source corpus**: MusicXML/MEI/kern with unique ids on every note, rest and measure. Where ids are missing, inject `id="n<k>"` on every `<note>` before rendering and keep the table `id -> (part, staff, voice, measure number, pitch, duration)`.

**Per-glyph ground truth from Verovio SVG** (tested approach)
- Render with `svgBoundingBoxes=True, svgViewBox=True, xmlIdSeed=<k>, svgAdditionalAttribute=["note@pname","note@oct","note@dur"]`, `adjustPageHeight=True`.
- Parse with lxml; for each `g` of class in {note, rest, accid, clef, keySig, keyAccid, meterSig, dots, flag, beam, stem, barLine, tuplet*, slur*, ...} read the sibling `bounding-box/rect`. Convert to pixels with `(v+500)/10 * (W/viewBox_w)`. Discard boxes with width < 1.
- Class label = SMuFL glyph name from the `use` href codepoint (via `glyphnames.json`) for glyphs, element class for stems/beams/barlines, plus the detector's vertical-position suffix for noteheads, rests, accidentals and clefs (clef position, accidental position).
- `staff_position` from staff-line geometry as in section 1.5 (formula tested; 9/9 notes matched the pitch/clef prediction). Also store the pitch-derived index and assert equality in the generator, and drop the sample when they disagree.
- Link back: `note.id` (survives from MusicXML), staff index within system, measure index (document order), measure number from `getMEI()`.
- Boxes for measure, staff, system computed from staff-line paths and content boxes (section 1.6) because Verovio leaves those empty.
- Also dump Verovio's own `getMEI()` and `getLog()` per sample for QA.

**Class design hint**: since the detector classes encode "symbol type + position" the label space is about (glyph types) x (-8..+16 positions). Keep positions as an auxiliary head or as a suffix and check that rare positions (far ledger lines) are oversampled by choosing source passages (e.g. transposed copies) so that all positions have at least a few thousand instances.

**Layout randomisation (Verovio)**: `font` from the 5; `scale` 52-84 (Transcoda's range, scale 100 is the default); `pageWidth` ~1050*U(1.8,2.4); `spacingStaff` 4-20; `spacingSystem` 3-10; `spacingLinear` 0.2-0.5; `spacingNonLinear` 0.5-0.8; `staffLineWidth` 0.1-0.3, `stemWidth` 0.1-0.5, `barLineWidth` 0.1-0.8 (ranges from the option table); `breaks` auto/line/smart; 1-6 systems per page; optional header/footer. Then crop measures/systems for the measure-crop detector, and keep a fraction of full-page images.

**Augmentation pipeline (applied to the clean raster, boxes tracked)**
1. Render to PNG with CairoSVG at random DPI (e.g. 100-300) and sometimes downsample to 60-100 DPI to mimic low resolution; keep boxes in float.
2. Paper/ink: Augraphy `InkBleed`, `Letterpress`, `LowInkRandomLines`, `NoiseTexturize`, `BleedThrough` (with a second, flipped page), `BadPhotoCopy`, `DirtyDrum`, `Folding`, `PageBorder`, `BookBinding`; remember `overlay_alpha=1.0`.
3. Geometry with box transform: small rotation (OLiMPiC used up to 1 degree for scans; use up to 3-5 for photos), perspective scale 0.02-0.08, page curl via `ocrodeg.noise_distort1d` or Augraphy `BookBinding`/`Geometric`, elastic distortion; apply the same displacement to box corners.
4. Photometric/camera: `LightingGradient`, `ShadowCast`, brightness/contrast/gamma, colour cast, Gaussian and motion blur, sensor noise, binarisation (Otsu/adaptive/Sauvola with random threshold) in about 20-30% of samples, JPEG quality 20-80 last.
5. Morphology: dilation/erosion (OLiMPiC), because thin staff lines vanish at low DPI.
6. Backgrounds: place the page on a desk/table texture for phone-photo samples and add a crop to the page; then for measure crops cut with a margin jitter (so crop boundary cuts stems and beams).
7. Hold out whole source works (not just samples) for validation; keep a real-image dev set from the start (target: the real fine-tune sets in the literature were on the order of 50-120 pages, e.g. SMT++ with fewer than 100 samples, Smashcima paper with 59 systems).

**Open items to verify before committing**
- LilyPond grob-box dump and `staff-position` access (build a 1-day spike).
- MuseScore 4 `.mpos/.spos` and plugin-based boxes on the actual target version, including macOS offscreen.
- Verovio rendering of flags, tuplets, slurs, ties, grace notes, dynamics, multi-voice offsets: check box coverage and ids on a test set; check `svgContentBoundingBoxes` interplay.
- That Verovio's MusicXML `id` passthrough also holds for rests inside tuplets and for chord notes in your corpus (worked for the notes and rests I tested).
- ScoreAug perturbation list (read the TISMIR PDF), Camera-PrIMuS filter parameters, DeepScoresV2 line-position field name.
- Smashcima: install and inspect the box output format.

**Scripts**: the tested prototype scripts are at `/private/tmp/claude-501/s/923478452917/scratchpad/work/` (`gen.py` for SVG parsing and box overlay, `pos.py` for the staff-position check, `aug2.py` for Augraphy + Albumentations with box tracking, `rich.musicxml` for the test score). That folder is temporary; copy them if you want to keep them.
