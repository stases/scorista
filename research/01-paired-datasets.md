# Paired image / symbolic-ground-truth datasets for OMR

Researched 2026-12-04. Every URL below was opened (or returned as a search result that I then cross-checked; see "Not verified" at the end). Where a fact could not be confirmed it says so. "Real" means the image is a real scan or photo of a physical or published page, not a render with simulated degradation.

## 1. Comparison table

REAL = real scans/photos with symbolic GT. Nothing I found is a real smartphone photo with verified symbolic GT (see section 4).

| Dataset | Image side | Level | Texture | Size | GT format | Positional alignment | License | Notes |
|---|---|---|---|---|---|---|---|---|
| PrIMuS | Synthetic (Verovio; Leipzig/Bravura/Gootville) | Staff (incipit) | Monophonic | 87,678 | MEI, semantic, agnostic, PlaineEasie | None | Not stated | Short single-staff incipits |
| Camera-PrIMuS | Synthetic + simulated "photo" distortion (GraphicsMagick) | Staff | Monophonic | same 87,678 | same | None | Not stated | Not real photos |
| GrandStaff | Synthetic (Verovio) | System | Pianoform | 53,882 | kern/ekern | None | HF card: MIT (underlying kern sources not verified) | 46,882 augmented train, 7,000 original test per SMT page |
| Camera GrandStaff | Synthetic + ImageMagick distortion | System | Pianoform | same scores | kern/ekern | None | HF `antoniorv6/camera_grandstaff` (card not opened) | Simulated photocopy |
| GrandStaff-LMX | Same as GrandStaff | System | Pianoform | 53,882 | LMX + MusicXML (+kern) | None | CC BY-SA (added files) | Release `grandstaff-lmx.2024-02-12.tar.gz` |
| FP-GrandStaff | Synthetic, 2970x2100 | Page | Pianoform | 688 pages | kern/ekern/bekern | None | Not stated | Built by concatenating GrandStaff systems; no HF dataset found |
| SMT Quartets | Synthetic + simulated old-ink/paper | System (~7 s excerpt) | String quartet | 38,051 | kern | None | Not stated | Haydn/Mozart/Beethoven |
| OLiMPiC synthetic | Synthetic (MuseScore) | System | Pianoform (Lieder piano part) | 17,945 (15,014/1,438/1,493) | LMX (+MusicXML) | None | CC BY-SA | 182 LMX tokens |
| **OLiMPiC scanned** | **REAL IMSLP flatbed scans** | System | Pianoform | dev+test (same systems as synthetic, 1,438 + 1,493) | LMX / MusicXML | **System bboxes** (manual) in `olimpic-1.0-sources-for-scanned` | CC BY-SA | Train is synthetic only |
| **OSSQ-OMR scanned** | **REAL IMSLP scans** (+ synthetic MuseScore) | System + staff | String quartet | 11,304 scanned / 13,240 synthetic systems; 93 scanned scores | LMXE, kern, ABC | YOLOv8-derived system/staff crops; layout manually matched | Not stated | ISMIR 2026 |
| **SMB (Sheet Music Benchmark)** | **REAL scans** (KernScores / public-domain) | Page + region | Mono, pianoform, quartet, other | 685 pages, 4,039 regions | kern, ekern | **Region bboxes** (% of page) | CC BY-NC 4.0, gated | Test-only |
| **Polish scores (PRAIG)** | **REAL historical scans** | Page | Pianoform | 117 (83/10/24) | ekern | None | Not stated; empty README | Used by SMT++ and Transcoda |
| **btrkeks/polish-scores** | REAL scans, resized 1485x1050 | Page | Pianoform | 112 | kern + MusicXML (curator's reading) | None | "other" | Eval only; unofficial derivative |
| **Legato Camera OpenScore Quartets** | **REAL IMSLP scans** (paired with MuseScore renders) | Page | String quartet | 252 | MusicXML | Page-level only | CC BY 4.0, gated | Not phone photos |
| **Legato Camera OpenScore Lieder** | **REAL IMSLP scans**, vocal staff whited out | Page | Piano part | 64 | MusicXML | Page-level only | CC BY 4.0 | Not phone photos |
| Legato 2 IMSLP Piano (32 pp), validation (130 pp) | REAL | Page | Piano/quartet | 32 / 130 | MusicXML | n/a | Release promised, no URL | Not available as far as verified |
| **MusiCorpus** | **REAL scans, mostly handwritten** (1700-1950) | Page + system | Mono to pianoform | 1,309 pages; 9,466 systems; ~881k symbols | MusicXML (page and system) + COCO symbol boxes, MuNG (OmniOMR part) | **Symbol boxes, layout boxes (page/system/staff/grandstaff/measure)** | CC BY-NC-SA 4.0 | Released Apr 2026 per OmniOMR page; LINDAT page not opened |
| 19MT-OMR | Real scans of 19th-c. theory book examples | Example | Mostly short examples | size not verified | kern | not verified | CC BY 4.0 (OSF), per secondary page | WoRMS 2022 |
| DoReMi | Synthetic (Dorico) | Page | Mixed | 6,432 pp | MusicXML, MEI, MIDI, XML | **Per-object bboxes + masks** | Not verified | MUSCIMA++/DeepScores-compatible |
| MSMD | Synthetic (LilyPond) | Page | Piano | 497 pieces; 344,742 notehead pairs | LilyPond, MuNG, MIDI (no MusicXML) | **Notehead boxes**, system corners | CC BY 4.0 (Zenodo) | Audio-sheet alignment dataset |
| zzsi/openscore | Synthetic (LilyPond) | Page | Lieder, quartets, orchestra | 14,129 / 455 / 329 transcribed pages | per-page MusicXML | Bar-number slice | CC BY-SA 4.0 | Quartet labels broken |
| btrkeks/verovio-synth-omr | Synthetic (Verovio) | Page | Mixed | 1,998 | kern + MusicXML | None | CC BY 4.0 | Eval only |
| PDMX-Synth (Legato) | Synthetic | Page | Mixed | ~214K images (abstract) / ~238K pairs (search snippet) | ABC | None | Not released as far as verified | Source PDMX is CC-BY, MusicXML only |
| Transcoda training set | Synthetic (Verovio + Augraphy) | Page (1-6 systems) | Mixed | 310,554 | kern | None | Not stated | Code on GitHub; data release not verified |

## 2. Notes per dataset

### PrIMuS and Camera-PrIMuS
- https://grfia.dlsi.ua.es/primus/ (opened). 87,678 RISM incipits, each one staff. Five files per incipit (PlaineEasie, image, MEI, semantic, agnostic). The ISMIR paper describes six; the page says five.
- Images: Verovio to SVG to PNG, three fonts. Camera-PrIMuS applies GraphicsMagick distortions "to simulate imperfections"; same incipits, images and encodings only. Downloads: `packages/primusCalvoRizoAppliedSciences2018.tgz`, `packages/CameraPrIMuS.tgz`.
- License not stated on the page. No alignment to symbol positions. The agnostic encoding does list vertical staff position per symbol, which matches your class design, but without pixel boxes.
- Quality: monophonic only, short, clean, single staff. Still the standard monophonic benchmark (a 2026 paper reports 99.3% pitch accuracy on it, https://arxiv.org/abs/2604.16446), so it is saturated and says little about real use.

### GrandStaff, Camera GrandStaff, Quartets (Sheet Music Transformer)
- https://grfia.dlsi.ua.es/sheet-music-transformer/ (opened), https://arxiv.org/html/2402.07596v2 (opened), HF https://huggingface.co/datasets/antoniorv6/grandstaff (opened; the dataset card is under PRAIG/grandstaff).
- GrandStaff: 53,882 system images of pianoform scores, kern. HF card: train 41.6k / val 4.62k / test 7.66k, MIT, ekern_1.0 transcriptions, empty README. Download: https://grfia.dlsi.ua.es/musicdocs/grandstaff.tgz. Training samples are augmentations of the encodings; the 7,000 test scores are original works from six composers in the Humdrum repository.
- Camera GrandStaff: same scores, ImageMagick distortion, "resemble low quality photocopies". Simulated, not real.
- Quartets: 38,051 seven-second single-system excerpts (kern), rendered with Verovio, distorted with simulated old ink and paper textures. Download link on the page is relative (`Quartets_dataset.tgz`). Page statement of splits is internally unclear.
- Kern requires explicit accidentals; the paper itself notes that metrics can unfairly penalise correct output.
- Page states no license for the tarballs.

### GrandStaff-LMX and OLiMPiC (UFAL)
- Paper https://arxiv.org/html/2403.13763v1 (opened), repo https://github.com/ufal/olimpic-icdar24 (opened), releases https://github.com/ufal/olimpic-icdar24/releases (opened; asset lists failed to load), data https://hdl.handle.net/11234/1-5419 (redirects to LINDAT, which then failed to load; so size and file list there are unverified).
- OLiMPiC is built from OpenScore Lieder (piano parts), converted with MuseScore 3.6.2, cut into systems. Synthetic: 17,945 systems (train 15,014; dev 1,438; test 1,493), 182 LMX tokens. Scanned: dev/test only, real IMSLP scans pulled with `pdfimages`; same systems as the synthetic dev/test. The paper text says 200 scores annotated; the table extraction was garbled, so treat the per-split score count as unverified.
- Alignment: authors manually annotated system bounding boxes on the IMSLP scans; they are in release asset `olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz` (source PDFs plus boxes).
- License: CC BY-SA for both datasets and for the GrandStaff-LMX added files; code MIT. ShareAlike matters if you ship a model trained on it; I have not checked how that applies.
- Known problems (from the paper): ~60 scores dropped during scan processing (inverted, rotated, layered images); ~52 + 9 scores excluded; LMX drops about 4% of MusicXML nodes; implicit triplets and cross-measure slurs are problematic; the scanned set is flatbed with little lighting unevenness or 3D deformation, so it does not represent phone photos. The SMB paper criticises OLiMPiC for limited repertoire and size.
- The README says the repo is outdated; current work is https://github.com/OmniOMR/zeus (opened) and https://github.com/OMR-Research/lmx (named there, not opened).

### FP-GrandStaff
- https://arxiv.org/html/2405.12105v2 (opened). 688 pages (60/20/20), 2970x2100, average 5 systems per page, kern/ekern/bekern. Synthetic concatenation of GrandStaff systems. Stated location: https://github.com/antoniorv6/SMT-plusplus (named in the paper, not opened by me). No HF dataset page found; HF only shows model `PRAIG/smt-fp-grandstaff` (seen in search results). No license stated.
- Same paper's fine-tuning stage uses "real music score pages" of the target corpus, but the version I read gave no counts or source.

### Polish scores
- https://huggingface.co/datasets/PRAIG/polish-scores (opened): 117 rows (83/10/24), 113 MB, images up to ~1.48k px wide, ekern transcriptions, empty README, no license.
- Derivative https://huggingface.co/datasets/btrkeks/polish-scores (opened): 112 pages, kern plus MusicXML, resized to 1485x1050, "evaluation only", labels reflect the curator's reading, license "other". Real degradation (ageing, ink bleed, handwritten annotations).
- Transcoda (https://arxiv.org/html/2605.10835, opened) uses 102 of 117 files after filtering as its only real-scan eval and also for model selection; SMT++ scores 80.16% OMR-NED there versus 63.97% for Transcoda (abstract, https://arxiv.org/abs/2605.10835). So this set is hard and tiny.
- I could not find the original paper describing how Polish scores were collected or transcribed; provenance is unverified.

### SMB, Sheet Music Benchmark
- Paper https://arxiv.org/html/2506.10488v2 (opened), page https://grfia.dlsi.ua.es/smb/ (opened), data https://huggingface.co/datasets/PRAIG/SMB (opened). ISMIR 2025.
- 685 pages, 4,039 regions (monophony 115 pp / 972; pianoform 469 / 2,686; quartet 79 / 304; other 22 / 77). Scans of public-domain sheet music taken from KernScores where available; ground truth is KernScores kern, linked to scans by experts, normalised to kern/ekern with kernpy. Bounding boxes per staff/system, plus page texture tags and diplomatic line-break marks.
- HF: gated, cc-by-nc-4.0, ~748 MB parquet, only a `test` split visible; `regions` hold `bbox` (percent of image), `raw`, `kern`, `ekern`. The paper recommends SMB as a test set; no official splits (baseline uses 5-fold CV).
- Limits: most samples are single-staff single-voice; quartet pages are few; some annotations needed manual repair. Noncommercial license is a restriction for anything beyond internal evaluation. Most scans are reportedly engraved scans, not phone photos (the paper does not describe capture method; unverified).
- Of everything I found this is the best page-level real-scan benchmark with symbolic GT and per-region boxes.

### OSSQ-OMR (2026)
- https://arxiv.org/html/2608.10978 (opened), repo https://github.com/MALerLab/string-quartet-omr-benchmark (stated in paper, not opened). ISMIR 2026.
- 24,544 system images (13,240 synthetic MuseScore, 11,304 scanned IMSLP), 98,172 staff images, 116 synthetic / 93 scanned scores (full scores, part-books, manuscripts). GT in LMXE, kern, ABC. Segmentation by a three-stage YOLOv8 pipeline (systems, staff height, staves). More than 100 hours of manual re-editing of MuseScore files to match scan layout.
- No measure-level annotation. Best scanned OMR-NED 5.9%. About 5% of system samples lost for kern, ~21% for ABC due to conversion errors. Dataset license not stated.
- Only string quartets, so it is low in diversity for your use but is the largest real-scan system-level set with symbolic GT that I found.

### Legato "Camera" sets, Legato 2
- Legato https://arxiv.org/abs/2506.19065 (opened; ICLR 2026). Eval data on HF: https://huggingface.co/datasets/guangyangmusic/OpenScore-StringQuartets (252 pages) and https://huggingface.co/datasets/guangyangmusic/OpenScore-Lieder (64 pages), both opened. Each row has `image_imslp` (real IMSLP scan) and `image_mscore` (MuseScore render of the same MusicXML), plus the MusicXML string. CC BY 4.0 (underlying OpenScore is CC0); quartets are gated. Lieder variant masks the vocal staff.
- "Camera" here means IMSLP scans, not phone photos (Legato 2, https://arxiv.org/html/2607.05769, describes them as scans/photocopies; opened).
- Legato 2 adds an IMSLP Piano set (32 pp), a 130-page validation set and a 1,024-page YOLO layout set; the authors "will release" data on publication, no URL (not verified).
- The "PDMX-Synth" training set (rendered PDMX with ABC): >214K images per the abstract; ~238K pairs per a search snippet, which I did not confirm in full text.

### MusiCorpus (2026)
- https://arxiv.org/abs/2605.18436 and https://arxiv.org/html/2605.18436v1 (opened). Hosting stated in paper: http://hdl.handle.net/20.500.12800/1-6147 (LINDAT; page failed to load, not verified). The OmniOMR page (https://ufal.mff.cuni.cz/grants/omniomr, opened) reports Scientific Data acceptance on 2026-11-24.
- 1,309 pages (784/206/319): 1,209 Dolores (Catalan archives, 1700-1950, mostly handwritten) + 100 OmniOMR (Moravian Library). 9,466 systems, ~881,392 symbol annotations, ~379,396 notes. MusicXML at page and system level, COCO symbol boxes (SMuFL class names), MuNG graphs and masks for OmniOMR, layout files (page, system, staff, grandstaff, measure). Complexity tags: monophonic, homophonic, polyphonic, pianoform.
- License CC BY-NC-SA 4.0, with each contributing institution's own LICENCE.txt. Dolores annotations trade symbol accuracy for scale; directives, lyrics, expression marks are not annotated; some transcriptions contain editorial changes; 16 OmniOMR pages needed MusicXML/MuNG fix. YOLOv12 baseline reported (e.g. noteheadBlack mAP@50 0.99 OmniOMR, 0.87 Dolores; clefs weaker).
- Handwriting-heavy, so mostly relevant to your stretch goal. Pitch/staff-position labels are not annotated per symbol; you derive them from boxes and staves.
- Companion: https://arxiv.org/abs/2606.09479 (ICDAR 2026, opened abstract): baseline on real manuscripts with complex piano notation, MuNG annotations, Smashcima synthetic data helps; dataset release not stated on the abstract page.

### DoReMi
- https://arxiv.org/abs/2107.07786 and https://elonashatri.github.io/doremi-dataset.html (the latter returned 404 in my fetch; figure of 6,432 images came from search results and https://www.aim.qmul.ac.uk/?p=1025, opened). Download: https://github.com/steinbergmedia/DoReMi (stated on the QMUL page, not opened).
- Dorico-rendered pages, PNG (binary/colour), MusicXML, MEI, MIDI, XML with per-object boxes. Designed to harmonise with MUSCIMA++ and DeepScores; paper reports 64% mAP trained on half the data. License and class count not verified.
- Pre-made boxes plus MusicXML make it the only synthetic page-level set I found that matches a detector-plus-rules design out of the box. Layout is Dorico-style only.

### MSMD
- https://zenodo.org/record/2597505 (opened; v1.1, 9.6 GB, CC BY 4.0), https://raw.githubusercontent.com/CPJKU/msmd/master/README.md (opened).
- 497 pieces (the paper abstract says 479), LilyPond-engraved page PNGs, LilyPond source, MuNG with notehead boxes linked to MIDI events (344,742 pairs), system corners as .npy. No MusicXML. Some pieces removed in 2019 for Da Capo alignment errors. A derived 1.9 GB version for score following is at https://zenodo.org/records/4745838 (opened; CC BY 4.0).
- Single engraver style (LilyPond), classical piano only.

### Open-score-derived and PDMX-based synthetic sets
- https://huggingface.co/datasets/zzsi/openscore (opened): LilyPond 2.24 renders with per-page MusicXML, CC BY-SA 4.0. The README itself says do not train on the quartets portion (3,746 of 6,410 pages have empty labels); lieder 2.1% empty; slurs/hairpins across pages may be missing.
- https://huggingface.co/datasets/btrkeks/verovio-synth-omr (opened): 1,998 pages, kern + MusicXML, CC BY 4.0, eval-only.
- PDMX: https://arxiv.org/abs/2409.10831 (via search result; not opened) and Zenodo records listed in search. 254,077 MusicXML files scraped from MuseScore, CC-BY with a flagged `license_conflict` column affecting 31,221 songs (use `no_license_conflict`, 222,856 songs). No images; this is a source for rendering your own pairs.
- Transcoda training set (https://arxiv.org/html/2605.10835, opened): 310,554 synthetic pages from PDMX (174,345 normalised files), GrandStaff, OpenScore, MuseTrainer. Code https://github.com/btrkeks/transcoda; I did not verify that the data itself is released.

### Other items found
- 19MT-OMR (WoRMS 2022): 19th-century German music-theory examples, kern, OSF https://osf.io/qm9z5 (CC BY 4.0 per search summary); sizes not verified. Source page https://napulen.github.io/publication/mossetal (opened, no details).
- SEILS (https://github.com/SEILSdataset/SEILSdataset, opened): 30 madrigals, scans of a 1582 print, but white mensural notation, so out of scope.
- DeepScores V2 (255,385 images, XML boxes), MUSCIMA++, CVC-MUSCIMA (1,000 handwritten scans), AudioLabs measure boxes, OpenScore corpora, MScoreLib: listed in https://github.com/apacha/OMR-Datasets (opened); I did not open the individual sites. They give boxes/graphs but not end-to-end MusicXML pairs. Cecilia (https://arxiv.org/abs/2611.27465, opened) says it will release expert MusicXML for CVC-MUSCIMA; no URL.
- Community "benchmarks" claiming phone photos: treat as weak evidence.
  - OMR-NorthStar v0.1 (https://github.com/gregoreesmaa/omr-northstar, opened): 125 pages, 31 "phone photo" pages, but the repo says scans and photos are pilot degradations derived from renders, not independently captured; 46 MusicXML files for 125 pages, GT provenance not stated; single maintainer.
  - PaperClef 12-score (https://github.com/poirot1226/paperclef-omr-benchmark, opened): phone photos are degraded versions of the authors' own renders; self-reported by a vendor.
  - Sheetly (https://www.trysheetly.com/compare/omr-benchmark, opened): photos are simulated; vendor-authored.

## 3. What is missing
- No dataset I could verify pairs real smartphone photos (perspective, glare, curl, uneven light) with symbolic ground truth. "Camera" in Camera-PrIMuS / Camera GrandStaff is simulated; "Camera" in Legato is IMSLP scans.
- No public dataset gives per-symbol boxes with staff-position labels over real printed scans. Box-level real-scan data exists only in MusiCorpus (mostly handwritten) and SMB (staff/system boxes only). Your detector classes (symbol type + staff line/space) would be derived by you.
- Real-scan evaluation sets with symbolic GT are small: SMB 685 pp, Polish ~112-117, Legato 252+64 pp, OLiMPiC scanned ~2.9k systems, OSSQ scanned 11.3k systems.

## 4. Recommendation (my judgement, based on the above)

### For training
1. Generate your own paired data. Existing image-to-sequence sets (PrIMuS, GrandStaff, OLiMPiC, Legato) have no symbol boxes, and your detector needs them. Render MusicXML from PDMX (about 223k files with no license conflict) plus OpenScore Lieder/Quartets with Verovio and LilyPond/MuseScore, and take symbol boxes and staff line/space from the rendering (SVG or MEI/Verovio element positions) rather than from a detector. This is a build task, not a download; I did not test the extraction.
2. Add heavy degradation for scans and photos (perspective, shadows, blur, JPEG, paper texture; Augraphy as in Transcoda). Camera-PrIMuS/Camera GrandStaff show the recipe but are weak simulations.
3. Use DoReMi for pre-existing boxes and MusicXML; MusiCorpus (NC license) only if you accept a non-commercial licence, and mainly for the handwritten stretch goal.
4. Use PrIMuS, GrandStaff, OLiMPiC-synthetic, Transcoda-style pages as extra pretraining or for an end-to-end baseline. Watch licences: OLiMPiC is CC BY-SA, MusiCorpus CC BY-NC-SA, SMB CC BY-NC, several sets state none.
5. Avoid zzsi/openscore quartets labels and be careful with OLiMPiC scanned train, which does not exist (train is synthetic only).

### For evaluation (keep out of training)
1. SMB (real scans, page and region boxes, kern; gated, non-commercial; test only).
2. OLiMPiC scanned dev/test (system level, bboxes, LMX/MusicXML).
3. OSSQ-OMR scanned split (system/staff level, quartets; check licence before use).
4. Legato Camera Quartets/Lieder (MusicXML, page level) and Polish scores (small, hard, label quality uncertain).
5. Build a small phone-photo test set yourself: photograph pages from OpenScore or SMB-covered pieces under realistic conditions, with MusicXML from the matched source. This is the only way to measure your actual use case because no verified public set exists.
6. Use OMR-NED (musicdiff-based, introduced with SMB) so your numbers are comparable.

## 5. Not verified
- Licence: PrIMuS, GrandStaff tarballs, Quartets, FP-GrandStaff, Polish scores (PRAIG), DoReMi, OSSQ-OMR dataset, 19MT-OMR (only via search summary).
- LINDAT pages for OLiMPiC and MusiCorpus failed to load (socket hang up, two attempts each); sizes and file lists from there are unconfirmed.
- OLiMPiC scanned per-split score counts; OSSQ GitHub repo contents; DoReMi GitHub contents and class count; the SMT++ repository; PDMX paper (via search results only); 19MT-OMR size.
- Whether Legato 2 and Mayer et al. data are or will be released.
- Camera GrandStaff HF dataset card (only seen via search).
