#!/bin/sh
# One command: create the venv (if missing), fetch the test scores, run the spike and the benchmark.
#   ./run_all.sh WORK_DIR        (WORK_DIR must be outside the repo; gets venv/, scores/, out/)
set -eu
WORK=${1:?usage: run_all.sh WORK_DIR}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK"
[ -x "$WORK/venv/bin/python" ] || { python3 -m venv "$WORK/venv" && "$WORK/venv/bin/pip" install -q -r "$HERE/requirements.txt"; }
[ -f "$WORK/scores/Notations.xml" ] || PYTHON="$WORK/venv/bin/python" "$HERE/fetch_scores.sh" "$WORK/scores"
cd "$HERE"
"$WORK/venv/bin/python" run_spike.py --out "$WORK/out" scores/stress.mei "$WORK"/scores/*.xml "$WORK"/scores/*.mei "$WORK"/scores/*.krn
"$WORK/venv/bin/python" bench.py scores/stress.mei "$WORK"/scores/*
echo "overlays: $WORK/out/overlays   crops: $WORK/out/crops   report: $WORK/out/report.txt"
