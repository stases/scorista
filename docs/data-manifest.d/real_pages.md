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
