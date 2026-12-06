# State of reader run 3

2026-12-06 08:40: plan written.
2026-12-06 (afternoon): the owner approved the plan and the budget (about 5 Opus 5.5 medium and 8 Astra 6.2 high agents). Part one started. Shared brief for all tasks: `~/.cache/scorista-agents/v3/common.md`; each task's brief and output: `~/.cache/scorista-agents/v3-<task>/brief.md`, `brief.out.md`, `brief.log`.

| Step of the plan | Task, worktree `scorista-wt/v3-<task>` | Agent | State |
|---|---|---|---|
| 1 generator, songs | gen-songs | Astra, detached | running |
| 1 generator, orchestral | gen-orch | Astra, detached | running |
| 1 vocabulary glyph-2, formats, integration into `v3/generator` | gen-lead | Opus medium | running |
| 2 one box per beam line | beams | Opus medium | done on `v3/beams` (156252c): labels already have one box per beam line; two assembly rules changed (real pages F1 0.888 to 0.898); the next run needs slanted, fused beams in the training strips; the branch also changes the sealed-work guard: that part waits for the owner's word; review owed |
| 3 articulations | artic | Astra, detached | running |
| 4 damage refit | damage-refit | Astra, detached | running |
| 6 trainer for mixed sets, chain script, runbook | trainer | Astra, detached | running |
| splits for songs and orchestra, end-to-end measure per kind | splits-eval | Astra, detached | running |
| 5 cross-reviews, visual inspection | — | — | not started: after the tasks report |
| gate, then part two (render, train, compare) | — | Slurm chain | not started |

Astra workers cannot commit: the orchestrating session (or gen-lead for the two generator tasks) commits their worktrees.

Related work outside this plan: the orchestral layout problem the owner saw in the app (systems split, staves lost): worktrees `orch-pipeline` and `orch-stitch`, report `docs/inspection/orchestra-layout.md`.
