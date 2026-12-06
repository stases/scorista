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
