- **Name** `legato_quartets`
- **What it contains** OpenScore string quartet pages. Each Parquet row pairs the scan (`image_imslp`) and MuseScore render (`image_mscore`) with that page’s `musicxml` string and original `filename` string. Both image columns are structs with binary `bytes` and string `path`. The extracted page index records the original shard, row, filename and all three output paths. `$SCORISTA_DATA/legato_quartets/pages.jsonl`
- **Scan resolution** All 252 scans are 1024 px wide. Heights range from 1392 to 1479 px, with a median of 1441.5 px. Staff space measured about 7.25, 7.6 and 6.2 px on three sampled pages. Projection profiles across all 252 pages estimate 6–8 px, with a median of 7 px. The Parquet image `path` fields are null. The shard contains no larger copy.
- **Source URL** [Hugging Face dataset](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets) · [pinned Parquet shard](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets/resolve/c5b16c487329bb5af9236b723d8a2a00389a3512/data/train-00000-of-00001.parquet)
- **Revision** `c5b16c487329bb5af9236b723d8a2a00389a3512`
- **SHA-256** `fa4aca6dfd5e2058efc464ea72c6ebd3b38b28a5a92b6e88b81670cc159e209c` for `$SCORISTA_DATA/legato_quartets/archives/data/train-00000-of-00001.parquet`. Matched the Hub’s published Git LFS SHA-256.
- **Licence** CC BY 4.0. The dataset card declares `license: cc-by-4.0`. [Pinned dataset card](https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets/blob/c5b16c487329bb5af9236b723d8a2a00389a3512/README.md)
- **Date fetched (UTC)** 2026-12-04T07:21:08.924556+00:00
- **Size on disk** 533,377,859 apparent bytes. The shard, extracted pages and JSONL index total 533,363,150 bytes, and the work index adds 14,709 bytes.
- **Path under `$SCORISTA_DATA`** `$SCORISTA_DATA/legato_quartets`
- **Counts** 252 pages with distinct filenames, 252 scan PNGs, 252 render PNGs, 252 MusicXML files, one Parquet shard and two indexes (one JSONL, one TSV). Each extracted image and MusicXML matched its original row byte for byte. All MusicXML files parsed as well-formed XML.
- **Anything not verified** Musical transcription accuracy and visual alignment. Sample PNGs were decoded. The fetch used the existing login.

All seven works are complete scores and also appear in the OpenScore String Quartets corpus. Exclude all seven from training renders. Use the per-page work assignments in `$SCORISTA_DATA/legato_quartets/works.tsv` for splitting. Some MusicXML measure numbers are irregular (for example, `X8`). Do not use measure numbers as keys.

| Work | IMSLP file ID | Pages | Movements |
| --- | --- | ---: | ---: |
| Elgar Op. 83 | 17231 | 60 | 3 |
| Dvořák Op. 51 | 407265 | 44 | 4 |
| R. Strauss Op. 2 | 79337 | 40 | 4 |
| Schubert D. 810 | 04047 | 36 | 4 |
| Haydn Op. 76 No. 2 | 28078 | 26 | 4 |
| Beethoven Op. 18 No. 1 | 04755 | 24 | 4 |
| Beethoven Grosse Fuge | 04771 | 22 | 1 |
