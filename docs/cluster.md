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

- CPU-only work that touches no data (tests, lint): `-p all -A basusers --gres=gpu:0`. Confirmed with a test job.
- CPU-only work on data (downloads, rendering, running other OMR tools): `-p delta -A deltausers --gres=gpu:0`. Confirmed with a test job; the node reaches the internet.
- Detector training at 1280 px or more: `delta` or `all6000` (48 GB cards). `delta` is shared with the owner's other projects; count the owner's running delta jobs first and stay within 8 GPUs in total. Long training runs go to `all6000` (2 GPUs at most) and may wait there.
- Small experiments and inference: the 24 GB cards on `all`.
- Request only the CPUs and memory a job uses. On `delta` and `all6000` the fair share is 16 CPUs per GPU; go lower when the job uses less.
- Nothing heavy runs on the login node. It has no usable GPU.

## Storage

| Path | Size | Free on 2026-12-04 | Visible from | Use |
|---|---|---|---|---|
| `$HOME` (ZFS `tank`) | 300 GB | 39 GB | login node and all compute nodes | repo, environments, Slurm logs |
| `/nvmestore` | 14 TB | 644 GB (shared) | ivi-cn033 (`delta`) only | all data (`$SCORISTA_DATA`) |
| node `/tmp` | RAM-backed (126 GB on the `all` node tested, 378 GB on ivi-cn033) | most of it | that node, for the life of the job | scratch inside a job; counts against the job's memory |

No user quota is reported by `quota`; the 300 GB is the dataset size. There is no shared scratch file system.

`$SCORISTA_DATA` is `/nvmestore/$USER/scorista` (owner's decision, 2026-12-04: all data on `/nvmestore`). Consequences:

- Every job that reads or writes data runs on `delta`: `-p delta -A deltausers`, with `--gres=gpu:0` for CPU-only work. The per-user limit there is 8 GPUs and 8 running jobs, shared with the owner's other projects.
- The login node cannot see the data. Agents check data through a short `delta` job, for example `srun -p delta -A deltausers --gres=gpu:0 -c 1 --mem=2G -t 5 ls "$SCORISTA_DATA"`.
- Slurm logs go to `$SCORISTA_LOGS` = `$HOME/scorista-logs`, in home, so that they can be read from the login node. Logs are small.
- Tests that need no dataset still run on `-p all -A basusers --gres=gpu:0`.

The first M0 fetch jobs ran before this decision and wrote to the home directory. That copy was copied to `/nvmestore` (job 312826, checksum comparison without differences) and deleted from home on 2026-12-04.

## Software

- Modules: Lmod with an OpenHPC tree (`gnu12`, `gnu15`, `intel`, `cmake`, `spack`, `charliecloud`). There are no Python, CUDA or PyTorch modules. Environments are built per project.
- `uv` 0.6.12 is in `~/.local/bin` and is visible on compute nodes (home is shared). The project environment is built with `uv`; Python 3.12 comes from `uv`.
- Present on the login node: `git`, `java`, `conda`, `codex` (codex-cli 0.174.0), `claude`.
- Not installed: `resvg`, MuseScore, LilyPond, the Hugging Face command-line tool. The environment must supply a rasteriser.
- Internet: reachable from the login node, from ivi-cn005 (`all`) and from ivi-cn033 (`delta`).

## Agents

- Opus 5.5 agents run as sub-agents of the orchestrating Claude Code session.
- Astra 6.2 agents run through `codex exec` on the login node. Smoke test on 2026-12-04 with codex-cli 0.174.0, logged in with a ChatGPT account: `gpt-6.2-astra` at effort `high` was accepted, the stdin brief worked, and `-o` wrote the final message (24 s).

What the smoke test showed about the `workspace-write` sandbox, and the command that follows from it:

| Finding | Consequence |
|---|---|
| No network by default | add `-c sandbox_workspace_write.network_access=true` (then `curl` and `sinfo` work) |
| Writes outside the worktree fail | data is written by Slurm jobs on `delta`, which run outside the sandbox; no extra writable folder is needed |
| The worktree's git metadata is read-only, so `git commit` fails | Astra agents leave changes uncommitted; the orchestrating session commits them |
| Approval requests are rejected in `exec` mode | add `-c approval_policy="never"` so a blocked command fails at once |
| A command with `rm -f` was refused by the automatic reviewer | briefs avoid asking for deletions |
| Environment variables pass through | `SCORISTA_DATA` is exported before the call |

```
export SCORISTA_DATA=/nvmestore/$USER/scorista
codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" \
  -s workspace-write -c sandbox_workspace_write.network_access=true \
  -c approval_policy="never" \
  -C <worktree> --color never \
  -o <output-file> - < <brief-file> > <log-file> 2>&1
```

Worktrees live next to the repository in `../scorista-wt/<task>`, one branch per task (`m0/<task>`). Briefs, logs and final messages live in `~/.cache/scorista-agents/<task>/`.
