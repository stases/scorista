# Data manifest

Every dataset, corpus and set of model weights the project uses lives under `$SCORISTA_DATA`, outside the repository, and has one entry here. An entry records what was fetched, from where and under what terms, so that anyone can fetch the same bytes again and check them.

Each entry has these fields:

| Field | What it holds |
|---|---|
| name | Short name used in code and reports. |
| contents | What the files are: images, annotations, MusicXML, weights, and for which pieces or pages. |
| source URL | Where it was downloaded from. |
| version | Release, tag, commit or upload date of the source. |
| SHA-256 | Checksum of each downloaded archive or file, as fetched. |
| licence | The licence as stated by the source, with a link to where it is stated. |
| date fetched | The date of the download, as YYYY-MM-DD. |
| size | Size on disk after unpacking. |
| path under `$SCORISTA_DATA` | Relative path of the unpacked data. |
| counts | Number of files, pages or items actually present on disk, counted after unpacking. |
| not verified | What could not be checked, for example a licence that the source does not state or a count that differs from the paper. |

Entries are written as one file per dataset in `docs/data-manifest.d/*.md`. The orchestrating session copies them into this file, in file-name order, under "Entries" when it merges a fetch task.

## Entries

### audiolabs_v2

- **Name** — `audiolabs_v2`
- **What it contains** — Scanned score pages and bounding boxes for whole-system measures, individual stave measures, and staves. The GitHub ZIP includes the PNGs alongside CSV, per-page JSON, and aggregate COCO JSON annotations. All page images came from this release.
- **Source URL** — [AudioLabs v2 ZIP](https://github.com/apacha/OMR-Datasets/releases/download/datasets/AudioLabs_v2.zip) · [release metadata](https://api.github.com/repos/apacha/OMR-Datasets/releases/assets/35501139)
- **Version or revision** — AudioLabs v2, release tag `datasets`, asset `35501139`. The bundled COCO document identifies its metadata version as `2.2`.
- **SHA-256 of archive** — `0b5ffff7503baa77027182054c553eabc8734b1fa32dbb708e81e30181933bfa` (locally measured and rechecked).
- **Licence** — Kletz and Pacha say v2 can be “used under the same license as the original AudioLabs dataset.” The release maintainers identify the original as “under CC BY-NC-SA 4.0 license.” The bundled COCO licence table lists “Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)”. In the release's `unpacked/coco/all_annotations.json`, 860 pages are labelled “Public Domain (source: IMSLP)” (843 Wagner and 17 Beethoven), and 80 are labelled “Provided by kind permission of Carus publishing house” (68 Schubert D911 and 12 Chorissimo). The Schubert pages inspected by the reviewer carry an “Edition Peters 9023” imprint. The licence text does not say whether a model trained on the data is adapted material. [V2 paper, section III-C](https://arxiv.org/pdf/2212.00378#page=10) · [maintainers’ catalogue](https://omr-datasets.readthedocs.io/en/latest/downloaders.html)
- **Date fetched** — 2026-12-04 UTC.
- **Size on disk** — 570,462,679 apparent payload bytes, comprising the 263,569,712-byte ZIP and 306,892,967 extracted bytes.
- **Path under SCORISTA_DATA** — `$SCORISTA_DATA/audiolabs_v2`
- **Counts** — 940 PNG pages, 940 per-page JSON files, 1 COCO JSON file, 129 CSV files and 1 ZIP. The 85,980 records include 24,186 system measures and 11,143 staves. Of the 50,651 stave-measure records, 50,064 are unique (587 exact duplicates on 10 pages). 919 pages have boxes and 21 have none. Counts agree across all three annotation formats.
- **Annotation geometry** — System-measure boxes are inset about 4 px vertically from the outer staff lines (worst case 14 px). COCO `area` is zero throughout and must be recomputed as width × height before COCO evaluation. There are no system or grand-staff boxes. Grouping by `SystemRowIndex` within each page yields 5,375 system rows. Systems have at most 5 staves; most systems have 2. The Wagner pages are piano reductions. The set contains no ensemble-score layouts.
- **Verification and limitations** — Every PNG header matched its per-page JSON dimensions. Sample Beethoven, Schubert, Wagner and Chorissimo pages decoded. All COCO box coordinates matched the per-page JSON and fell within their referenced images. Upstream supplied no archive digest. The scope of onward reuse for the pages labelled Carus is not stated.

### deepscores_v2_dense

- **Name** — DeepScoresV2 dense (`deepscores_v2_dense`)
- **What it contains** — Rendered sheet-music pages, oriented and axis-aligned symbol boxes in the original train and test JSON, and per-page instance and semantic segmentation masks.
- **Source URL** — [Zenodo release](https://zenodo.org/records/4012193) · [dense archive](https://zenodo.org/records/4012193/files/ds2_dense.tar.gz)
- **Version or revision** — 2.0, Zenodo record 4012193.
- **SHA-256 of archive** — `ds2_dense.tar.gz` · `b08d7a9d34e62ad4854ddfbabc21a758c4bd2d93ff818457cc64e630602fc64e`. The archive also matches Zenodo’s published MD5, `7237318e381e6e0848ec30eb82decb83`.
- **Licence** — “Creative Commons Attribution 4.0 International” under Rights → License on the [Zenodo record](https://zenodo.org/records/4012193).
- **Date fetched (UTC)** — 2026-12-04.
- **Size on disk** — 1,837,603,162 apparent bytes for the archive and extracted regular files, including the 741,814,529-byte archive. This excludes directories and fetch metadata.
- **Path under SCORISTA_DATA** — `$SCORISTA_DATA/deepscores_v2_dense`
- **Counts** — 1,714 page images (1,362 train, 352 test), 1,714 instance masks and 1,714 semantic masks. The 2 annotation JSON files contain 1,134,168 annotations (889,833 train, 244,335 test). The data declares 136 DeepScores category IDs, 115 of which appear in the annotations. The Zenodo record says 135. Counts use the DeepScores category for each symbol and exclude its alternate MUSCIMA++ mapping. None of the “Small” (cue or grace) notehead classes occur.
- **Notehead staff position** — All 356,686 notehead annotations carry an integer `rel_position` in `comments`. Train has 280,424, ranging from −40 to +31. Test has 76,262, ranging from −21 to +31. No other annotations carry the field.
- **Staff-position convention** — Zero is the middle staff line. Each line or space upwards adds 1. Across all noteheads, staff-box geometry gives exact agreement for 97.7% in train and 97.3% in test. Even positions are on lines and odd positions are in spaces, with 0 class mismatches. Missing staff boxes account for the geometric disagreements. In train, 18 pages have noteheads but no staff box, as do 6 pages in test. There are 48 zero-height staff boxes and 223 train pages with staves that lack a staff box.
- **Evaluation split** — 197 of the 209 test source pieces also appear in train in other fonts or on other pages. Split by source piece for evaluation to avoid leakage.
- **Image verification** — Checked every page filename and header dimension against the JSON, matched both mask filename sets, and decoded three page/mask triplets. Pixel-level annotation accuracy remains unaudited.

### layout_detector_weights

- **Name** — `layout_detector_weights`
- **What it contains** — One native YOLOv8m layout detector checkpoint and its released training arguments. The checkpoint’s class names are `system_measures`, `stave_measures`, `staves`, `systems`, and `grand_staff`.
- **Source URL** — [released checkpoint](https://github.com/v-dvorak/omr-layout-analysis/releases/download/ola-v1.0/ola-layout-analysis-1.0-2024-10-10.pt) · [training YAML](https://github.com/v-dvorak/omr-layout-analysis/releases/download/ola-v1.0/ola-layout-analysis-1.0-2024-10-10-args.yaml) · [release metadata](https://api.github.com/repos/v-dvorak/omr-layout-analysis/releases/assets/198243613)
- **Version or revision** — Release tag `ola-v1.0`, asset `198243613`. Its training arguments specify `model: yolov8m.pt`. [Release and training arguments](https://github.com/v-dvorak/omr-layout-analysis/releases/tag/ola-v1.0)
- **SHA-256 of checkpoint** — `01db42a05b1ed12807f9b309ec119403c8a0959f2ed477dca64ba55ce2b385a2` (locally measured and rechecked).
- **SHA-256 of training arguments** — `2ade7f62331d0549322529958f75594f91be503dca756517dfc79c873029d0d7` (locally measured).
- **Licence and training provenance** — “MIT License”, “Copyright (c) 2024 Vojtech Dvorak”, covers the repository code only. The checkpoint carries its own metadata field, `license`, with the literal value “AGPL-3.0 (https://ultralytics.com/license)” in the internal ZIP member `best/data.pkl`. The release notes give no additional weights-specific terms. According to the source repository documentation, the checkpoint was trained on a combined dataset that includes AudioLabs v2 (CC BY-NC-SA 4.0 annotations). [Tagged dataset documentation](https://github.com/v-dvorak/omr-layout-analysis/blob/ola-v1.0/README.md#dataset-overview) · [Tagged code licence](https://github.com/v-dvorak/omr-layout-analysis/blob/ola-v1.0/LICENSE) · [checkpoint release](https://github.com/v-dvorak/omr-layout-analysis/releases/tag/ola-v1.0)
- **Date fetched** — 2026-12-04 UTC.
- **Size on disk** — 52,047,188 apparent payload bytes, comprising the 52,045,697-byte checkpoint and 1,491-byte training YAML.
- **Path under SCORISTA_DATA** — `$SCORISTA_DATA/layout_detector_weights`
- **Counts** — 1 checkpoint, 1 training YAML, 0 page images and 0 annotated boxes across all classes.
- **Verification and limitations** — Verified the SHA-256, internal ZIP member CRCs, and literal class and licence metadata using static inspection of pickle opcodes. Upstream supplied no digest. Inference and model performance were not tested.

### legato_lieder

- **Name** `legato_lieder`
- **What it contains** The vocal staff is masked with white rectangles in both the scan and the render (dataset card v1.2, 12 pages re-masked). The MusicXML holds only the piano part (one part, two staves, verified on all 64 pages). Tempo text above the vocal staff is masked in the image but present in the MusicXML. Each Parquet row pairs the scan (`image_imslp`) and MuseScore render (`image_mscore`) with that page’s `musicxml` string and original `filename` string. Both image columns are structs with binary `bytes` and string `path`. The extracted page index records the original shard, row, filename and all three output paths. `$SCORISTA_DATA/legato_lieder/pages.jsonl`
- **Scan resolution** All 64 scans are 1024 px wide. Heights range from 1280 to 1582 px, with a median of 1412 px. Median staff space is 8 px. The Parquet image `path` fields are null. The shard contains no larger copy.
- **Source overlap** Six of the nine LEGATO Lieder IMSLP files are also OLiMPiC sources (#9951, #15779, #16883, #16890, #271883, #81909).
- **Source URL** [Hugging Face dataset](https://huggingface.co/datasets/guang-yang/OpenScore-Lieder) · [pinned Parquet shard](https://huggingface.co/datasets/guang-yang/OpenScore-Lieder/resolve/23aeec1819f459e22fc27e1950b19a8e5187fc33/data/train-00000-of-00001.parquet)
- **Revision** `23aeec1819f459e22fc27e1950b19a8e5187fc33`
- **SHA-256** `1fd1bbcbc28065d5cba779a4f163fdfe1f9884614a270f7086dc5250f572b398` for `$SCORISTA_DATA/legato_lieder/archives/data/train-00000-of-00001.parquet`. Matched the Hub’s published Git LFS SHA-256.
- **Licence** CC BY 4.0. The dataset card declares `license: cc-by-4.0`. [Pinned dataset card](https://huggingface.co/datasets/guang-yang/OpenScore-Lieder/blob/23aeec1819f459e22fc27e1950b19a8e5187fc33/README.md)
- **Date fetched (UTC)** 2026-12-04T07:23:48.369996+00:00
- **Size on disk** 79,156,989 apparent bytes for the shard, extracted page files and index.
- **Path under `$SCORISTA_DATA`** `$SCORISTA_DATA/legato_lieder`
- **Counts** 64 pages with distinct filenames, 64 scan PNGs, 64 render PNGs, 64 MusicXML files, one Parquet shard and one JSONL index. Each extracted image and MusicXML matched its original row byte for byte. All MusicXML files parsed as well-formed XML.
- **Anything not verified** Musical transcription accuracy and visual alignment. Sample PNGs were decoded. The fetch used the existing login.

### legato_quartets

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

### olimpic

- **Name** `olimpic`
- **What it contains** Piano grand staff (one part, two staves) from OpenScore Lieder. The scanned release covers dev and test only, with no scanned train split. System crops include the lyrics line and parts of neighbouring staves. The release pairs these crops with MusicXML and linearized MusicXML (LMX), plus the companion source PDFs, extracted page images, score mappings and system boxes. Each released system has a PNG, MusicXML and LMX sharing one score ID and system stem. The mapping for that stem identifies the source document, page and system box.
- **Scan resolution** System crops range from 664 to 5818 px wide, with a median of 2950 px.
- **Source overlap** Six of the nine LEGATO Lieder IMSLP files are also OLiMPiC sources (#9951, #15779, #16883, #16890, #271883, #81909).
- **Source URL** [OLiMPiC dataset release](https://github.com/ufal/olimpic-icdar24/releases/tag/datasets) · [scanned archive](https://github.com/ufal/olimpic-icdar24/releases/download/datasets/olimpic-1.0-scanned.2024-02-12.tar.gz) · [source archive](https://github.com/ufal/olimpic-icdar24/releases/download/datasets/olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz.tgz)
- **Version** OLiMPiC 1.0, 2024-02-12, GitHub release tag `datasets`.
- **SHA-256 (scanned archive)** `a84091b50154251b66d37b50806f98d8a6d758b4195d2aa9805d1b9cb78e6993` for `$SCORISTA_DATA/olimpic/olimpic-1.0-scanned.2024-02-12.tar.gz`. The archive also matched the deposited MD5 `cca3555c8a469fc7d9d349fb66040a40`. [LINDAT checksum](https://lindat.mff.cuni.cz/repository/server/api/core/bitstreams/e809419e-daa0-400c-a45f-3e5bbf5673d9/checksum)
- **SHA-256 (source archive)** `8b77529d06cbf3d0f392af7ea5457906a510cf6ca7dad8eb751f6839bfde39f8` for `$SCORISTA_DATA/olimpic/olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz.tgz`. Measured locally. Both gzip streams passed CRC and length checks.
- **Licence** The scanned dataset’s licence file says “Attribution-ShareAlike 4.0 International” (CC BY-SA 4.0). A separate licence for the source archive is not stated. `$SCORISTA_DATA/olimpic/unpacked/olimpic-1.0-scanned/LICENSE` · [LINDAT dataset record](https://hdl.handle.net/11234/1-5419)
- **Date fetched (UTC)** 2026-12-04T07:20:38.469282+00:00
- **Size on disk** 3,769,064,647 apparent bytes for the two archives and extracted files.
- **Path under `$SCORISTA_DATA`** `$SCORISTA_DATA/olimpic`
- **Counts** 200 scores, 2,931 system PNG/MusicXML/LMX triplets (1,438 dev and 1,493 test) paired to 780 distinct pages in 120 source PDFs. The full source archive has 159 PDFs containing 3,021 PDF pages, 3,307 extracted page-image PNGs, 202 score-mapping YAMLs covering 2,961 systems on 788 pages, and 121 box-annotation YAMLs. Two additional mapped scores account for 30 systems without released triplets. Across both archives there are 2,931 MusicXML files, 2,931 LMX files and 6,238 PNGs. Every released system resolved to an existing page image, source PDF and bounding box. Every MusicXML parsed, and every LMX was nonempty.
- **Anything not verified** No publisher checksum was found for the source archive. pypdf reported malformed cross-reference entries in the source PDFs. A second parser (PDFium) independently counted the same 3,021 pages. Individual PDF rights, visual crop placement and transcription accuracy were not independently checked.

### openscore

- **Name** — openscore
- **What it contains** — Voice and piano songs, string quartets with score and part PDFs, and orchestral movements with separate Hauptstimme melody extracts and annotations.
- **Source URLs** — [Lieder](https://github.com/OpenScore/Lieder), [StringQuartets](https://github.com/OpenScore/StringQuartets), [Orchestra](https://github.com/MarkGotham/Hauptstimme)
- **Version or revision** — Lieder `38c5db510224d9facdc4b08d741fc788cfb58ea8`, StringQuartets `2614b0b2958dd1ce3f52e172a43e5f4d0e29570f`, Orchestra `9309b15c44b8e1e8c5ebce5b88173a16f72dd243`. Each checkout is one commit deep.
- **Integrity** — Each corpus must have its pinned commit at HEAD, the root tree listed below, a successful `git fsck --full` and an empty `git status --porcelain --untracked-files=all`. The fetch also verifies a SHA-256 over the checked-out files.
- **Licence** — Lieder and String Quartets each include “CC0 1.0 Universal”. The Orchestra README states “Scores: CC0 1.0 Universal”, “Annotations: CC-By-SA” and “Code: MIT”. Its licence file reads “MIT License”. [Lieder licence](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/LICENSE.txt) [String Quartets licence](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/LICENSE.txt) [Orchestra scope](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/README.md#licence) [Orchestra licence](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/LICENSE)
- **Date fetched (UTC)** — 2026-12-04T07:24:41.284303+00:00
- **Size on disk** — Job `312861` measured 3,616,129,965 apparent bytes including Git metadata and the per-file checksum index, excluding the report and fetch lock. The three source trees contain 2,709,354,448 apparent bytes. After checkout, the fetch sums actual tracked file lengths and checks each corpus against its pinned total below.
- **Path under $SCORISTA_DATA** — `$SCORISTA_DATA/openscore` contains `Lieder`, `StringQuartets` and `Orchestra`.
- **Counts** — 1,754 distinct full scores with direct MusicXML and 0 MuseScore-only. Local metadata identifies a specific IMSLP source file for 1,716 scores. The table counts files by format and deduplicates representations for the score totals. Counts for all file types are in `$SCORISTA_DATA/openscore/FETCH_REPORT.json`.
- **Verification scope** — Quartet rendering was tested with Verovio 6.4.1. Musical fidelity and alignment to real scans remain unverified. IMSLP references were read locally. Upstream gives no version for the Orchestra annotation licence.

| Corpus | Metadata claim | Score catalogue rows | Full scores on disk | .mscx | .mscz | .mxl files | .musicxml | Other score files | Full scores with MusicXML | MuseScore-only | On-disk scores with IMSLP source file ID |
|---|---:|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| Lieder | 1,454 scores | 1,462 YAML | 1,462 | 1,352 | 1,462 | 1,462 | 0 | 0 | 1,462 | 0 | 1,462 |
| String Quartets | 698 scores | 196 YAML, 197 TSV | 196 | 122 | 74 | 196 | 0 | 196 score PDFs, 784 part PDFs | 196 | 0 | 196 |
| Orchestra | 94 scores across sets | 94 YAML, 94 TSV | 96 | 0 | 96 | 192 | 0 | 2 .krn test fixtures outside corpus | 96 | 0 | 58 |

Lieder has 8 more scores than its corpus summary. All catalogue IDs match on-disk filenames, including 48 whose catalogue directories differ from the checkout. The catalogue gives 576 distinct IMSLP file IDs. [Corpus summary](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/data/corpus.yaml) [Score catalogue](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/data/scores.yaml)

String Quartets’ aggregate of 698 equals the sum of the set catalogue’s movement counts. The extra TSV ID `sq32239823` shares Mozart K.168 and IMSLP file `#64129` with the on-disk `sq31275512`. All 197 TSV rows carry file IDs, covering 174 distinct IMSLP files across the 196 on-disk scores. The repository also contains 3 statistical PDFs. [Corpus summary](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/corpus.yaml) [Set catalogue](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/sets.tsv) [Score catalogue](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/scores.tsv)

Orchestra’s “c.100” movements are self-reported in the README. Its set table sums to 94 and its composer table to 93. The additional movements on disk are the opening movements of Haydn’s Symphony No. 104 and Schubert’s Symphony No. 5. The 192 MXL files comprise 96 full scores and 96 single-stave melody extracts. The two Humdrum fixtures cover Bach movements already counted. The set catalogue links to IMSLP work pages. The MusicXML identification headers identify 15 distinct IMSLP source files across 58 movements. The remaining 38 have no specific IMSLP file ID in the checked score metadata. The fetch report maps each of the 58 movements to its file ID. File numbers in the audio catalogue identify recordings. [Orchestra README](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/README.md) [Score catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/scores.tsv) [Set catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/sets.tsv) [Composer catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/composers.tsv)

#### Checkout integrity

From each corpus root, the following pipeline reproduces its checksum. It orders tracked paths by filename bytes, hashes each checked-out file, and hashes the resulting list, including its filenames and newlines.

```bash
set -o pipefail
git ls-files -z | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum
```

| Corpus | Git root tree | Tracked bytes | Checkout SHA-256 |
|---|---|---:|---|
| Lieder | `4cc02acf365c1c231a9c281d567c7196b50019a3` | 667,262,469 | `15da2c9431fb38795f17d2d2e4be515bcee485f5db341d6a5367f261f06ce7e1` |
| StringQuartets | `7c07ae94554f2126c1d61c5f6ac2a85becaf2b2b` | 1,896,603,703 | `74bff9135112f2147210b2bd7b64b9e417786e292cddc0a6f4e28b4136ecfc90` |
| Orchestra | `038a9ddf46ac6458b5171cadad0519ef64b6f021` | 145,488,276 | `9baa80a2ff02ed7a7f83d009178e350160d4c9c12d144ed670ab4276269f51f8` |

The per-file index can also be verified with `sha256sum --check SHA256SUMS` from `$SCORISTA_DATA/openscore`. The report records each corpus tree, checkout SHA-256 and tracked byte count.

#### Rendering and training splits

Verovio 6.4.1 loaded and rendered 195 of the 196 quartet scores, producing 8,249 pages (median 43 per score). Loading `Berg,_Alban/String_Quartet,_Op.3/sq8955300.mxl` crashed Verovio with SIGFPE. Across 160 scores, Verovio emitted 8,425 “dashes/extender lines could not be closed” warnings and dropped dashed text lines such as crescendos. Of the 196 quartet scores, 194 have four parts, one has five and one has six.

Keep the following seven scores out of training renders. They are the sources of the 252 LEGATO real-scan test pages. The remaining 189 scores by 61 composers have no LEGATO page.

| Score ID | Work |
|---|---|
| `sq7362818` | Elgar, Op. 83 |
| `sq9137469` | Dvořák, Op. 51 |
| `sq9608209` | R. Strauss, Op. 2 |
| `sq7397765` | Schubert, D. 810 |
| `sq12772795` | Haydn, Op. 76 No. 2 |
| `sq8071278` | Beethoven, Op. 18 No. 1 |
| `sq10502527` | Beethoven, Grosse Fuge |

The Orchestra full-score MXL files contain 7,893 Hauptstimme annotations in 70 of 96 scores, encoded as red lyrics (`<lyric color="#FF0000">`). These are CC BY-SA annotations added to the engraving. Strip them before rendering. A 23-staff system overflows Verovio’s default page.
- **Name** `real_pages`
- **What it contains** Full-resolution pages of the scanned quartet works whose LEGATO pages are in `legato_quartets`. There is one lossless 8-bit greyscale PNG per PDF page, decoded from the page's embedded scan image without resampling (the image is extracted, not rendered). Each page is paired with its LEGATO page, and the affine map from LEGATO page pixels to full page pixels is recorded with its residuals. Staff space, skew and staff-line bend are measured on each full page. Only the two validation works are processed: Haydn Op. 76 No. 2 (IMSLP file 28078) and Dvořák Op. 51 (IMSLP file 407265).
- **Source** Seven scan PDFs that the owner downloaded by hand from IMSLP on 2026-12-04, at `$SCORISTA_DATA/imslp_scans/`. No script downloaded anything from IMSLP, and imslp.org was not visited for this entry. `validation/` holds the two PDFs used here. `sealed_test/` holds the five sealed test works (Elgar Op. 83, R. Strauss Op. 2, Schubert D. 810, Beethoven Op. 18 No. 1, Grosse Fuge). These are stored and untouched: they were not opened, listed, hashed or rasterised, and no LEGATO page of these works was opened.
- **Version** `IMSLP28078-PMLP57211-Op76No2.pdf`, 26 pages, PDF 1.3 written by Mac OS X 10.5.6 Quartz on 2009-01-30. Each page holds one 1-bit image (Flate, ICC-based grey) at 600 dpi, between 4800 x 6750 and 4867 x 6797 px; the 26 pages come in 16 different sizes. `IMSLP407265-PMLP06071-Dv_4tet_51_sc_ed-2.pdf`, 44 pages, PDF 1.3 written by ImageMagick on 2024-05-23. Each page holds one 1-bit CCITT G4 image at 800 dpi, 4183 x 5932 px on every page. Printed editions, as seen on the pages: the Haydn pages come from a collected edition (printed page 118 on PDF page 6 to page 138 on PDF page 26) with the running head "Op. 76, No. 2"; the Dvořák is the Eulenburg miniature score No. 299, plate E.E. 6065 (Ernst Eulenburg Ltd).
- **SHA-256** `080bc80e872f37350aa429c2605cc145a809a6bdfb431181df8026c01b162b72` for `imslp_scans/validation/IMSLP28078-PMLP57211-Op76No2.pdf`. `48218c4982d8a27d65f2ff446d498434b45a208bbcf929aeda62dfa406ce9b90` for `imslp_scans/validation/IMSLP407265-PMLP06071-Dv_4tet_51_sc_ed-2.pdf`. Both match the lines for these files in `imslp_scans/SHA256SUMS`; only the validation lines of that file were read. Every derived file is listed in `real_pages/validation/SHA256SUMS`, which passed `sha256sum -c`. That list's own SHA-256 is `817b374cf9dcb6198fddb15f0e18e0eb8e536c533bb4bf111d89d83f3d3a52c5`.
- **Licence** Not checked. The PDFs carry no text layer and no licence statement, and the IMSLP file pages, which state the copyright status and the licence of the scans, were not visited. The scanned editions are a collected edition of Haydn quartets and a Eulenburg score that names Dvořák's death year (1904); their copyright status was not checked. The project is personal and non-commercial (`docs/decisions.md`, 2026-12-04).
- **Date** PDFs downloaded by the owner on 2026-12-04. Pages derived on 2026-12-04 by `scripts/real_pages/real_pages.py` through `jobs/real_pages.sbatch` (job 313310, 56 s, 4 CPUs, 2.7 GB peak memory).
- **Size on disk** 23,420,378 bytes for `real_pages/validation`: 70 PNGs, `pages.tsv`, two correspondence tables, `run.json` and `SHA256SUMS`.
- **Path under `$SCORISTA_DATA`** `real_pages/validation/<work>/page-NNN.png`, where `<work>` is `Haydn_Op76No2` or `Dvorak_Op51` and NNN is the 1-based PDF page number. Also `real_pages/validation/pages.tsv`, `correspondence/<work>.tsv`, `run.json` and `SHA256SUMS`.
- **Counts** 70 pages (26 + 44), one per PDF page. Each was decoded to its stored size and read back equal to the decoded pixels. The source images are 1-bit, so the PNGs hold only the values 0 and 255.
- **Anything not verified** Licence and copyright status of the scans and editions. Whether the Haydn edition is the one IMSLP names for file 28078. Barline positions and anything other than staff lines on the full pages. Geometry of the 21 staves that the measurement did not find. Dense beamed passages can pull a line's centres onto a beam; the per-staff pooled fit removes these points, but an inlier fraction is recorded per page (`inlier_frac_min`, lowest 0.89). Whether the sealed PDFs follow the naming `IMSLP<id>-*.pdf` that the scripts expect; the sealed folder was not listed, so a sealed run may stop with a count of missing PDFs.

`pages.tsv` has one row per PDF page. It holds the work, the IMSLP file, the LEGATO file name, the PDF page, the image path relative to `$SCORISTA_DATA`, size, source and PNG bit depth, dpi, staff space, skew, bend, match scores, the affine map and its residuals, and the pixel comparison with the LEGATO page. The affine map is six numbers `a b c d e f`: page `X = a x + b y + c`, `Y = d x + e y + f` for LEGATO pixel `(x, y)`. Pixel centres sit at integer coordinates.

#### Extraction check

Each page was also rendered at the image's own resolution and compared with the extracted image. Ink overlap (intersection over union) is 1.000 on all 44 Dvořák pages and 0.930-0.957 on the Haydn pages. The Haydn images sit 0.56-0.76 pt off the page origin, so a render resamples every edge. That explanation was not tested further. The extracted pixels are the stored pixels in either case.

#### Page correspondence

LEGATO page N is PDF page N for all 70 pages. This was verified by content. Both pages were reduced to 256 px wide, and the centre of each LEGATO page was searched in each PDF page of its work over shifts and five scales, using normalised cross-correlation of the blurred ink. The claimed partner was the best match in every row and every column. Claimed-pair scores are 0.980-1.000 (Haydn) and 0.998-0.999 (Dvořák). The best wrong match is 0.499-0.693 and comes from another page of the same edition with the same staff layout. The weakest case is Haydn page 3: 0.991 against 0.689 for PDF page 18. The lowest claimed score is Haydn page 1: 0.980 against 0.597. The pairing code accepts a page by number, or by content when the number disagrees and the best match leads the next by 0.2, so that a PDF with an extra cover page is still paired correctly. In this run all 70 pages were paired by number.

#### Affine map

The map was fitted per page by ECC image alignment (OpenCV, full affine model) at half and then full LEGATO resolution. The ECC correlation is 0.9992 or higher on every page. The map is a pure scale: 4.687-4.755 for Haydn (about the image width divided by 1024) and 4.0844 for Dvořák. Rotation is below 0.001° and shear is below 1e-5. Two residuals were measured, both in full-page pixels. First, the local shift of 128 px tiles after the map (phase correlation): RMS 0.35-0.69 px per page, largest tile 1.5 px. Second, the full-page staff-line centres carried into the LEGATO page and compared with the line centres seen there: median 0.25-0.67 px per page, 95th percentile at most 3.3 px, which is 0.1 staff space.

#### Differences between the two versions

The LEGATO page is the same scanned image, reduced to 1024 px wide. After the map, the pixel correlation is 0.988-0.997, and the six difference images checked by eye show only one-pixel edges. Neither version is rotated against the other. No blank or title page is present in one version and missing from the other: both works have the same number of pages in both versions, paired in order.

The crops differ slightly. The Dvořák LEGATO frame is the whole image, offset by half a LEGATO pixel (about 2 page px), probably the resampler's pixel-corner convention. The Haydn LEGATO frame matches the PDF page box, which is slightly smaller than the image: 1-7 px are missing at the top and up to 5 px at the right of some pages, at most about one LEGATO pixel.

The full pages are 1-bit black and white. The LEGATO pages are 8-bit grey with all 256 levels, and 76-84% of their pixels are pure black or white, as expected when a black-and-white image is reduced; LEGATO did not binarise them again. Ink present in one version and not in the other is 3-9% of the ink, at stroke edges, and similar on every page. There is no sign of cleaning, despeckling or other preprocessing in LEGATO.

#### Measured on the full pages

Staves were found by tracking staff-line centres in strips four staff spaces wide and grouping five lines spaced one staff space apart. 1,099 of the 1,120 staves were found (the true count comes from the MusicXML, per `docs/layout/04-geometry-and-hybrid.md`). Skew and bend are per staff, from all five lines together.

| | Haydn (26 pages, 600 dpi) | Dvořák (44 pages, 800 dpi) |
|---|---|---|
| Staff space, px (median over a page's staves) | 33.41-33.74, median 33.56 (1.42 mm) | 28.99-29.39, median 29.19 (0.93 mm) |
| The same in LEGATO pixels | 7.13 | 7.15 |
| Staff-line thickness, px | 7.0-10.9, median 8.9 | 5.2-8.2, median 7.9 |
| Skew per page (median of staves) | -0.12° to +0.15° | -0.11° to +0.11° |
| Spread of skew between staves of one page | 0.28-0.79°, median 0.51° | 0.13-0.56°, median 0.24° |
| Largest bend per page (cubic fit against straight fit) | 1.7-6.6 px, median 4.4 px (at most 0.20 staff space) | 1.8-8.5 px, median 3.3 px (at most 0.29 staff space) |

The pages are hardly rotated, but their staves are not parallel. On Haydn page 6 the staff angle runs from -0.22° at the top to +0.27° at the bottom, a fan rather than a rotation. This is the same in LEGATO, since it is the same image. The geometric layout prototype of `docs/layout/04-geometry-and-hybrid.md` was tried first and not used. At full resolution and at 0.4x it fitted several staves one line off (per-staff spaces of 26-33 px on a page with a 33 px space); its comb was tuned on 7-9 px spaces and thin lines, which is the likely cause.

#### Environment

The scripts use their own environment, declared inline (PEP 723) in `scripts/real_pages/real_pages.py` with pinned PyMuPDF, NumPy, OpenCV and Pillow. The project environment has neither PyMuPDF nor OpenCV, and adding them would change `uv.lock` for every branch; the fetch scripts follow the same pattern. The job builds this environment with `uv sync --script` and calls its Python. The pure logic (allowed works, pairing, maps, staff measurement) needs only NumPy and is tested in the project environment. The OpenCV and PyMuPDF parts are tested when those packages are present.

#### Sealed works

The scripts take the works as an explicit list. A sealed work is refused unless the run is marked `--sealed-run`, and a sealed run accepts only sealed works, makes no pictures and prints only counts (`tests/real_pages/test_allowlist.py`, `test_cli.py`). After the owner approves it, the sealed run is `SEALED=1 sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_pages.sbatch` from the repository root, with `SCORISTA_DATA` and `SCORISTA_LOGS` exported.
