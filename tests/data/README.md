# Test data

Small scores used by the tests in `tests/generator/` and `tests/formats/`, and the
end-to-end fixture `fixtures/trio` built from `fixture_trio.mei`. Only files that are in the
public domain, or written for this project, are committed here.

| file | source | licence |
|---|---|---|
| `stress.mei` | written for this project (copy of `spikes/label_extraction/scores/stress.mei`) | project file |
| `fixture_trio.mei` | written for this project: the score of the stage file format fixture `fixtures/trio` (see `docs/formats.md`, section 14) | project file |
| `edge_cases.mei` | written for this project: cross-staff notes at a clef change, a slur over four systems, hidden notes under a visible beam | project file |
| `layout_quartet.mei` | written for this project: a bracketed four-staff group, every barline kind the layout names, a courtesy time signature at a system end, a hairpin over a system break, all text roles but lyrics | project file |
| `layout_orchestra.mei` | written for this project: twenty staves (too tall for A4 at Verovio's default size), one group symbol, staves that rest for a whole system | project file |
| `events_cases.musicxml` | written for this project: what Verovio's MusicXML import loses or changes and the writer must keep (a triplet, a 9-in-4 group, a hidden rest filling a voice, an unprinted staccato, a detached-legato, a unison, an octave line, a tie, a chord with one hidden note, a slur over a barline) | project file |
| `eval_cases.musicxml` | written for this project: the evaluation tests' score (two parts, two voices, a chord, a grace note, a triplet, ties, a hidden and a visible rest, a clef change inside a bar, an articulation, printed accidentals) | project file |
| `layout_song.musicxml` | written for this project: MusicXML credits with `credit-type`, a voice with lyrics, a two-staff piano | project file |
| `Schubert_Lindenbaum.mei` | MEI Sample Collection, via verovio.org: `https://raw.githubusercontent.com/rism-digital/verovio.org/d2da5e50270ff1aacf223a8180add56458b64ac1/examples/downloads/Schubert_Lindenbaum.mei` (SHA-256 `e157030edf3946fe3532ca5b0ea6bdde6e48b10e2bfd94d7393f93c41b8b3516`) | the file's `<availability>` reads: "This encoding is in the public domain. However, the sources used to create it may be under copyright. We believe their use by the MEI project for educational and research purposes is covered by the Fair Use doctrine. However, we will remove any material from the project archive when requested to do so by the copyright owner." Schubert's song (1827) is out of copyright. |

The other five scores of the prototype's test set (`Accidentals.xml`,
`Notations.xml` and `Bach_Invention_No_1_BVW.772.xml` from verovio.org, which
states no licence; `schoenberg_op19_2.xml` and `mazurka06-2.krn` from the
music21 corpus, whose licence varies per file) are not committed.
`tests/generator/fetch_scores.py` downloads them, pinned to a commit or tag and
checked by SHA-256, to `$SCORISTA_DATA/test_scores/label_extraction/`; only
`pytest -m slow` needs them.
