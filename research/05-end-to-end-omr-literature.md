# End-to-end / sequence-generating OMR: literature and models, 2017-2026

Compiled 2026-12-04. Every URL below was opened during research; numbers were read from the page named. Where a figure could not be read or conflicts between sources, it is flagged "UNVERIFIED" or "CONFLICT". Metrics are lower-is-better throughout (SER/CER/LER/TEDn/OMR-NED are all error rates).

Important caveat on metrics: the numbers in different papers are NOT comparable. TEDn, OMR-NED (SMB definition), homr's own OMR-NED (different denominator, own parser) and format-specific SER (kern/ABC/LMX) differ. Several recent papers also use their own conversion paths (ABC to MusicXML, kern to MusicXML), and LEGATO notes that conversion failures dominate some baselines' scores.

## 1. Comparison table

| Work (year) | Input | Output encoding | Architecture / params | Training data | Headline metrics | Real scans? | Code / weights / licence |
|---|---|---|---|---|---|---|---|
| CRNN-CTC (Calvo-Zaragoza et al., ISMIR 2017; Appl. Sci. 2018) | single monophonic staff | agnostic / semantic symbol sequence (CTC) | CNN + BLSTM + CTC; params not read | PrIMuS, >80k synthetic monophonic incipits | not re-read (see notes) | mostly synthetic | github.com/OMR-Research/tf-end-to-end; licence not checked |
| GrandStaff CRNN / Camera-GrandStaff (Rios-Vila et al., IJDAR 2023) | one system (grand staff) | **kern | CRNN; params not read | GrandStaff 53,882 synthetic | as re-measured by SMT paper: CER 5.0 / SER 7.3 / LER 23.2 (GrandStaff) | synthetic + synthetic camera distortion | IJDAR page blocked (login redirect); only second-hand numbers |
| TrOMR (Li et al., NetEase; ICASSP 2023) | single staff 128x1280 (full page via separate staff detector) | 4 branches: rhythm, pitch, accidental, note/non-note | ViT-style: ResNet patch encoder + 4-layer decoder, 256 d, 8 heads; params not reported | ~0.4M synthetic staves (MSD) + 10,000 photographed pages (CMSD; 71,292 staff crops) | merged SER: MSD poly 0.025; CMSD-P 0.024; CMSD-S 0.023; full pipeline CMSD-Page 0.027 (staff detector P 98.99 / R 97.32) | yes, own phone photos of paper and screen, but authors' own test split | github.com/NetEase/Polyphonic-TrOMR, Apache-2.0, training code not released, weights not stated in README |
| SMT (Rios-Vila et al., 2024, arXiv 2402.07596) | one system | **kern | ConvNeXt (first 3 stages) / CNN encoder + 8-layer, 4-head, 256-d decoder; params not reported | GrandStaff (46,882 synthetic train), Camera-GrandStaff, Quartets 38,051 | SMT-NeXt CER/SER/LER: GrandStaff 3.9/5.1/13.1; Camera 5.3/6.2/13.5; Quartets 1.3/1.4/5.6 | no, all synthetic or synthetically distorted | project page grfia.dlsi.ua.es/sheet-music-transformer; licence not stated in paper |
| SMT++ (Rios-Vila et al., arXiv 2405.12105, v4 Jun 2025) | full page | bekern (**kern variant) | same SMT-NeXt, 2D positional encoding; params not stated | synthetic pages from GrandStaff systems + curriculum; FP-GrandStaff 688 rendered pages; fine-tune on Mozarteum 101 pp, Polish 117 pp | FP-GrandStaff SER 6.9; real zero-shot SER Mozarteum 38.9 / Polish 65.4; fine-tuned 14.1 / 25.8 (<100 pages) | yes, two small real scan corpora | github.com/antoniorv6/SMT (older: SMT-plusplus, "no longer maintained"), MIT code; weights in HF collection antoniorv6; weight licence not read |
| Zeus + LMX / OLiMPiC (Mayer et al., ICDAR 2024, arXiv 2403.13763) | one system (grand staff), height 192 | LMX (224 tokens, linearised MusicXML) | ResNet-like CNN + 2 BiLSTM + LSTM decoder w/ Bahdanau attention; params not reported | GrandStaff 53,882; OLiMPiC synthetic 15,014 train; **no real images in training** | GrandStaff SER 2.77; OLiMPiC synthetic SER 11.3 / TEDn 13.7; **real IMSLP scans SER 17.7 / TEDn 18.4 (with augmentation); 59.9 / 44.4 without** | yes, 1,493 hand-checked scanned test systems (flatbed) | github.com/ufal/olimpic-icdar24 MIT; Zeus weights CC BY-SA (releases page); data CC BY-SA |
| LEGATO (Yang et al., arXiv 2506.19065; ICLR 2026) | full page / multi-page (tiled into 4x448 px patches per segment) | ABC | frozen Llama-3.2-11B-Vision encoder (836M) + 101M decoder trained from scratch (+5.9M projector); small variant 8.5M decoder | PDMX-Synth, 238,386 synthetic pairs | own Table 1, TEDn_convert / OMR-NED: IMSLP piano camera 3.8 / 44.3 (Legato) vs SMT++ 75.2 / 91.9; Lieder camera 22.1 / 44.9 | yes but only 32 IMSLP pages + synthetic "camera" renders | github.com/guang-yng/legato, MIT; v1 weights not confirmed in the paper |
| LEGATO 2 (Yang et al., arXiv 2607.05769; NeurIPS 2026) | one system at a time, page segmented by YOLOv8-m (~26M) | system-level ABC, merged | Llama-3.2-Vision encoder + 113.7M trainable decoder; 2,048-token context | PDMX-Synth; YOLO on 1,024 hand-annotated pages | OMR-NED page-level: IMSLP piano 34.2; Lieder camera 43.6; quartets camera 31.6; quartets rendered 17.1 | IMSLP piano 32 pp only | github.com/guang-yng/legato MIT; weights HF guang-yang/legato-2 (transcriber + YOLO segmenter) |
| Transcoda (Dratschuk and Swoboda, arXiv 2605.10835, May 2026) | full page, fixed 1485x1050 | normalised **kern, BPE 3,000, grammar-constrained decoding | ConvNeXt-V2-tiny + 8-layer decoder, 58.8M | 310,554 synthetic pages (Verovio + Augraphy), optional MAE pretrain on ~200k IMSLP images | OMR-NED synthetic 18.46; real Polish scans 63.97 (vs SMT++ 80.16, Legato 86.73) | Polish scans only | github.com/btrkeks/transcoda (authors' claim; not opened); licence not stated |
| MuSViT (Penarrubia et al., arXiv 2606.31811, ECCV 2026) | full page (encoder; transcription head details not read) | not verified (SER reported, so a sequence decoder; encoding not read) | ViT encoder ~85M (Light ~25M), MAE pretrain | 9.7M IMSLP pages (~400k works) | fine-tuned full-page SER: Mozarteum 10.5, Polish 11.3 (prior SOTA 14.1 / 25.8) | yes, same two small corpora | HF PRAIG/musvit (gated), CC BY-NC-SA 4.0 on project page: non-commercial |
| homr (liebharc) | camera photo / PDF; UNet segmentation + staff detection + per-staff dewarp | symbol tokens (rhythm, pitch, lift, articulation, slur) then MusicXML | segmentation UNets (from oemer) + TrOMR-derived transformer; params not given | Grandstaff, OpenScore Lieder, PDMX subset, Lieder pasted onto phone photos; 2-4 days training | self-reported own-metric OMR-NED: Polish 14.0, SMB 12.7 | yes (phone photos) | github.com/liebharc/homr AGPL-3.0 code and weights; weights' dataset licensing "open question" |
| copisteria (KobiMusic, 2026) -- detector pipeline, not e2e | PNG/JPEG/PDF page | MusicXML | detector (270 classes; 28.7M or 1.94M) + 2M transformer "evidence" model + rule-based layout | 31,800 synthetic pages from 28,000 PDMX scores | self-reported OMR-NED: quartets 8.6, Lieder 16.9, Polish piano 31.5 | yes, claimed on real scans | github.com/kobimusic/copisteria Apache-2.0 code; HF weights, weight licence not stated on GitHub |
| Cecilia (arXiv 2611.27465, Nov 2026) | measure-bounded segments | compact canonicalised MusicXML ("Cecilia") | not read | not read | 4-condition OpenScore macro NED 0.2232 vs Legato 2 0.2998 | camera conditions | no code link found |
| VLMs, zero-shot (OmniScore-Bench, LEGATO 2 baselines, MusiXQA) | page | free text / ABC / JSON | general VLMs | none for OMR | best multipage NED 39.9; typical frontier page OMR-NED about 89-94 | printed scans in OmniScore | proprietary / n/a |

## 2. Notes per work

### 2.1 CRNN-CTC lineage (Calvo-Zaragoza et al.)
- Pages opened: search results only (MDPI Applied Sciences 8(4):606, https://www.mdpi.com/2076-3417/8/4/606 ; ISMIR 2017 https://archives.ismir.net/ismir2017/paper/000034.pdf ; code https://github.com/OMR-Research/tf-end-to-end/blob/master/README.md). I did not open the full texts, so I report only what the search snippets stated: CNN+RNN trained with CTC on PrIMuS (>80,000 monophonic single-staff incipits), staff-level input, no segmentation or staff-line removal, scope restricted to monodic scores, earlier evaluation synthetic.
- Role as baseline: the SMT paper (https://arxiv.org/html/2402.07596v2) re-implemented a CRNN baseline: GrandStaff CER/SER/LER 5.0/7.3/23.2, Camera-GrandStaff 7.2/9.9/29.5, Quartets 21.9/22.5/67.0, with only 22.5% of quartet outputs rendering. So CRNN-CTC loses on polyphony (CTC is monotonic one-dimensional) but is competitive on single-system pianoform SER.
- A 2026 handwriting paper (https://arxiv.org/html/2609.05662v1) notes concatenating staves for a CRNN creates long sequences that BLSTMs model poorly, with huge fold variance (SER 45.7 +/- 27.8 on FMT-C).
- The IJDAR 2023 GrandStaff paper (https://link.springer.com/article/10.1007/s10032-023-00432-z) redirected to a login wall; not read.

### 2.2 TrOMR / Polyphonic-TrOMR
- Paper: https://arxiv.org/pdf/2308.09370 (binary PDF; text read via https://ar5iv.labs.arxiv.org/html/2308.09370). Repo: https://github.com/NetEase/Polyphonic-TrOMR.
- Staff-level. A separate staff detection module (256x1024 input) crops staves from pages; P/R 98.45/98.75 on AudioLabs v2, 98.99/97.32 on CMSD-Page at IoU 0.4. So TrOMR itself is a hybrid: detector then per-staff e2e model.
- Output factorised into rhythm/pitch/accidental sequences plus a note/non-note branch with a consistency loss. Without the consistency loss merged SER 0.047 vs 0.007 (MSD). Dynamics, ties, tuplets not covered at publication.
- Realism: training only on synthetic MSD gives merged SER 0.528 on screen photos (CMSD-S, moire) and 0.081 on paper photos; adding the real photographed data gives 0.023-0.024. Camera data in training is the main lever. Test sets are the authors' own splits.
- Paper table inconsistency: TrOMR merged SER on MSD is 0.025 in one table and 0.007 in another; unexplained.
- Independent re-test: in the SMT++ paper, TrOMR (YOLOv8 layout + TrOMR) got SER 25.7% (Mozarteum) and 53.2% (Polish) after fine-tuning, vs SMT++ 14.1 / 25.8 (https://arxiv.org/html/2405.12105v4). Note this was TrOMR re-trained by SMT++'s authors on GrandStaff, not the NetEase weights.
- Repo README says training code "will be open source later"; Apache-2.0; weights not mentioned in the README I read (https://github.com/NetEase/Polyphonic-TrOMR). The repo has 17 commits, so it appears dormant; its descendant is homr.

### 2.3 Sheet Music Transformer (SMT)
- https://arxiv.org/html/2402.07596v2 (arXiv v2 29 Apr 2024). System-level, **kern output. The paper chose kern over MusicXML/MEI because of verbosity.
- Three encoders; the Swin-T variant failed to converge (GrandStaff SER 70.1), ConvNeXt best. No parameter count reported.
- Errors: pitch misplacements, missing accidentals; kern's explicit-accidental convention yields redundant GT that text metrics penalise.
- Render success: SMT-NeXt 98.6% / 96.4% / 90.7% vs CRNN 70.3 / 51.1 / 22.5 (GrandStaff / Camera / Quartets). Invalid outputs are a real concern for any sequence output.
- No real scanned data used in this paper.

### 2.4 SMT++ (full page)
- https://arxiv.org/html/2405.12105v4 (v1 20 May 2024 ... v4 27 Jun 2025). arXiv page lists no journal reference (an earlier search hit pointed at a Springer IJCV URL, s11263-025-02654-6, but the page redirected to a login wall, so I cannot confirm that it is the published SMT++).
- Full page, no layout analysis. Curriculum on synthetic pages, 1-5 systems; fine-tuned with <100 real pages per corpus (5-fold, split by piece).
- Real-scan table (SER, average over folds):

| System | Mozarteum | Polish |
|---|---|---|
| PhotoScore | 70.3 (50% success) | 83.3 (75% success) |
| SoundSlice | 34.5 | 54.9 |
| Audiveris | 94.6 | 94.9 |
| Oemer | 90.3 | 75.2 |
| TrOMR (layout + composition) | 25.7 | 53.2 |
| SMT++ zero-shot | 38.9 | 65.4 |
| SMT++ fine-tuned | 14.1 | 25.8 |

  Fine-tuned LER on Polish is 58.2%, i.e. line-level exact accuracy is poor even at 25.8% SER.
- Documented failure modes (authors): slurs skipped (absent from GrandStaff), dots often missed, errors concentrate in last systems of long pages, pages with more systems than seen in training degrade (SER 35.3% on 8-system pages for a 5-system model), data hungry, generator lacks vocabulary. Commercial/open tools crashed on some samples (scored 100% SER).
- Hallucination is not discussed by the authors (confirmed by reading the text).
- Page sizes: FP-GrandStaff 2970x2100, Mozarteum 1229x900, Polish 2100x1484; training resolution not specified.
- Independent evaluations of SMT++ are poor: LEGATO paper gives SMT++ 92.9% / 88.8% unconvertible outputs on quartet camera/rendered (https://arxiv.org/html/2506.19065v1); Transcoda reports SMT++ OMR-NED 92.23 on synthetic and 80.16 on Polish scans (https://arxiv.org/html/2605.10835); homr's benchmark gives SMT 78% on Polish (https://github.com/liebharc/homr/blob/main/Benchmark.md). SMT++ does not generalise outside the authors' distribution (pianoform, GrandStaff-like engraving, Verovio rendering).

### 2.5 Zeus / LMX / OLiMPiC ("Practical End-to-End OMR for Pianoform Music")
- https://arxiv.org/html/2403.13763v1 (ICDAR 2024). Code https://github.com/ufal/olimpic-icdar24 (MIT; datasets and Zeus weights CC BY-SA, downloadable from releases; README says repo is becoming outdated and points to newer Zeus/LMX repos).
- LMX: depth-first traversal of MusicXML, 224 tokens, only state changes encoded, drops dynamics/barline styles/pedal (~4% of nodes), no nested tuplets. Output is directly round-trippable to MusicXML, which is the design argument for it.
- The most decision-relevant real-scan result in this survey: trained on synthetic only, flatbed IMSLP scans: SER 59.9 / TEDn 44.4 without augmentation; 17.7 / 18.4 with augmentation. Synthetic: 12.0 / 14.4. So augmentation (shifts, rotation, erosion/dilation, contrast) closes most of the synthetic-to-real gap for flatbed scans. Phone-camera images were not tested (authors say so).
- Errors: implicit (unmarked) triplets about 1.5% of SER, multi-measure slurs de-linearised in wrong order; canonicalisation depends on MuseScore 3.6.2.
- System-level; page-to-system splitting is outside the experiment.
- Params not reported. OMR-NED not used. Dataset: 1,438 dev / 1,493 test systems, 200 scores.

### 2.6 LEGATO (v1) and LEGATO 2
- LEGATO: https://arxiv.org/html/2506.19065v1 (ICLR 2026, https://proceedings.iclr.cc/paper_files/paper/2026/hash/eba22e306ead56b4ef108a615c6dad4a-Abstract-Conference.html). First large pretrained-encoder OMR for multi-page typeset scores, ABC output.
- Training data size conflict: 238,386 pairs in the body vs ">214K" in abstract/conclusion.
- Evaluation is with its own TEDn_convert via ABC to MusicXML and with OMR-NED; the only baseline is SMT++. On IMSLP piano (32 pages, camera): TEDn_convert 3.8 vs 75.2 for SMT++; OMR-NED 44.3 vs 91.9. Dense quartets hardest; long sequences truncated before the decoder; rest-duration and natural/sharp confusions. Authors warn the metric can favour the model whose format matches the conversion path, and ABC may be disadvantaged. Eval set is only 32 pages.
- LEGATO 2: https://arxiv.org/html/2607.05769, code https://github.com/guang-yng/legato (MIT), weights https://huggingface.co/guang-yang/legato-2 (named in the GitHub README; I did not open the HF page). Moves to a hybrid: YOLOv8-m system detector + system-level VLM decoder with left-truncated previous-system context. Ablation: validation OMR-NED 70.2 (full page, v1) to 48.5 with system segmentation. The authors' own result, i.e. segmentation helped. OMR-NED page-level (lower is better): IMSLP piano 34.2 (Legato 1: 44.3; Audiveris 71.5; Gemini 3.1 Pro 89.1); Lieder camera 43.6; quartets camera 31.6. Simulated YOLO errors give 47.4, still ahead of Audiveris and Gemini.
- Stated limitations: synthetic training only, lyrics excluded, synthetic-to-real distribution gap, no hallucination analysis, truncation at 1,024 prior tokens. Frontier VLMs score above 89 OMR-NED on page recognition.
- Audiveris caveat: images were ~72 DPI and upscaled to 250-300 DPI; Audiveris therefore may be understated.

### 2.7 Transcoda
- https://arxiv.org/abs/2605.10835 / https://arxiv.org/html/2605.10835. 58.8M params, full page, kern with normalisation and grammar-constrained decoding, trained in ~6 h on one RTX 5090 on 310k synthetic pages. Thesis: data and target normalisation matter more than model scale (removing normalisation raises synthetic OMR-NED to 82.5).
- Real scans: only the Polish set (63.97 vs SMT++ 80.16, Legato 86.73). Does not compare to homr/Audiveris/VLMs (though copisteria's table lists Transcoda: Lieder 48.4, Polish 55.1).
- Failure modes (authors): structural errors on dense pianoform (hallucinated voice splits/merges, which can derail the rest of the page), runaway repetition loops in 1.18% of synthetic cases even with grammar decoding, semantic gap on degraded/dense/handwritten-annotated scans, courtesy accidentals dropped.
- Code at github.com/btrkeks/transcoda claimed by authors and referenced from homr benchmark; licence not stated; I did not open the repo.

### 2.8 MuSViT (foundation-scale pretraining)
- https://arxiv.org/html/2606.31811, project https://grfia.dlsi.ua.es/musvit/, ECCV 2026. MAE-pretrained ViT (~85M; Light ~25M) on 9.7M IMSLP pages; two-stage curriculum (DeepScoresV2 synthetic warm-up, then IMSLP).
- Fine-tuned full-page SER: Mozarteum 10.5 and Polish 11.3 (prior SOTA 14.1 / 25.8; this is SMT++). Staff-level average 8.6 vs prior 8.0 (not better). DeepScoresV2 detection mAP50 97.0 vs 90.5, but different heads and adaptation (not like-for-like).
- This is the only real "foundation-scale" OMR effort I found. It is an encoder, not a transcription system; the two real corpora are small (101 + 117 pages) so the SER gain has high variance. Licence CC BY-NC-SA 4.0 stated on the project page: non-commercial. Weights gated on HF (https://huggingface.co/PRAIG/musvit). Paper notes training on real scores from scratch was unstable.
- No large foundation model that outputs MusicXML for OMR was found other than LEGATO-family (frozen Llama-3.2-Vision encoder).

### 2.9 homr (liebharc)
- https://github.com/liebharc/homr, AGPL-3.0 (code and weights; https://github.com/liebharc/homr/blob/main/LICENSE_FAQ.md says weights' compatibility with training-data licences is an "open legal question"; no commercial licence offered). 506 stars at time of reading.
- Architecture (README): UNet segmentation (staff-line fragments, noteheads, stems, rests, barlines, clefs) from oemer; staff detection anchored on clefs/barlines; perspective dewarping per staff; TrOMR-derived transformer per staff; rule-based MusicXML writer. It is a hybrid in which the e2e part is the per-staff recogniser.
- Training (https://github.com/liebharc/homr/blob/main/Training.md): Grandstaff, Lieder, PDMX subset, plus Lieder pasted on phone photos; 2-4 days training; latest run 617: system SER 3.6% on its own test set, Polish 13.8%, SMB 12.7% (own OMR-NED). Params and resolution not given.
- Own benchmark (https://github.com/liebharc/homr/blob/main/Benchmark.md) uses a homr-specific tokeniser and parser; it is a self-reported comparison and the table contains its own caveats (SMT musicdiff 101.4%, unexplained). Not to be compared numerically to LEGATO/SMB OMR-NED.
- Unsupported: octave lines, octave clefs, beams, glissandi.

### 2.10 copisteria (detector pipeline that beats e2e, self-reported)
- https://huggingface.co/kobimusic/copisteria and https://github.com/kobimusic/copisteria (Apache-2.0 code; v1.3.4; 39 stars; no independent evaluation found).
- Relevant because it is the same design as the one we plan: symbol detector (270 classes, including staff position and note attributes) + rule-based geometry + a small transformer for context + MusicXML writer. Trained from scratch on 31,800 synthetic pages from 28,000 PDMX scores with scan effects. Reported OMR-NED (their metric, own runs): quartets 8.6, Lieder 16.9, Polish 31.5 (24.7 if scored on notes and rests only), vs homr 42.3 / 48.3, Audiveris 51.8-66.9, Transcoda 48.4 / 55.1, Legato 2 31.6 (paper figure; the author could not run it as weights were unreleased at the time).
- Note that the weights of Legato 2 are now released (see 2.6), so this head-to-head could be re-run.
- Caveats: the author's own benchmark, 1800-1900s printed scans; unmarked triplets misread; relies on hand-made staff/bar rules; Polish GT covers only notes/rests/beams/tuplets; Audiveris produced no output for 54 of 252 quartet scans.

### 2.11 Related 2025-2026 items
- Sheet Music Benchmark (SMB): https://arxiv.org/abs/2506.10488 (ISMIR 2025). 685 pages / 4,039 regions in **kern from KernScores; defines OMR-NED = (I + D)/(N1 + N2) on visual symbols. Only SMT baseline evaluated: OMR-NED 57.4 (pianoform, kern), 92-94 for monophony and quartet; SER 31.4 pianoform. The authors say "ample room for improvement" and attribute it partly to Transformers needing large corpora. Dataset on HF PRAIG/SMB; the dataset licence was not stated on the page I read.
- Active learning (https://arxiv.org/html/2611.25975): pretrained SMT on synthetic (GrandStaff), zero-shot SER on Mozarteum 75.2 and Polish 61.6; with 50 labelled pages 18.0 and 27.2; oracle (all data) 16.4 / 24.9. About 10 labelled pages cut error substantially. Practical implication: a handful of in-domain pages matter more than anything else for e2e.
- Handwritten full-page (https://arxiv.org/html/2609.05662v1): synthetic typeset pretraining helps SMT on handwritten monophonic data; SMT SER 26.9-32.8 vs CRNN/Unfolding 40-82; irrelevant to printed-piano target except as evidence about pretraining.
- Cecilia (https://arxiv.org/abs/2611.27465): layout-inclusive compact MusicXML representation, measure-bounded segments; only the abstract was read; no code link found.
- No fine-tune of Donut / Pix2Struct / Florence-2 / Qwen-VL for OMR was found in searches (two searches); the only trace is that Qwen2.5-VL's report lists music sheets among document types. The nearest is Phi-3-MusiX in MusiXQA (below) and the LEGATO family (Llama-3.2-Vision encoder reused, decoder trained from scratch). Also, LEGATO 2's ablation says a Qwen-3-VL-2B encoder swap underperformed on most sets. Absence of evidence in two searches, not proof of absence.

### 2.12 General VLM benchmarks
- OmniScore-Bench, https://arxiv.org/abs/2611.17870 and https://arxiv.org/html/2611.17870 (read first 100k of 148k chars): 3,000 questions, 24 subtypes, rendered / printed-scan / handwritten; 12 VLMs. Transcription corpus NED x100 (lower better), best per task: T4.1 monophonic excerpts GPT-6 Astra 23.5; T4.2 single-staff polyphony GPT-6 Astra 21.4; T4.3 single page GPT-6 Astra 26.8; T4.4 multipage Claude Opus 5.5 39.9 (GPT-6 Astra 50.6). Others: Gemini 4 Argon 46.2 / 29.0 / 52.0 / 88.3; Claude Fable 5.1 64.4 / 69.2 / 59.3 / 77.1. Model names are as printed on the page; I cannot independently confirm them. The paper's NED is its own metric and is NOT comparable to OMR-NED on LEGATO's sets. Findings: no model does well on full transcription (best multipage 39.9); localisation of noteheads is ~90% F1 for GPT-6 models vs 7.9% for Opus; output-format violations and length terminations are major; removing the image drives pitch accuracy to near zero for some models (so image reading matters). Code/benchmark release promised, no link seen.
- LEGATO 2 compares Gemini 3.1 Pro and GPT-5 / GPT-5 Mini / Gemini 3 Flash: Gemini 3.1 Pro page-level OMR-NED 89-94 across sets (essentially failing), embedded text CER 58.1 vs Legato 2 24.8. They also show Legato 2 as a "context" input helps VLMs on MusiXQA (OMR split G-Acc: Gemini 3 Flash 8.4 to 25.3), i.e. VLMs reason better over symbolic OMR output than over raw images.
- MusiXQA (https://arxiv.org/html/2506.23009v3): synthetic MusiXTeX sheets; GPT-4o OMR G-Acc 4.0; fine-tuned Phi-3-MusiX (kern+) 68.4 G-Acc but on synthetic images from the same generator; GPT-4o's high PNLS reflected format matching. Paligemma2 outputs meaningless. Gemini/Claude not evaluated there.
- SSMR-Bench (https://arxiv.org/abs/2509.04059): reasoning on sheet music; model names not on the abstract page; visual format remains challenging.
- The numbers in these VLM papers disagree in scale (OmniScore NED vs OMR-NED vs QA accuracy) and come from papers published in the last weeks (OmniScore-Bench is 3 weeks old); treat as indicative.

## 3. Synthesis

### 3.1 Documented failure modes of e2e models
1. **Synthetic-to-real gap is the dominant failure.** Zeus: SER 12.0 synthetic vs 59.9 on real scans without augmentation (17.7 with). SMT++: SER 6.9 on FP-GrandStaff vs 38.9-65.4 zero-shot on real corpora. Transcoda: 18.46 synthetic vs 63.97 on Polish scans. TrOMR on screen photos: 0.528 without real photographed data vs 0.023 with. Independent runs of SMT++ on other data give 78-92 OMR-NED.
2. **Invalid / unconvertible output.** SMT++ 88.8-92.9% unconvertible on quartets (LEGATO paper); CRNN 22.5% rendering on quartets; Legato-small 27.9% kern conversion failures; LEGATO 2 merging fails on ill-formed syntax and drops trailing systems. LMX and grammar-constrained decoding (Transcoda) are mitigations.
3. **Long-sequence / page-length drift.** SMT++: errors concentrate in last systems, 5-system model degrades on 8-system pages (SER 35.3). LEGATO: multi-page and long sequences truncated; LEGATO 2 had to go system-by-system with left-truncated context and a YOLO segmenter; its ablation shows the segmentation improves validation OMR-NED from 70.2 to 48.5. Transcoda: runaway repetition loops in 1.18% of cases.
4. **Dense polyphony and structure.** Transcoda: hallucinated voice splits/merges that derail the rest of the page; LEGATO: quartets hardest, rests of similar duration confused; SMB: SMT quartet OMR-NED ~92 (SER 39.8). Implicit triplets (Zeus 1.5% SER), multi-measure slurs (Zeus), tuplets generally (copisteria also misreads unmarked triplets).
5. **Vocabulary gaps inherited from synthetic generators.** Slurs missing in GrandStaff so SMT++ skips them; dots missed; courtesy accidentals dropped (Transcoda); lyrics excluded (LEGATO family, copisteria). Dynamics, pedal, barline styles dropped by LMX.
6. **Unseen engraving style / out-of-distribution layout.** All e2e training sets are Verovio/MuseScore renders (GrandStaff, PDMX-Synth, OLiMPiC). LEGATO 2 itself says real-data performance is limited by distribution shift; MuSViT notes real-score training from scratch is unstable; the active-learning paper shows zero-shot SER 61-75 on the two real corpora.
7. **Hallucination:** no paper measures it explicitly; SMT++ never uses the term; LEGATO 2 does not analyse it. Observable proxies are the invalid/unconvertible outputs, repetition loops and hallucinated voice structure above. Frontier VLMs are the exception: they fabricate plausibly (OmniScore: valid output with consistent transposition errors; relation confusion slur/tie).
8. **Metric fragility.** Different metrics rank systems differently (LEGATO notes metric conversion bias; homr's SMT row exceeds 100%). Numbers across papers cannot be lined up.

### 3.2 What authors say about detection pipelines vs e2e
- SMT++ authors: detection-based methods "output a collection of music primitives that require further assembly and encoding"; layout-analysis pipelines need dedicated annotated data and segmentation boundaries can hide page context; they also admit e2e models are data hungry and the generator is limiting.
- Mayer et al. frame e2e as practical because of linearised MusicXML (no assembly step) but only at system level.
- LEGATO 2: names "compounding error propagation" as the weakness of pipelines, yet ends up with a YOLO segmenter + system-level VLM and says it "combines modular and end-to-end components". Its ablation shows segmentation helps. So even the e2e camp has converged on detect-systems-then-read.
- TrOMR: staff detector then per-staff transformer. homr: segmentation + staff detection + dewarp + per-staff transformer. Both hybrid.
- Transcoda: argues data and target normalisation, not model scale, are the lever.
- copisteria (the only fully detection+rules+small-transformer system I found with MusicXML out): reports the best self-reported numbers on real scans. Unreviewed, one author, but design matches ours.

### 3.3 Head-to-head comparisons found
- No peer-reviewed head-to-head between a detection+assembly pipeline (object detector with symbol+staff-position classes) and e2e transformer on the same real-scan benchmark with a common metric.
- Closest: (a) SMT++ paper: SMT++ vs Audiveris, Oemer, PhotoScore, SoundSlice, TrOMR on real Mozarteum/Polish (table above). Audiveris and Oemer are legacy symbol-segmentation pipelines and scored 75-95% SER there, but those were run as shipped and some pages crashed. (b) homr's benchmark and copisteria's README (both author-run, both self-reported) comparing homr, Audiveris, Transcoda, SMT, Legato, Oemer. (c) LEGATO 2: Legato 2 vs Audiveris on IMSLP piano 34.2 vs 71.5 OMR-NED (Audiveris input upscaled from 72 DPI).
- Those results say: modern learned systems (e2e or hybrid) beat classical Audiveris/Oemer by a wide margin on real scans; they do not say e2e beats a *modern* learned detector pipeline. copisteria claims the reverse but without independent confirmation.

### 3.4 State of the art on real scanned piano music as of 2026-12-04
Best verifiable figures (none of them is directly comparable to any other, none is independent):
- Highest-accuracy fine-tuned on real pianoform pages: MuSViT fine-tuned SER 10.5 (Mozarteum, 101 pages) / 11.3 (Polish Digital Scores, 117 pages) (https://arxiv.org/html/2606.31811). 5-fold CV, small corpora, in-domain fine-tuning with GrandStaff-style pretraining; needs labelled in-domain pages; non-commercial licence.
- Prior: SMT++ fine-tuned 14.1 / 25.8 (and zero-shot 38.9 / 65.4).
- Off-the-shelf, no fine-tuning, OMR-NED on 32 IMSLP piano pages: Legato 2 34.2; Legato 1 44.3. On Polish scans with the OMR-NED metric: copisteria 31.5 (self-reported), homr 14.0 under homr's own metric but 48.3 under copisteria's run, Transcoda 55.1-63.97, SMT++ 80.2. Because homr's own and copisteria's metric differ so much for the same system, there is no consistent ranking on Polish.
- Synthetic-only trained with flatbed scans: Zeus SER 17.7 / TEDn 18.4 on 1,493 real IMSLP Lieder systems (system-level).
- Phone photos: TrOMR paper (own data, staff level) merged SER 0.023-0.027; homr targets phone photos but reports only own-metric numbers; Legato's "camera" sets are synthetic distortions, not real phone photos.
- Frontier VLMs: unusable for transcription (OMR-NED 89-94 at page level in LEGATO 2; best multipage NED 39.9 in OmniScore-Bench with the model names/metric noted above).
- Reasonable summary: roughly 10-25% SER / 30-45% OMR-NED is the best demonstrated range for real scanned pianoform pages; error-free MusicXML is not achieved by anything. I could not find a published figure for high-resolution commercial scans of modern engraved piano music, phone photos of real printed pages with an independent benchmark, or any e2e result on dense late-Romantic piano.

### 3.5 Implications for a detection-based plan (judgement, not a literature finding)
- E2E-with-decoder options are not obviously stronger on real scans than a well-built detector pipeline; none of the e2e failure modes (page-length drift, unconvertible output, voice hallucination) occurs in a detector, but a detector pipeline moves the burden to assembly rules (voice, rhythm, tuplets, ties), where the published e2e models also err (implicit triplets, slurs, courtesy accidentals).
- Cheap hedges: use Legato 2 (MIT, weights released) and Zeus (MIT/CC BY-SA, weights) as reference baselines on our own real test set; use LMX or ABC style tokens only if we need a decoder; consider the copisteria-style small transformer for context (it has Apache-2.0 code).
- Data lesson repeated across papers: real or well-augmented scan images matter more than architecture (Zeus 59.9 to 17.7, TrOMR 0.528 to 0.023, active learning needs ~10-50 real pages).

## 4. Not verified or open

- Parameter counts for CRNN, SMT, SMT++, Zeus, TrOMR, homr: not reported in papers I read (homr Training.md gives none).
- IJDAR GrandStaff paper (link.springer.com/article/10.1007/s10032-023-00432-z) and the Springer s11263-025-02654-6 page: login redirect, not read; its relation to SMT++ is unconfirmed.
- TrOMR full PDF could not be parsed; numbers come from ar5iv; weights availability not confirmed.
- MuSViT: figures from the HTML text (first 100k of 107k chars); a secondary search snippet gave different parameter counts (~39.4M for Light on HF page); the paper says ~25M encoder + 8M decoder.
- Transcoda and Cecilia repositories not opened; Cecilia/Transcoda licence unknown. LEGATO 2 HF page not opened (README read). SMT++ HF weight licence not read.
- NeurIPS 2026 acceptance of LEGATO 2 and Transcoda: taken from the GitHub README and search results (neurips.cc/virtual/2026/poster/155049 and /156033 appeared in results; not opened).
- OmniScore-Bench: truncated at 100k of 148k chars; model names as printed on the page; benchmark release link not seen.
- copisteria and homr benchmark numbers are self-reported by their authors; I did not run any system.
- No independent paper compared Claude/Gemini/GPT directly on OMR-NED against a dedicated OMR model beyond LEGATO 2 (Gemini 3.1 Pro, GPT-5) and OmniScore-Bench. Claude was only evaluated in OmniScore-Bench.
- No Donut/Pix2Struct/Florence-2/Qwen fine-tune for OMR found in two searches.
- Ranking on Polish scans differs by evaluator (see 3.4). Any "state of the art" claim is therefore conditional on whose benchmark is used.

## 5. URLs opened

- https://arxiv.org/html/2402.07596v2 (SMT)
- https://arxiv.org/html/2405.12105v4 and https://arxiv.org/abs/2405.12105 (SMT++)
- https://arxiv.org/html/2403.13763v1 (Zeus/LMX/OLiMPiC); https://github.com/ufal/olimpic-icdar24
- https://arxiv.org/html/2506.19065v1 (LEGATO); https://github.com/guang-yng/legato
- https://arxiv.org/html/2607.05769 (LEGATO 2); https://arxiv.org/pdf/2607.05769 (binary, unreadable)
- https://ar5iv.labs.arxiv.org/html/2308.09370 (TrOMR); https://github.com/NetEase/Polyphonic-TrOMR
- https://github.com/liebharc/homr, /blob/main/Benchmark.md, /blob/main/LICENSE_FAQ.md, /blob/main/Training.md, /releases
- https://arxiv.org/html/2605.10835 and https://arxiv.org/abs/2605.10835 (Transcoda)
- https://huggingface.co/kobimusic/copisteria; https://github.com/kobimusic/copisteria
- https://arxiv.org/abs/2611.27465 (Cecilia)
- https://arxiv.org/html/2606.31811, https://arxiv.org/abs/2606.31811, https://grfia.dlsi.ua.es/musvit/ (MuSViT)
- https://arxiv.org/abs/2611.17870, https://arxiv.org/html/2611.17870 (OmniScore-Bench)
- https://arxiv.org/html/2506.23009v3 (MusiXQA); https://arxiv.org/abs/2509.04059 (SSMR-Bench)
- https://arxiv.org/abs/2506.10488, https://arxiv.org/html/2506.10488 (SMB)
- https://arxiv.org/html/2611.25975 (active learning); https://arxiv.org/html/2609.05662v1 (handwritten full-page)
- https://github.com/antoniorv6/SMT-plusplus (SMT++ repo)
- Search results only (not opened): MDPI Applied Sciences 8(4):606, ISMIR 2017 paper 000034, tf-end-to-end repo.
