#!/usr/bin/env bash
# The built app's network and its own files, on Linux: runs the smoke session of the app under strace and lists every
# internet address it connects to (only 127.0.0.1, the engine, is expected) and whether any file inside the app
# changed while it ran; the session shows its window (--smoke-screenshot), so the preview is part of it. Needs strace and a
# display.
#
#   scripts/quiet-check.sh <app folder, e.g. release/linux-unpacked> <PDF or image> <output folder>
set -u
app=$1 input=$2 out=$3
mkdir -p "$out"
digest() { (cd "$app" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16); }
before=$(digest)
XDG_CONFIG_HOME="$out/config" strace -f -qq -e trace=connect,sendto,sendmsg,bind -o "$out/trace.txt" \
  "$app/scorista" --no-sandbox --smoke-open "$input" --smoke-export "$out/out.musicxml" --smoke-screenshot "$out/shot.png" 2>/dev/null
code=$?
after=$(digest)
addresses=$(grep -oE 'inet_addr\("[^"]+"\)|inet_pton\(AF_INET6, "[^"]+"' "$out/trace.txt" | sort | uniq -c)
echo "smoke session: exit $code"
echo "internet addresses (calls):"
echo "${addresses:-  none}"
echo "app files: $([ "$before" = "$after" ] && echo unchanged || echo CHANGED)"
others=$(echo "$addresses" | grep -vE '"(127\.0\.0\.1|0\.0\.0\.0)"' | grep -c .)
[ "$code" = 0 ] && [ "$before" = "$after" ] && [ "$others" = 0 ]
