# Installing the viewer app on a Mac

Since 2026-12-05 the app is the standalone Scorista: it opens on its start screen, reads PDFs and images with its own engine and models, and exports MusicXML (`app/README.md`); it is installed from the `.dmg` of the release (`docs/app/INSTALL.md`). Building it from the repository as below needs the engine bundle and the models folder (step 3). The bundle viewer this guide describes is under View > Bundle Viewer, and edit mode under View > Editor.

The viewer is a desktop app, `Scorista.app`, that shows score pages with their labels: the correct labels where they exist, the models' predictions, or both compared. It reads bundles: folders of page images and label files made on the cluster (format in [bundle-format.md](bundle-format.md)). The app needs no cluster, GPU or Python on the Mac.

The app is on the main branch, in the folder `app/`.

What has been tested: on 2026-12-04 the owner reported that the app installed from the branch `app-preview` and started on the owner's Mac, following steps 2 to 4 (clone, `npm install`, `npm run app`, open). Not yet reported from the Mac: zooming with a trackpad pinch, the title bar, opening a bundle by dropping its folder on the window, and the fonts. On the cluster, the bundle command of step 5 was run as written on the `delta` partition on 2026-12-04. The first-launch dialogs of step 4 and the copy of step 6 are written from what macOS and rsync normally do; correct this guide when they turn out otherwise. The prediction samples of step 7 and their controls were checked in the browser-only entry on the cluster (Chromium through Playwright, 2026-12-04), not yet in the Mac app.

## 1. What the Mac needs

Two tools, both checked in the Terminal app:

1. git. Check with `git --version`. If macOS instead offers to install the "command line developer tools", accept; that installs git. You can also start that install yourself with `xcode-select --install`.
2. Node.js 22.12 or later, which includes npm. Check with `node --version` (it must print `v22.12.0` or higher) and `npm --version`. If either is missing or Node.js is older, install the current LTS release with the macOS installer from https://nodejs.org, or, if Homebrew is installed, with `brew install node`.

## 2. Get the repository

Copy the repository's address from the "Code" button on its GitHub page, then, with that address in place of the one in quotes:

```
cd ~
git clone 'https://github.com/stases/scorista.git' scorista
```

## 3. Build and install the app

```
cd ~/scorista/app
npm install
SCORISTA_ENGINE_DIR=<engine bundle> SCORISTA_MODELS_DIR=<models folder> npm run app
```

The two folders are the engine bundle made by `packaging/engine/build.sh` and a models folder with its `manifest.json`; `npm run app` stops with a message naming what is missing. `npm install` downloads the app's dependencies into `app/node_modules` (the first time takes a few minutes). `npm run app` builds the app and installs `Scorista.app` into `/Applications`, or into `Applications` in your home folder when it cannot write to `/Applications`; its last line says where.

To run the app from the repository without installing it, use `npm start` in the same folder instead of `npm run app`.

## 4. First launch

Open `Scorista.app` from the folder `npm run app` named. The app is not signed by a registered Apple developer; because it is built on the Mac itself rather than downloaded, macOS may open it without asking. If macOS refuses to open it with a double-click:

1. In Finder, right-click (or Control-click) `Scorista.app`, choose Open, and confirm Open in the dialog.
2. If no Open button appears, open System Settings, go to Privacy & Security, scroll to the message about Scorista being blocked, and click Open Anyway.

macOS remembers the choice; later launches work with a double-click. On first launch the app shows the sample bundle that comes with it: the first three pages of a Haydn string quartet (`app/sample/haydn-op64-6`). Later launches show the bundle opened last.

## 5. Make a bundle on the cluster

This step is only needed for scores other than the sample. On the cluster, log in with ssh, go to your clone of the repository (any branch that contains `src/scorista/generator`, such as `main` or `app-preview`), and render pages of a score into a bundle. The commands need `uv` on the path (see the README's Setup section). Scores live under `$SCORISTA_DATA`, which only the `delta` node can see, so the export runs there through Slurm. Bundles go to the home directory, which the login node can see. For pages 1 to 3 of the Haydn quartet of the sample:

```
uv sync --locked
export SCORISTA_DATA=/nvmestore/$USER/scorista
score="$SCORISTA_DATA/openscore/StringQuartets/scores/Haydn,_Joseph/String_Quartet_in_E-flat_major,_Hob.III64,_Op.64_No.6/sq7300376.mxl"
out="$HOME/scorista-bundles/haydn-op64-6"
mkdir -p "$(dirname "$out")"
srun -p delta -A deltausers --gres=gpu:0 -c 2 --mem=4G -t 15 \
  .venv/bin/python -m scorista.viewer.bundle "$score" --out "$out" --pages 1-3
```

`uv sync --locked` builds or updates the Python environment in `.venv/` of the clone; it is quick once the environment exists. The export then runs that environment's Python directly. `uv run` is not used under `srun`, because Slurm starts the task with SIGCHLD blocked, and `uv run` then never notices that the export has finished and waits until the time limit.

For another score, set `score` to its path and `out` to a new folder. The score can be MusicXML (`.musicxml`, `.xml`), compressed MusicXML (`.mxl`) or MEI, in UTF-8. `--pages` takes one page (`2`) or a range (`1-3`) within the score and defaults to all pages; `--font` chooses the music font (Bravura, Gootville, Leipzig, Leland or Petaluma; default Leland). The output folder must not exist yet or be empty.

The command prints, per page, the number of cells, symbols, noteheads and position disagreements, and ends with a line that says `valid`. Three quartet pages take under 10 seconds and make a bundle of about 1 MB. When the export fails, the command says why and leaves no output folder behind.

## 6. Copy the bundle to the Mac

On the Mac, with what you type after `ssh` to log in to the cluster in place of `name@cluster`:

```
mkdir -p ~/Documents/scorista-bundles
rsync -a 'name@cluster:scorista-bundles/haydn-op64-6' ~/Documents/scorista-bundles/
```

This makes the folder `~/Documents/scorista-bundles/haydn-op64-6`. `scp -r 'name@cluster:scorista-bundles/haydn-op64-6' ~/Documents/scorista-bundles/` does the same if rsync is not wanted.

## 7. Open the bundle

In the app, choose File > Open Bundle… and select the bundle folder (the folder that contains `bundle.json`), or drag that folder onto the app's window. File > Open Recent lists the bundles opened before.

### The prediction samples

The repository carries three bundles in which the two models, the layout detector and the symbol reader, ran on whole pages that they saw for the first time. Open them with File > Open Bundle… from the folder `app/sample/` of your clone (for example `~/scorista/app/sample/rendered-val`):

- `rendered-val`: three pages of string quartets of the validation split (Mozart K. 158, Schumann Op. 41 No. 2, Borodin No. 1), rendered by our generator. The truth is exact for the layout and for the symbols.
- `deepscores-val`: three DeepScoresV2 pages of the pieces held out from the reader's training, the data closest to it. The truth covers staves and symbols only; predicted systems, bars, barlines and text have nothing to be compared with and are drawn dotted grey in Compare.
- `scans-val`: one scanned page each of Haydn Op. 76 No. 2 and Dvořák Op. 51, the two works kept for validation. There is no box truth for these pages. Scan / Reference switches the page to the clean engraving of the same music that the LEGATO dataset ships, with the same system breaks; it is a picture to compare by eye, not ground truth, and no label is drawn on it.

Truth and Prediction switch the two layers on and off, together or apart; with both on, the truth is drawn in thin grey outlines and the predictions in the layer colours, lightly filled. Compare, available while both are on, colours every predicted item, and every true item that no prediction found, by its match status: correct, missed (dashed), extra, wrong class, wrong position, and not comparable (dotted grey) for classes that the truth does not cover or that have no counterpart in the other vocabulary. The status bar counts the symbols per status on the page, the inspector those of the selected cell. Score sets the lowest score of the predictions shown; a true item whose prediction falls below it counts as missed. Systems, Staves, Bars, Barlines, Text, Symbols and Positions switch the layers of labels as before. The matching rule is in [bundle-format.md](bundle-format.md), "Match status".

## 8. Edit a project

Edit mode shows a project of the local service (`docs/editor/service.md` on the service's branch): the models' reading of each page, which you accept or correct, and then export as MusicXML. Open it with File > Open Project (Shift-Command-O); the View and Edit switch in the toolbar goes back to the bundles. The app talks to the service at `http://127.0.0.1:8765` unless you set another address: it is shown at the bottom left of the edit window, and a click on it lets you type a new one (Enter keeps it). When no service answers, the window says so and offers the same field.

The real service runs on the cluster as a job (`docs/editor/running.md` on the service's branch). The Mac reaches it through a tunnel, with how you reach the login node in place of `<login>`; leave it open while you edit:

```
ssh -N -L 8765:127.0.0.1:8765 -J <login> ivi-cn033
```

Without the service, the app's stand-in serves one test page (the trio fixture of the repository) with two errors put in on purpose, in a second Terminal window:

```
cd ~/scorista/app
npm run standin
```

What edit mode does: the left column lists the pages with their state (read, edited, accepted) and their number of flags, adds pages from an image or a PDF (Add pages…), lists the flags of the page, and holds Accept page and Export…. The right column shows the bar in focus as it would be exported, engraved small and as a list of notes and rests, its flags with Mark right (a bar marked right shows no flags), and what is selected: a symbol's class (type to search) and staff (or none), a notehead's position, a barline's kind, a text block's role, or for a staff Read again and the option to read a moved staff again automatically. Without that option a staff whose lines you move gets a Read again button on the page. Every change is saved through the service at once; the status bar says Saving or Saved, or what went wrong, and a change the service did not take is never shown as saved: the page is loaded again from the service and the error stays. While the models read, the status bar shows how far they are, with Stop waiting. Undo (Command-Z) and Redo (Shift-Command-Z) are the service's. Help > Keyboard Shortcuts lists the keys.

The app reaches only a service on this computer (`127.0.0.1` or `localhost`); its requests carry no `Origin` header, which the service requires of the app. A browser page that should reach the service (the development page of `npm run web`) needs the service started with `--allow-origin 'http://127.0.0.1:*'`.

Not yet tried on the Mac: everything in this section. On the cluster it was checked in Chromium through Playwright against the stand-in and against the real service in fake mode, and in the built Electron app under a virtual display against both (2026-12-05).

## 9. Update

```
cd ~/scorista
git pull
cd app
npm install
npm run app
```

`git pull` updates the clone. A clone made earlier from the preview branch switches to main first with `git checkout main`. `npm install` is only needed when the app's dependencies changed. Quit the app before `npm run app`, since it replaces the installed copy.

## Troubleshooting

- `node --version` prints a version below 22.12, or `npm run app` fails with errors about unsupported syntax or engines: install Node.js 22.12 or later (step 1) and run `npm install` again.
- `git clone` asks for a user name and password, or fails with "Permission denied (publickey)": git on this Mac cannot read the repository. Sign in to GitHub for git (with an SSH key added to the GitHub account for an `git@github.com:` address, or with GitHub's own sign-in for an `https://` address), then clone again.
- macOS says the app "cannot be opened because the developer cannot be verified": use the right-click Open or Privacy & Security steps in section 4.
- The app says a folder is not a bundle: select the folder that holds `bundle.json`, not the `pages` folder inside it, and check that the copy is complete (step 6 copies the whole folder).
- The bundle command on the cluster stops with "exists and is not an empty folder": set `out` to a new folder or delete the old one.
- The bundle command stops with "is not a valid bundle" and a list of problems: the exporter made a bundle that does not match the format and wrote nothing. Keep the printed output and report it.
