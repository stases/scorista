#!/bin/bash
# Checks of the built app on a Mac (the CI job runs them after packaging/build-mac.sh --dmg).
#
#   packaging/smoke/mac.sh engine RESULTS      the engine of a copy of the app in a folder with a
#                                              space runs the smoke test (smoke.py); the copy's
#                                              signature still verifies afterwards
#   packaging/smoke/mac.sh app RESULTS         the app starts, draws its window (screenshot),
#                                              quits, and leaves no engine process
#   packaging/smoke/mac.sh gatekeeper RESULTS  what Gatekeeper says and does with the app as a
#                                              user gets it: from the .dmg with the quarantine
#                                              attribute, then with the attribute removed
set -uo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
build="$root/build/mac"
step=$1
results=$2/$step
mkdir -p "$results"
copy="$build/Smoke Test/Scorista.app"
fail=0
check() { echo "CHECK $*"; }
bad() { echo "FAIL $*"; fail=1; }

engine_left() { pgrep -fl 'scorista-engine|scorista\.service' || true; }

quit_app() {  # $1: pid of the app's main process; SIGTERM makes Electron quit as from the menu
  kill "$1"
  for _ in $(seq 30); do kill -0 "$1" 2>/dev/null || return 0; sleep 0.5; done
  echo "the app did not quit within 15 s of SIGTERM; killing it"
  kill -9 "$1"
}

case $step in
engine)
  rm -rf "$build/Smoke Test"
  mkdir -p "$build/Smoke Test"
  ditto "$build/Scorista.app" "$copy"
  python3 "$root/packaging/smoke/smoke.py" --engine "$copy/Contents/Resources/engine" \
    --models "$copy/Contents/Resources/models" --out "$results" --coreml || bad "smoke.py"
  codesign --verify --deep --strict --verbose=2 "$copy" > "$results/codesign-after-run.txt" 2>&1 \
    && check "signature of the copy still verifies after the engine ran" \
    || bad "signature of the copy broken after the engine ran (the engine wrote into the app)"
  cat "$results/codesign-after-run.txt"
  ;;

app)
  [[ -d $copy ]] || { echo "run the engine step first"; exit 1; }
  "$copy/Contents/MacOS/Scorista" > "$results/app.log" 2>&1 &
  pid=$!
  sleep 20
  if kill -0 "$pid" 2>/dev/null; then check "the app runs after 20 s"; else bad "the app exited"; fi
  screencapture -x "$results/window.png" && check "screenshot taken" \
    || echo "screencapture failed with status $? (not counted as a failure)"
  ps -axo pid,ppid,rss,command | grep -i scorista | grep -v grep > "$results/processes.txt"
  cat "$results/processes.txt"
  quit_app "$pid"
  sleep 3
  left=$(engine_left)
  if [[ -z $left ]]; then check "no engine process after quit"; else bad "engine left after quit: $left"; fi
  tail -50 "$results/app.log"
  ;;

gatekeeper)
  # The runner's Gatekeeper state first: an assessment with Gatekeeper off says nothing.
  spctl --status 2>&1 | tee "$results/spctl-status.txt"
  if ! grep -q enabled "$results/spctl-status.txt"; then
    sudo spctl --global-enable 2>&1 || sudo spctl --master-enable 2>&1
    spctl --status 2>&1 | tee -a "$results/spctl-status.txt"
  fi
  spctl -a -vv "$build/Scorista.app" > "$results/spctl-app.txt" 2>&1
  echo "exit $?" >> "$results/spctl-app.txt"
  cat "$results/spctl-app.txt"

  q="$build/Quarantine"
  rm -rf "$q"
  mkdir -p "$q/Applications" "$q/mnt"
  dmg=$(ls "$build"/*.dmg)
  cp "$dmg" "$q/Scorista.dmg"
  xattr -w com.apple.quarantine "0083;$(printf '%x' "$(date +%s)");Safari;$(uuidgen)" "$q/Scorista.dmg"
  hdiutil attach -nobrowse -readonly -mountpoint "$q/mnt" "$q/Scorista.dmg"
  echo "quarantine on the app inside the mounted dmg:"
  xattr -p com.apple.quarantine "$q/mnt/Scorista.app" 2>&1
  ditto "$q/mnt/Scorista.app" "$q/Applications/Scorista.app"
  hdiutil detach "$q/mnt"
  qapp="$q/Applications/Scorista.app"
  if xattr -p com.apple.quarantine "$qapp" > /dev/null 2>&1; then
    echo "the copied app carries the quarantine attribute (inherited from the dmg)"
  else
    echo "the copied app carries no quarantine attribute; setting it as a browser download would"
    xattr -w com.apple.quarantine "0083;$(printf '%x' "$(date +%s)");Safari;$(uuidgen)" "$qapp"
  fi
  xattr -l "$qapp" | tee "$results/xattr-quarantined.txt"
  spctl -a -vv -t exec "$qapp" > "$results/spctl-quarantined.txt" 2>&1
  echo "exit $?" >> "$results/spctl-quarantined.txt"
  cat "$results/spctl-quarantined.txt"

  since=$(date '+%Y-%m-%d %H:%M:%S')
  open "$qapp" > "$results/open-quarantined.txt" 2>&1
  echo "open exit $?" >> "$results/open-quarantined.txt"
  sleep 12
  screencapture -x "$results/open-quarantined.png" || echo "screencapture failed with status $?"
  pids=$(pgrep -f "$qapp/Contents/MacOS/Scorista" || true)
  echo "app processes after open with quarantine: ${pids:-none}" | tee -a "$results/open-quarantined.txt"
  pgrep -fl 'CoreServicesUIAgent|AppTranslocation' >> "$results/open-quarantined.txt" 2>&1
  cat "$results/open-quarantined.txt"
  for p in $pids; do quit_app "$p"; done
  killall CoreServicesUIAgent 2>/dev/null
  log show --start "$since" --style compact \
    --predicate 'process == "syspolicyd" OR process == "CoreServicesUIAgent" OR subsystem == "com.apple.syspolicy.exec"' \
    2>&1 | tail -80 > "$results/gatekeeper-log.txt"

  xattr -dr com.apple.quarantine "$qapp"
  open "$qapp" > "$results/open-cleared.txt" 2>&1
  echo "open exit $?" >> "$results/open-cleared.txt"
  sleep 12
  screencapture -x "$results/open-cleared.png" || echo "screencapture failed with status $?"
  pids=$(pgrep -f "$qapp/Contents/MacOS/Scorista" || true)
  echo "app processes after open without quarantine: ${pids:-none}" | tee -a "$results/open-cleared.txt"
  for p in $pids; do quit_app "$p"; done
  [[ -n $pids ]] || bad "the app did not start after the quarantine attribute was removed"
  ;;

*)
  echo "usage: packaging/smoke/mac.sh engine|app|gatekeeper RESULTS" >&2
  exit 2
  ;;
esac
exit $fail
