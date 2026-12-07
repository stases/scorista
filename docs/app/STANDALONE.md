# Scorista as a standalone Mac app

Date: 2026-12-05. Owner's request: an app that is downloaded, sits in Applications, runs natively on the Mac with its own copies of the layout model and the symbol reader, takes PDFs or images, shows a preview of what it read, and exports MusicXML. Correcting boxes and re-reading (the edit mode) comes later; it stays in the code and out of the way. This file is the contract between the four tasks that build it. Branch `app/standalone`, cut from `m2/integration`.

## Shape

```
Scorista.app
  Electron shell (app/)                 window, file dialogs, preview, export
  Resources/engine/                     a private Python with the scorista package and its few dependencies
  Resources/models/                     manifest.json + layout.onnx + reader.onnx (the model versions of this build)
                                        + latin-v5/ (optional instrument-name recognizer, 7.9 MB, outside the manifest;
                                        docs/stitch-part-names.md; without it or with a bad checksum, parts are "Part N")

 the shell starts the engine as a child process:  engine --project-root <folder> --models <folder> --port 0 --token <random> --parent-pid <pid>
 the engine is the existing local service (src/scorista/service) with the existing pipeline;
 it runs the models through ONNX Runtime, so the app carries no PyTorch.
```

Projects live in `~/Library/Application Support/Scorista/projects/<name>/` in the stage file formats. Nothing leaves the machine.

Updates (2026-12-07, version 0.1.4). A copy built from a clone with `packaging/build-mac.sh` carries `Contents/Resources/install.json` (the clone's folder, the PATH of the build, the commit and branch). Check for Updates fetches that clone, lists the new commits of the branch's upstream, and Update pulls it (fast-forward only), runs `packaging/build-mac.sh --build-only`, copies the new app next to the installed one and swaps the two after the app quits (`app/src/main/update.ts`). A copy from a dmg has no record and says how to switch. This replaces electron-updater, which needs a Developer ID signature and public releases. The CI job tests it from install to reopened app (`packaging/smoke/mac.sh update`).

## Parts and owners

| Part | Where | Task |
|---|---|---|
| Model snapshots as ONNX, a torch-free inference path, `models/manifest.json`, parity and speed numbers | `src/scorista/infer/`, `scripts/export_models/` | models |
| The engine: the service started for the app (port 0, token, parent watchdog), a dependency set without torch, the relocatable Python bundle and its build script for macOS arm64 (and the same on Linux for testing here) | `src/scorista/service/`, `packaging/engine/` | engine |
| The app: the simple flow (open or drop files, progress, preview, export), engine lifecycle in the Electron main process, the installable build (`.dmg`, Applications) | `app/` | app |
| Build and proof on a real Mac: GitHub Actions on a macOS arm64 runner that builds the engine and the app, runs a smoke test of the packaged app on a test page, publishes the `.dmg`, and writes its results where they can be read without the GitHub API; the owner's install steps | `.github/workflows/`, `packaging/`, `docs/app/INSTALL.md` | release |

## Interfaces

- `models/manifest.json`: `{"format": 1, "layout": {"file", "name", "version", "sha256", "input", "classes"}, "reader": {...}, "built": date}`. The engine reads models only through it; another model version is another folder with its manifest. `SCORISTA_MODELS` or `--models <folder>` selects it.
- `scorista.infer`: `load(models_folder) -> Models` with the same call signatures the pipeline uses today for the layout model and the reader (`src/scorista/pipeline/`, `layout/predict.py`, `reader/predict.py`), backed by ONNX Runtime (CPU provider always; CoreML provider on macOS when it gives the same results). Torch remains usable on the cluster through the old path; the pipeline picks by what the models folder holds.
- Engine command: `python -m scorista.service --project-root <folder> --models <folder> --port 0 --token <t> --parent-pid <pid>` (`--project-root` holds all documents; `--project` stays for a single project on the cluster); it prints one line `{"port": N}` on stdout when ready, requires the token on every request (header `X-Scorista-Token`), and exits when the parent is gone. All calls as in `docs/editor/service.md`.
- App to engine: the calls of `docs/editor/service.md`; `POST /pages` with a file, `GET /jobs/{id}`, `GET /pages/{id}/image|layout|symbols|events|flags`, `GET /musicxml`.
- The engine bundle: `packaging/engine/build.sh <out folder>` produces a folder with `bin/scorista-engine` (a launcher), runnable after being moved; no network at run time.

## What "done" means

On a macOS arm64 machine with nothing installed: download the `.dmg`, drag to Applications, open, drop a PDF or images, see pages appear with a preview of the reading, export MusicXML. Proven by the CI smoke test on a macOS runner (the packaged app's engine reads a test page and returns MusicXML with the expected bar and note counts) and by the same test on Linux here.

The app is not signed with an Apple developer certificate (none exists); it is signed ad hoc, and `docs/app/INSTALL.md` says how to open it the first time.

## Scripted session for the smoke test

`Scorista --smoke-open <file> --smoke-export <path.musicxml> [--smoke-screenshot <path.png>]` opens the file into a fresh document, waits for the reading, writes the MusicXML, and quits with exit code 0; on a failure it prints one line on stderr and exits non-zero. The engine is stopped before the app exits.
