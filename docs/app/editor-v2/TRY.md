# Try the correcting editor

For **0.2.1-beta.2**, start with the [new trial guide](TRIAL-021.md).

This guide covers the published **0.2.0-beta.1**. The download and the original editor branch both predate the [new corrections and musician’s tour](REVIEW-020.md). To try development changes, use a separate copy of the project. The beta cannot replay new operation types, even when they are in redo history.

| Way | Time |
|---|---|
| Download the test build | about 2 minutes |
| Build branch `sa/editor-1` from your clone | about 5 minutes |
| The tour below | about 5 minutes |
| Go back to 0.1.4 | about 2 minutes |

Terms: a part-bar is one part in one bar. "Checked" means you said the notes of that bar are right. The instruments step is the screen that shows which staff is which instrument.

## The quick way: download the test build

Close Scorista first. Then:

1. Download `Scorista-0.2.0-beta.1-arm64.dmg` from https://github.com/stases/scorista/releases/tag/app-v0.2.0-beta.1 (under Assets).
2. Open the dmg and drag Scorista onto Applications. Click Replace when the Mac asks.
3. Run `xattr -dr com.apple.quarantine /Applications/Scorista.app` in Terminal, then open Scorista.

The app is not signed with an Apple developer certificate, so the Mac refuses the first open without step 3. Instead of step 3, open the app once, click Done, then click Open Anyway in System Settings > Privacy & Security.

The test build replaces the installed 0.1.4: it has the same app name and bundle id (`org.scorista.viewer`). Your documents stay where they are (in `~/Library/Application Support/Scorista`), and the test build opens them. It writes nothing into a document until you make the first correction.

A copy from the dmg does not update itself. Scorista > Check for Updates… shows one sentence: clone the repository and run packaging/build-mac.sh once. It offers no update, so it cannot replace the test build with main. If you follow that sentence, run it on branch `sa/editor-1` (next section): a build of main replaces the editor with main.

## Go back to 0.1.4

Download `Scorista-0.1.4-arm64.dmg` from https://github.com/stases/scorista/releases/tag/app-v0.1.4, drag it onto Applications and click Replace. Run the same `xattr` command.

0.1.4 opens every document, also one with corrections. It does not know the corrections file: it shows and exports what the app read, without your corrections. The corrections stay in the document, and the test build shows them again when you install it again. Not tested on a Mac.

## The clone way: build the branch on the Mac

Close Scorista first. Your clone must have no changes of its own.

```
cd ~/Documents/scorista
git fetch origin
git switch sa/editor-1
packaging/build-mac.sh
```

`git switch sa/editor-1` makes a local branch that follows `origin/sa/editor-1`. The build installs the app in /Applications. Check for Updates then follows `sa/editor-1`.

To go back to main from the clone:

```
cd ~/Documents/scorista
git switch main
git pull --ff-only
packaging/build-mac.sh
```

Check for Updates then follows main again. Your documents stay; main treats the corrections as 0.1.4 does (above).

## Five-minute tour

1. Open a PDF of chamber music: File > Open… (⌘O). Wait until all pages are read.
2. Click "Review notes". The editor opens on the first bar of the top part.
3. Step with ← and →. A bar marked "Doubtful" says why in the right panel.
4. Fix a rhythm: click a note, then press a digit (0 whole, 1 half, 2 quarter, 3 eighth, 4 sixteenth). Period adds a dot.
5. Fix a pitch: select a note, press ↑ or ↓.
6. Add a very high note: press N, move the pointer far above the staff on the scan, click.
7. Listen: press P for the bar, L with the bar before.
8. Press Return: "Mark checked · Next" marks the bar checked and goes on.
9. Undo anything with ⌘Z, redo with ⇧⌘Z.
10. Export: ⌘E. The sheet lists checked and unchecked bars per part; click "Export".
11. Open an orchestral PDF (5 or more staves in a system). Click "Review notes".
12. If the app is unsure about an instrument, the "Instruments" step opens first with one question card.
13. Answer the card, or click a name beside a staff to change it. "Correct the notes" goes to the notes.
14. "Instruments" in the toolbar of the notes opens the step again.
15. The switch "Ask when unsure / Decide automatically": press ⌘, in a document, or use "…" in the Instruments step.

"Decide automatically" ignores your answers and exports what 0.1.4 exports. Your answers stay for a switch back.

## Limitations of the published 0.2.0-beta.1

- You cannot split or join systems by hand. The Instruments step shows where the app split or joined a system.
- No re-read of a bar: the app never reads the pixels again.
- Second voices and tuplets cannot be made by hand.
- No pace estimate: the footer shows counts only.
- Playback is one plain synthesized sound.
- Instrument names show the key after the name ("Clarinet 2 in A"); the export keeps the printed form ("A Clarinet 2").

## What to tell us after the try

1. Which correction took you the most clicks or keys, and on which bar?
2. Did a bar you checked ever change after a later correction, and was that clear?
3. Did the Instruments step ask a question that was obvious to you, or miss one that was wrong?
4. Was the added high note at the pitch you clicked?
5. Did the export open correctly in your notation program, with your corrections?
