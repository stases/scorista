#!/bin/sh
# Download the small test scores used by the spike into $1 (keep it outside the repo).
# Files are treated as data only; nothing from them is executed.
set -eu
DEST=${1:?usage: fetch_scores.sh DEST_DIR}
mkdir -p "$DEST"
BASE=https://raw.githubusercontent.com/rism-digital/verovio.org/gh-pages
for f in examples/musicxml/Accidentals.xml examples/musicxml/Notations.xml \
         examples/musicxml/Bach_Invention_No_1_BVW.772.xml examples/downloads/Schubert_Lindenbaum.mei; do
  curl -sSfL -o "$DEST/$(basename "$f")" "$BASE/$f"
done
# Two files from the music21 corpus (needs music21 installed in the venv's python).
PY=${PYTHON:-python3}
"$PY" -I - "$DEST" <<'EOF'
import sys, zipfile, shutil, pathlib, music21
c = pathlib.Path(music21.__file__).parent / "corpus"
dest = pathlib.Path(sys.argv[1])
shutil.copy(c / "chopin" / "mazurka06-2.krn", dest)
z = zipfile.ZipFile(c / "schoenberg" / "opus19" / "movement2.mxl")
(dest / "schoenberg_op19_2.xml").write_bytes(z.read("movement2.xml"))
EOF
ls -l "$DEST"
