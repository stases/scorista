# Spike: can a general VLM decompose a score page into measures?

Findings: `research/15-spike-vlm-bar-decomposition.md`.

Pipeline (scripts are standalone; run each with `python -I`):

| Script | What it does |
|---|---|
| `make_testset.py <corpus_dir> <out_dir>` | Renders page 1 of each MusicXML file with Verovio (A4, scale 40), rasterises with resvg at 1240x1754 px (~150 dpi), extracts ground truth from the SVG (systems, staves, system-spanning measures, per-staff measures, barline x), and writes a degraded copy (1-2 deg rotation, grey paper + illumination gradient, blur, noise, JPEG q35) with transformed boxes (axis-aligned box of the rotated rectangle). |
| `overlay.py <png> <gt.json> <out.png> [pred.json] [label]` | GT measures as red outlines; predicted measures as translucent magenta/cyan fills. |
| `query_vlm.py <claude_bin> <model> <prompt_id> <png> <out.json> [tag] [effort]` | Sends one image to a Claude model through headless Claude Code (`-p`, `--input-format stream-json`, image as a native content block, no tools, short custom system prompt). Prompts: `measures`, `barlines`, `measures_nodims`, `crop`. Records text, parsed JSON, usage, cost, latency. |
| `crop_systems.py <pages> <baseline_out> <crops>` | Cuts one crop per system using the classical detector's system boxes (for the hybrid test). |
| `assemble_crops.py <crops> <crop_runs> <runs>` | Maps per-system crop answers back to page coordinates. |
| `classical_baseline.py <png> <out.json>` | Background-normalised darkness, projection-profile deskew, staff lines as row-profile peaks, 5-line uniform-spacing search, systems by a left connecting line, barlines as full-height thin columns that agree across all staves of a system. |
| `reparse.py <dir>...` | Re-parses stored replies with the current JSON extractor (takes the last complete JSON object, because models sometimes correct themselves mid-reply). |
| `tables.py <score.json> <edges.json>` | Prints the markdown tables used in the research note. |
| `score.py <pages> <runs> <baseline_out> <out.json>` | Hungarian IoU matching of system-spanning measure boxes; P/R at IoU 0.5/0.75, mean IoU, missed/invented, per-system measure count, system boxes, separable affine drift fit (leave-one-page-out and per-page oracle), run-to-run consistency, latency and cost. `score.py <pages> <runs> <base> x --edges` prints per-edge pixel errors. |

Run files are named `<model>__<prompt>__<page>__<run>.json` (e.g. `haiku-5-5__measures__P1_joplin_clean__r1.json`); `score.py` groups by `<model>|<prompt>`. The `claude` CLI was not on PATH on the test machine. The runs used the Claude Code binary bundled with the VS Code extension and its existing sign-in (pass the binary path as the first argument).

Environment used: Python 3.13 venv with `verovio` 6.4.1, `resvg-py`, `pillow`, `numpy`, `scipy`, `music21` (only for its bundled corpus). Test scores came from the music21 corpus (Foster, Joplin, Clara Schumann, Schubert, Robert Schumann, Beethoven op. 18/1, Mozart K.80, Bach BWV 66.6). No corpora, renders or run outputs are kept in the repo.

Overlays here:

- `overlay_haiku_joplin_clean.png`: Haiku 5.5, full-page `measures` prompt, dense piano page. Measure counts mostly right but barlines placed on an even grid instead of on the real barlines.
- `overlay_sonnet_foster_clean.png`: Sonnet 5.5, single-staff lead sheet. Same even-grid drift; boxes also too low/tall.
- `overlay_classical_joplin_degraded.png`: classical baseline on the degraded Joplin page.
