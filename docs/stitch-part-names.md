# Printed instrument names in MusicXML

Measured. The offline reader named seven of eight parts across two complete scanned quartets. The eighth exported as `Part 1`. All seven names were correct.

My reading. Ship the Latin PP-OCRv5 recognizer with the existing Python engine. It adds 7.86 MB of weights and alphabet, under Apache 2.0. [Upstream model](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec) · [ONNX conversion](https://huggingface.co/monkt/paddleocr-onnx/tree/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/languages/latin)

| Validation pages | Pages | Printed blocks found on the right staff / printed | Extra boxes | Correct labels accepted / printed | Wrong labels accepted |
|---|---:|---:|---:|---:|---:|
| Rendered quartets | 36 | 72/72 | 0 | 66/72 | 0 |
| Rendered songs | 38 | 83/83 | 31 | 40/83 | 0 |
| Rendered orchestra | 8 | 172/172 | 0 | 149/172 | 0 |
| Real quartets | 70 | 8/8 | 36 | 7/8 | 0 |

## Where the numbers come from

Measured. A block is one printed line. Several lines beside one staff can describe one part. The table counts a name only when both the transcription and its attachment are correct.

Measured. The clean sample took the first two available pages per score, including openings without names. It covers 18 quartet scores, 20 songs and four orchestral movements from two symphonies. All belong to full-pipeline validation. It deliberately gives openings more weight than uniform page sampling.

Measured. The app's e033 models predicted the layout, including the usual staff fit and tiled pass. The reader saw only page pixels and predicted geometry. Reference strings came from `text.json` after prediction. Boxes were paired once, by descending intersection area divided by union area, with a minimum overlap of 0.50.

Measured. The predicted owner's left middle line had to match the reference staff within one staff space. A staff space is the distance between adjacent lines. Either member of a two-staff brace also counted for a name shared by the pair. Every matched block passed the stricter individual-staff test. All 17 printed piano labels were accepted. In the 20 song opening exports, each of those labels named a single two-staff part.

Measured. On the second orchestral pages, 64 of 79 labels were accepted. Among the refusals, the recognizer read `Cl 2` as `C1 2` and `Fl 2` as `F1 2`. The 18 song labels on second pages were verse markers or ambiguous initials. The reader declined all 18.

Measured. Both scans print four names beside the opening system. The remaining 68 pages print none. I inspected the full-height left margins of all 70 pages through the validation guard. I checked the eight boxes against the printed staff order in the stored e033 layouts. Page numbers and publisher text accounted for extra detections.

Measured. Reassembling the stored symbols and exporting each complete work gave all four names on the 44-page work. On the 26-page work, the first violin's weakest character scored 0.839. Its part kept the generic name. Neither export acquired a transposition.

## Three offline readers

| Reader | Correct accepted blocks / 335 printed | Added payload and licence | CPU time per detected crop |
|---|---:|---|---|
| Latin PP-OCRv5 plus exact vocabulary | 262/335, including 7/8 real | 7,862,832 bytes of ONNX weights and 1,634 bytes of alphabet. Apache 2.0. Existing ONNX Runtime. | 16.9 ms median, 17.8 ms at the 95th percentile |
| Whole-word image matching | 105/335 by instrument identity, including 0/8 real | Zero added assets. Uses bundled MuPDF under its existing AGPL or commercial licence. [MuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) | 1.87 ms median, 2.12 ms at the 95th percentile |
| Apple Vision via Electron | Not tested | Zero bundled weights. Proprietary macOS framework plus a signed native helper. | Mac timing unmeasured |

Measured. Timings cover 402 detected crops on a Linux CPU, using one recognition thread. The ONNX timing includes decoding and acceptance checks. Opening the ONNX session and checking its assets took 78 ms. The template index took 3.06 seconds to construct.

Measured. The template baseline rendered 4,802 spellings in regular and bold Roman type. These included dotted and undotted abbreviations, keys and numbers. It compared normalized ink images and penalized aspect-ratio differences. Acceptance required similarity of 0.85 and a 0.025 lead over the next distinct instrument, number or key. Of 107 accepted labels, 105 identified the right instrument and 101 also matched the spelling ignoring case. It read Flute 2 as Flute 3 and E Horn 1 as F Horn I.

My reading. A closed list helps verify recognized letters. Matching whole words to fixed typefaces lost names across editions and confused two musically important details. The recognizer handles far more type variation at a small cost per labeled system.

Not tested. On macOS, the Electron main process could send local crops to a bundled Swift helper using Vision's accurate recognition mode. Check supported languages for the installed revision. Return candidate strings and confidences to the same vocabulary and ownership checks. A Mac comparison would need precision, coverage and helper startup time on these same crops. [Apple Vision text recognition](https://developer.apple.com/documentation/vision/recognizing-text-in-images)

## What reaches the score

Measured. The engine reads only detected instrument boxes with a staff owner. It pads each crop by 18% of the box height and rescales it to 48 pixels high. It collapses consecutive predictions of the same character. A blank between two letters preserves both letters in `II`.

Measured. Confidence is the minimum model probability across emitted non-space characters. It is a selection score. It has no calibrated interpretation as a probability of correct naming. Admission requires at least 0.90, or 0.99 for labels carrying a key.

Measured. The whole string must identify a listed instrument in English, German, French or Italian. The parser accepts abbreviations, Roman or Arabic numbers, and explicit keys. The exported name retains the recognized spelling and numbering. The block centre must lie beside the staff or near the middle of its piano or harp brace. Contradictory families, numbers or keys on the same part restore the generic name.

Measured. The recognizer's alphabet lacks the musical flat sign. It can emit a lowercase `b` or omit the sign. For a single-letter key, the reader checks the crop for one compact ink component at the pitch token. A bare B is accepted only in the explicit German form `Klarinette in B`. It never sets playback pitch.

Measured. A separate 21-crop spelling check used a font containing the flat glyph. Thirteen of 18 instrument labels were accepted with the correct musical meaning. Two accepted flats appeared as `Ab` and `Eb`. The three negative controls were declined. These examples exercise spellings absent from the real quartets.

Measured. The packaging step stages weights, alphabet, source notice and licence with the models. The staged bundle loaded on Linux and exported the trio fixture as Violin, Viola and Part 3. Both build and engine verify the weight and alphabet digests. Recognition runs locally. Older model folders retain generic naming. With the new weights, exporting an older project reads names from its saved pixels and layout. The accepted strings use the existing prediction form of `text.json`. Saved automatic names are rechecked when layout geometry changes.

## When playback pitch changes

My reading. A printed instrument key identifies a possible interval. The other parts' key signatures provide separate evidence that the publisher used written pitch.

Measured. Automatic transposition covers single-staff clarinets explicitly in A or B-flat. At least two named concert-pitch parts must agree on every key signature and its location. The clarinet's signatures must differ by the expected interval throughout. A doubtful part assignment or layout flag vetoes transposition. Other families and conflicting evidence retain the existing warning.

Measured. Four orchestral openings passed through both models, assembly, stitching and export. Of 82 parts, 78 received correct printed names and four kept generic names. The source MusicXML specifies six A clarinets. Four received the correct interval and two retained written playback pitch. Both C clarinets kept concert playback pitch.

Measured. Each accepted A clarinet exported diatonic −2 and chromatic −3. Tests verify diatonic −1 and chromatic −2 for B-flat. The written note stays on the printed pitch. The MusicXML interval determines its sound. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/)

Not tested. Neither real work contains a transposing instrument. There is no independent estimate for real orchestral scores, damaged multilingual labels, or B-flat clarinet playback in scans. These validation pages informed the rules. A very confident misreading can still pass them. Mac speed and the signed app build remain unmeasured.

## Reproducing the measurement

Measured. The audit used base commit `2f8189e`, the shared engine environment, and CPU-only Slurm jobs. Run the following from the checkout under a Delta allocation. Choose a fresh run name for collection.

```sh
bash packaging/part-names.sh "$SCORISTA_DATA/tmp/night/side-names"
bash jobs/part_names.sbatch render audit2
bash jobs/part_names.sbatch real audit2
bash jobs/part_names.sbatch score audit2
bash jobs/part_names.sbatch spellings
bash jobs/part_names.sbatch export-real
bash jobs/part_names.sbatch export-render orchestra
bash jobs/part_names.sbatch export-render song
```

Measured. The scoring command emits one JSON line per page with truth strings, matched owners, readings, acceptance decisions and timings. Real source images are opened through `scripts/scan_look/realguard.py`. The rendered sample uses explicit validation score IDs for songs and orchestra.
