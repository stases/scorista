#!/bin/bash
# Last step of the Mac workflow, run whatever happened before: writes status.txt, sizes and
# checksums into $RESULTS and pushes $RESULTS as <run number>-<short sha>/ onto the orphan
# branch ci-results, so that the outcome can be read with git alone.
# Environment: RESULTS, STEPS (the workflow's steps context as JSON), JOB_STATUS, and the
# GITHUB_* variables of the runner.
set -uo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
build="$root/build/mac"
mkdir -p "$RESULTS"
cd "$RESULTS" || exit 1

failed=$(jq -r 'to_entries[] | select(.value.conclusion == "failure") | .key' <<< "$STEPS" | head -1)
if [[ -n $failed ]]; then
  echo "failed at $failed" > status.txt
elif [[ $JOB_STATUS != success ]]; then
  echo "$JOB_STATUS" > status.txt
else
  echo ok > status.txt
fi
jq -r 'to_entries[] | "\(.key): \(.value.outcome)"' <<< "$STEPS" >> status.txt

{
  echo "commit $GITHUB_SHA ($GITHUB_REF_NAME)"
  echo "run $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID (attempt $GITHUB_RUN_ATTEMPT)"
  echo "runner $(sw_vers -productVersion) $(uname -m), $(sysctl -n machdep.cpu.brand_string), $(sysctl -n hw.ncpu) CPUs, $(($(sysctl -n hw.memsize) / 1073741824)) GB"
  echo "node $(node --version 2>/dev/null), uv $(uv --version 2>/dev/null)"
} > run.txt

if [[ -d $build/Scorista.app ]]; then
  {
    du -sh "$build/Scorista.app" "$build/Scorista.app/Contents/Resources/engine" \
      "$build/Scorista.app/Contents/Resources/models" "$build/Scorista.app/Contents/Frameworks" 2>&1
    ls -l "$build"/*.dmg "$build"/*.zip 2>&1
  } | sed "s|$build/||" > sizes.txt
  codesign -dv --verbose=4 "$build/Scorista.app" > codesign.txt 2>&1
  codesign --verify --deep --strict --verbose=4 "$build/Scorista.app" >> codesign.txt 2>&1
  echo "verify exit $?" >> codesign.txt
  wc -l < "$build/macho.txt" | sed 's/$/ Mach-O files signed/' >> codesign.txt
fi
for f in "$build"/*.dmg; do
  [[ -f $f ]] || continue
  {
    shasum -a 256 "$f" | sed "s|$build/||"
    echo "artifact: $GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID (Artifacts, at the bottom of the page)"
    [[ -f release.txt ]] && echo "release: $(cat release.txt)"
  } > dmg.txt
done
cat status.txt

dir="$GITHUB_RUN_NUMBER-${GITHUB_SHA:0:7}"
work=$(mktemp -d)/ci-results
cd "$root" || exit 1
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for attempt in 1 2 3 4 5; do
  rm -rf "$work"
  git worktree prune
  if git fetch --depth 1 origin ci-results; then
    git worktree add --detach "$work" FETCH_HEAD
  else
    git worktree add --orphan -b "ci-results-$attempt" "$work"
  fi
  mkdir -p "$work/$dir"
  cp -R "$RESULTS"/. "$work/$dir/"
  git -C "$work" add -A
  git -C "$work" commit -q -m "Mac app run $dir: $(head -1 "$RESULTS/status.txt")"
  git -C "$work" push origin HEAD:refs/heads/ci-results && exit 0
  sleep $((attempt * 5))
done
echo "could not push the results" >&2
exit 1
