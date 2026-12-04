# Cluster

Inspected on 2026-12-04 from the login node `ivi-h1` with `sinfo`, `scontrol`, `sacctmgr`, `df`, `module avail` and two one-minute CPU jobs. Everything below was measured that day unless marked otherwise. Node states and free space change; re-check before a large job.

## Partitions this account can use

The account belongs to four Slurm accounts. Each maps to partitions and has a per-user limit.

| Partition | Account (`-A`) | Nodes | GPUs | CPUs / RAM per node | Per-user limit | Max time |
|---|---|---|---|---|---|---|
| `delta` | `deltausers` | ivi-cn033 | 8 × RTX 6000 Ada (48 GB) | 128 / 773 GB | 8 GPUs, 128 CPUs, 750 GB | 7 days |
| `all6000` | `all6000users` | ivi-cn032 | 8 × RTX 6000 Ada (48 GB) | 128 / 773 GB | 2 GPUs, 32 CPUs, 190 GB | 7 days |
| `all` (default) | `basusers` | ivi-cn001, 005, 006 | 4 × GTX 1080 Ti (11 GB) each | 48 / 256 GB | 8 GPUs, 96 CPUs, 250 GB | 7 days |
| | | ivi-cn002, 004, 010, 014 | 3 × RTX 3090 (24 GB) each | 48 / 256 GB | | |
| | | ivi-cn015 | 4 × RTX A5000 (24 GB) | 48 / 256 GB | | |
| | | ivi-cn016, 017 | 4 × Titan RTX (24 GB) each | 48 / 256 GB | | |
| `biggpu` | `basusers` (not tested) | ivi-cn019 | 4 × GTX 1080 Ti (11 GB) | 48 / 256 GB | as above | 7 days |

GPU memory sizes are the standard sizes for those models; they were not read with `nvidia-smi` in this inspection. The account also has `linuxusers` (8 GPUs, 96 CPUs, 500 GB); which partition it maps to was not checked. The other partitions (`hava`, `avicenna`, `ragnar`, `cisco`, `comcrim`, `cees`, `cees6000`, `quva`, `geodude`, `film`, `orion`) belong to other groups.

The default time limit is 15 minutes on every partition, so every job script must set `-t`.

## How to choose

- CPU-only work (downloads, rendering, tests, running other OMR tools): `-p all -A basusers --gres=gpu:0`. Confirmed with a test job.
- Detector training at 1280 px or more: `delta` or `all6000` (48 GB cards). `delta` is shared with the owner's other projects; count the owner's running delta jobs first and stay within 8 GPUs in total. Long training runs go to `all6000` (2 GPUs at most) and may wait there.
- Small experiments and inference: the 24 GB cards on `all`.
- Request only the CPUs and memory a job uses. On `delta` and `all6000` the fair share is 16 CPUs per GPU; go lower when the job uses less.
- Nothing heavy runs on the login node. It has no usable GPU.

## Storage

| Path | Size | Free on 2026-12-04 | Visible from | Use |
|---|---|---|---|---|
| `/home/thadziv` (ZFS `tank`) | 300 GB | 39 GB | login node and all compute nodes | repo, environments, `$SCORISTA_DATA` for M0 to M2 |
| `/nvmestore` | 14 TB | 644 GB (shared) | ivi-cn033 (`delta`) only | large data from M3 on: PDMX, bulk renders, training sets |
| node `/tmp` | RAM-backed (126 GB on the `all` node tested, 378 GB on ivi-cn033) | most of it | that node, for the life of the job | scratch inside a job; counts against the job's memory |

No user quota is reported by `quota`; the 300 GB is the dataset size. There is no shared scratch file system.

`$SCORISTA_DATA` is `/home/thadziv/data/scorista`. The M0 datasets are a few GB in total. Before M3, decide where PDMX (14.4 GB) and the renders go: home has too little room for rendering at scale, and `/nvmestore` can only be read by jobs on `delta`, which ties training on that data to `delta`.

## Software

- Modules: Lmod with an OpenHPC tree (`gnu12`, `gnu15`, `intel`, `cmake`, `spack`, `charliecloud`). There are no Python, CUDA or PyTorch modules. Environments are built per project.
- `uv` 0.6.12 is in `~/.local/bin` and is visible on compute nodes (home is shared). The project environment is built with `uv`; Python 3.12 comes from `uv`.
- Present on the login node: `git`, `java`, `conda`, `codex` (codex-cli 0.174.0), `claude`.
- Not installed: `resvg`, MuseScore, LilyPond, the Hugging Face command-line tool. The environment must supply a rasteriser.
- Internet: reachable from the login node. The plan assumes it on compute nodes; the first fetch jobs confirm it.

## Agents

- Opus 5.5 agents run as sub-agents of the orchestrating Claude Code session.
- Astra 6.2 agents run through `codex exec` on the login node. Smoke test on 2026-12-04 with codex-cli 0.174.0, logged in with a ChatGPT account: `gpt-6.2-astra` at effort `high` was accepted, the stdin brief worked, and `-o` wrote the final message (24 s).

What the smoke test showed about the `workspace-write` sandbox, and the command that follows from it:

| Finding | Consequence |
|---|---|
| No network by default | add `-c sandbox_workspace_write.network_access=true` (then `curl` and `sinfo` work) |
| Writes outside the worktree fail | add `--add-dir "$SCORISTA_DATA"` for tasks that write data |
| The worktree's git metadata is read-only, so `git commit` fails | Astra agents leave changes uncommitted; the orchestrating session commits them |
| Approval requests are rejected in `exec` mode | add `-c approval_policy="never"` so a blocked command fails at once |
| A command with `rm -f` was refused by the automatic reviewer | briefs avoid asking for deletions |
| Environment variables pass through | `SCORISTA_DATA` is exported before the call |

```
export SCORISTA_DATA=/home/thadziv/data/scorista
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" \
  -s workspace-write -c sandbox_workspace_write.network_access=true \
  -c approval_policy="never" --add-dir "$SCORISTA_DATA" \
  -C <worktree> --color never \
  -o <output-file> - < <brief-file> > <log-file> 2>&1
```

Worktrees live in `~/GitHub/scorista-wt/<task>`, one branch per task (`m0/<task>`). Briefs, logs and final messages live in `~/.cache/scorista-agents/<task>/`.
