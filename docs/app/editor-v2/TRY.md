# Try the correcting editor

Result: the first version of the correcting editor is on branch `sa/editor-1`. Install it on the Mac from your clone with the four commands below; four other commands bring main back.

| Step | Time |
|---|---|
| Install the branch (build on the Mac) | about 5 minutes |
| The tour below | about 5 minutes |
| Go back to main | about 5 minutes |

Terms: a part-bar is one part in one bar. "Checked" means you said the notes of that bar are right. The instruments step is the screen that shows which staff is which instrument.

## Install the branch

Close Scorista first. Your clone must have no changes of its own.

```
cd ~/Documents/scorista
git fetch origin
git switch sa/editor-1
packaging/build-mac.sh
```

`git switch sa/editor-1` makes a local branch that follows `origin/sa/editor-1`. The build installs the app in /Applications. Check for Updates then follows `sa/editor-1`.

## Go back to main

```
cd ~/Documents/scorista
git switch main
git pull --ff-only
packaging/build-mac.sh
```

Check for Updates then follows main again. Your documents stay. Main does not know the corrections file: it shows and exports what the app read, without your corrections (Not tested on a Mac).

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

## Known not to work in this version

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
