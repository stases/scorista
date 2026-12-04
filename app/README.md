# Scorista viewer

Needs Node.js 22.12 or later.

```
cd app && npm install && npm run app
```

`npm run app` builds Scorista.app on a Mac and installs it in /Applications. `npm start` runs the app from this folder without installing it, and `npm test` runs the unit tests. `npm run web` serves the browser-only entry (`web.html`) with the first bundle of `sample/`; `web.html?sample=<folder>` opens another one.

The app reads bundle versions 0 and 1 ([../docs/bundle-format.md](../docs/bundle-format.md)). The bundles in `sample/` are the first page bundle of a Haydn quartet (version 0, truth only) and three bundles with the predictions of the layout detector and the symbol reader (version 1): rendered quartet pages and DeepScoresV2 pages with truth, and two scanned pages with a reference picture. [../docs/app-install.md](../docs/app-install.md) says how to open them and what the switches do. `python -m scorista.viewer.samples` rebuilds them on the cluster through `jobs/predict_reader.sbatch`.

## First launch checklist

1. Install from a checkout whose path contains a space, with `npm run app`. Expected: Scorista.app is in /Applications, `codesign --verify --deep --strict /Applications/Scorista.app` reports no error, `codesign -dv` shows an ad-hoc signature, and the app opens from Finder on the sample score.
2. Run `npm run app` again while an older copy is installed, then once more from a standard (non-admin) account. Expected: the first run replaces the whole app; the second either replaces it or installs in ~/Applications and says so, and a working copy is left in place either way.
3. Drag the toolbar background, then click every toolbar button, at the default and at the smallest window size. Expected: the background moves the window, the traffic lights and buttons each respond on their own, and a long title ends in an ellipsis without covering any control.
4. Press ⌘=, ⌘+, ⌘− and ⌘0, then resize the window and pinch over a note. Expected: each shortcut zooms once, ⌘0 reads 100%, the pinch keeps the note under the fingers, and two-finger scrolling pans the page.
5. Drop a bundle folder whose name contains a space on the window, then drop a single file. Expected: the folder opens once; the file gives a short native message and the open score stays as it was.
6. Open two different bundles in quick succession with File > Open Recent. Expected: the second one is shown, and its labels sit on its own ink.
7. On a Retina display, select the same notehead on the page and in the inspector at a low, an odd and a high zoom, then hold Space. Expected: ink, boxes, crop and clicks coincide at every zoom, and holding Space shows the ink alone.
8. Click a slur, a dynamic and a barline on the page. Expected: each is selected, and the inspector shows its class, its size and a crop around it.
9. Compare page 1, bar 4, in light and in dark mode at a 1440 × 900 window with the accepted mockup. Expected: the same colours, type and spacing.
10. Close the window, click the Dock icon, press ⌘O with no window open, then press ⌘Q. Expected: closing leaves the app running, the Dock icon brings back one window, ⌘O opens a window with the chosen bundle, and ⌘Q quits.
11. Open `sample/rendered-val`, switch Truth, Prediction and Compare, move Score, and select a predicted notehead. Expected: both layers can be on together and differ in style; Compare is available only while both are on; the counts in the status bar change with Score; the inspector shows the selected prediction's score.
12. Open `sample/scans-val` and switch Scan and Reference. Expected: Reference shows the clean engraving of the same page without labels; Scan brings the labels back.
