# Installing the viewer app on a Mac

The viewer is a desktop app, `Scorista.app`, that shows rendered score pages with their labels. It reads bundles: folders of page images and label files made on the cluster (format in [bundle-format.md](bundle-format.md)). The app needs no cluster, GPU or Python on the Mac.

What has been tested: the bundle command of step 5 (on a CPU node of the `all` partition, with the score in the home directory rather than under `$SCORISTA_DATA`) and the bundle checks it runs. What has not been tested: nothing in this guide has been run on a Mac yet. The app's build and install commands, the first-launch steps and the opening of bundles are written from how the app is being built and from what macOS normally requires; correct this guide when the first install shows otherwise.

## 1. What the Mac needs

Two tools, both checked in the Terminal app:

1. git. Check with `git --version`. If macOS instead offers to install the "command line developer tools", accept; that installs git. You can also start that install yourself with `xcode-select --install`.
2. Node.js 22 or later, which includes npm. Check with `node --version` (it must print `v22` or higher) and `npm --version`. If either is missing or Node.js is older, install the current LTS release from https://nodejs.org (the macOS installer), or with Homebrew: `brew install node`.

## 2. Get the repository

```
cd ~
git clone <repository-url> scorista
```

`<repository-url>` is the address shown under "Code" on the repository's GitHub page.

## 3. Build and install the app

```
cd ~/scorista/app
npm install
npm run app
```

`npm install` downloads the app's dependencies into `app/node_modules` (the first time takes a few minutes). `npm run app` builds the app and installs `Scorista.app` into `/Applications`.

To run the app from the repository without installing it, use `npm start` in the same folder instead of `npm run app`.

## 4. First launch

The app is not signed by a registered Apple developer. Because it is built on the Mac itself rather than downloaded, macOS may open it without asking. If macOS refuses to open it with a double-click, the usual ways past this are:

1. In Finder, open `/Applications`, right-click (or Control-click) `Scorista.app`, choose Open, and confirm Open in the dialog.
2. If no Open button appears, open System Settings, go to Privacy & Security, scroll to the message about Scorista being blocked, and click Open Anyway.

macOS remembers the choice; later launches work with a double-click. On first launch the app shows the sample bundle that comes with it: the first three pages of a Haydn string quartet (`app/sample/haydn-op64-6`).

## 5. Make a bundle on the cluster

On the cluster, in your clone of the repository, render pages of a score into a bundle. Scores live under `$SCORISTA_DATA`, which only the `delta` node can see, so the command runs there through Slurm. Bundles go to the home directory, which the login node can see:

```
mkdir -p "$HOME/scorista-bundles"
srun -p delta -A deltausers --gres=gpu:0 -c 2 --mem=4G -t 15 \
  uv run --with-requirements requirements-generator.txt \
  python -m scorista.viewer.bundle "$SCORISTA_DATA/<path-to-score>.mxl" \
  --out "$HOME/scorista-bundles/<name>" --pages 1-3
```

The score can be MusicXML (`.musicxml`, `.xml`), compressed MusicXML (`.mxl`) or MEI. `--pages` takes one page or a range and defaults to all pages; `--font` chooses the music font (default Leland). The output folder must not exist yet or be empty. The command prints, per page, the number of cells, symbols, noteheads and position disagreements, then checks the bundle and says `valid`. Three quartet pages take about 15 seconds, most of it the first time uv sets up the environment, and make a bundle of about 1 MB.

## 6. Copy the bundle to the Mac

On the Mac:

```
rsync -a <user>@<cluster>:scorista-bundles/<name> ~/Documents/scorista-bundles/
```

`<user>@<cluster>` is how you log in to the cluster with ssh. `scp -r` works the same way if rsync is not wanted.

## 7. Open the bundle

In the app, choose File > Open Bundle… and select the bundle folder (the folder that contains `bundle.json`), or drag that folder onto the app's window.

## 8. Update

```
cd ~/scorista
git pull
cd app
npm install
npm run app
```

`npm install` is only needed when the app's dependencies changed, but running it each time does no harm. Quit the app before `npm run app`, since it replaces the installed copy.

## Troubleshooting

- `node --version` prints a version below 22, or `npm run app` fails with errors about unsupported syntax or engines: install Node.js 22 or later (step 1) and run `npm install` again.
- `git clone` asks for a user name and password, or fails with "Permission denied (publickey)": the repository is private and git on this Mac is not signed in to GitHub. Sign in with the GitHub app or `gh auth login`, or add an SSH key to the GitHub account, then clone again.
- macOS says the app "cannot be opened because the developer cannot be verified": use the right-click Open or Privacy & Security steps in section 4.
- The app says a folder is not a bundle: select the folder that holds `bundle.json`, not the `pages` folder inside it, and check that the copy is complete (step 6 copies the whole folder).
- The bundle command on the cluster stops with "is not empty": choose a new `--out` folder or delete the old one.
- The bundle command prints problems instead of `valid`: the bundle does not match the format; keep the output and report it.
