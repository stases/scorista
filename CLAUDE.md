# scorista: instructions for Claude Code sessions

Read `HANDOFF.md`, then `PLAN.md`, then `docs/decisions.md` before doing anything else. They carry the decisions, findings and the approved plan from the session in which this project was designed. Treat the decisions there as made; do not reopen them unless the owner asks or new measurements contradict them.

## Standing rules

- **Approval gates.** Work through one milestone of `PLAN.md` at a time. At the end of each milestone, report results against its exit criteria and stop for the owner's approval before starting the next.
- **Agent budget.** At most 5 Opus 5.5 agents (effort high) and 10 Astra 6.2 agents (effort high, through `codex exec`) running at the same time. The orchestrating session breaks work into tasks, writes the briefs, reviews and merges.
- **Isolation.** Every agent works in its own git worktree on its own branch. Only the orchestrating session merges into `main`.
- **Cross-review.** Code written by an Astra agent is reviewed by an Opus agent and the other way round, before merging.
- **One owner for the stage file formats** (`src/scorista/formats/`). Other agents propose changes to the owner; they do not edit the formats themselves.
- **Heavy work goes through SLURM** (`sbatch`), never on a login node: training, rendering at scale, running other OMR tools, large downloads that take long. On the laptop this project started on, three parallel OMR tool runs exhausted the memory.
- **Data stays outside the repo**, under `$SCORISTA_DATA`. Every dataset gets a line in `docs/data-manifest.md` with source URL, checksum, licence and date fetched.
- **IMSLP is not scraped.** Its robots rules disallow the download handlers and file pages. Use the published datasets built on it, or files the owner provides. See `research/11-imslp-datasets.md`.
- **Tests are the contract.** A task is done when its tests pass and its output has been looked at; for anything that draws or labels images, open the overlay and check it by eye. A silent labelling bug in the first experiment was only caught that way.
- **Report honestly.** Say what was measured, on how many samples, and what could not be verified. Numbers taken from papers or READMEs are marked as self-reported.
- **No secrets or personal details in the repo**, and none in prompts sent to outside services.

## Running an Astra agent

```
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" \
  -s workspace-write -C <worktree> --color never \
  -o <output-file> - < <brief-file> > <log-file> 2>&1
```

`-o` writes the agent's final message; no file is written when a run fails. This form passed the smoke test on the cluster on 2026-12-04 (codex-cli 0.174.0). The sandbox has no network, cannot write outside the worktree and cannot commit, so real tasks use the extended command in `docs/cluster.md` (network on, `$SCORISTA_DATA` writable, approvals off), and the orchestrating session commits an Astra agent's changes.
