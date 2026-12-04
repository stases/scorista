# Layout model study: summary

Date: 2026-12-04. Status: five of six reports are in; the geometry prototype (report 04) is still running, and this summary will be updated with it. No layout model has been trained. Everything below is from the reports in this folder; "measured" means measured by the agent named there, on the data and sample size it states.

## The question

The layout model looks at a whole page and finds the systems (all staves that play together), the staves, and the barlines. From these the pipeline builds the grid of cells (a cell is one staff in one bar) and cuts the inputs of the symbol reader. Which network should it be, and how should the task be posed?

## Where the reports agree

1. Pose the task as a grid per system, not as loose boxes: staves are the rows, barlines shared by the staves of the system are the column borders, and cells are derived from the two (reports 05, 06, 03).
2. A box detector alone cannot give the staff-line positions the reader needs. A row error of 0.25 staff spaces moves a note by one step; on the real scans that is under 2 px. The line positions must come from a fit or from a pixel-level model inside each staff region (reports 01, 02, 05, 06).
3. Score layout by exact counts (systems, staves, bars per system) and by position error in staff spaces, not by box overlap scores, which barely react to errors of the size that matters (reports 05, 06).
4. The training data for ensemble layout must come from our own generator. No real ensemble page with layout labels is on disk; AudioLabs is 93% two-staff systems (report 03).

## The surprise: the existing detector is already a strong counter

Report 02 measured the published layout detector, unchanged, on our pages. On the 70 real validation scans: the number of systems is right on 69 of 70 pages; bars per system are right in 271 of 276 systems, and 274 after removing duplicate boxes; staves per system are right in 274 of 276 after merging split boxes. On 39 rendered quartet pages its staff boxes are within 0.25 staff spaces of the true outer lines for 98% of staves. It works only at the input size it was trained with (640 px); any other size breaks it.

Its weakness is position, not counting: on scans its staff boxes sit about 0.2 staff spaces off the lines, bar edges stop about half a staff space before the barline, and a box cannot follow a staff whose height changes along the page.

## Where the reports differ

How to get the exact lines. Report 01 recommends a pixel-level network (a U-Net with outputs at full resolution: staff-line and barline heatmaps) next to a YOLO26 detector for the box-like objects. Reports 02, 05 and 06 recommend a staged pipeline: a detector for coarse boxes, then a line fit, then barlines searched in the straightened staff with a vote across the staves of the system. Report 04, still running, measures how far plain geometry gets without any network; it decides between the two.

## What the generator needs first (report 03)

Four gaps block layout training today: Verovio draws quartet barlines per staff while real editions draw them through the group; orchestral systems run off the page; each barline and the title block become one merged box; hidden empty staves appear only where the score encodes them. The rendered notation is also larger than on the real scans (117 staff spaces across the page against about 146). Scan damage must move the labels with the pixels through one geometric map.

## Proposed order of experiments (none started)

1. Shift the staff lines of the reader's validation strips on purpose (offset, spacing, tilt) and measure how fast the reader's accuracy falls. This replaces the derived tolerance of 0.25 staff spaces with a measured one. About 0.5 GPU-hours.
2. Build the layout exporter of the generator with the four fixes and a damage step, render about 3,000 pages at the notation size of real scans.
3. Fine-tune a detector on those pages at 1024 to 1280 px and add the line fit and the barline vote; compare with the unchanged published detector on the 70 validation scans by counts and offsets. About 3 GPU-hours.
4. If the line fit fails on scans, train the pixel-level network of report 01 as its replacement. About 3 GPU-hours.
5. The end-to-end check: the reader's accuracy with true layout against predicted layout.

## Limits

The real validation set is two works with about 276 systems; it cannot separate 98% from 96%. Orchestral pages were not tested by any report. Skew and curvature of the real scans were not measured. All numbers from papers are self-reported.

## The reports

| File | Content |
|---|---|
| `01-candidate-networks.md` | Survey of networks; shortlist |
| `02-existing-detector-measured.md` | The published detector on our pages, measured |
| `03-training-data-and-labels.md` | What data and labels exist; what the generator gives and lacks |
| `04-geometry-and-hybrid.md` | Geometry-first prototype (pending) |
| `05-task-formulation.md` | How to pose the task; required accuracy; metrics |
| `06-risks-and-experiment-plan.md` | Risks; cost; experiment plan |
