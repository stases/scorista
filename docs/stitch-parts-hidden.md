# Identifying orchestral staves across pages

Measured. On seven rendered movements, the revised stitcher recovered 2,331 sounding notes with names and 8,793 without names. Fifteen applied part intervals agreed with the sources.

| Export on the same 315 pages | Notes F1 before | Notes F1 after | Additional matched notes |
|---|---:|---:|---:|
| Printed-name reader | 0.7992 | 0.8347 | 2,331 |
| No name reader or text | 0.6110 | 0.7450 | 8,793 |

Measured. Each export contained 65,511 notes against 65,682 reference notes. Notes F1 counts matches on sounding pitch, onset, duration and grace status. It equals twice the matches divided by the combined note counts.

## Where the recovered notes went

| Movement | Named matches gained | Without names | Newly enabled intervals in the named export |
|---|---:|---:|---|
| Beethoven 21/1 | 0 | 0 | — |
| Beethoven 21/2 | 0 | 0 | — |
| Beethoven 21/3 | 158 | 0 | Double bass |
| Beethoven 21/4 | 0 | 0 | — |
| Brahms 98/1 | 0 | 0 | — |
| Brahms 98/2 | 1,687 | 3,719 | Two A clarinets, two E horns, two E trumpets, double bass |
| Brahms 98/4 | 486 | 5,074 | Double bass |

Measured. The seven sources encode one sounding interval per instrument. The audit compared both diatonic steps and semitones, including any octave already carried by the clef. It examined every exported interval in roster order. The printed-name reader uses optical character recognition (OCR).

Measured. The starting writer applied six intervals across 274 staff rows. All agreed with the sources. The revised writer applied fifteen, with zero wrong sounding intervals. All 480 physical staff rows receiving a transpose agreed with their position-matched source instrument. Three literal XML transpositions differed from the sources. All three are Brahms double basses. The sources use an octave-down clef. The detector supplied an ordinary bass clef, and the exporter supplied the octave through transposition.

Measured. The reviewer's saved app projects also improved. They use the service's own PDF layout, symbol and event stages. Re-export reran the current label reader on the saved pixels.

| App project | Matched notes before → after | Notes F1 before → after |
|---|---:|---:|
| Beethoven 21/3 | 2,329 → 2,487 | 0.8435 → 0.9008 |
| Brahms 98/2 | 4,434 → 6,005 | 0.6284 → 0.8510 |

## Seven changes

1. A doubtful staff assignment withholds the interval for each part that could receive or lose that staff. The matcher checks every path within the existing one-point margin. A resolved layout split leaves uniquely placed instruments eligible. Earlier serialized scores with score-wide flags retain the older conservative export.
2. The fullest system seeds the roster. A later named entrant fits between observed neighbours, using order across systems and bracket membership. The late trombones receive their own parts and rests before entry. Without names, identical staff counts can hide a substitution. The stitcher keeps the existing roster when it cannot identify another player.
3. A shared staff exports once under its joint label. Examples include “Fl. a 2”, “Fl. 1.2”, “2 Flauti” and “Cor. (F) 1.2”. If the players also appear separately, their individual parts hold the separate passages. Both rest during the joint passage. This preserves chords and divided writing without duplicating notes or allocating an unmarked voice to a player. A bare “a 2” can inherit a family from a single ordered player pair between known neighbours.
4. The table below supplies the candidate intervals. Keyless brass can use an explicit crook confirmed on two distinct systems. The pre-existing weakest-character threshold for keyed OCR is 0.90. A duplicate crop cannot supply a second system. A generic abbreviation cannot confirm a crook. Conflicting readings, a nonzero written signature, or an ambiguous assignment veto this exception. C horns remain flagged.
5. The instrument supplies its octave through ordinary clef changes. A double bass in tenor clef still sounds an octave down. A cello stays at written pitch. When an explicit octave clef supplies the shift, the writer cancels the redundant transposition there and restores it at an ordinary clef.
6. Brackets and braces around distinct score parts become numbered MusicXML part groups. Wider systems supply the group boundaries first. A reduced group contained within one already seen adds no duplicate. A keyboard or harp on two staves keeps MusicXML's default multi-staff brace. The notes retain written pitches. The transpose element gives their sounding interval. [MusicXML 4.0 part groups](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/part-group/) and [transpositions](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/).
7. Without names, an oversized box can contain successive reduced systems. Repeated copies of the opening's distinctive closing section locate their boundaries. Its bracket must enclose fewer staves than the full opening. Clefs must agree in order, allowing omitted players and a bass-to-tenor clef change. A shortened or changed section also needs a gap larger than its internal gaps at the proposed cut. Each piece must fit the roster. A cut cannot cross any bracket. Anonymous staves receive no instrument names or playback intervals.

Measured. Changes 2 through 6 added coverage without moving pooled F1 on these seven movements. Fixtures exercise each case. The new keyless-brass exception found no repeated explicit crooks in these predicted labels.

My reading. A joint part preserves what is printed. Assigning its individual voices to players would require additional evidence. The score stage has no fields for group boundaries or repeated label evidence. The app rebuilds these from saved page stages on export. A standalone serialized score can recover only intervals supported by its names, flags, keys and clefs.

## Instrument intervals

The signs below run from written to sounding pitch. “Key” requires agreement with at least two named concert-pitch references and a strict majority at every signature change. “Crook” also permits the two-system exception on keyless treble-clef brass. “Clef” means the instrument octave still required after reading the printed clef.

| Part | Sound of written C4 | MusicXML (diatonic, chromatic, octaves) | Source rule |
|---|---|---|---|
| A clarinet | A3 | −2, −3, 0 | Key, low A |
| B-flat clarinet | B♭3 | −1, −2, 0 | Key, low B♭ |
| E-flat soprano clarinet | E♭4 | +2, +3, 0 | Key, high E♭ |
| B-flat bass clarinet | B♭2 | −1, −2, −1 | Key, treble-clef bass clarinet |
| English horn | F3 | −4, −7, 0 | Key, F alto oboe |
| Alto flute | G3 | −3, −5, 0 | Key, G alto flute |
| Horn in A | A3 | −2, −3, 0 | Crook, descending minor third |
| Horn in G | G3 | −3, −5, 0 | Crook, descending fourth |
| Horn in F | F3 | −4, −7, 0 | Crook, descending fifth |
| Horn in E | E3 | −5, −8, 0 | Crook, descending minor sixth |
| Horn in E-flat | E♭3 | −5, −9, 0 | Crook, descending major sixth |
| Horn in D | D3 | −6, −10, 0 | Crook, descending minor seventh |
| Horn in German H | B2 | −1, −1, −1 | Crook, descending minor ninth |
| Horn in B-flat basso | B♭2 | −1, −2, −1 | Crook, descending major ninth |
| Horn in C | C3 or C4 | Unresolved | High and low C both occur |
| Trumpet in A | A3 | −2, −3, 0 | Crook, descending minor third |
| Trumpet in B-flat | B♭3 | −1, −2, 0 | Crook, descending second |
| Trumpet in D | D4 | +1, +2, 0 | Crook, rising second |
| Trumpet in E-flat | E♭4 | +2, +3, 0 | Crook, rising minor third |
| Trumpet in E | E4 | +2, +4, 0 | Crook, rising major third |
| Trumpet in F | F4 | +3, +5, 0 | Crook, rising fourth |
| Piccolo | C5 | 0, 0, +1 | Clef, octave higher |
| Contrabassoon | C3 | 0, 0, −1 | Clef, octave lower |
| Double bass | C3 | 0, 0, −1 | Clef, octave lower |
| Cello | C4 | No transpose | Concert pitch in bass and tenor clefs |

The interval table follows the published written-to-sounding rules for orchestral instruments. The bass clarinet entry assumes treble notation. Historical bass-clef conventions differ. The high or low register matters even when the concert key signature agrees. [University of Texas at El Paso instrument tables](https://utminers.utep.edu/charlesl/transpose.html).

Fa, Sol and La mean F, G and A. Sib and Mi b denote B-flat and E-flat. German B denotes B-flat in a German label. H denotes B natural, and Es denotes E-flat. An isolated English B can be ambiguous. The fixed-do spellings and the keyless-brass convention follow music theory. [Carnegie Mellon transposition notes, pp. 5–7](https://www.andrew.cmu.edu/user/johnito/music_theory/transp/Transposition.pdf).

My reading. The roster weights and near-tie margin came from the first study below. The closing-bracket rule and its treatment of partial groups were developed on this validation panel. They are engraving and detector heuristics. The threshold of two systems for an explicit crook is an evidence decision. The intervals themselves were taken from the instrument sources.

## Paired measurements for each change

Each table compares the preceding change with the next. Equal measurements appear once. The first four columns omit all names. “Predicted” uses the frozen reader stages. “True” uses the rendered stage labels. “Inferred” assigns staff identities. “Supplied” uses position-matched reference identities. The named export uses predicted pages and accepted OCR.

Within each comparison, inferred and supplied identities use the same system boundaries. Change 7 repairs boundaries in both predicted corners. The true-page corners retain the rendered system boundaries. F1 is pooled over notes.

<details>
<summary>1. Part-specific interval decisions</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.8435 → 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.6377 → 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7105 → 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.7992 → 0.8347 |

</details>

<details>
<summary>2. Union of named staves</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.8347 |

</details>

<details>
<summary>3. Shared player labels</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.8347 |

</details>

<details>
<summary>4. Historical transpositions and keyless brass</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.8347 |

</details>

<details>
<summary>5. Instrument octave across clefs</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.8347 |

</details>

<details>
<summary>6. MusicXML groups and transpose</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 | 0.7460 | 0.7981 | 0.8040 | 0.8347 |

</details>

<details>
<summary>7. Matching without printed names</summary>

| Movement | Predicted, inferred | Predicted, supplied | True, inferred | True, supplied | Named export |
|---|---:|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 | 0.9287 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 | 0.9698 |
| Beethoven 21/3 | 0.7823 | 0.8435 | 0.7834 | 0.8446 | 0.9008 |
| Beethoven 21/4 | 0.8405 | 0.8529 | 0.8453 | 0.8577 | 0.9273 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 | 0.7320 |
| Brahms 98/2 | 0.1256 → 0.6324 | 0.5938 → 0.6377 | 0.7748 | 0.7801 | 0.8676 |
| Brahms 98/4 | 0.3025 → 0.7045 | 0.7079 → 0.7105 | 0.7808 | 0.7870 | 0.7490 |
| Pooled | 0.6110 → 0.7450 | 0.7460 → 0.7508 | 0.7981 | 0.8040 | 0.8347 |

</details>

## Regression panels and schema

Measured. Each change was checked against serialized part-bars, including unscored markings. The totals below count emitted XML measures. Reference score lengths in the earlier evaluation differ.

| Panel | Pages | Exported part-bars per run | Changed with names | Changed without names |
|---|---:|---:|---:|---:|
| Rendered quartets, 18 scores | 595 | 60,650 | 0 | 0 |
| Rendered songs, 20 scores | 56 | 2,139 | 0 | 0 |
| Guarded quartet scan pages, two works | 70 | 6,340 | 0 | 0 |

Measured. An intermediate rule also split boxes at whole-ensemble brackets. Without names it changed 17,732 part-bars in three quartet scores. Restricting this evidence to a section inside the ensemble removed those changes.

Measured. The project comparator read all seven named exports. Nested brackets, braces and transposition passed the local MusicXML 4.0 schema fixture. Six complete movement exports passed the schema.

Measured. Beethoven 21/1 already failed at bar 111 in the starting export. Two repeat-ending stops share a barline in each of 18 parts. The same defect occurs in seven quartet guard scores. A separate exporter repair validated all seven movements and changed 68 quartet part-bars. The seven requested changes preserve the guard bars. The ending repair is available independently.

Not tested. The movements belong to two symphonies. No independent orchestral scan cohort was available. A shared staff, a never-tutti trombone and the newly listed crooks have fixture coverage. Their frequency and recognition on damaged orchestral scans remain unknown.

Measured. The packaged Linux engine passed its four smoke inputs with and without the label reader. All five symbol files matched the references byte for byte. The trio image, quartet PDF and title-and-music PDF gained one bracket each. Removing only these group declarations reproduced their original XML trees.

## Reproducing this round

The study uses the first round's frozen layouts, symbols and assembled events. It reads only the pinned validation cohort. The real-page path uses the validation guard. The submitted job snapshots its source directory and installs the pinned comparison code in that snapshot.

Run the baseline at the reviewed commit. Supply its job ID as the third argument for every subsequent change. An empty second argument uses the earlier OCR cache. Use `refresh` for a changed label vocabulary. Subsequent changes can reuse that job's label cache by ID.

```sh
sbatch -o "$SCORISTA_LOGS/night/orch-parts/round-two-%j.out" jobs/parts_round_two.sbatch "$baseline_src"
sbatch -o "$SCORISTA_LOGS/night/orch-parts/round-two-%j.out" jobs/parts_round_two.sbatch "$change_src" refresh "$baseline_job"
sbatch -o "$SCORISTA_LOGS/night/orch-parts/round-two-%j.out" jobs/parts_round_two.sbatch "$next_src" "$label_job" "$baseline_job"
```

Measured. Each stage was replayed from the reviewed commit with its tests first. The respective new suites had 2, 2, 11, 16, 2, 1 and 1 failing cases before implementation. Each subsequent stitch suite passed. The final stitch replay passed 226 tests. The full CPU suite passed 1,437 tests with six skips. Three skips require PyTorch and three are slow renders.

## First-round record

The following measurements and implementation descriptions refer to first-round commit `ef88bc8`. The second round started from the reviewed commit `99ff71f`. Its score-wide veto, roster construction and octave eligibility were revised above.

Measured. Assembled notes F1 rose from 0.5934 to 0.7992 across 315 rendered pages. All seven movements improved. The matcher identified 6,060 of 6,061 detected staff rows.

| Validation movement | Pages | Review | Printed names branch | New assignment and writer |
|---|---:|---:|---:|---:|
| Beethoven Op. 21/1 | 65 | 0.8483 | 0.8483 | 0.9287 |
| Beethoven Op. 21/2 | 22 | 0.8242 | 0.8242 | 0.9698 |
| Beethoven Op. 21/3 | 17 | 0.6639 | 0.8062 | 0.8435 |
| Beethoven Op. 21/4 | 33 | 0.7364 | 0.8120 | 0.9273 |
| Brahms Op. 98/1 | 105 | 0.6841 | 0.6841 | 0.7320 |
| Brahms Op. 98/2 | 17 | 0.1256 | 0.1256 | 0.6377 |
| Brahms Op. 98/4 | 56 | 0.3025 | 0.3025 | 0.7105 |
| All notes pooled | 315 | 0.5934 | 0.6085 | 0.7992 |

Measured. The three columns found 38,927, 39,918 and 52,425 notes. Each had 65,511 output notes against 65,682 expected. Exact part-bars rose from 23,677 to 29,058 of 35,600.

F1 counts a match on sounding pitch, onset, duration and grace status. It equals twice the matches divided by the combined reference and output note counts.

### Changing only staff identity

Measured. Giving predicted staves their true identities gains 0.1526 pooled F1 in the review pipeline. The three constant-roster movements gain zero. Their remaining losses have other causes.

| Movement | Predicted pages, guessed IDs | Predicted pages, true IDs | True pages, guessed IDs | True pages, true IDs |
|---|---:|---:|---:|---:|
| Beethoven 21/1 | 0.8483 | 0.8483 | 0.8659 | 0.8659 |
| Beethoven 21/2 | 0.8242 | 0.8242 | 0.8526 | 0.8526 |
| Beethoven 21/3 | 0.6639 | 0.8435 | 0.6650 | 0.8446 |
| Beethoven 21/4 | 0.7364 | 0.8529 | 0.7392 | 0.8577 |
| Brahms 98/1 | 0.6841 | 0.6841 | 0.7434 | 0.7434 |
| Brahms 98/2 | 0.1256 | 0.5938 | 0.6256 | 0.7801 |
| Brahms 98/4 | 0.3025 | 0.7079 | 0.6570 | 0.7870 |
| Pooled | 0.5934 | 0.7460 | 0.7398 | 0.8040 |

Measured. The table keeps each page arm's system grouping and bar decisions fixed. All four columns use the old writer and receive no text. On true pages, the builder sees the original cells and events with only the staff IDs removed.

Measured. Row accuracy counts detected staves. The score F1 denominator includes all reference notes. Each predicted middle line matched a distinct true line on the same page. The largest distance was 0.713 staff spaces. Only the part ID crossed into the oracle arm.

Measured. Three Brahms detector boxes combine successive systems. The same instrument recurs within each box. The old builder keeps the first reading of a duplicated part-bar. This leaves 64,940 notes with oracle IDs, against 65,511 with guessed IDs.

Measured. Directly setting or clearing IDs through the old public entry point reproduced 27 of the 28 score cells above. Clearing them also enables system joins. On true Beethoven 21/3 that path scored 0.1749, bringing the pooled true-pages/guessed-IDs corner to 0.7192.

My reading. That extra loss belongs to grouping. The fixed-system comparison isolates assignment. The review's 0.9167 is a mean over single-page comparisons against processed true pages. Its pooled page F1 is 0.8854. Neither uses the full OpenScore score as its reference.

### What the true pages lose

Measured. Supplying only the source MusicXML transposition to each true-page output raises F1 from 0.8040 to 1.0000. All 12,875 previously missed notes match. Every reference part in this panel has at most one distinct interval.

| Part kind | Notes lost to keyed interval | Notes lost to octave-only interval | Key metadata differences | Clef metadata differences |
|---|---:|---:|---:|---:|
| Flute | 0 | 0 | 1,105 | 0 |
| Oboe | 0 | 0 | 1,073 | 0 |
| Clarinet | 3,832 | 0 | 1,032 | 0 |
| Bassoon | 0 | 0 | 1,209 | 84 |
| Contrabassoon | 0 | 0 | 60 | 0 |
| Horn | 2,968 | 3,023 | 745 | 4 |
| Trumpet | 1,010 | 0 | 544 | 0 |
| Trombone | 0 | 0 | 207 | 0 |
| Timpani | 0 | 0 | 61 | 0 |
| Violin | 0 | 0 | 1,504 | 0 |
| Viola | 0 | 0 | 669 | 20 |
| Cello | 0 | 0 | 673 | 14 |
| Double bass | 0 | 2,042 | 587 | 0 |
| Total | 7,810 | 5,065 | 9,469 | 122 |

Measured. Key, clef and other causes each account for zero remaining missed notes in every row. The supplied true events already specify their written pitches. Key and clef metadata still change exact-bar results. Printed accidentals, ties and meter also enter that measure.

Measured. The review supplied events without links to marks or timed signs. The fallback mistook ordinary note accidentals for signatures and moved some opening signs to the bar end. The stitcher now uses the page assembler's sign ownership and onsets for these legacy pages. It retains the original events.

Measured. With true IDs and printed names from the true text, the revised writer scored 0.8637. Key differences fell to 56 and clef differences to two. This diagnostic gives the writer more information than the app receives.

### Following a reduced system

The opening system supplies the ordered roster when it shows the full ensemble. A later fuller system can supply missing rows. An anonymous box larger than the opening gives unreliable bracket and key evidence.

The recognizer checks the complete printed name and its owner. English, French, German and Italian aliases map abbreviations to instruments. Player numbers distinguish violin I and II. “a 2” means both players. “Vc. e Cb.” identifies a shared cello and bass line.

On export, a project with the revised reader rechecks older automatic labels from saved pixels and preserves manual corrections. Without the reader, previously verified labels remain usable.

An explicit name or part ID anchors a row. Three uniquely identified labels in the same increasing order can corroborate an abbreviated system on its first appearance. Shorter automatic readings retain the existing repeated-system check. Conflicting readings can leave a part unnamed.

A bracket or brace can narrow the candidate rows to an instrument family. Labelled neighbours locate that family when several groups share a shape. A confirmed keyboard brace keeps two adjacent staves together, subject to stronger name and ID evidence.

For each visible row, the dynamic program either takes the next available roster row or skips it. A skip leaves a resting part. The program retains the two highest-scoring distinct assignments at each step. This gives the exact two leaders without enumerating all subsets.

A compatible printed identity scores 16 points, family-group membership 4, clef 2 and written key 1. Contradictions subtract the corresponding weight. Missing evidence contributes zero. Order is mandatory. With equal staff counts, there is exactly one ordered assignment.

When the leaders differ by at most one point, the first differing staff keeps the higher slot. The system gets a `parts` flag. Its bar index identifies where to inspect. A clearly assigned reduction still gets a hidden-staves flag.

Measured example. Beethoven 21/3, page 3 shows 11 of the opening 18 rows. “Ob 1” and “Ob 2” identify roster rows 3 and 4. Exactly two opening rows precede them. This puts the two unread top labels on flute 1 and flute 2.

“Bsn 1” and “Bsn 2” identify rows 7 and 8. The bracketed strings occupy rows 14 through 18. The two clarinets, two horns, two trumpets and timpani receive rests. All eleven assignments agree with the position-matched IDs.

If an oversized box restarts the printed order, the matcher checks for repeated independent instruments on both sides. A cut must leave room for each reduction and preserve every observed bracket. The largest intervening staff gap breaks a boundary tie. A layout flag records the split.

### Playback pitch and conflicting evidence

The writer keeps the printed notes. It writes the sounding interval separately in MusicXML. Keyed A and B-flat clarinets, F/E/E-flat horns and B-flat/D/E/E-flat trumpets have explicit candidate intervals.

At least two named concert-pitch parts must corroborate the interval. A strict majority must agree at each signature change. The writer carries each signature until its next change. Conflicting signatures or any part or layout doubt withhold the interval for the score. On Brahms 98/2, the predicted layout needed splits. All 401 row IDs scored correctly, yet the writer withheld intervals. Its true-layout export with printed names scored 0.9748.

A named piccolo in an ordinary treble clef sounds one octave higher. Double bass and contrabassoon in an ordinary bass clef sound one octave lower. An explicit octave clef already moves the pitch. The writer requires compatible clefs throughout to add an instrument octave.

Measured. Beethoven writes the double bass with an ordinary bass clef and a downward octave interval. Brahms writes its octave in the clef. Applying both would lower the Brahms bass twice. The named C horns in these references sound an octave low. The printed “C Horn” alone leaves high versus low C unresolved.

Measured. Brahms 98/1 opens with one sharp in the concert parts and four flats in both E trumpets. The reference specifies a rising major third. Those signatures do not corroborate that interval. The A clarinets' rendered signatures agree for 432 bars, then coincide with the concert signature for nine bars. The source retains its A-clarinet interval.

My reading. A separately keyed brass staff, a keyless natural horn and a conversion discrepancy can all defeat a common-key check. These disagreements remain visible. The writer leaves these intervals unresolved.

### Tuning and held-out movements

Measured. Each fit tried bracket weights 4, 6 and 8, crossed with near-tie margins 0, 1 and 2. The objective was correctly assigned physical staff rows. Names, clefs and signatures retained their prespecified weights.

| Movements used to choose costs | Held-out movements | Correct rows | Correct rows in reduced systems | Held-out assembled F1 |
|---|---|---:|---:|---:|
| Beethoven 1, 3 and Brahms 1, 2 | Beethoven 2, 4 and Brahms 4 | 2,104/2,105 | 1,018/1,019 | 0.8319 |
| Beethoven 2, 4 and Brahms 4 | Beethoven 1, 3 and Brahms 1, 2 | 3,956/3,956 | 446/446 | 0.7775 |

Measured. All nine settings tied on each fit. Ties preferred the smallest bracket weight and a margin of one point, the weight of a key signature. Both fits selected 4 and 1. Only the positional evaluator sees true IDs.

Measured. The one incorrect row was staff 5 on Brahms 98/4, page 13. It went to clarinet 1 instead of clarinet 2. Its system received a `parts` flag. The other 1,464 rows of reduced systems matched. Full systems contributed 4,596 rows.

My reading. These splits test cost selection within two symphonies. The parser, repair rules, confidence checks and playable intervals were developed with access to validation findings. The folds share composers, instrumentation and engraver. They provide no independent estimate for a new symphony.

### Regression panels and smoke inputs

| Panel | Pages | Notes F1 before and after | Exact part-bars before and after | Changed part-bars |
|---|---:|---:|---:|---:|
| Rendered quartets, 18 scores | 595 | 0.9176 | 41,265/47,196 | 0 |
| Rendered songs, 20 scores | 56 | 0.8503 | 1,664/2,123 | 0 |
| Guarded quartet scans, two works | 70 | 0.8885 | 4,616/6,336 | 0 |

Measured. Every serialized part-measure matched after XML canonicalization, including unscored markings. This held against the review baseline and the printed-names branch. The changed part-bar list is empty for every work.

Measured. An intermediate rule trusted a five-row box in a quartet with 244 four-row systems. It changed 3,172 output part-bars and introduced differences in 219 previously clean reference part-bars. Another trial carried keys forward from uncertain row assignments. The final rule requires an identified larger roster for bracket and signature evidence. A later key is learned only on an identified staff. These guard failures informed the rule.

Measured. On Linux, the bundled engine with the original smoke models reproduced all four reference MusicXML files and all five symbol files byte for byte. With the optional printed-name reader installed, the five symbol files and the title-and-music export still matched byte for byte.

| Smoke input with the optional reader | Intended XML differences from the committed reference, in part order |
|---|---|
| Trio image | Names become Violin, Viola, Violoncello. |
| Quartet PDF | Names become Violin 1, Violin 2, Viola, Violoncello. |
| Orchestral image | Names become Fl 1, Ob 1, Cl 1, Bsn 1, Hn 1, Hn 2, Vln 1, Vln 2, Vla, Vc, Cb. Part 11 gains a downward octave. |
| Title-and-music PDF | Identical bytes. |

Measured. Removing those name replacements and the bass's transpose element makes the four XML trees equal. The bass keeps its written notes. Its interval has diatonic and chromatic zero and an octave change of −1.

Measured. The full CPU test suite passed 1,391 tests. Three slow rendering tests and three tests requiring PyTorch were skipped.

Not tested. There are no real orchestral scans in validation. The 70 guarded pages contain quartets. The panel has no piccolo. Its playback rule has a synthetic test. Coverage of the new multilingual spellings on damaged scans remains unmeasured. Mac hardware, Core ML and signed-app execution were outside this Linux reference run.

### Reproducing the comparisons

Use the CPU allocation in the supplied job. Run each mode after its inputs finish. The checkout needs the final layout-review prediction cache, the existing printed-name weights and the pinned validation renders. The real scan reader resolves each page and its MusicXML through the validation guard.

```sh
mkdir -p "$SCORISTA_LOGS/night/orch-parts"
for mode in cache labels corners fixed attribution before after original guards folds known smoke
do
    sbatch --wait -o "$SCORISTA_LOGS/night/orch-parts/$mode-%j.out" jobs/hidden_parts.sbatch "$mode"
done
```

The cache mode reassembles stored layout and symbol predictions. It runs the starting branch's name reader on the matching pixels. The labels mode repeats recognition with the revised vocabulary. Sealed split tables and sealed works are unnecessary.

The corners and fixed modes use the review stitcher at commit `08b4a1e`. The before mode uses the printed-names branch at `1aaaaf8`. Rendered comparisons use the review evaluator at `1e59dff5`. The guarded comparison uses the original real-page measure, one page at a time.

The attribution mode changes only the interval on the old true-page export. The known mode supplies the new writer with true pages, true IDs and printed instrument strings. The guards mode compares each output part-measure in both baselines against the final export.
