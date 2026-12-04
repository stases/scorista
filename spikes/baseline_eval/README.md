# baseline_eval

Scripts for the baseline spike in `research/14-spike-baseline-tools.md`: run existing open-source OMR tools on a few
OLiMPiC systems and score their MusicXML against the ground truth. No data, venvs or weights live here.

| File | What it does |
|---|---|
| `render.py` | `render`: ground-truth MusicXML to a clean PNG with Verovio + cairosvg (staff space about 22 px). `degrade`: phone-photo stand-in (about 2 degrees rotation and slight perspective, uneven light, grey ink, blur sigma 1.2 px, noise, JPEG q35). |
| `run_tools.py` | Runs one tool (homr, oemer, copisteria) over `scan/`, `render/`, `degraded/`, keeps logs, appends to `runs.tsv` (tool, condition, id, gt, pred, seconds). |
| `evaluate.py` | Note-level metric, stdlib only. `--table runs.tsv` prints one JSON line per run. The docstring defines every number and what is ignored. |
| `tedn.py` | TEDn from the OLiMPiC code (`ufal/olimpic-icdar24`, needs `zss`, `Levenshtein`; `--normalize` also needs `music21`). |
| `summarize.py` | Micro-averaged markdown table per tool and condition from the two JSONL files. |

## Data layout

```
<data>/scan/<id>.png        OLiMPiC 1.0 scanned, test split (IMSLP scan crops of one piano system)
<data>/gt/<id>.musicxml     the matching OpenScore Lieder piano-part system
<data>/render/<id>.png      python -I render.py render gt/<id>.musicxml render/<id>.png
<data>/degraded/<id>.jpg    python -I render.py degrade render/<id>.png degraded/<id>.jpg --seed <n>
```

OLiMPiC scanned set: `https://github.com/ufal/olimpic-icdar24/releases/download/datasets/olimpic-1.0-scanned.2024-02-12.tar.gz`
(225 MB, CC BY-SA). The spike used 10 systems from 10 different scores, drawn from `samples.test.txt` with
`random.Random(1234)` (one random score order, one random system per score).

## Run

```
python -I run_tools.py --tool homr  --exe <homr-venv>/bin/homr  --data <data> --runs <runs>
python -I run_tools.py --tool oemer --exe <oemer-venv>/bin/oemer --data <data> --runs <runs>
python -I evaluate.py --table <runs>/runs.tsv > eval.jsonl
# TEDn per run (adds tool/condition/sample keys yourself, see the research note), then
python -I summarize.py eval.jsonl tedn.jsonl
```

Install notes (macOS arm64, Python 3.11): `pip install "homr[cpu]"` works as is (models download on first run,
about 110 MB). oemer 0.1.8 depends on `onnxruntime-gpu`, which has no macOS wheel: install `onnxruntime` and the
other dependencies by hand, then `pip install --no-deps oemer`, and fetch only the two `.onnx` checkpoints
(`1st_model.onnx` to `oemer/checkpoints/unet_big/model.onnx`, `2nd_model.onnx` to `oemer/checkpoints/seg_net/model.onnx`)
instead of letting it also download the unused TensorFlow `.h5` files. Do not use oemer's `--save-cache` (pickle).
