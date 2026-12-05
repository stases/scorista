#!/bin/bash
# One step of the Mac workflow: its output also into $RESULTS/<name>.log, its time and exit
# status into $RESULTS/timing.txt.
#   packaging/ci/step.sh NAME COMMAND [ARGUMENTS...]
name=$1
shift
mkdir -p "$RESULTS"
start=$(date +%s)
"$@" 2>&1 | tee "$RESULTS/$name.log"
status=${PIPESTATUS[0]}
echo "$name $(($(date +%s) - start)) s, exit $status" >> "$RESULTS/timing.txt"
exit "$status"
