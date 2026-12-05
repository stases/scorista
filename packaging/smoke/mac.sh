#!/bin/bash
# Checks of the built app on a Mac (the CI job runs them after packaging/build-mac.sh --dmg).
#
#   packaging/smoke/mac.sh engine RESULTS      the engine of a copy of the app in a folder with a
#                                              space runs the smoke test (smoke.py); the copy's
#                                              signature still verifies afterwards
#   packaging/smoke/mac.sh app RESULTS         the app's scripted session reads page.png and
#                                              exports MusicXML (compared with the Linux
#                                              reference); then a plain start, a screenshot, quit,
#                                              and no engine process left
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

# Runs a command for at most $1 seconds (macOS has no timeout command); status 137 when stopped.
limit() {
  local seconds=$1 pid watchdog status
  shift
  "$@" &
  pid=$!
  (sleep "$seconds"; kill -9 "$pid") > /dev/null 2>&1 &
  watchdog=$!
  wait "$pid"
  status=$?
  kill "$watchdog" 2> /dev/null
  return $status
}

engine_left() { pgrep -fl 'scorista-engine|scorista\.service' || true; }

quit_app() {  # $1: pid of the app's main process; SIGTERM makes Electron quit as from the menu
  kill "$1"
  for _ in $(seq 30); do kill -0 "$1" 2> /dev/null || return 0; sleep 0.5; done
  echo "the app did not quit within 15 s of SIGTERM; killing it"
  kill -9 "$1"
}

screenshot() {  # $1: file; the runner may refuse screen capture, which is recorded, not failed
  limit 20 screencapture -x "$1" && echo "screenshot $1" || echo "screencapture failed with status $? ($1)"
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
    || bad "signature of the copy broken after the engine ran (something wrote into the app)"
  cat "$results/codesign-after-run.txt"
  ;;

app)
  [[ -d $copy ]] || { echo "run the engine step first"; exit 1; }
  start=$(date +%s)
  limit 300 "$copy/Contents/MacOS/Scorista" --smoke-open "$root/packaging/smoke/page.png" \
    --smoke-export "$results/session.musicxml" --smoke-screenshot "$results/window.png" \
    > "$results/session.log" 2>&1
  status=$?
  echo "scripted session: exit $status after $(($(date +%s) - start)) s"
  tail -20 "$results/session.log"
  [[ $status == 0 ]] && check "scripted session exited with 0" || bad "scripted session exited with $status"
  if cmp -s "$results/session.musicxml" "$root/packaging/smoke/reference/page.png/score.musicxml"; then
    check "the app's MusicXML equals the Linux reference"
  else
    bad "the app's MusicXML differs from the Linux reference (or is missing)"
    diff "$results/session.musicxml" "$root/packaging/smoke/reference/page.png/score.musicxml" | head -20
  fi
  sleep 2
  left=$(engine_left)
  [[ -z $left ]] && check "no engine process after the session" || bad "engine left after the session: $left"

  "$copy/Contents/MacOS/Scorista" > "$results/app.log" 2>&1 &
  pid=$!
  sleep 20
  kill -0 "$pid" 2> /dev/null && check "a plain start runs after 20 s" || bad "the app exited on a plain start"
  screenshot "$results/screen.png"
  ps -axo pid,ppid,rss,command | grep -i scorista | grep -v grep | tee "$results/processes.txt"
  quit_app "$pid"
  sleep 3
  left=$(engine_left)
  [[ -z $left ]] && check "no engine process after quit" || bad "engine left after quit: $left"
  tail -30 "$results/app.log"
  ;;

gatekeeper)
  # The runner's Gatekeeper state first: an assessment with Gatekeeper off says nothing.
  limit 30 spctl --status 2>&1 | tee "$results/spctl-status.txt"
  if ! grep -q enabled "$results/spctl-status.txt"; then
    limit 30 sudo -n spctl --global-enable 2>&1
    limit 30 spctl --status 2>&1 | tee -a "$results/spctl-status.txt"
  fi
  limit 60 spctl -a -vv "$build/Scorista.app" > "$results/spctl-app.txt" 2>&1
  echo "exit $?" >> "$results/spctl-app.txt"
  cat "$results/spctl-app.txt"

  # As a user gets it: the dmg downloaded by a browser (quarantine attribute), the app dragged
  # out of it into a folder.
  q="$build/Quarantine"
  rm -rf "$q"
  mkdir -p "$q/Applications" "$q/Cleared" "$q/mnt"
  cp "$(ls "$build"/*.dmg)" "$q/Scorista.dmg"
  mark="0083;$(printf '%x' "$(date +%s)");Safari;$(uuidgen)"
  xattr -w com.apple.quarantine "$mark" "$q/Scorista.dmg"
  limit 120 hdiutil attach -nobrowse -readonly -mountpoint "$q/mnt" "$q/Scorista.dmg" > /dev/null
  echo "quarantine on the app inside the mounted dmg: $(xattr -p com.apple.quarantine "$q/mnt/Scorista.app" 2>&1)"
  ditto "$q/mnt/Scorista.app" "$q/Applications/Scorista.app"
  ditto "$q/mnt/Scorista.app" "$q/Cleared/Scorista.app"
  limit 60 hdiutil detach "$q/mnt" > /dev/null
  qapp="$q/Applications/Scorista.app"
  if xattr -p com.apple.quarantine "$qapp" > /dev/null 2>&1; then
    echo "the copied app carries the quarantine attribute (inherited from the dmg)"
  else
    echo "the copied app carries no quarantine attribute; setting it as a browser download would"
    xattr -w com.apple.quarantine "$mark" "$qapp"
  fi
  xattr -l "$qapp" | tee "$results/xattr-quarantined.txt"
  limit 60 spctl -a -vv -t exec "$qapp" > "$results/spctl-quarantined.txt" 2>&1
  echo "exit $?" >> "$results/spctl-quarantined.txt"
  cat "$results/spctl-quarantined.txt"

  # First open with the attribute: `open` waits for the user's answer to the dialog, so it runs
  # in the background; a launch held by Gatekeeper shows up as a process of a translocated copy.
  since=$(date '+%Y-%m-%d %H:%M:%S')
  open "$qapp" > "$results/open-quarantined.txt" 2>&1 &
  opener=$!
  sleep 15
  screenshot "$results/open-quarantined.png"
  {
    echo "open still waiting after 15 s: $(kill -0 "$opener" 2> /dev/null && echo yes || echo no)"
    echo "engine processes: $(pgrep -fl 'scorista-engine' || echo none)"
    echo "processes of the app:"
    pgrep -fl 'Scorista.app/Contents/MacOS/Scorista' || echo none
  } | tee -a "$results/open-quarantined.txt"
  kill "$opener" 2> /dev/null
  pkill -9 -f 'AppTranslocation/.*/Scorista.app' 2> /dev/null
  killall CoreServicesUIAgent 2> /dev/null
  sleep 3
  limit 90 log show --start "$since" --style compact \
    --predicate 'process == "syspolicyd" OR process == "CoreServicesUIAgent"' 2>&1 \
    | grep -iE 'scorista|gatekeeper|quarantin|notari|assess|translocat' | tail -80 > "$results/gatekeeper-log.txt"

  # Open after `xattr -dr com.apple.quarantine` (a fresh copy, so that nothing of the held
  # launch above is reused): the app must start and start its engine, with Finder's bare PATH.
  capp="$q/Cleared/Scorista.app"
  xattr -dr com.apple.quarantine "$capp"
  limit 60 spctl -a -vv -t exec "$capp" > "$results/spctl-cleared.txt" 2>&1
  echo "exit $?" >> "$results/spctl-cleared.txt"
  limit 30 open "$capp" > "$results/open-cleared.txt" 2>&1
  echo "open exit $?" >> "$results/open-cleared.txt"
  engine=""
  for _ in $(seq 60); do
    engine=$(pgrep -f "$capp/Contents/Resources/engine" || true)
    [[ -n $engine ]] && break
    sleep 1
  done
  sleep 3
  screenshot "$results/open-cleared.png"
  pids=$(pgrep -f "$capp/Contents/MacOS/Scorista" || true)
  {
    echo "app processes: ${pids:-none}"
    echo "engine processes of this copy: ${engine:-none}"
  } | tee -a "$results/open-cleared.txt"
  [[ -n $pids ]] && check "the app runs after the quarantine attribute was removed" \
    || bad "the app did not start after the quarantine attribute was removed"
  [[ -n $engine ]] && check "its engine started (opened through LaunchServices)" \
    || bad "the app opened through LaunchServices started no engine within 60 s"
  for p in $pids; do quit_app "$p"; done
  sleep 3
  left=$(engine_left)
  [[ -z $left ]] && check "no engine process after quit" || bad "engine left after quit: $left"
  ;;

*)
  echo "usage: packaging/smoke/mac.sh engine|app|gatekeeper RESULTS" >&2
  exit 2
  ;;
esac
exit $fail
