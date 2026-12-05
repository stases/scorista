# Scorista viewer

Needs Node.js 22.12 or later.

```
cd app && npm install && npm run app
```

`npm run app` builds Scorista.app on a Mac and installs it in /Applications. `npm start` runs the app from this folder without installing it, and `npm test` runs the unit tests. `npm run web` serves the browser-only entry (`web.html`) with the first bundle of `sample/`; `web.html?sample=<folder>` opens another one.

`npm run e2e` runs the end-to-end tests: the browser entry in Chromium through Playwright against the stand-in service (Chromium must be installed for Playwright; on the cluster it is). `npm run standin` starts the stand-in service on 127.0.0.1:8765 (or the port given after `--`), and `npm run web` then opens the editor with `web.html?service=http://127.0.0.1:8765`.

The app reads bundle versions 0 and 1 ([../docs/bundle-format.md](../docs/bundle-format.md)). The bundles in `sample/` are the first page bundle of a Haydn quartet (version 0, truth only) and three bundles with the predictions of the layout detector and the symbol reader (version 1): rendered quartet pages and DeepScoresV2 pages with truth, and two scanned pages with a reference picture. [../docs/app-install.md](../docs/app-install.md) says how to open them and what the switches do. `python -m scorista.viewer.samples` rebuilds them on the cluster through `jobs/predict_reader.sbatch`.

## Edit mode

Edit mode (`src/renderer/edit/`) shows a project of the local service and changes it, with the calls and answers of `docs/editor/service.md` on the service's branch (how to use it: `../docs/app-install.md`, section 8). The window reaches the service only through `src/shared/service.ts`; in the Electron app the main process makes the requests, so the window itself has no network access. Calls that run a model answer with a job, which the client polls and whose progress the status bar shows. The edit model (`ops.ts`) changes layout.json and symbols.json as `../docs/formats.md` defines them and derives what follows from the geometry (cells and bar numbers, the marks' staff, cell and position, barline ink, text owners, canonical order); a new mark goes without an id and a resized or new stroke or curve without geometry, which the service derives. `tests/edit.test.ts` runs the repository's validator (`scorista.formats.validate_page_set`) on what each kind of edit writes, when Python 3.10 or later is found (`SCORISTA_PYTHON`, else `python3`). The page's marks are drawn on one canvas the size of the view, so panning and zooming draw no DOM element per mark. A selection holds one kind of object, so that every edit is one call and one undo.

The stand-in service (`standin/`) has the calls of the real one and serves `../tests/data/fixtures/trio` with its ground truth as if a model had read it, with two errors put in on purpose (a notehead a step too high with score 0.41, one augmentation dot missing). Its assembly, checks, re-reading and MusicXML are stand-ins; what each does is written at the top of `standin/standin.ts`. `e2e/service.e2e.ts` runs against the real service in fake mode when `SCORISTA_SERVICE` names its address (a fresh project folder, started with `--allow-origin 'http://127.0.0.1:*'`).

A change the service refuses or does not answer is never shown as saved: the changes queued after it are dropped, the page is loaded again, and the error stays visible. Answers are installed only while they belong to the service and page shown. In the Electron app the main process keeps the service's address, accepts it only on this computer, sends routes of it only, follows no redirect, and sends no `Origin` header (Node's fetch; `src/main/service-proxy.ts`). The note panel works out pitches from the assembler's staff positions with the clef and key signs of the part so far, a clef change at its onset, the bar's accidentals and ties from the bar before (`src/renderer/edit/bar.ts`), until the score stage's output can be asked for.

When cells are derived again after a layout edit, a `repeat_start` barline that before the edit was the left border of a cell of a staff and the right border of none (it opens a bar after a stretch of clef, key or time signature) keeps that role on that staff: no cell ends at it, the cell after it starts at it, and the stretch before it belongs to no cell. Every other barline crossing a staff, except the system's start barline, ends one cell and starts the next.

The note panel engraves the bar with Verovio (npm `verovio` 6.4.1, LGPL-3.0, a JavaScript and WebAssembly module of 8.3 MB in the built app, loaded the first time a bar is shown).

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
13. Run `npm run standin` in a Terminal, then choose File > Open Project. Expected: the trio page with two flags; the first flag's bar is engraved on the right; pressing Down on its notehead changes A5 to G5 and the flag goes; Command-Z brings it back.
14. Pinch and two-finger scroll over the page in edit mode, then drag a barline and a notehead. Expected: the marks stay on their ink while zooming, and the bar's notes on the right change after the drag.
