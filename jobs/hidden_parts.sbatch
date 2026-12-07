#!/bin/bash
#SBATCH -J hidden-parts
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 01:00:00
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
work="$SCORISTA_DATA/tmp/night/orch-parts"
mode=${1:?supply a study mode as described in docs/stitch-parts-hidden.md}
code="$work/code-$SLURM_JOB_ID-$mode"
export PYTHONPYCACHEPREFIX="$code/bytecode"
mkdir -p "$code" "$work" "$SCORISTA_LOGS/night/orch-parts"
if [[ $mode == smoke ]]; then
    export PATH="$HOME/.local/bin:$PATH"
    export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv" SCORISTA_BUILD_CACHE="$SCORISTA_DATA/cache/engine-build"
    packaging/engine/build.sh "$code/engine" --platform linux-x86_64
    py="$SCORISTA_DATA/envs/engine-orch-stitch/bin/python"
    "$py" packaging/smoke/smoke.py --engine "$code/engine" --models "$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033" --out "$SCORISTA_LOGS/night/orch-parts/smoke-original"
    "$py" packaging/smoke/smoke.py --engine "$code/engine" --models "$SCORISTA_DATA/tmp/night/side-names/stage-test.wH1FN3" --out "$SCORISTA_LOGS/night/orch-parts/smoke-labels"
    for ref in packaging/smoke/reference/*/*; do
        rel=${ref#packaging/smoke/reference/}
        cmp "$ref" "$SCORISTA_LOGS/night/orch-parts/smoke-original/$rel"
        case "$rel" in
            *.symbols.json|title-and-music.pdf/score.musicxml)
                cmp "$ref" "$SCORISTA_LOGS/night/orch-parts/smoke-labels/$rel" ;;
        esac
    done
    "$py" - "$SCORISTA_LOGS/night/orch-parts/smoke-labels" <<'PY'
from pathlib import Path
import sys
from lxml import etree

names = {
    "page.png": ["Violin", "Viola", "Violoncello"],
    "pages.pdf": ["Violin 1", "Violin 2", "Viola", "Violoncello"],
    "orchestra.png": ["Fl 1", "Ob 1", "Cl 1", "Bsn 1", "Hn 1", "Hn 2",
                      "Vln 1", "Vln 2", "Vla", "Vc", "Cb"],
}
parser = etree.XMLParser(remove_blank_text=True)
for case, parts in names.items():
    rel = Path(case) / "score.musicxml"
    expected = etree.parse(Path("packaging/smoke/reference") / rel, parser)
    actual = etree.parse(Path(sys.argv[1]) / rel, parser)
    for label, name in zip(expected.findall("part-list/score-part/part-name"), parts, strict=True):
        label.text = name
    if case == "orchestra.png":
        attr = expected.find("part[@id='P11']/measure/attributes")
        transpose = etree.SubElement(attr, "transpose")
        for field, value in (("diatonic", "0"), ("chromatic", "0"), ("octave-change", "-1")):
            etree.SubElement(transpose, field).text = value
    assert etree.tostring(expected, method="c14n") == etree.tostring(actual, method="c14n"), case
PY
    exit
fi
case "$mode" in
original|corners|fixed) git archive 08b4a1e src | tar -x -C "$code" ;;
cache|before) git archive 1aaaaf8 src | tar -x -C "$code" ;;
labels|after|folds|guards|attribution|known) cp -r src "$code" ;;
*) echo "Unknown study mode: $mode" >&2; exit 2 ;;
esac
# Use the review's comparator for rendered pages, the checkout's for the real guard.
cp -r "$code/src/scorista/eval" "$code/guard_eval"
git archive 1e59dff5 src/scorista/eval | tar -x -C "$code"
export PYTHONPATH="$code/src"
py="$SCORISTA_DATA/envs/engine-orch-stitch/bin/python"
"$py" scripts/pipeline_check/hidden_parts.py "$mode" render "${@:2}"
if [[ $# == 1 && ( $mode == before || $mode == after || $mode == original || $mode == guards ) ]]; then
    cp -r "$code/guard_eval/." "$code/src/scorista/eval/"
    "$py" scripts/pipeline_check/hidden_parts.py "$mode" real
fi
