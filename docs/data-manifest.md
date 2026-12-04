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
