# OpenScore

- **Name** — openscore
- **What it contains** — Voice and piano songs, string quartets with score and part PDFs, and orchestral movements with separate Hauptstimme melody extracts and annotations.
- **Source URLs** — [Lieder](https://github.com/OpenScore/Lieder), [StringQuartets](https://github.com/OpenScore/StringQuartets), [Orchestra](https://github.com/MarkGotham/Hauptstimme)
- **Version or revision** — Lieder `38c5db510224d9facdc4b08d741fc788cfb58ea8`, StringQuartets `2614b0b2958dd1ce3f52e172a43e5f4d0e29570f`, Orchestra `9309b15c44b8e1e8c5ebce5b88173a16f72dd243`. Each checkout is one commit deep.
- **SHA-256 of each archive** — The Git pack digests appear in the table below and in [/home/thadziv/data/scorista/openscore/SHA256SUMS](/home/thadziv/data/scorista/openscore/SHA256SUMS).
- **Licence** — Lieder and String Quartets each include “CC0 1.0 Universal”. The Orchestra README states “Scores: CC0 1.0 Universal”, “Annotations: CC-By-SA” and “Code: MIT”. Its licence file reads “MIT License”. [Lieder licence](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/LICENSE.txt) [String Quartets licence](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/LICENSE.txt) [Orchestra scope](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/README.md#licence) [Orchestra licence](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/LICENSE)
- **Date fetched (UTC)** — 2026-12-04T07:24:41.284303Z
- **Size on disk** — 2,184,267,264 allocated bytes (ZFS, measured with `du -s -B1`), 3,614,476,372 apparent regular-file bytes including Git metadata, checksums and report. The three checked-out source trees contain 2,709,354,448 apparent bytes.
- **Path under $SCORISTA_DATA** — [/home/thadziv/data/scorista/openscore](/home/thadziv/data/scorista/openscore) contains [/home/thadziv/data/scorista/openscore/Lieder](/home/thadziv/data/scorista/openscore/Lieder), [/home/thadziv/data/scorista/openscore/StringQuartets](/home/thadziv/data/scorista/openscore/StringQuartets), [/home/thadziv/data/scorista/openscore/Orchestra](/home/thadziv/data/scorista/openscore/Orchestra).
- **Counts** — 1,754 distinct full scores with direct MusicXML and 0 MuseScore-only. Local metadata identifies a specific IMSLP source file for 1,716 scores. The table counts files by format and deduplicates representations for the score totals. Counts for all file types are in [/home/thadziv/data/scorista/openscore/FETCH_REPORT.json](/home/thadziv/data/scorista/openscore/FETCH_REPORT.json).
- **Anything not verified** — Musical fidelity, rendered layout and scan alignment were not assessed. IMSLP references were read locally. Upstream does not state a version for the Orchestra annotation licence or publish SHA-256 values for negotiated Git packs.

| Corpus | Metadata claim | Score catalogue rows | Full scores on disk | .mscx | .mscz | .mxl files | .musicxml | Other score files | Full scores with MusicXML | MuseScore-only | On-disk scores with IMSLP source file ID |
|---|---:|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| Lieder | 1,454 scores | 1,462 YAML | 1,462 | 1,352 | 1,462 | 1,462 | 0 | 0 | 1,462 | 0 | 1,462 |
| String Quartets | 698 scores | 196 YAML, 197 TSV | 196 | 122 | 74 | 196 | 0 | 196 score PDFs, 784 part PDFs | 196 | 0 | 196 |
| Orchestra | 94 scores across sets | 94 YAML, 94 TSV | 96 | 0 | 96 | 192 | 0 | 2 .krn test fixtures outside corpus | 96 | 0 | 58 |

Lieder has 8 more scores than its corpus summary. All catalogue IDs match on-disk filenames, including 48 whose catalogue directories differ from the checkout. The catalogue gives 576 distinct IMSLP file IDs. [Corpus summary](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/data/corpus.yaml) [Score catalogue](https://github.com/OpenScore/Lieder/blob/38c5db510224d9facdc4b08d741fc788cfb58ea8/data/scores.yaml)

String Quartets’ aggregate of 698 equals the sum of the set catalogue’s movement counts. The extra TSV ID `sq32239823` shares Mozart K.168 and IMSLP file `#64129` with the on-disk `sq31275512`. All 197 TSV rows carry file IDs, covering 174 distinct IMSLP files across the 196 on-disk scores. The repository also contains 3 statistical PDFs. [Corpus summary](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/corpus.yaml) [Set catalogue](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/sets.tsv) [Score catalogue](https://github.com/OpenScore/StringQuartets/blob/2614b0b2958dd1ce3f52e172a43e5f4d0e29570f/data/scores.tsv)

Orchestra’s “c.100” movements are self-reported in the README. Its set table sums to 94 and its composer table to 93. The additional movements on disk are the opening movements of Haydn’s Symphony No. 104 and Schubert’s Symphony No. 5. The 192 MXL files comprise 96 full scores and 96 single-stave melody extracts. The two Humdrum fixtures cover Bach movements already counted. The set catalogue links to IMSLP work pages. The MusicXML identification headers identify 15 distinct IMSLP source files across 58 movements. The remaining 38 have no specific IMSLP file ID in the checked score metadata. The fetch report maps each of the 58 movements to its file ID. File numbers in the audio catalogue identify recordings. [Orchestra README](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/README.md) [Score catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/scores.tsv) [Set catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/sets.tsv) [Composer catalogue](https://github.com/MarkGotham/Hauptstimme/blob/9309b15c44b8e1e8c5ebce5b88173a16f72dd243/data/composers.tsv)

Verification job `312791` checked all 18 pack digests and parsed all 1,754 full MusicXML scores and 96 melody extracts, finding notes in each. Initial fetch job `312782` wrote the data before its launcher stalled and was cancelled. A launcher fix completed in job `312800`. Job `312805` encountered HTTP 403 while re-reading GitHub size metadata. Final job `312813` used the measured totals for the pinned commits, reused all local blobs and exited successfully.

## Git pack checksums

The shallow fetch retained these pack archives. Git verified the objects against the pinned revisions.

| Corpus | Git pack ID | SHA-256 |
|---|---|---|
| Lieder | `12d35899d283948ee400d92e03ae7a8fbc26f7f7` | `4924ebfdaa1b9d75e83e54b5f464b0b97b019b9d88a5e7cef7c04575d1efc8dc` |
| Lieder | `89d00490b336af0f1ee5663c7844cba8f34e1061` | `8d4a735617371887848c949eaf409aa7877a0aeec8d29889c3c1dd3bc3904c69` |
| Lieder | `c7358f3942f4c15ce0cc91779f0bd97bd8e101e9` | `20ae80ba6dad21cf164a8b8f2246fbfa166baa4c1ae6bb5dee37c2ea76c3a031` |
| Lieder | `e28605cbd189f5ec65be50580b8ba7c09c42632c` | `17fd60537143a77d62c9b242f90c4398883e86eb0f4be787ab57173db728ced5` |
| Lieder | `feebad74be79e42d642137af7cce88562fe6eb79` | `f9c49e5aedaa1096735c24bef29448d5f0d37df8c2e60d67967edb69ccd36bac` |
| StringQuartets | `1ba0b0174a121b7bf77f7980e311ae87133f3a6e` | `5907ac8ef56f13b85ddb94d7f2351fd540170baf581cecd0a41aeddc320a36f8` |
| StringQuartets | `2efcb6d04209b17f12d7c3d19ca55adde7965571` | `dcbc921cdbd42632a108abf15071cd3e880bd5abdf408f8e65b7351ced47383a` |
| StringQuartets | `36464dae23a77e3810650585f0d0b98ca21891c6` | `0f50ab1762e9de484fbd5cab1ce438f87667f150728c4217e2be6081622eb2ec` |
| StringQuartets | `4b8800b2b9c5ebf7dd42cc49fc8a8dbf61593f03` | `1721feb65dc4b022b26da1d6fae2b48b32913c29d5e562df1d45c4d78ee71eb5` |
| StringQuartets | `54840177a884ec85ff4c7f66a759a2675ffc99d5` | `1ae4e86e65b34591e95f8e0d5a043f365dc3c6c36bd0309b68cbd482f7432bfd` |
| StringQuartets | `9a00adf467cc782ba46c90fc62ba56546c407488` | `6536333f7a422ef3250c2ca46a2893afec3b19e1d7aad0874f1e6c6fe20ba694` |
| StringQuartets | `adbfb0022fa47a06d45b02ec88c1b92a96d62f4e` | `ce50734ec84a9e6733209f34b2daa5e043075c704bb6923bb931aac8404e1ccf` |
| StringQuartets | `b29a66236effedebb068fd21623db8b666ab8b12` | `fc4648ab7d4984eb7e36715b6040a5524843d2b0ebf3a1e68746cb6251772d4a` |
| StringQuartets | `cc5146119b5ae04aa40cf4a4ee33c036e5836db9` | `ad9f050271b3716a31386882bbe124e2a8035e2f074546baec58df7329535b57` |
| StringQuartets | `f3ab17305ff1c8e76761b880d5d97c6273bccae0` | `f6874b90cf15699b574b4e3b277ad570d3ef896e44fc2983d6a886ca2a76d891` |
| StringQuartets | `fb2258194aec741e278c2e5ff32283b86d75a78b` | `62c7aa74c11dd46ba59d909148a682099f7659c09b667d7eea8a6f25b2309254` |
| Orchestra | `26173137766b3a4adad656b2a10a8480a850383f` | `7948f53b171acc61007228d2fabf91fd3bf3ec10bf74c04202731fe1ac65ca1b` |
| Orchestra | `9243cf15445205dfeccd468ba8614ed547c1928a` | `644e8cc0c75454abf5dab18ef28166fadf566c53c7cd8426909350e8c80bd192` |
