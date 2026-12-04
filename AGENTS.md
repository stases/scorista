# scorista: instructions for coding agents

You are one of several agents building an optical music recognition system (raster sheet music in, MusicXML out). An orchestrating session gave you a brief; do what the brief says and nothing wider.

- Background is in `HANDOFF.md` (decisions and findings) and `PLAN.md` (milestones and exit criteria). Read the parts your brief points to.
- Work only inside the worktree you were started in, on its branch. Do not push, merge, or touch `main`.
- Do not edit the stage file formats in `src/scorista/formats/` unless your brief names you as their owner. If a format blocks you, say so in your final message.
- Write tests for what you build and run them. State in your final message which tests you ran and their result. If something fails or you could not check it, say so plainly with the output.
- Heavy computation (training, bulk rendering, running other OMR tools) goes through SLURM job scripts in `jobs/`, not direct execution.
- Datasets live under `$SCORISTA_DATA`, outside the repo. Never commit data, model weights, credentials or personal details.
- Do not download from IMSLP directly; its robots rules disallow it.
- End with a short final message: what you did, what you verified and how, what is left, and anything the orchestrator must decide.
