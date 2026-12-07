# The engine bundle

The Mac app carries its own Python with the scorista service and the few packages it needs (docs/app/STANDALONE.md). `build.sh` makes that folder; the app's build puts it at `Scorista.app/Contents/Resources/engine/` and starts `bin/scorista-engine` (docs/editor/service.md, "As the engine of the Mac app").

```
packaging/engine/build.sh <out folder> [--platform macos-arm64|linux-x86_64]
```

The platform defaults to the machine's own; either can be built on either machine, since nothing is compiled. It needs bash, curl, tar and uv; building for the other platform also needs a Python 3.12 that `uv python find 3.12` finds (for byte-compiling). On the cluster, `jobs/engine_bundle.sbatch` builds both and checks the Linux one (`check.py`).

## What it does

1. Downloads CPython 3.12.16 of python-build-standalone release 20261201 (`install_only_stripped`) and checks its sha256 against the value pinned in the script; the archive is cached in `$SCORISTA_BUILD_CACHE` (default `~/.cache/scorista-engine-build`).
2. Installs the engine's packages as wheels of the target platform with their hashes checked, from `requirements.txt`, which is exported from the repository's lock (`engine` group of pyproject.toml): numpy, opencv-python-headless, onnxruntime, Pillow, PyMuPDF. No torch. For macOS the wheels are those for macOS 15 or later on arm64 (opencv-python-headless 5.1.0.95 has none for older systems), so the app needs macOS 15; for Linux those for glibc 2.28 or later on x86-64.
3. Copies the parts of the scorista package the engine runs (a missing one stops the build): `assemble` (without its measuring script), `checks`, `edits`, `export`, `formats`, `infer`, `pipeline`, `service`, `stitch`, `structure`, and from `layout` and `reader` only `predict.py` (and what it imports) with the reader's class list. No training code, generator, viewer, evaluation or tests; the fixture page of the fake mode comes along (`scorista/tests/data/fixtures/trio`, 160 KB). A `.pth` file puts it on the Python's path.
4. Removes what the engine does not use: headers, docs, Tcl/Tk, the standard library's tests, idlelib, ensurepip and pip, the other executables in `bin/`, `libpython` (the executable holds the interpreter), onnxruntime's model tools and its C library, and protobuf, flatbuffers and packaging (declared by onnxruntime for its tools; inference imports none of them).
5. Fails if any symbolic link is left.
6. Byte-compiles everything with `--invalidation-mode unchecked-hash`: the bytecode is used whatever the files' times are after copying, and Python never needs to write it. Paths in the bytecode start at `/engine`, not at the build folder. The compiler is the pinned CPython itself: the bundle's own, or, when building for the other platform, the same version for this machine (`uv python install 3.12.16`); the build stops if it is another version.
7. Writes the launcher and `BUILD.json` (platform, Python, the archive's sha256, the requirements' sha256, commit, and as date the commit's time or `SOURCE_DATE_EPOCH`, so that two builds of one commit are the same), and on its own platform imports every package once with the bundle's Python in an empty environment.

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

The launcher finds the interpreter relative to its own path, so the folder can be moved anywhere, also to a path with spaces, and it needs no PATH. `-I` makes Python ignore `PYTHONPATH`, `PYTHONHOME` and the other `PYTHON*` variables, the user's site-packages and the current folder; every other variable (`SCORISTA_PROVIDER`, `SCORISTA_TOKEN`, `SCORISTA_MODELS`) passes through. `-B` stops Python from writing bytecode. The launcher sets `ORT_DISABLE_TELEMETRY=1` before anything runs (see "Network and files"); it uses no program, so it needs no PATH.

## Read-only at run time

Nothing is written inside the bundle when it runs: projects and the log are under the project root, bytecode is compiled at build time, and temporary files go to the system's temporary folder. The check on Linux makes the copied bundle read-only (`chmod -R a-w`) before running it and compares a digest of all its files before and after. On a Mac a write into the app would break its signature; the release task's smoke test verifies the signature after the engine ran.

## Signing on macOS (for the release task)

Every Mach-O file inside an app must carry a signature; the app is signed ad hoc (no developer certificate). The macOS bundle built on 2026-12-05 holds 70 Mach-O files, all arm64, none universal (protobuf's, the one universal file, is removed with protobuf):

| What | How many | Where |
|---|---|---|
| The interpreter (executable) | 1 | `python/bin/python3.12` |
| Python extension modules (Mach-O "bundle", `.so`) | 30 | `python/lib/python3.12/lib-dynload/` (2), `site-packages/numpy/` (18), `PIL/` (8), `cv2/cv2.abi3.so` |
| Dynamic libraries | 39 | `site-packages/cv2/.dylibs/` (16), `PIL/.dylibs/` (18), `pymupdf/` (4: `libmupdf.dylib`, `_mupdf.so`, `_extra.so`, `libmupdfcpp.so`), `onnxruntime/capi/onnxruntime_pybind11_state.so` |

`jobs/engine_bundle.sbatch` writes the full list of a build to `$SCORISTA_DATA/engine/<commit>/macho.txt`. The rule for the release task:

- Find them by content, not by name: every regular file that `file` reports as Mach-O (several dynamic libraries end in `.so`, and the list changes with package versions).
- Sign each one, deepest paths first, then the app: `codesign --force --sign - --timestamp=none <file>`. No `--options runtime` (hardened runtime) with an ad-hoc signature: library validation would refuse to load the libraries, and the hardened runtime is only needed for notarisation, which needs a certificate.
- Then sign the app (`codesign --force --sign - Scorista.app`) and verify with `codesign --verify --deep --strict --verbose=2 Scorista.app`, also after the engine has run.
- Nothing may be added or changed inside the app after signing: no `__pycache__` and no logs (the launcher's `-B`, unchecked-hash bytecode and the project root take care of this); clear extended attributes first (`xattr -cr`).
- The bundle holds no symbolic links (the build fails otherwise), so nothing points outside the app.

## Sizes

Built on 2026-12-05 from the engine branch merged with the models branch: apparent size (what a Mac stores), and the folder as tar.gz (default compression, near what a compressed `.dmg` adds):

| | macOS arm64 | Linux x86-64 |
|---|---|---|
| Folder | 234 MB, 2,223 files | 392 MB, 2,224 files |
| tar.gz | 88 MB | 147 MB |

Largest parts (MB, apparent):

| Part | macOS | Linux |
|---|---|---|
| OpenCV (`cv2`, with its bundled libraries: FFmpeg, OpenSSL, X11, OpenBLAS on Linux) | 66 | 172 |
| PyMuPDF (`pymupdf`, libmupdf) | 58 | 64 |
| ONNX Runtime | 43 | 36 |
| numpy (with its libraries) | 17 | 48 |
| The standard library | 19 | 21 |
| The interpreter | 18 | 30 |
| Pillow (with its libraries) | 13 | 22 |
| scorista with the fixture page | 2 | 2 |

The engine uses OpenCV for one call (`cv2.remap`, cutting the strip of a bent staff); OpenCV with its video libraries is the largest part on both platforms. Replacing that call by numpy would save about 66 MB on macOS; not done here, since `scorista.infer` and the reader's strip code are another task's.

## Network and files

ONNX Runtime 1.32 sends usage events to Microsoft (`mobile.events.data.microsoft.com`, seen under strace on Linux: a DNS query and an HTTPS connection while reading pages) and keeps a device id and an event store in `~/.cache/Microsoft/DeveloperTools/.onnxruntime/`, unless `ORT_DISABLE_TELEMETRY=1` is set before it starts; `disable_telemetry_events()` alone did not stop the connection. The engine sets the variable before it loads the models (`scorista.service.__main__.load_models`). With it, the check saw no network call but the bind to 127.0.0.1 and no file under HOME. Whether the macOS build sends the same events was not seen; the variable is the same.

## Proved where

`check.py` wants a new work folder (it deletes nothing) and fails (exit status 1) when the bundle changed, a file appeared under HOME, a run did not exit cleanly, MusicXML failed, a page failed, the bundle read a page otherwise than the same code in-process, or anything but the bind to 127.0.0.1 touched the network. The fake run has no HOME, TMPDIR or PATH at all.

On Linux (cluster, `check.py` through `jobs/engine_bundle.sbatch`): the bundle copied to a path with a space, read-only, started with an empty PATH and PYTHONPATH and only HOME set, in fake mode and with the ONNX models on three pages (a rendered validation page, a real validation page through `realguard`, a PDF); the stage files are the same as those of the same code and models run in-process; under strace its only network call is the bind to 127.0.0.1; nothing is written under HOME or into the bundle. On macOS nothing has been run here (no Mac on the cluster): that the interpreter and the wheels load on macOS 15, the signature rule, CoreML, memory and speed are for the release task's macOS job.
