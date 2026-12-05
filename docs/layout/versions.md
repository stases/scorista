# Printed versions of the layout pages

Date: 2026-12-05. Milestone M1. Owner's decision of the same day: print damage for the layout model is made offline, several versions per page, stored at the layout resolution; geometry stays fresh in the loader. Code: `src/scorista/layout/versions.py`, `scanaug.split` and `scanaug.at_staff_space`, `layout/dataset.py` (`write_prints`), the loader in `reader/train.py` (`damage_label`). Pictures: `$SCORISTA_LOGS/m1-layout-damage/` (its `README.txt` says what each file shows).

## What is built

For every training page, `dataset.render_job` draws the page as before (clean, stored at the largest staff space the loader may draw, at most 12 px), then draws the same SVG again at 30 px per staff space (`versions.render_print`, the same render entry point and zoom times the factor, so labels scale with the page), and makes `K` = 4 prints: the print part of a recipe of `engraved_inked_full` (`scanaug.split`: the steps before the geometric block), each from its own seed (dataset seed, page seed, k). Each print is reduced to the stored page's size by area averaging (`cv2.INTER_AREA`, grey output) and written to `versions/train/<page>/<k>.png`, with `versions/train/<page>.json` holding per print its seed, its recipe (`Recipe.to_dict`) and the label-file lines whose ink vanished.

A label's ink vanished in a print when the print keeps less than 25% of the ink pixels (darker than 128) that the clean drawing has in the label's box grown by one pixel, measured at 30 px per staff space (the stored grey page cannot say this: a staff line 0.27 spaces thick is grey at 9 px). The loader drops such labels for that print.

The loader (`versions.VersionMix`, the one table `versions.MIX`) draws per sample, from (seed, page, epoch): the version (clean 0.20, `engraved_inked_full` 0.50, `engraved_inked_low` 0.20, `scan_low` 0.10), for an inked version one of the stored prints uniformly, then a fresh recipe of the version's geometry preset (`versions.GEOMETRY`) through `scanaug.ScanDamage`: the scan part of the recipe (`split`), redrawn at the drawn staff space (`at_staff_space`), one remap, boxes moved by the same map. The clean version gets the geometry of `engraved_inked_full` (fan, bends per staff, skew, shift, crop); `scan_low` keeps its own recipe (rotation up to 2 degrees, bend, perspective, blur, noise, JPEG). `--clean` in `layout.train` still means a random staff space only.

Validation, fixed seeds: `images/val` (clean), `images/val_scan_low` (as `val_damaged` before), `images/val_inked_full` and `images/val_inked_low` (one print per page and preset, that preset's geometry drawn as the loader draws it, vanished labels dropped); the views of a page share their seed, so their staff space is the same unless a draw had to be repeated. `layout.train` reports each damaged view in its own section; the real validation pages are unchanged.

## Choices and what they rest on

- Threshold before the reduction. The real pages reach the model as bilevel scans reduced by area averaging (`layout.real.load`). The print part ends bilevel (tested: only 0 and 255), so the bilevel scan's threshold at 128 is a no-op at print resolution, and the stored print is the bilevel page reduced to grey. Thresholding after the reduction gives jagged, broken staff lines and barlines at 7-9 px per space (second panel of every sheet) and was not chosen.
- One set of prints for both inked presets. `engraved_inked_full` and `engraved_inked_low` draw their print part identically for a seed; they differ after the geometry (a threshold at 128 against a contrast of 1.0-1.25 about mid-grey). With the threshold moved before the reduction, the two inked versions at layout scale differ only by that contrast and their geometry draws.
- Recipe split. `split(recipe)` gives (print, scan) with `print.steps + scan.steps == recipe.steps`; applying both on the fast path equals applying the recipe, bit for bit (tested on two presets, three seeds, at 30 px). The loader's former `ValueError` came from two places: print steps without an OpenCV path at 9 px, and the warp's bends drawn in pixels of the preset's 29-34 px target and kept when the target was replaced by 7-12 px, which could reach the folding limit. `at_staff_space` scales the lengths the presets draw in output pixels (warp bends, bend, translation, crop) with the target, so the map is the same in staff spaces. This also changes `scan_low` slightly: its bend, translation and crop were drawn for its own 7-10 px target and kept at the loader's 7-12 px; now they follow the target.
- One job instead of a Slurm array. `delta` is one node; an array of N tasks on it gives no more CPUs than one task with N times the CPUs, costs N of the 8 running jobs per user, and would need a merge step for the report and the atomic rename of the build. The build stays one `scorista.layout.dataset` process with a pool.

## Measured on the 40-page sample

Sample: `--scale 0.012` (36 training pages: 18 quartet, 9 song, 9 orchestral; 4 validation pages), built after the render-look fix was on main.

- Offline cost per page, one worker: 11.9 s median for a training page (the print part 7.7 s of it: the render at 30 px and four prints), 9.4 s for a validation page. Largest print canvas 50 Mpx. Peak memory about 0.55 GB per worker (10.9 GB for 20 workers).
- Storage per training page (apparent size): clean PNG 0.25 MB, raw array 2.68 MB (0.25 MB on disk: `/nvmestore` compresses), four prints 1.09 MB, labels 0.01 MB; about 4.0 MB, 1.6 MB on disk. Per validation page about 1.5 MB for its four views.
- Vanished labels: 1 of about 24,000 label-prints (one lyric syllable). The print rarely erases a whole label; it erases parts of labels (below).
- Loader, one core (`cv2.setNumThreads(1)`), file reads included, 120 samples each: clean 11 ms, inked versions 23-24 ms, `scan_low` 24 ms, the mix 21 ms mean.
- Look at 9 px per staff space, 14 real validation pages against 18 rendered quartet pages per version (crude statistics without labels: dark vertical runs of at most 0.6 spaces, mostly staff lines and stroke widths; ink is 255 minus grey): page ink share real 0.143, inked versions 0.142, clean 0.102; black share (under 64) real 0.120, inked 0.111-0.114, clean 0.061; mean thin dark run real 2.41 px, inked 2.66 px, clean 2.01 px. The prints match the real pages' darkness and are about 10% heavier in thin strokes. Content differs between the two sets (two works against 18 scores), so this is a rough comparison.

By eye (`$SCORISTA_LOGS/m1-layout-damage/`): boxes stay on staves, bars, barlines, systems, brackets and text after the geometry on every overlay opened; thin barlines survive the reduction as 1-2 px grey-black lines. What differs from the real pages at this scale: stroke edges are rougher; stacked beams fill into black slabs (the renders' beams sit 0.14 spaces apart against 0.34 on the scans, an open point of `docs/scan-look.md`); on some pages pale patches erase the staff lines of one staff over several staff spaces (overlay 12, last system), and a pale word can lose most of its strokes while keeping its box.

## Full build

After the render-look fix is in the checkout (it is on main since 229b6d7), from the repository root:

    export SCORISTA_DATA=/nvmestore/$USER/scorista SCORISTA_LOGS=$HOME/scorista-logs
    sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/build_layout_pages.sbatch

It writes `$SCORISTA_DATA/derived/layout_pages_v1` (refused if it exists). Estimate from the sample: about 3,300 pages at 9.4-11.9 s each, about 11 CPU hours; with 64 workers about 15-25 minutes (the v0 build ran 1.8 times its CPU time over its worker count); about 12.5 GB apparent, 5 GB on disk; about 35 GB of memory.
