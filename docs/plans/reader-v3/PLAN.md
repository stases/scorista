# Reader run 3: all three kinds of score, one box per beam line, articulations, refit damage

Date: 2026-12-06. Owner's decisions of that day: the next reader run trains on string quartets, songs and orchestral scores; each beam line gets its own box; articulation classes are checked and rebalanced; the damage presets are refit on the current renders. This file is the plan and the runbook. A session that starts fresh reads this file and `STATE.md` beside it and continues from the first step that is not marked done. Status: proposed, waits for the owner's word on the budget.

## Steps

Part one needs agents (a live session). Part two is one chain of Slurm jobs and needs no session.

Part one, in parallel where possible:

1. Generator for songs and orchestral scores: stage files with complete labels for both kinds (lyrics as text, braces and parts with two staves, small staves), the vocabulary classes that stopped 22 quartet scores, and the audit that every drawn mark has a label. Output: a list of scores per kind that render cleanly; scores that fail are left out and counted.
2. Beam labels: one box per beam line in the labels and in the reader's class design, with the cutter and assembly reading them; assembly numbers on truth marks must not fall.
3. Articulations: check the labels of staccato, accent, tenuto and the other articulation classes on rendered pages against the print; set class weights or sampling so that small marks count; state the rule.
4. Damage refit: fit the strengths of the inked presets to the real validation pages on the 30 px renders, at the staff sizes of all three kinds (orchestral staves are small); the redraw rule becomes a rare guard.
5. Cross-review of each change by a second model, then fixes. Visual inspection of training strips of each kind after damage: boxes on symbols, beam lines separate, articulation boxes present.
6. The chain script of part two, tested with a short dry pass (labelled `dry-`).

Gate between the parts: the automatic label audit passes on the rendered set, the inspection verdict says the labels are right, and the test suite passes. The gate is a file, `GATE.md`, written by the orchestrating session. Without it the chain does not start.

Part two, chained with Slurm dependencies (`jobs/reader_v3_chain.sh` submits all of it):

7. Render the three kinds at 30 px per staff space into `$SCORISTA_DATA/rendered/m3-mixed-v1`, with the audit and the event check.
8. Train `reader-v3-a` (YOLO26s, start from `reader-v2-a` best, 1 GPU, 16 CPUs, epochs of a fixed number of strips sampled across the kinds, real-scan check every 10 epochs).
9. Export the best checkpoint to ONNX, parity check, and the whole chain on the 70 real validation pages and on rendered validation pages of each kind, with the current reader beside it.
10. Write `RESULT.md` with the table. No app build and no model replacement happens automatically.

## Budget

| Item | Amount |
|---|---|
| Agents at the same time | up to 5 Opus 5.5 high, 4 Astra 6.2 high, 2 Fable 5.2 medium |
| Agent time, part one | 4 to 6 hours, including one fix round per change |
| Reserve | one further fix round (2 hours) |
| CPU, rendering and audits | about 40 CPU-hours (about 1.5 hours on 32 cores) |
| GPU, training | 1 GPU for about 16 to 18 hours; real-scan checks 2 minutes each |
| Disk on the data volume | about 15 GB |
| Mac builds | none in this plan; 2 runs later if the new reader goes into the app |

## What can go wrong, and what then

- Songs or orchestral scores fail in the generator in large numbers: the run uses the scores that pass the audit, and the count per kind is reported; under 40 scores of a kind, the owner is asked before training.
- The session stops during part one: a new session continues from `STATE.md`; nothing in part one is lost except the turn in progress.
- The new reader is not better on the real pages: nothing changes in the app; the result says where it lost.
