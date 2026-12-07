# State of reader run 3

2026-12-06 08:40: plan written.
2026-12-06 (afternoon): the owner approved the plan and the budget (about 5 Opus 5.5 medium and 8 Astra 6.2 high agents). Part one started. Shared brief for all tasks: `~/.cache/scorista-agents/v3/common.md`; each task's brief and output: `~/.cache/scorista-agents/v3-<task>/brief.md`, `brief.out.md`, `brief.log`.

| Step of the plan | Task, worktree `scorista-wt/v3-<task>` | Agent | State |
|---|---|---|---|
| 1 generator, songs | gen-songs | Astra | done: 126 of 400 songs write and pass both audits (274 stopped: 173 on glyphs without a class, 86 on cross-staff links); gen-lead joins it |
| 1 generator, orchestral | gen-orch | Astra, detached | running |
| 1 vocabulary glyph-2, formats, integration into `v3/generator` | gen-lead | Opus medium | running |
| 2 one box per beam line | beams | Opus medium | done on `v3/beams` (156252c): labels already have one box per beam line; two assembly rules changed (real pages F1 0.888 to 0.898); the next run needs slanted, fused beams in the training strips; the branch also changes the sealed-work guard: that part waits for the owner's word; review owed |
| 3 articulations | artic | Astra | done on `v3/artic` d463d00; in review |
| 4 damage refit | damage-refit | Astra | done on `v3/damage-refit` d263af2 (first-draw redraws 152 of 560 down to 2); in review |
| 6 trainer for mixed sets, chain script, runbook | trainer | Astra | done on `v3/trainer` 337d5cf; dry chain not yet run; in review |
| splits for songs and orchestra, end-to-end measure per kind | splits-eval | Astra | done on `v3/splits-eval` e4acda5; baseline notes F1 with the current models: quartets 0.960, songs 0.577, orchestra 0.450; in review |
| 5 cross-reviews, joining into `v3/reader` (worktree `v3-reader`), dry chain | reader-integration | Opus medium | running |
| 5 visual inspection of training strips | — | Fable | after `v3/reader` has sheets |
| gate, then part two (render, train, compare) | — | Slurm chain | not started |

Astra workers cannot commit: the orchestrating session (or gen-lead for the two generator tasks) commits their worktrees.

Related work outside this plan: the orchestral layout problem the owner saw in the app (systems split, staves lost): worktrees `orch-pipeline` and `orch-stitch`, report `docs/inspection/orchestra-layout.md`.

## Later on 2026-12-06

All tasks of part one have a first result. The reader-side branches and the generator branch (`v3/generator` 581110a: songs, orchestral scores, vocabulary glyph-2) are joined on `v3/reader` (worktree `v3-reader`, 1c4d26d at the time of writing; 1,334 tests and 170 torch tests pass). The dry chain ran end to end on three scores per kind and ended COMPLETE, including a requeue after a node failure and the time-limit path. Findings of the first review are in `docs/plans/reader-v3/reviews.md` on that branch.

Decisions taken by the orchestrating session: a score that fails the audit is left out and counted, and the chain stops only when a kind has fewer than 40 clean training scores or the kept set still has errors; the staccato loss weight is dropped (its own measurement did not support it) and replaced by a renderer option that draws staccato dots at 0.5 to 1.0 of their size, since real missed dots are half as large as rendered ones; old `_v1` preset names are not added to the trainer.

Running: follow-ups on `v3/reader` (the dot option, a check set of 16 quartet, 24 song and 12 orchestral scores with 96 training strips for the visual inspection in `$HOME/scorista-logs/v3/reader/sheets2/`, the class list); a second cross-review of the joined branch (`~/.cache/scorista-agents/v3-reader/review.run`).

Before the gate: that review and its fixes; the visual inspection of `sheets2`; then `GATE.md` naming the commit, and `jobs/reader_v3_chain.sh` started from a checkout at that commit (see `RUNBOOK.md` on the branch).

Waits for the owner: whether the sealed-work guard may also open the MusicXML of the two validation works (the chain's last stage, the end-to-end comparison on the real pages, does not run without it; the rest of the chain does); what to do with two pilot folders that hold six sealed orchestral movements (`tmp/v3/gen-orch/pilot-01`, `pilot-02`: never used for training; not deleted).

## 2026-12-06, midday

The generator is done: `v3/generator` 8734d6f writes audited stage files for all three kinds (check sets: 15 of 16 quartets, 38 of 40 songs, 10 of 10 orchestral movements pass; full runs: 368 of 400 songs, 82 of 86 orchestral movements; 181 of 188 quartets write). Every kind clears the rule of 40 clean training scores. Summary per kind: `docs/generator-kinds.md` on that branch.

The second cross-review of `v3/reader` (at 48b5660) says not ready for the gate. Four high findings: accidentals and dots of cross-staff piano notes land on the wrong staff; a staccato dot drawn smaller changes its class; the event check accepts swapped piano hands; the gate file parser accepts a line that rejects the commit. Text: `~/.cache/scorista-agents/v3-reader/review.out.md`. The joining agent merges 8734d6f and fixes all findings, then reruns the check set, the inspection strips and the dry chain.

App 0.1.3 (orchestral fix): branch `sa/release-013` b6a3251 pushed, Mac build running; no tag yet.

## 2026-12-06, 23:20: reader run 3 started

The chain runs on Slurm from `v3/reader` at c7045cd8c95d7a0e7643df6fb3893aed653b16be (code commit f219027), set `m3-mixed-v1`, run `reader-v3-a`, settings: equal weights for quartets, songs and orchestral scores, 30 epochs, 200,000 strips per epoch. Jobs: prepare 319975, render 319976 (six tasks, two at a time), audit 319977, train 319978, real check 319979, export 319980, compare 319981, real pages end to end 319982, result 319983, status 319984. Files: `$SCORISTA_DATA/runs/reader-v3/reader-v3-a/` (the result lands there as `RESULT.md` and `RESULT.json`). Expected: render about 4.5 hours, training 17.5 to 20 hours (one requeue at the 24-hour limit is possible and handled). If the chain ends early: `jobs/reader_v3_chain.sh --resume m3-mixed-v1 reader-v3-a` from the worktree `v3-reader` (see `RUNBOOK.md` there).

Before the start: two cross-reviews and two independent audits of the joined branch, each followed by fixes with tests that fail without them (reviews.md on the branch; audits in the worktree `pt-audit`: `AUDIT.md`, `AUDIT2.md`); a visual inspection of 96 training strips and 16 selected crops (`~/.cache/scorista-agents/night/strip-inspection.md`: no confirmed label error in the random strips; one systematic error on stems, flags and articulations of piano notes drawn on the other staff, fixed in f219027 and checked by eye on the regenerated crops); the dry chain `dry-v3r-check6` complete at f219027; 1,411 CPU tests and 173 torch tests pass. The three points of the second audit were fixed after it; no third audit ran.

Known and left: an arpeggio line without a box and a "– 3 –" sign in two song strips, a faint accidental that is still a target, dots of very high lower-staff heads outside the strip; no local spooling of W&B metrics during an outage. The branch lacks main's later page-side fixes, so the per-kind comparison at the end of the chain is recomputed on main after the merge. The run stops by itself if a kind has fewer than 40 clean training scores after the audit.

## 2026-12-07, 06:42: first chain stopped, second chain started

The first chain (`m3-mixed-v1` / `reader-v3-a`, jobs 319975 to 319984) hung in its render stage from 01:05: one quartet (Schubert D. 887, page 44, an "ffz" dynamic) makes the SVG rasteriser panic on valid input; the panic killed a pool worker and the parent waited without end. Five of six render tasks had finished; no training ran. The orchestrating session noticed it only at 05:25 because its watcher had ended. The chain was cancelled at 06:42.

Fix on `v3/reader` 7ca7ce2: such a panic is the score's recorded failure (no partial labels are published), a dead worker ends the render task with an error, and a stop request that arrives during validation is honoured. Tests fail on the old commit; the dry chain `dry-v3r-reader8` is complete on the new one. Left out on purpose after review (unobserved hazards, risk of false alarms in a long run): time bounds on data loader, audit pools, W&B and the periodic real check. Known and open: a resume from the checkpoint of the last epoch is refused by the trainer if the job dies between that checkpoint and its final evaluation; this matters only if 30 epochs take more than about 23 hours.

Second chain, started 06:42 from `v3/reader` at 7ca7ce2d4c5d7eee881946a3bba93875a5243918: set `m3-mixed-v2`, run `reader-v3-b`, same settings. Jobs: prepare 320457, render 320458, audit 320459, train 320460, real check 320461, export 320462, compare 320463, real pages end to end 320464, result 320465, status 320466. The finished renders of the first set could not be reused (the set is bound to its commit); rendering takes about 1.5 hours again. Resume if needed: `jobs/reader_v3_chain.sh --resume m3-mixed-v2 reader-v3-b`. The first set `rendered/m3-mixed-v1` stays on disk until the owner says to delete it.

## 2026-12-07: training runs and a control

`reader-v3-b` trains since 08:28 (job 320460): 484,709 training strips on 11,299 pages, about 33 minutes per epoch with validation, expected end of training about 01:00 on 2026-12-08. The render task that hung the night before finished in 39 minutes; the audit passed.

At the owner's request a control run `reader-v3-b-scratch` trains beside it (job 320735, 1 GPU; then real check 320736, export 320737, compare 320738, real pages end to end 320739, result 320740, status 320741; three-way table 320742 waits for both runs). It differs from `reader-v3-b` in the starting weights only: the generic pretrained YOLO26s file instead of the best checkpoint of `reader-v2-a` (run folders compared by checksum). Lineage of the main run: generic weights, then the first reader on DeepScores strips, then `reader-v2-a` on quartets, then `reader-v3-b`. Built on branch `v3/reader-scratch` (b18d1c6) from the same pinned code; the main chain was not touched. The result lands in `$SCORISTA_DATA/runs/reader-v3/reader-v3-b-scratch/RESULT-3way.md`. W&B: run `reader-v3-b-scratch`, group `reader-v3-b`. After the first epoch: mAP50-95 on the pooled clean validation view 0.915 for the main run and 0.816 for the control.
