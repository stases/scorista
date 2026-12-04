# Symbolic score corpora and real-scan sources for an OMR system

Research date: 2026-12-04. Every URL below was opened in this session unless marked "not opened". Counts I computed myself from downloaded files are marked (measured). Nothing here is legal advice; licence statements are what the sources say, not a clearance.

## 1. Comparison table

Legend for "Render + ship models": whether the licence, as stated, lets you render images and train and commercially deploy a model. "Redistribute renders" means publishing the rendered image dataset.

| Corpus | Size (verified) | Format | Mix / complexity | Licence as stated | Render + ship models | Redistribute renders | URL |
|---|---|---|---|---|---|---|---|
| PDMX (v9, 2025-06-01) | 254,077 scores; 222,856 in `no_license_conflict`; 102,635 deduplicated; 77,354 both (measured) | MusicXML (.mxl), PDF, MIDI, JSON MusicRender | Crowd-sourced MuseScore uploads; >50% solo, >90% under 5 tracks; classical+folk dominate, 67% untagged genre; quality uneven, only 14,182 rated | Dataset CC BY 4.0; items selected because uploader marked Public Domain Mark (210,364) or CC0 (43,713) (measured) | Probably yes for the `no_license_conflict` subset (see 2.1); my inference, not a clearance | Attribution needed; same caveats | https://zenodo.org/records/15571083 |
| PDMX-Synth (LEGATO) | 238,386 image-ABC pairs | images + ABC | Rendered from PDMX with MuseScore 3.6.2 and abcm2ps | Says "we release"; licence not stated on page I read | Unverified | Unverified | https://arxiv.org/html/2506.19065v1 |
| MetaScore | 963K scores, 6.1 GB, ZIPs by letter | Score format inside ZIPs not stated | MuseScore forum scrape with tags; breadth far beyond public domain | CC BY 4.0 on the record, but nothing says the 963K scores are public domain | Do not rely on it; rights in the underlying scores are unverified | No | https://zenodo.org/records/17290490 |
| Xmader/musescore-dataset | Count unverified | Metadata + IPFS refs of musescore.com scores | Unofficial dump of musescore.com | GitHub returns HTTP 451; Muse Group asked for removal (secondary report) | No | No | https://www.github.com/Xmader/musescore-dataset (HTTP 451) |
| OpenScore Lieder | 1,454 scores / 143 composers (corpus.yaml); 1,462 entries in scores.yaml; 1,352 `.mscx` in the repo tree (measured) | MuseScore .mscx, convertible to MusicXML/PDF | Voice+piano, 19th c., professionally proofread; moderately complex | CC0 | Yes | Yes | https://github.com/OpenScore/Lieder |
| OpenScore String Quartets | 698 scores / 63 composers (corpus.yaml); 197 rows in scores.tsv; 122 `.mscx` in repo tree (measured) | .mscx | 4 staves, multi-part, classical/romantic | CC0 | Yes | Yes | https://github.com/OpenScore/StringQuartets |
| OpenScore Orchestra (Hauptstimme repo) | about 100 movements | .mscz, .mxl, .krn, CSVs | Full orchestral; Beethoven 37 and Bach B minor Mass 27 movements | Scores CC0, annotations CC BY-SA, code MIT | Yes (scores) | Yes (scores) | https://github.com/MarkGotham/Hauptstimme |
| Mutopia Project | 2,124 pieces (site home page) | LilyPond .ly, PDF, MIDI | Guitar 395, harpsichord 183, cello 107 among instruments shown; piano, voice and organ also present; baroque to romantic; site newest item seen was 2019 | Per piece: Public Domain, CC BY, or CC BY-SA | Yes for PD/CC BY; CC BY-SA needs review | PD and CC BY yes; CC BY-SA share-alike | https://www.mutopiaproject.org/ , https://www.mutopiaproject.org/legal.html |
| KernScores / humdrum-data | humdrum-data: 26,490 files, 18.4M notes, about 388 MB. KernScores homepage claimed 108,703 files per a search snippet (site not reachable from here, unverified) | **kern (Humdrum) | Bach chorales (370), Beethoven/Mozart/Haydn sonatas, Essen folk, Joplin, Chopin, Josquin, Polish music, etc. | Mixed; no blanket licence. Each directory has `.info` pointing to the source repo licence; files carry YEC/YEM records | Per collection; must check | Per collection | https://github.com/humdrum-tools/humdrum-data |
| Josquin Research Project scores | 22 composer dirs, count not stated | **kern | Renaissance vocal, white mensural-style repertoire encoded in modern notation | CC BY-NC 4.0 (LICENSE.txt, measured by download) | No (non-commercial) | No | https://github.com/josquin-research-project/jrp-scores |
| CPDL | over 27,800 scores (Wikipedia, as of 2017-12-01, stale) | PDF, Finale, Sibelius, NWC, LilyPond, MIDI; MusicXML not listed | Choral, Renaissance/Baroque | Default licence derived from GPL; per-editor licences | Unclear; check per file | No (GPL-style terms) | https://en.wikipedia.org/wiki/Choral_Public_Domain_Library (cpdl.org itself returned 403) |
| Wikifonia remnants: EWLD / OpenEWLD | EWLD "more than 5,000" scores; OpenEWLD about 502 MusicXML files (measured from repo tree) | MusicXML, SQLite | Lead sheets (melody, chords, lyrics) | EWLD: restricted, non-commercial statement required. OpenEWLD: claims PD-only content; code MIT. Wikifonia itself closed 2013-12-25 (Wikipedia) | OpenEWLD plausible; EWLD no | OpenEWLD per its claim | https://github.com/00sapo/OpenEWLD , https://zenodo.org/records/1476555 , https://en.wikipedia.org/wiki/Wikifonia |
| WikiMusicText | 1,010 lead sheets | ABC | From Wikifonia | CC BY-NC 4.0 | No | No | https://huggingface.co/datasets/sander-wood/wikimusictext |
| music21 corpus | Count not stated on the page I read; many composers incl. Bach, Beethoven, Josquin, Essen, Nottingham, Joplin | MusicXML, Humdrum, ABC, RomanText | Mixed | Per-file; I could not read the licence page | Check per file | Check | https://www.music21.org/music21docs/about/referenceCorpus.html ; code is BSD-3 per GitHub API |
| When-in-Rome | about 2,000 analyses of 1,500 distinct works | .mxl scores + RomanText | Quartets, piano sonatas, chorales, Lieder samples, etc. | New content CC BY-SA 4.0; converted sets keep original licences | Per sub-corpus | Per sub-corpus | https://github.com/MarkGotham/When-in-Rome |
| DCML Annotated Piano Corpus (Zenodo) | 264 scores, 9 composers | MuseScore .mscx + TSV | Romantic piano, harmonic labels | CC BY-NC-SA 4.0 | No | No | https://zenodo.org/records/8329516 |
| DCML ABC (Beethoven quartets) | 70 movements, 16 quartets | .mscx | String quartet | CC BY-NC-SA 4.0 | No | No | https://github.com/DCMLab/ABC |
| DCML meta-repo | 12 corpora listed; counts and licences not on page | .mscx | | Check each | | | https://github.com/DCMLab/dcml_corpora |
| ASAP / (n)ASAP | 222 scores (table) / 236 distinct per text; 1,067 MIDI performances | MusicXML, MIDI, annotations; no score images | Piano, 16 composers | CC BY-NC-SA 4.0 | No | No | https://github.com/fosfrancesco/asap-dataset , https://raw.githubusercontent.com/CPJKU/asap-dataset/main/README.md |
| MAESTRO v3 | 1,276 performances, 198.7 h; no scores | audio + MIDI | Piano performance | CC BY-NC-SA 4.0 | Not useful (no notation) | | https://magenta.tensorflow.org/datasets/maestro |
| PianoCoRe (2026) | 250,046 performances of 5,625 pieces; 1,591 scores note-aligned | MIDI + alignments | Piano MIDI; no scans mentioned | Not read | Not useful for engraving | | https://arxiv.org/abs/2605.06627 |
| The Session | tunes.json: 55,884 settings, 23,209 distinct tunes (measured) | ABC inside JSON | Irish/folk melodies, single staff | LICENSE.md: share and adapt, commercial OK, but forbids any processing "with Large Language Models" | Likely OK for a non-LLM detector, but the clause is broad; ask the maintainer | Same clause | https://www.github.com/adactio/TheSession-data (licence read from raw LICENSE.md) |
| IrishMAN (HF) | 216,284 tunes | ABC | Session + abcnotation.com | MIT label but "research use only, not commercial" in the card | No | No | https://huggingface.co/datasets/sander-wood/irishman |
| abcnotation.com tune collections | Not verified (503) | ABC | Mixed folk | Per collection | Check | Check | https://abcnotation.com/tunes (503) |
| Lakh MIDI (LMD-full) | 176,581 MIDI files | MIDI | Pop/rock/other, many copyrighted works | CC BY 4.0 on the compilation; known copyrighted content | No, plus MIDI is a poor engraving source (2.9) | No | https://colinraffel.com/projects/lmd/ |
| zzsi/openscore (HF) | 37,274 rows; Lieder 1,424 train scores, 14,129 train pages | LilyPond-rendered SVG pages + per-page MusicXML | OpenScore Lieder, Quartets, Orchestra | CC BY-SA 4.0 | Yes (derivative of CC0 sources) | Yes, share-alike | https://huggingface.co/datasets/zzsi/openscore |
| verovio-synth-omr (HF) | 1,998 clean pages | image + **kern | PDMX, Musetrainer, GrandStaff, OpenScore | CC BY 4.0 on card; sources keep their licences | Benchmark only | | https://huggingface.co/datasets/btrkeks/verovio-synth-omr |
| MSMD (Mutopia, LilyPond) | 497 pieces | PDF pages, MuNG XML with notehead boxes, audio | Mutopia classical, with notehead bounding boxes | LICENSE file exists, terms not shown | Check | Check | https://github.com/CPJKU/msmd |

## 2. Notes per corpus

### 2.1 PDMX and the MuseScore scrapes

- **PDMX.** Zenodo v9 (2025-06-01) lists the record as CC BY 4.0 and 14.4 GB total (pdf.tar.gz 9.6 GB, mxl 1.9 GB, data 2.2 GB, PDMX.csv 225 MB). The first version was published 2024-09-15 and the arXiv paper says "over 250K" (254,077). Sources: https://zenodo.org/records/15571083 , https://zenodo.org/records/13763756 , https://arxiv.org/html/2409.10831v2 , https://github.com/pnlong/PDMX .
- **Licence inconsistency.** The paper contradicts itself: Table I says CC-0/Public Domain, the introduction says CC-BY. The Zenodo record also says that the public MuseScore page and the metadata inside the files disagree for 31,221 songs (12.29%). The authors followed the website and flagged these in `license_conflict`; they recommend the `no_license_conflict` subset (222,856 songs).
- **Measured on PDMX.csv v9** (downloaded and parsed): 254,077 rows; licence field is `publicdomain` 210,364 and `cc-zero` 43,713; `license_conflict` True 31,221; deduplicated 102,635; deduplicated AND no conflict 77,354; of those 77,354, `is_original` is False for 70,437 (91%), i.e. most are uploader arrangements or transcriptions of other people's tunes, not original compositions. `is_original` False means "public domain" depends on the uploader's claim being right about the underlying work. Genre field in that 77,354: 34,402 untagged, 31,540 classical, 4,462 folk, 268 jazz. Median 33 bars and 299 notes per score. 54,034 of 77,354 uploads come from a MuseScore Pro account. I could not compute a piano share (the `tracks` column does not hold instrument names in a form I could parse) and the paper does not report one.
- **Commercial use.** The paper's authors describe it as commercially usable (a search summary of the paper; I did not locate the sentence). The Zenodo page itself says nothing about commercial use. The risk is the uploader-claim problem above, not the dataset licence. For training a detector on rendered images, the practical exposure is small if you use only `no_license_conflict`, but I cannot clear it; redistribution of renders is the riskier act.
- **Follow-ups.** No separate PDMX 2.0 found as of 2026-12-04; the latest is Zenodo v9. Derived works: MetaScore (963K, CC BY 4.0 label, same group, 2025-10-08), PDMX-Synth in LEGATO (238,386 image-ABC pairs), and the Transcoda benchmark uses PDMX among its sources (https://huggingface.co/datasets/btrkeks/verovio-synth-omr).
- **MuseScore.com scrapes.** The Xmader dataset repo is unreachable (HTTP 451 Unavailable For Legal Reasons) and a secondary report says Muse Group asked the author to remove it but did not file a formal DMCA notice (https://www.github.com/Xmader/musescore-dataset ; the search summary cited https://www.linuxadictos.com/en/muse-group-wants-to-close-the-musescore-downloader-project%27s-github-repository.html , which redirected and which I did not read in full). MuseScore.com Terms of Service returned 403, so I could not verify its scraping clause. Treat musescore.com scrapes as unusable for a product. MetaScore's 963K scores are not selected for public-domain status as far as I could tell; I could not verify what rights cover them.

### 2.2 OpenScore

- **Lieder and Quartets are CC0** and transcribed from IMSLP editions by volunteers with proofreading. READMEs: https://github.com/OpenScore/Lieder , https://github.com/OpenScore/StringQuartets . The Lieder README mentions MuseScore, not IMSLP, but the metadata does the pairing (see 3.2).
- **Count mismatch.** corpus.yaml says 1,454 Lieder and 698 quartet scores, but the repo tree has 1,352 and 122 `.mscx` files respectively (measured via the GitHub tree API). The quartet number likely counts movements. Count after you clone.
- **Orchestra**: about 100 movements, bundled with Gotham's Hauptstimme annotations; copied from "clearly identified and unequivocally public source editions on IMSLP" (README). Separate verification of the MuseScore.com orchestra set: not found.
- **Status**: StringQuartets repo had a push on 2026-12-04, so the corpora are alive (GitHub API).

### 2.3 Mutopia
2,124 pieces; LilyPond sources are the real value because LilyPond output carries the notehead positions (MSMD builds boxes from it). Licences vary by piece, CC BY-SA means adaptations must be share-alike. Whether a rendered training image is an "adaptation" is unsettled; avoid CC BY-SA pieces if you want zero doubt. The git repo (https://github.com/MutopiaProject/MutopiaProject) is cloneable; its piece count was not shown. The newest news items I saw were dated 2019, so expect little growth.

### 2.4 Humdrum / KernScores / JRP
humdrum-data has 26,490 files and builds named collections (Bach chorales 370, sonatas, Essen, Joplin, JRP, Chopin). No blanket licence; per-repo. JRP is CC BY-NC 4.0, so it is out for a commercial product. kernscores.stanford.edu and kern.humdrum.org were unreachable (timeouts; kern.humdrum.org served a maintenance page from another institute), so the 108,703-file figure is unverified. KernScores also hosts public-domain scans of some pieces; the SMB benchmark paper says so (see 3.3).

### 2.5 CPDL, Wikifonia, abc
- CPDL: page blocked (403). Wikipedia says over 27,800 scores as of 2017 and a GPL-derived default licence. No MusicXML-based research corpus found. Low priority: mostly PDF/Finale/Sibelius, GPL-style terms.
- Wikifonia closed 2013-12-25 for copyright-licence reasons; PDMX authors say it has no clear licensing, which is why they avoided it. OpenEWLD (about 502 MusicXML files by my count) is the only redistributable piece, and its public-domain claim is the maintainer's.
- The Session: 23,209 distinct tunes in 55,884 settings (measured). Licence is permissive except for a clause banning processing with large language models; ambiguous for a CNN detector. IrishMAN and WikiMusicText are research-only labels.

### 2.6 DCML, When-in-Rome, ASAP, music21, MAESTRO
DCML and ASAP are CC BY-NC-SA, so use them for evaluation or research only. When-in-Rome re-hosts many of them (converted scores keep the original licence). MAESTRO is audio+MIDI only and has no score; ASAP aligns MusicXML scores to MAESTRO recordings and ships no images. "Symphonies" as a distinct corpus: not found; I have no source for it.

### 2.7 Lakh and MIDI-derived scores
LMD-full is 176,581 MIDI files, CC BY 4.0 on the compilation but with known copyrighted music; "no attempt was made to remove invalid MIDI files". Why it is weak for engraving (my reasoning, not from a source): MIDI has no voices, beams, stem direction, enharmonic spelling, clef/key choices, slurs or articulations, so an auto-quantised conversion produces unidiomatic notation and your detector learns the wrong layout statistics. The PDMX paper makes the same point that MIDI-only datasets lack notation.

### 2.8 Other 2024-2026 sets worth knowing
- zzsi/openscore (HF): rendered with LilyPond 2.24 + Emmentaler. Known bug: about 58% of quartet pages have empty `musicxml`; the card says not to train on that portion.
- MusiCorpus (arXiv 2605.18436, 2026-05-18): 1,309 historical, mostly handwritten pages with MusicXML and symbol annotations; no download link given; under review at Scientific Data.
- Mayer et al. (arXiv 2606.09479): states no public dataset of real musical manuscripts exists; their real set is 159 piano systems from the Moravian Library; not released as of the text I read.
- Sheet Music Benchmark (arXiv 2506.10488): 685 pages with **kern, scans from KernScores; HF `PRAIG/SMB`; licence not stated on the page I read.

## 3. Real scans

### 3.1 IMSLP rules (verified)
- IMSLP now has 264,260 works, 896,322 scores and 16.09M pages (main page, opened 2026-12-04).
- robots.txt (fetched 2026-12-04): `Crawl-delay: 2`; disallows `/wiki/Special:` (this includes `Special:ImagefromIndex`, the file download handler, listed explicitly), `/wiki/File:`, `/images/`, `/index.php`. So automated bulk fetching of the scan files is something the site tells crawlers not to do. The MediaWiki API at `/api.php` answered a search query and is not disallowed; I did not read any policy on API volume.
- `IMSLP:Terms_of_Use` exists but has no text. The General Disclaimer and FAQ say each file is public domain or released under a licence, with Canada (Petrucci), EU and Asia items hosted on separate sites with their own rules. A forum thread asking about bulk download has no staff answer. Conclusion: no explicit bulk-download permission; scans are per-file licensed, so do not redistribute scans without checking each file's licence. For internal evaluation, rate-limit and contact IMSLP first.
- Sources: https://imslp.org/robots.txt , https://imslp.org/wiki/Main_Page , https://imslp.org/wiki/IMSLP:FAQ , https://imslp.org/wiki/IMSLP:General_disclaimer , https://imslp.org/wiki/IMSLP:Terms_of_Use , https://forums.imslp.eu/viewtopic.php?p=47026 .

### 3.2 OpenScore to IMSLP edition pairing (verified)
Yes, with edition-level precision. In OpenScore Lieder `data/scores.yaml`, 1,462 of 1,462 entries carry `imslp: '#NNNNNN'` (576 distinct IDs, because songs from one volume share a file) and in StringQuartets `data/scores.tsv`, 197 of 197 rows carry an `imslp` column. I resolved one: `#04771` leads to https://imslp.org/wiki/Special:ReverseLookup/4771 which redirects to the Große Fuge, Op.133 work page anchored at `IMSLP04771`, i.e. a specific file. So these IDs name a specific scanned file, not just a work. Two papers confirm the use: OLiMPiC says each OpenScore score references its original IMSLP document and that, because OpenScore follows the source layout (measures per system, systems per page), the scan and transcription share layout (https://arxiv.org/html/2403.13763v1).

### 3.3 Existing paired datasets
| Dataset | What | Release | Licence | Notes |
|---|---|---|---|---|
| OLiMPiC (Lieder, piano parts) | Dev 1,438 and test 1,493 systems, synthetic + real IMSLP scans; train 15,014 synthetic | http://hdl.handle.net/11234/1-5419 | CC BY-SA | Not verified that the real-scan images ship in the archive; paper says it does for dev/test. System level, LMX targets. About 60 scores skipped due to bad PDFs. |
| OSSQ-OMR (string quartets) | 116 scores, 24,544 system and 98,172 staff images; 93 full-score scans hand-aligned (more than 100 h), 17 part-books, 6 manuscripts | https://github.com/MALerLab/string-quartet-omr-benchmark (URL from paper footnote; I did not open the repo) | Paper CC BY 4.0; image licence not addressed | arXiv 2608.10978 (Aug 2026): https://arxiv.org/html/2608.10978 . Corrected MuseScore sources released as git commits on top of OpenScore. System/staff level, not measure. |
| OpenScore-StringQuartets (HF, guangyangmusic) | 252 page examples: IMSLP scan + MuseScore render + MusicXML | https://huggingface.co/datasets/guangyangmusic/OpenScore-StringQuartets | CC BY 4.0, source CC0; gated | Splits not documented; second repo ID mismatch noted on page. |
| LEGATO eval sets | 32 IMSLP piano scans hand-annotated; quartet 252 pages; Lieder 64 pages | https://arxiv.org/html/2506.19065v1 | not stated | |
| SMB | 685 pages, KernScores scans + **kern | huggingface.co/datasets/PRAIG/SMB (from paper) | not stated | https://arxiv.org/html/2506.10488v2 ; scans from KernScores, not IMSLP. |
| Measure-alignment IMSLP work | ISMIR 2019 measure alignment (audio/score/image) and Meuleman TU Delft 2021 thesis with manual measure mapping | Dataset links not found | Unverified | https://archives.ismir.net/ismir2019/paper/000014.pdf (PDF unreadable via fetch), https://repository.tudelft.nl/record/uuid:a26d8b8b-bcb7-4606-a8e3-5ec1cae7e03e . Search summary only; whether either releases data is unverified. |

I found no project releasing measure-level alignment between IMSLP scans and OpenScore/other symbolic scores at scale. The nearest are OSSQ-OMR (system/staff) and OLiMPiC (system).

### 3.4 Other scan sources
- Internet Archive: has scanned sheet music reachable by keyword search; I did not find a count or a bulk interface for scores. Its Public Resource project (2026-07-22) ran OMR on about 200 public-domain pieces using Soundslice's engine and publishes audio; the MusicXML is not stated to be released. https://blog.archive.org/2026/07/22/bringing-forgotten-music-back-to-life-with-optical-music-recognition/
- Library of Congress: "Music for the Nation" says it knows of no US copyright or restrictions (with the usual caveat); no bulk API confirmed. https://www.loc.gov/notated-music/collections/
- Europeana: metadata CC0, API key required, `reusability=open` filter; content rights vary per provider, 270,000+ music items. https://europeana.eu/en/rights/terms-of-use
- Gallica (BnF), BSB: not verified.

## 4. Recommendation

**Training renders (priority order)**
1. OpenScore Lieder + String Quartets + Orchestra (CC0). About 1,350 + 122 + 100 files in the repos; convert with `mscore`/MuseScore 4 CLI to MusicXML, re-render with several engravers. Clean licence, strong IMSLP link.
2. PDMX `no_license_conflict`, deduplicated (77,354 scores; or 222,856 if you accept near-duplicates and weight them down). This is the diversity source: arrangements, lead sheets, piano, folk. Filter out `has_paywall`, very long aspect ratio scores (LEGATO dropped aspect ratio over 10), and optionally `is_original = False` if you want a conservative legal posture (leaves about 6,917 originals, so probably too aggressive).
3. Mutopia PD and CC BY pieces via LilyPond (adds a third engraver, notehead boxes for free, guitar/cello/baroque).
4. humdrum-data collections that are public-domain (Bach chorales, Joplin, Beethoven/Mozart/Haydn sonatas) with Verovio, after checking each `.info` licence; skip JRP (NC).
5. Folk tunes from The Session/ABC for single-staff text-and-chord layouts, only after clearing the LLM clause. Skip Lakh.
6. Do not use: MetaScore, musescore.com scrapes, CPDL (GPL terms), JRP, DCML, ASAP (NC), Wikifonia EWLD.

Ship models only; do not publish rendered datasets unless you have confirmed every source licence and kept attribution (PDMX CC BY, Mutopia CC BY, CC BY-SA propagation).

**Real-scan test set**
1. Seed from OLiMPiC dev/test (CC BY-SA) and OSSQ-OMR (93 hand-aligned quartet scans), which already solve pairing and layout alignment. Check licences with the authors before commercial benchmarking.
2. Extend with your own pairs: take OpenScore Lieder/Quartets/Orchestra entries, resolve the `imslp` file ID via `Special:ReverseLookup` (one-off lookups, or the MediaWiki API), download the single PDF by hand or at a very low rate, and verify layout match (measures per system and system count per page) by comparing barline counts from MuseScore's SVG export with a detected staff/barline count. About 60 of OLiMPiC's candidate scores were dropped for bad scans, so expect a loss rate near that.
3. Add photographed or phone-scanned variants of your own prints for the camera condition, as OpenScore-StringQuartets-HF does.
4. Keep the scans internal. IMSLP per-file licences and robots.txt do not grant redistribution rights for the images; publish only the IDs and your alignment files.
5. Hand-correct a few hundred measures yourself where the edition and OpenScore differ (OSSQ-OMR needed more than 100 h for 93 scores, so budget accordingly).

## 5. Not verified
- MuseScore.com Terms of Service (403) and any Muse Group statement on PDMX.
- KernScores total count and licence page (site unreachable); music21 corpus size and licence page; CPDL current count (403); abcnotation.com (503).
- PDMX piano/instrument mix (not in paper; CSV `tracks` column not parseable here); the "commercially viable" sentence location in the PDMX paper.
- OLiMPiC archive actually containing the real-scan images; OSSQ-OMR repo contents and image licence; SMB licence.
- Meuleman and ISMIR 2019 dataset availability and licences.
- Internet Archive, BnF Gallica, BSB scan counts and bulk terms.
- Mutopia per-instrument counts for piano and voice (home page list was partial) and per-licence breakdown.
- "Symphonies" corpus: could not identify.
- GitHub `.mscx` counts versus metadata counts (Lieder 1,352 vs 1,454; quartets 122 vs 698); resolve after cloning.
