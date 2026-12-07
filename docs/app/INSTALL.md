# Installing Scorista on a Mac

Scorista runs on Macs with Apple silicon (M1 or later) and macOS 15 Sequoia or later. Everything it needs is inside the app: the reading engine, both models and a small text reader for the printed instrument names. It reads your files on the Mac and sends nothing anywhere.

## Download

The app comes as a disk image, `Scorista-0.1.4-arm64.dmg` for version 0.1.4 (about 280 MB). Take it from the Releases page of the scorista repository on GitHub: open the newest `app-v…` release and click the `.dmg` under Assets. The release text lists its SHA-256 and the model versions inside. Between releases, every build of the workflow "Mac app" keeps its disk image for 30 days: open the repository's Actions tab, click the newest green run of "Mac app", and download the file under Artifacts at the bottom of the page (it arrives as a zip holding the dmg; double-click it).

When GitHub cannot build it, build it on the Mac itself, as described at the end.

## Install

Double-click the dmg and drag Scorista onto the Applications folder in its window. Then eject the disk image.

## The first open

The app has no Apple developer signature, so macOS refuses the first open of a downloaded copy. Right-click and Open no longer get past this. Do this once:

1. Double-click Scorista in Applications. macOS shows "“Scorista” Not Opened: Apple could not verify “Scorista” is free of malware that may harm your Mac or compromise your privacy." Click Done, not Move to Trash.
2. Open System Settings, then Privacy & Security, and scroll down to Security. It says "“Scorista” was blocked to protect your Mac." Click Open Anyway and confirm with your password or Touch ID.
3. Click Open Anyway in the dialog that follows.

From then on Scorista opens like any other app. Instead of these steps you can remove the download mark in Terminal; the app then opens at once:

```
xattr -dr com.apple.quarantine /Applications/Scorista.app
```

## What it does with your files

Open or drop PDFs and page images. Each file becomes a document; its pages are read one by one. Pages without music (a title page, a preface, a blank page) stay in the document and are skipped; a page that cannot be read stays with the reason and the others are read. Export writes the MusicXML of the pages that were read. Only one copy of Scorista runs at a time.

## Your documents

Each document you open in Scorista is kept as a project folder here:

```
open ~/Library/Application\ Support/Scorista/projects
```

## Update

A copy built from a clone of the repository (the last section) updates itself. Choose Scorista > Check for Updates…: the app fetches the clone, lists the commits that are new on its branch, and Update pulls them, builds the app again and replaces it when you restart. While a new version is there, a quiet line under the toolbar says so. Your documents stay where they are.

A copy from a dmg does not update itself; Check for Updates says how to switch. Download the new dmg and drag Scorista onto Applications again, choosing Replace. A downloaded update needs the first-open step again.

## Remove

Drag Scorista from Applications to the Trash. To remove your documents and settings as well:

```
rm -rf ~/Library/Application\ Support/Scorista
```

## The log

When a reading fails, the app offers its log. The engine's log is in the projects folder:

```
open ~/Library/Application\ Support/Scorista/projects/logs
```

## Known limits

Reading takes a few seconds a page: on GitHub's slowest Mac (3 cores of an M1) 4 s for a small page and 9 s for a large one, with up to 1.4 GB of memory (docs/app/mac-numbers.md); a newer Mac is faster. The app reads printed scores; handwritten music is not supported. It is tested on GitHub's macOS 26 machines, not on macOS 15 itself.

## Building it on your Mac

You need Node.js 22 or later (from nodejs.org) and uv (from astral.sh/uv); git and the rest come with macOS and its command line tools. From the repository folder, one command builds the app, signs it for this Mac and installs it in /Applications:

```
packaging/build-mac.sh
```

The build fetches the models from the repository's `models` branch, the instrument-name reader from Hugging Face, and its own Python, so it needs the network; on GitHub's Mac it takes about four minutes. A copy built this way opens without the first-open step.

A copy built this way also remembers where it came from: the folder of the clone, the PATH of the Terminal it was built in (so that it finds git, Node.js and uv later), the commit and the branch. That is what Check for Updates uses. An update runs only `git fetch` and `git pull --ff-only` in that folder, to the clone's own remote, and then the same build script; nothing else goes over the network from the app. It refuses when the clone has changes of its own, commits that are not on its remote, or another branch checked out, and says which. When the build fails, the installed app stays as it was. The engine is built again only when its sources changed since the last build in that folder; otherwise the last one is reused, which saves about two minutes. Each update writes its log here:

```
open ~/Library/Application\ Support/Scorista/logs/update.log
```

To switch from a dmg copy to a copy that updates itself, once:

```
git clone git@github.com:stases/scorista.git ~/Documents/scorista
cd ~/Documents/scorista
packaging/build-mac.sh
```

The script replaces the copy in Applications. If the clone already exists, run `git pull` in it instead of `git clone`. If uv was installed with its own installer and is not yet on the PATH of this Terminal, run `source $HOME/.local/bin/env` first.
