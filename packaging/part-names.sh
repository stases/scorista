#!/bin/bash
# Called at build time only. Distribute the model and its license inside the private app.
set -euo pipefail
out=${1:?models directory}/latin-v5
mkdir -p "$out"
url=https://huggingface.co/monkt/paddleocr-onnx/resolve/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/languages/latin
for file in rec.onnx dict.txt; do
  curl --fail --location --silent --show-error --retry 2 "$url/$file" -o "$out/$file"
done
(cd "$out" && shasum -a 256 -c <<'HASHES'
614ffc2d6d3902d360fad7f1b0dd455ee45e877069d14c4e51a99dc4ef144409  rec.onnx
3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff  dict.txt
HASHES
)
curl --fail --location --silent --show-error --retry 2 \
  https://www.apache.org/licenses/LICENSE-2.0.txt -o "$out/LICENSE.txt"
cat > "$out/SOURCE.txt" <<'NOTICE'
Latin PP-OCRv5 mobile recognition model and character dictionary, Apache License 2.0.
Original: https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec
ONNX conversion: https://huggingface.co/monkt/paddleocr-onnx/tree/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65
NOTICE
