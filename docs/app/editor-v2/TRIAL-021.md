# Trying Scorista 0.2.1-beta.2

A five-minute tour for musicians moving from [0.2.0-beta.1](TRY.md). The editor works offline. This build uses the same recognition models and adds ways to inspect and repair their readings.

**Before you start**, quit the previous build. Keep it in place and copy this test app into a different folder. Open only one copy at a time. Check **Scorista → About Scorista** for version **0.2.1-beta.2**. The two versions share a document library. Import your PDF again as a new document and leave existing projects intact.

The Mac build requires Apple silicon and macOS 15 or later. It is signed ad hoc and lacks Apple notarization. See [Apple’s guidance on downloaded apps](https://support.apple.com/en-us/102445) if macOS displays an alert.

## Find a bar

1. Open a familiar page with **⌘O**. Once reading finishes, click **Review notes** beside **Export…**.
2. If **Instruments** opens first, compare the proposed names with the left margin. Click a name to correct it, then follow the questions. **Skip** takes you to the notes and leaves those checks open.
3. Click a bar in the miniature score or press **D** for the next doubtful bar. Read the reason at the right. Hold **Space** to see the scan without overlays.
4. A missing instrument name can affect an entire part. The editor now shows this notice once above the music and again at export. Hiding the notice leaves the question open.

## Change a note by hand

Click its head in the enlarged scan, its head in **Reading**, or its symbol under the engraved staff. In 0.2.1-beta.2 the hollow center of a half or whole note in **Reading** selects it as well. The box and the note name at the right identify the selection. If you see a rest, select a pitched note before trying the pitch or tremolo buttons.

| Action | Key or control |
|---|---|
| Move one staff position | ↑ or ↓. Hold Shift to move an octave. |
| Change pitch spelling | Click ♭, ♮ or ♯. Click the same sign again to clear it. |
| Change duration | Click the note value, or press **0** whole, **1** half, **2** quarter, **3** eighth, **4** sixteenth or **5** thirty-second. |
| Add or remove a dot | **.** |
| Select the previous or next event | **J** or **K** |
| Add a missing note or rest | **N** or **R**, choose its length, then click the staff. For a chord, align the new head above or below a note. **Esc** leaves the tool. |
| Change a note to silence | **Make rest** preserves its duration. **Delete** removes the selected note or rest. |
| Try a change and take it back | **⌘Z** undoes, **⇧⌘Z** redoes. **Original** shows the first reading. Choose **Current** to continue editing. |

## Try a suggestion

On some doubtful bars a reason and **Apply** now appear together. Compare with the scan first. A four-beat reading can still have wrong notes. If the proposed reading is wrong, continue manually. Scorista leaves it alone until you choose **Apply**.

- On a beam, compare the two ends with the notes inside. Applying the suggested values can change several notes at once. One **⌘Z** reverses the group.
- An *a 2* marking can be mistaken for a duplet. **Ignore the 2 for rhythm** takes the numeral out of the rhythmic reading. Check for a real tuplet first. The words themselves are not added to the export.
- **Keep one copy of the note** removes a possible duplicate at the same pitch. Check for a true unison first. The length of the bar stays the same.

## Correct a performance sign

**Tremolo** sits beside **Fermata**. Choose **Single** for repeated strokes on one note. Choose **Pair** on the first of two eligible adjacent notes for alternation. Match the stroke count to the scan. The two notes share one written length. Changing the value of either changes both. **No tremolo** restores the two full durations, so check the beat count again.

Select a note, chord or rest and click **Fermata** to add or remove a hold. Check the engraving above the selected event. The hold goes into MusicXML. Playback leaves the bar at its written length.

## Repair an ensemble and export

A system contains the staves that play together. If Scorista puts strings after the winds when they should play together, choose **Instruments → Split or join systems…** and click **Join** above the strings. If it combines two successive lines, click **Split** above the first staff of the next line. Choose **Done**. Check the names, barlines and the first notes on both sides. Undo if the groups are wrong.

Press **P** for the bar, **L** to include the preceding bar or **⇧P** for the ensemble. **Return** marks a bar checked and advances. **C** checks or reopens it in place. Edits save independently of that check. Open **Export…** or press **⌘E**, review the counts and notices, choose **MusicXML, uncompressed** and click **Export**. Check the exported passage in your usual notation program.

## What to report

A useful example includes the version, instrument, page and bar, the expected reading and what the app did. Include whether the change survived export. Note any correct music that a suggestion would have damaged. Share an excerpt only if you have permission.

## Returning to the earlier beta

The earlier beta cannot read a history with a new tremolo, fermata, paired duration or system edit, even after undo if redo still holds the command. Keep working on that project in this version or reopen the untouched older project in the previous version. The [development report](REVIEW-020.md) covers the evidence and compatibility test.
