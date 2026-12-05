# The engine bundle

The Mac app carries its own Python with the scorista service and the few packages it needs (docs/app/STANDALONE.md). `build.sh` makes that folder; the app's build puts it at `Scorista.app/Contents/Resources/engine/` and starts `bin/scorista-engine` (docs/editor/service.md, "As the engine of the Mac app").

```
packaging/engine/build.sh <out folder> [--platform macos-arm64|linux-x86_64]
```

The platform defaults to the machine's own; either can be built on either machine, since nothing is compiled. It needs bash, curl, tar and uv; building for the other platform also needs a Python 3.12 that `uv python find 3.12` finds (for byte-compiling). On the cluster, `jobs/engine_bundle.sbatch` builds both and checks the Linux one (`check.py`).

## What it does

1. Downloads CPython 3.12.16 of python-build-standalone release 20261201 (`install_only_stripped`) and checks its sha256 against the value pinned in the script; the archive is cached in `$SCORISTA_BUILD_CACHE` (default `~/.cache/scorista-engine-build`).
2. Installs the engine's packages as wheels of the target platform with their hashes checked, from `requirements.txt`, which is exported from the repository's lock (`engine` group of pyproject.toml): numpy, opencv-python-headless, onnxruntime, Pillow, PyMuPDF. No torch. For macOS the wheels are those for macOS 15 or later on arm64 (opencv-python-headless 5.1.0.95 has none for older systems), so the app needs macOS 15; for Linux those for glibc 2.28 or later on x86-64.
3. Copies the parts of the scorista package the engine runs: `assemble` (without its measuring script), `checks`, `export`, `formats`, `infer`, `pipeline`, `service`, `stitch`, and from `layout` and `reader` only `predict.py` (and what it imports) with the reader's class list. No training code, generator, viewer, evaluation or tests; the fixture page of the fake mode comes along (`scorista/tests/data/fixtures/trio`, 160 KB). A `.pth` file puts it on the Python's path.
4. Removes what the engine does not use: headers, docs, Tcl/Tk, the standard library's tests, idlelib, ensurepip and pip, the other executables in `bin/`, `libpython` (the executable holds the interpreter), onnxruntime's model tools and its C library, and protobuf, flatbuffers and packaging (declared by onnxruntime for its tools; inference imports none of them).
5. Fails if any symbolic link is left.
6. Byte-compiles everything with `--invalidation-mode unchecked-hash`: the bytecode is used whatever the files' times are after copying, and Python never needs to write it. Paths in the bytecode start at `/engine`, not at the build folder.
7. Writes the launcher and `BUILD.json` (platform, Python, the archive's sha256, the requirements' sha256, commit, date), and on its own platform imports every package once with the bundle's Python.

## Layout

```
bin/scorista-engine           the launcher (sh): runs python3.12 -I -B -m scorista.service "$@"
python/bin/python3.12         the interpreter (the only executable)
python/lib/python3.12/        the standard library, lib-dynload, site-packages/ (the packages,
                              scorista.pth)
scorista/src/scorista/        the engine's part of the scorista package
scorista/tests/data/fixtures/trio/   the fake mode's page
BUILD.json
```

The launcher finds the interpreter relative to its own path, so the folder can be moved anywhere, also to a path with spaces, and it needs no PATH. `-I` makes Python ignore `PYTHONPATH`, `PYTHONHOME` and the other `PYTHON*` variables, the user's site-packages and the current folder; every other variable (`SCORISTA_PROVIDER`, `SCORISTA_TOKEN`, `SCORISTA_MODELS`) passes through. `-B` stops Python from writing bytecode.

## Read-only at run time

Nothing is written inside the bundle when it runs: projects and the log are under the project root, bytecode is compiled at build time, and temporary files go to the system's temporary folder. The check on Linux makes the copied bundle read-only (`chmod -R a-w`) before running it and compares a digest of all its files before and after. On a Mac a write into the app would break its signature; the release task's smoke test verifies the signature after the engine ran.

## Signing on macOS (for the release task)

Every Mach-O file inside an app must carry a signature; the app is signed ad hoc (no developer certificate). The macOS bundle built on 2026-12-05 holds 70 Mach-O files: 1 executable (`python/bin/python3.12`), 29 Python extension modules (`.so`, Mach-O "bundle") and 40 dynamic libraries (`.dylib`, mostly under `cv2/.dylibs/`, `PIL/.dylibs/`, `pymupdf/`). `jobs/engine_bundle.sbatch` writes the current list (`macho.txt`); none is universal (the one that was, protobuf's, is removed), all are arm64. The rule:

- Find them by content, not by name: every regular file that `file` reports as Mach-O (some have no `.so` or `.dylib` suffix, and the list changes with package versions).
- Sign each one, deepest paths first, then the app: `codesign --force --sign - --timestamp=none <file>`. Do not use `--options runtime` (hardened runtime) with an ad-hoc signature: library validation would refuse to load the libraries, and the hardened runtime is only needed for notarisation, which needs a certificate.
- Then sign the app (`codesign --force --sign - Scorista.app`) and verify with `codesign --verify --deep --strict --verbose=2 Scorista.app`, also after the engine has run.
- Nothing may be added or changed inside the app after signing: no `__pycache__`, no logs (the launcher's `-B` and the project root take care of this), and clear extended attributes first (`xattr -cr`).
- The bundle holds no symbolic links (the build fails otherwise), so nothing points outside the app.

## Sizes

Measured on 2026-12-05 (apparent size; tar.gz with default compression):

| | macOS arm64 | Linux x86-64 |
|---|---|---|
| On disk | see the last check | see the last check |

The largest parts are the native libraries of onnxruntime, OpenCV and PyMuPDF; the report of the engine task has the measured table.

## Proved where

On Linux (cluster, `check.py`): the bundle moved to a path with a space, read-only, started with an empty PATH and PYTHONPATH, in fake mode and with the ONNX models on three pages; under strace its only network call is the bind to 127.0.0.1. On macOS nothing has been run here (no Mac on the cluster): that the interpreter and the wheels load, the signature rule, CoreML and the speed are for the release task's macOS job.
