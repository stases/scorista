#!/bin/bash
# Creates or updates the GitHub release $TAG with the dmg and zip in build/mac and the text of
# packaging/release-notes.md, followed by the commit, the model versions and the checksums.
# Run by the Mac workflow (GH_TOKEN, GITHUB_* set); writes the release's address to
# $RESULTS/release.txt.
set -euo pipefail
cd "$GITHUB_WORKSPACE/build/mac"
{
  cat "$GITHUB_WORKSPACE/packaging/release-notes.md"
  echo
  echo "Built from commit $GITHUB_SHA, models of $(jq -r .built models/manifest.json):"
  jq -r '"- layout model \(.layout.name), \(.layout.version)", "- symbol reader \(.reader.name), \(.reader.version)"' models/manifest.json
  echo
  echo "SHA-256:"
  echo '```'
  shasum -a 256 ./*.dmg ./*.zip | sed 's| \./| |'
  echo '```'
} > notes.txt
cat notes.txt
gh --version | head -1
# A tag with a pre-release part (app-v0.2.0-beta.1) gives a pre-release, which GitHub never shows as the latest.
prerelease=false
if [[ $TAG == *-* ]]; then prerelease=true; fi
if gh release view "$TAG" > /dev/null; then
  gh release edit "$TAG" --title "Scorista $TAG" --notes-file notes.txt --prerelease="$prerelease"
else
  gh release create "$TAG" --target "$GITHUB_SHA" --title "Scorista $TAG" --notes-file notes.txt --prerelease="$prerelease"
fi
gh release upload "$TAG" ./*.dmg ./*.zip --clobber
gh release view "$TAG" --json url,assets --jq '.url, (.assets[] | "\(.name) \(.size)")'
gh release view "$TAG" --json url --jq .url > "$RESULTS/release.txt"
