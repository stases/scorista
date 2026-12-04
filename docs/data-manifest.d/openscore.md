# OpenScore

- **Name** — openscore
- **What it contains** — Voice and piano songs, string quartets with score and part PDFs, and orchestral movements with separate Hauptstimme melody extracts and annotations.
- **Source URLs** — [Lieder](https://github.com/OpenScore/Lieder), [StringQuartets](https://github.com/OpenScore/StringQuartets), [Orchestra](https://github.com/MarkGotham/Hauptstimme)
- **Version or revision** — Lieder `38c5db510224d9facdc4b08d741fc788cfb58ea8`, StringQuartets `2614b0b2958dd1ce3f52e172a43e5f4d0e29570f`, Orchestra `9309b15c44b8e1e8c5ebce5b88173a16f72dd243`. Each checkout is one commit deep.
- **Integrity** — Each corpus must have its pinned commit at HEAD, the root tree listed below, a successful `git fsck --full` and an empty `git status --porcelain --untracked-files=all`. The fetch also verifies a SHA-256 over the checked-out files.
- **Licence** — Lieder and String Quartets each include “CC0 1.0 Universal”. The Orchestra README states “Scores: CC0 1.0 Universal”, “Annotations: CC-By-SA” and “Code: MIT”. Its licence file reads “MIT License”. [Lieder licence](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/LICENSE.txt) [String Quartets licence](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/LICENSE.txt) [Orchestra scope](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/README.md#licence) [Orchestra licence](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/LICENSE)
- **Date fetched (UTC)** — 2026-12-04T07:24:41.284303Z
- **Size on disk** — Job `312840` measured 3,616,129,965 apparent bytes including Git metadata and the per-file checksum index, excluding the report and fetch lock. The initial fetch measured 3,614,476,372 apparent bytes with the original pack checksum index and report. The three source trees contain 2,709,354,448 apparent bytes. After checkout, the fetch sums actual tracked file lengths and checks each corpus against its pinned total below.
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

Initial fetch job `312782` wrote the data before its launcher stalled and was cancelled. A launcher fix completed in job `312800`. Job `312805` encountered HTTP 403 while re-reading GitHub size metadata. Job `312813` used the measured totals for the pinned commits, reused all local blobs and exited successfully. After the move to delta, job `312840` verified all three checkout hashes with all Git transports disabled and retained the original fetch date. A subsequent run from another worktree (job `312841`) replaced the shared report and index using a different checksum format. The measurements below use the convention from job `312840`.

## Checkout integrity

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

## Rendering and training splits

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
