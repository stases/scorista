**Scorista 0.2.1-beta.2** · Mac with Apple silicon · macOS 15 or later

Try the correcting editor on a score you know. Scorista reads PDFs and page images locally and exports MusicXML.

**Use a fresh import.** This beta shares your document library with earlier builds. Version 0.2.0-beta.1 cannot open a project with a new kind of edit in its undo or redo history. Keep older projects intact.

### What changed since 0.2.1-beta.1

In **Review notes → Reading**, click the middle of a half or whole note. The hollow center now selects the note just like its outline. Try **↑** for pitch, **3** for an eighth note, then **⌘Z** to undo.

### Other changes since 0.2.0-beta.1

- **Review notes** can now suggest a rhythm change or flag a possible duplicate. Read the reason and compare the scan before choosing **Apply**. One undo reverses the entire suggestion.
- Select a note to set **Tremolo** or a note or rest to toggle **Fermata**. The score and MusicXML keep these signs. **Play bar** sounds measured tremolos and keeps the written time at a fermata.
- **Instruments → Split or join systems…** lets you decide which staves play together. Check the names and bar numbers afterwards.
- Score-wide warnings appear together. **D** moves between doubtful bars. Check pitches and accidentals even when the beats add up.

### Try it

1. Quit Scorista. Download the **arm64 DMG** from Assets and copy the app into a separate folder so you can keep your previous build.
2. The app has an ad hoc signature and lacks Apple notarization. If macOS displays an alert, see [Apple’s guidance for opening downloaded apps](https://support.apple.com/en-us/102445).
3. Import a fresh copy of the PDF. Choose **Review notes**, try an edit and press **P** to hear the bar.
4. Follow the [five-minute tour](https://github.com/stases/scorista/blob/app-v0.2.1-beta.2/docs/app/editor-v2/TRIAL-021.md) and open an export in your notation program.

For feedback, include the instrument, bar number and what you expected to see or hear. The [technical review](https://github.com/stases/scorista/blob/app-v0.2.1-beta.2/docs/app/editor-v2/REVIEW-020.md) explains the changes, tests and remaining limitations.
