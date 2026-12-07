### latin_ppocrv5_rec

- **Name** — `latin_ppocrv5_rec`
- **What it contains** — The Latin-alphabet PP-OCRv5 mobile text recognition model as ONNX (`rec.onnx`) and its character list (`dict.txt`). The engine reads printed instrument names with it (docs/stitch-part-names.md). The download also holds a `config.json`, which the engine does not use.
- **Source URL** — [ONNX conversion, pinned commit](https://huggingface.co/monkt/paddleocr-onnx/tree/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/languages/latin) · [original model](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec)
- **Version or revision** — Commit `7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65` of `monkt/paddleocr-onnx`, folder `languages/latin`. The conversion card names paddle2onnx as the converter and does not name the person who ran it.
- **SHA-256** — `rec.onnx` `614ffc2d6d3902d360fad7f1b0dd455ee45e877069d14c4e51a99dc4ef144409`; `dict.txt` `3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff`. The engine and `packaging/part-names.sh` check both.
- **Licence** — Apache 2.0. Both model cards declare `license: apache-2.0`. Neither card states the terms of the training data. [Conversion card](https://huggingface.co/monkt/paddleocr-onnx) · [original card](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec)
- **Date fetched** — 2026-12-06.
- **Size on disk** — 7,862,832 bytes (`rec.onnx`) and 1,634 bytes (`dict.txt`).
- **Path under SCORISTA_DATA** — `$SCORISTA_DATA/tmp/night/side-names/latin-v5` (study copy). The app build fetches its own copy into `models/latin-v5` (`packaging/part-names.sh`).
- **Counts** — 1 ONNX file, 1 character list.
- **Not verified** — That the third-party ONNX file equals a fresh paddle2onnx conversion of the original weights. The training data of the original model and its terms.
