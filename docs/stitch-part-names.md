# Printed instrument names in MusicXML

Measured. The revised reader accepted 270 of 335 printed labels and zero wrong names. Both complete scanned quartets exported all four names correctly.

Measured. On the reviewer's 20 cut-short boxes, it recovered 16 complete names and refused four. Wrong acceptances fell from six to zero.

| Pages | Printed labels | Accepted | Refused printed | Extra boxes refused | Wrong accepted |
|---|---:|---:|---:|---:|---:|
| Rendered quartets (36) | 72 | 69 | 3 | 0 | 0 |
| Rendered songs (38) | 83 | 34 | 49 | 31 | 0 |
| Rendered orchestra (8) | 172 | 159 | 13 | 0 | 0 |
| Real quartets (70) | 8 | 8 | 0 | 36 | 0 |
| Total (152) | 335 | 270 | 65 | 67 | 0 |

## Choosing the confidence limits

Measured. Each fold selected limits on two rendered score kinds. It then applied those limits to the third kind and the same 70 real pages.

| Kinds used to choose limits | Plain / keyed limit | Held-out kind | Accepted | Refused | Wrong | Real accepted / refused / wrong |
|---|---|---|---:|---:|---:|---|
| Songs and orchestra | 0.80 / 0.90 | Quartet | 69 | 3 | 0 | 8 / 36 / 0 |
| Quartets and orchestra | 0.80 / 0.90 | Song | 34 | 80 | 0 | 8 / 36 / 0 |
| Quartets and songs | 0.85 / refuse all keyed | Orchestra | 124 | 48 | 0 | 8 / 36 / 0 |

Measured. Here refusals include extra detector boxes. A wrong acceptance includes a spelling error ignoring case, a wrong part attachment, or an accepted extra box.

Measured. For plain and keyed labels separately, we tried 0.80, 0.85, 0.90, 0.95, 0.97, 0.99, 0.995, 1.00 and refusing all. Each fit maximized accepted labels subject to zero errors on its tuning pages. Ties used the stricter limit. The quartet and song tuning pages supplied no eligible keyed reading.

Measured. The deployment fit used all three rendered kinds and selected 0.80 and 0.90. The first table uses this fit. Only the fold table holds out each rendered kind when choosing limits. The real pages and adversarial crops had no vote in either fit.

My reading. Holding out a kind tests threshold transfer within this audit. Earlier work used these pages to design the vocabulary and geometry rules. We also inspected rendered margins to distinguish braces from clipped letters. An independent estimate needs new works.

## Right-edge check on the reviewer's crops

| Crop type, four fonts | Accepted | Refused | Wrong accepted |
|---|---:|---:|---:|
| Full boxes including blurred and small type (180) | 100 | 80 | 0 |
| Right edge cut short (20) | 16 | 4 | 0 |

Measured. The fonts were Nimbus Roman regular and italic, C059 Roman and DejaVu Sans. Each face supplied five shortened boxes, 38 unmodified controls and seven small or blurred controls.

Measured. All four faces recovered the complete `Violoncello`, `Violino II`, `Violino III` and `Flauto 3`. All four refused `Cornetto`, which is outside the vocabulary. The reviewer scores instrument identity, including number and key. These cases are a regression check for the crop rule.

## Where the numbers come from

Measured. A block is one printed line. Several lines beside one staff can describe one part. The table counts a name only when both the transcription and its attachment are correct.

Measured. The clean sample took the first two available pages per score, including openings without names. It covers 18 quartet scores, 20 songs and four orchestral movements from two symphonies. All belong to full-pipeline validation. It deliberately gives openings more weight than uniform page sampling.

Measured. The app's e033 models predicted the layout, including the usual staff fit and tiled pass. The reader saw only page pixels and predicted geometry. Reference strings came from `text.json` after prediction. Boxes were paired once, by descending intersection area divided by union area, with a minimum overlap of 0.50.

Measured. The predicted owner's left middle line had to match the reference staff within one staff space. A staff space is the distance between adjacent lines. Either member of a two-staff brace also counted for a name shared by the pair. Every matched block passed the stricter individual-staff test. All 17 printed piano labels were accepted. In the earlier 20 song opening exports, each of those labels named a single two-staff part.

Measured. On the second orchestral pages, 70 of 79 labels were accepted. Among the refusals, the recognizer read `Cl 2` as `C1 2` and `Fl 2` as `F1 2`. The 18 song labels on second pages were verse markers or ambiguous initials. The reader declined all 18.

Measured. Both scans print four names beside the opening system. The remaining 68 pages print none. I inspected the full-height left margins of all 70 pages through the validation guard. I checked the eight boxes against the printed staff order in the stored e033 layouts. Page numbers and publisher text accounted for extra detections.

Measured. Exporting the stored symbols and newly read names gave Violino I, Violino II, Viola and Violoncello on both works. Neither export acquired a transposition.

## Earlier baseline comparison

| Reader | Correct accepted blocks / 335 printed | Added payload and licence | CPU time per detected crop |
|---|---:|---|---|
| Latin PP-OCRv5 plus exact vocabulary | 262/335, including 7/8 real | 7,862,832 bytes of ONNX weights and 1,634 bytes of alphabet. Apache 2.0. Existing ONNX Runtime. | 16.9 ms median, 17.8 ms at the 95th percentile |
| Whole-word image matching | 105/335 by instrument identity, including 0/8 real | Zero added assets. Uses bundled MuPDF under its existing AGPL or commercial licence. [MuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) | 1.87 ms median, 2.12 ms at the 95th percentile |
| Apple Vision via Electron | Not tested | Zero bundled weights. Proprietary macOS framework plus a signed native helper. | Mac timing unmeasured |

Measured. These results used the previous crop and acceptance rule. Timings cover 402 detected crops on a Linux CPU, using one recognition thread. The ONNX timing includes decoding and acceptance checks. Opening the ONNX session and checking its assets took 78 ms. The template index took 3.06 seconds to construct.

Measured. The template baseline rendered 4,802 spellings in regular and bold Roman type. These included dotted and undotted abbreviations, keys and numbers. It compared normalized ink images and penalized aspect-ratio differences. Acceptance required similarity of 0.85 and a 0.025 lead over the next distinct instrument, number or key. Of 107 accepted labels, 105 identified the right instrument and 101 also matched the spelling ignoring case. It read Flute 2 as Flute 3 and E Horn 1 as F Horn I.

My reading. A closed list helps verify recognized letters. Matching whole words to fixed typefaces lost names across editions and confused two musically important details. The recognizer handles far more type variation at a small cost per labeled system.

Not tested. On macOS, the Electron main process could send local crops to a bundled Swift helper using Vision's accurate recognition mode. Check supported languages for the installed revision. Return candidate strings and confidences to the same vocabulary and ownership checks. A Mac comparison would need precision, coverage and helper startup time on these same crops. [Apple Vision text recognition](https://developer.apple.com/documentation/vision/recognizing-text-in-images)

## What reaches the score

Measured. The engine reads instrument boxes with a staff owner. It pads the left and vertical edges by 18% of the detected height. It probes up to four box heights past the right edge, within the original page.

Measured. A pixel below 205 on the 8-bit grayscale image counts as ink. The reader follows ink until it finds clear columns spanning 65% of the padded height. A shorter gap needs 30% and an adjacent ink component spanning the entire padded height, as a brace or barline does. Both gaps require at least three columns. Left, top or bottom edge ink, an unresolved right edge, and blank crops cause refusal. Every vocabulary entry, including a prefix such as `Violon`, requires visible paper after the ink.

Measured. After checking that space, the recognizer trims excess trailing paper and resizes the crop to 48 pixels high. It collapses consecutive predictions of the same character. A blank between two letters preserves both letters in `II`. Confidence is the minimum probability across emitted non-space characters. It is an uncalibrated selection score.

Measured. The whole string must identify a listed instrument in English, German, French or Italian. The parser accepts abbreviations, Roman or Arabic numbers, and explicit keys. The exported name retains the recognized spelling and numbering. The block centre must lie beside the staff or near the middle of its piano or harp brace. Contradictory families, numbers or keys on the same part restore the generic name.

Measured. One accepted automatic name can label a part. Staff alignment uses it only when two distinct systems agree on family, number and key at that row. The systems must have the same staff count. A conflicting reading at that position vetoes the evidence. Multiple text boxes on one staff count once.

Measured. This rule applies to both the reference part name and the row being matched. Full systems still map in printed order. Before corroboration, split-system repair ignores automatic readings. On reduced systems, unsupported names leave the decision to row order, braces, known part IDs and clefs. Person-entered names retain their existing authority.

Measured. The recognizer's alphabet lacks the musical flat sign. It can emit a lowercase `b` or omit the sign. For a single-letter key, the reader checks the crop for one compact ink component at the pitch token. A bare B is accepted only in the explicit German form `Klarinette in B`. It never sets playback pitch.

Measured before this revision. A separate 21-crop spelling check used a font containing the flat glyph. Thirteen of 18 instrument labels were accepted with the correct musical meaning. Two accepted flats appeared as `Ab` and `Eb`. The three negative controls were declined. These examples exercise spellings absent from the real quartets.

Measured. The packaging step stages weights, alphabet, source notice and licence with the models. The staged bundle loaded on Linux and exported the trio fixture as Violin, Viola and Part 3. Both build and engine verify the weight and alphabet digests. Recognition runs locally. Older model folders retain generic naming. With the new weights, exporting an older project reads names from its saved pixels and layout. The accepted strings use the existing prediction form of `text.json`. Export also rechecks automatic names saved with the previous reading rule. A project without the optional recognizer discards those stale automatic readings during export. Person-entered corrections survive.

## When playback pitch changes

My reading. A printed instrument key identifies a possible interval. The other parts' key signatures provide separate evidence that the publisher used written pitch.

Measured. Automatic transposition covers single-staff clarinets explicitly in A or B-flat. At least two named concert-pitch parts must agree on every key signature and its location. The clarinet's signatures must differ by the expected interval throughout. A doubtful part assignment or layout flag vetoes transposition. Other families and conflicting evidence retain the existing warning.

Measured before this revision. Four orchestral openings passed through both models, assembly, stitching and export. Of 82 parts, 78 received correct printed names and four kept generic names. The source MusicXML specifies six A clarinets. Four received the correct interval and two retained written playback pitch. Both C clarinets kept concert playback pitch.

Measured in those exports. Each accepted A clarinet exported diatonic −2 and chromatic −3. Tests verify diatonic −1 and chromatic −2 for B-flat. The written note stays on the printed pitch. The MusicXML interval determines its sound. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/)

Not tested. Neither real work contains a transposing instrument. There is no independent estimate for real orchestral scores, damaged multilingual labels, or B-flat clarinet playback in scans. These validation pages informed the rules. A very confident misreading can still pass them. Mac speed and the signed app build remain unmeasured.

## Model source, licence and conversion

Measured. PaddlePaddle publishes the Latin PP-OCRv5 mobile recognizer. The publisher account `monkt` hosts the ONNX graph. Its upload commit identifies the submitting account. The card credits PaddleOCR for the weights and Paddle2ONNX for conversion. Both model cards declare Apache License 2.0. Neither the card nor the upload identifies who ran the converter, its exact settings or the upstream weight revision. [Upload commit](https://huggingface.co/monkt/paddleocr-onnx/commit/e354f8b15881682fcf241fc2cd493425c031376d) · [Pinned conversion card](https://huggingface.co/monkt/paddleocr-onnx/blob/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/README.md) · [Upstream card](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec/blob/08fe4a9d06aca318ebf5b899a034bbfda36496b4/README.md)

Measured. Upstream revision `08fe4a9d06aca318ebf5b899a034bbfda36496b4` predates the ONNX upload. Its 502 YAML dictionary entries reproduce the bundled dictionary byte for byte as UTF-8 lines with a final newline. Both give SHA-256 `3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff`. The later upstream revision `ab2cd5c` lists 836 characters. Start a parity check with the earlier revision. [Earlier alphabet](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec/blob/08fe4a9d06aca318ebf5b899a034bbfda36496b4/inference.yml) · [Later alphabet](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec/blob/ab2cd5cc5fa6309be2e5acdfe66eca2c2c127d57/inference.yml)

Measured. Neither card supplies a Latin training-corpus inventory or the corresponding data licences. The 3,111 Latin images in PaddleOCR's accuracy table describe evaluation. The training data terms remain unknown. Converting the same weights ourselves would establish converter provenance only. [Multilingual evaluation](https://www.paddleocr.ai/main/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html)

Not tested. To make an independent conversion, use a CPU environment with pinned, compatible PaddlePaddle 3.x, Paddle2ONNX with JSON graph support, ONNX and ONNX Runtime. Record package versions and hashes. Stage `inference.json`, `inference.pdiparams` and `inference.yml` from revision `08fe4a9`. Its listed parameters are 7,804,259 bytes with SHA-256 `ecebeaac46267ecaa9f21025ac3ba8972a93c4a906c505ceb8a525299e466e0a`. Extract `PostProcess.character_dict` as above. Verify the decoder adds blank at index zero and space at the end. [Upstream inference files](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec/tree/08fe4a9d06aca318ebf5b899a034bbfda36496b4)

Measured. The pinned ONNX binary imports operator set 14. Its producer metadata is empty. Input `x` takes three float channels, height 48 and dynamic width. Output `fetch_name_0` has 504 classes per time step. The conversion card reports operator set 11 and the conversion configuration describes height 32. Use the inspected graph as the parity target. [Conversion configuration](https://huggingface.co/monkt/paddleocr-onnx/blob/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/languages/latin/config.json)

Not tested. Export floating-point weights into a separate directory and run the ONNX checker. Record the emitted operator set and any automatic upgrade. Expect about 8 MB plus a 1.6 kB dictionary, based on the bundled 7,862,832-byte graph. [Paddle2ONNX CLI](https://github.com/PaddlePaddle/Paddle2ONNX/blob/develop/README_en.md)

```sh
mkdir -p candidate
paddle2onnx --model_dir upstream --model_filename inference.json \
  --params_filename inference.pdiparams --opset_version 14 \
  --enable_onnx_checker True --save_file candidate/rec.onnx
```

Not tested. Compare upstream Paddle inference, the candidate graph and the pinned graph on identical CPU float32 inputs. Use the engine's three identical grayscale channels, height 48, normalization to [−1, 1] and zero padding after normalization. Test widths below, at and above 320, through the engine limit of 640. Check input names, dynamic width, output shapes and class order. Compare per-timestep probabilities with recorded maximum absolute error and a prespecified tolerance, for example `atol=1e-5, rtol=1e-4`. Compare decoded strings, weakest-character scores and every acceptance decision on the audit crops, including repeated numerals, accidentals and near-threshold refusals.

Not tested. Investigate any disagreement before changing a packaging digest. Byte equality is unnecessary for numerical and decoding parity. Conversion, numerical equivalence and training-data permissions remain unverified.

## Reproducing the measurement

Measured. CPU-only Slurm jobs used the existing model, original page images and fixed detection boxes from the first audit. No additional weights were needed. Run these commands from the checkout under a Delta allocation.

```sh
bash jobs/part_names.sbatch crosscheck audit1
bash jobs/part_names.sbatch export-real
```

Measured. The first command emits one record per detection and a summary for each fit. Real images are opened through the validation guard. The rendered sample uses explicit validation score IDs for songs and orchestra. The reviewer rerun used the original five cuts, 45 full-box cases and four fonts. The baseline collection modes remain available for use with a fresh run name.
