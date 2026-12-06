# Visual inspection of the standalone app (screenshots of 2026-12-05)

**Verdict: ship after these fixes.**

The app is calm, restrained and clear about its one job. Six things stand between it and a first version the owner would be pleased with: the red count badges, the unexplained pink tint, a page counter that contradicts itself while reading, two different whites in dark mode, error screens that speak in the engine's words, and engraved systems that do not line up with the scan.

## How this was done

All 21 files in the `shots` folder were opened: ten screens in light and dark, plus `packaged_smoke_capture.png`. Every screenshot is 1440 x 900 (the smoke capture 1439 x 872). Regions with small detail were enlarged 2x to 6x with Lanczos resampling; the 52 enlargements are in the logs folder under `inspection/sa-app/`, named `<screenshot>__<region>.png`. Text and background colours were sampled from the pixels and the contrast ratio computed with the usual WCAG formula (4.5 to 1 is the common threshold for small text).

Each statement below is marked **Seen** (with the file) or **Judgement**.

The screenshots come from the Linux build under a virtual display. They show no Mac title bar, no traffic lights, Linux fonts and Linux scrollbars. See the last section.

## Table of fixes, most valuable first

| # | Screenshot | Place | What is wrong | Exact change |
|---|---|---|---|---|
| 1 | `preview_notes_*`, `reading_*`, `export_*`, `about_*`, `engine_stopped_*` | Page strip, top right corner of each thumbnail | A filled red pill with a white bold number (19, 43, 18, 24) sits on every page. It is the most saturated thing on the screen. It reads as "43 errors" in an app where nothing can be corrected. It also covers the corner of the thumbnail. | Remove the pill. Under the thumbnail, put one grey line in the same small type as the page number: `1 · 19 to check`. No fill, no red. Pages with nothing flagged show only the number. |
| 2 | `preview_notes_*` | Scan, tinted bars | The tint is the same red family as an error. No word anywhere on the screen says what it means. The count also seems to count staves within bars (the tint is drawn per staff per bar), not bars, and nothing says so. | Change the tint from red to a soft amber, like a highlighter. Keep red for real errors only. Say the meaning once: the strip line from fix 1 ("19 to check") plus a tooltip on a tinted bar, `Check this bar`. Make the count count what the label says. |
| 3 | `reading_*` | Toolbar centre versus strip top | The toolbar says `1 / 2`. The strip says `Page 3 of 4` and shows four thumbnails. Two different totals on one screen. | While reading, the toolbar counter uses the final total: `1 / 4`. The arrows only step through pages already read. |
| 4 | `preview_notes_dark`, `preview_boxes_dark`, `reading_dark` | The two pages | In dark mode the scan is pure white (255, 255, 255) and the engraved page is warm off-white (244, 242, 236). Side by side they look like a mistake. In the Boxes view both pages are pure white again. The pure white pages are harsh against the near-black window. | In dark mode give both pages the same paper tone in both views. Multiply the scan by the paper colour (244, 242, 236) so its white becomes that tone and its ink stays black. Apply the same to thumbnails and to the right page of the Boxes view. |
| 5 | `preview_notes_*` | Right pane, vertical position of systems | The systems are broken at the same bars on both sides (good), but they are not at the same height. System 1 is at y 205 on the scan and y 95 engraved. The engraved systems are taller, so system 4 is at y 680 on the scan and below y 810 engraved, half off the screen. The eye must travel diagonally. | Place each engraved system so its top staff starts at the same height as the same system on the scan. If the engraved system is taller, scale the engraved page down slightly so four systems fit the same height as the scan. Scroll the two panes together. |
| 6 | `not_music_*`, `no_staves_*` | Centre message | The second line is the engine's raw text: `not a readable PDF: Failed to open stream` and `no staff lines found`. Neither says what to do. | Line 1 stays: `notes.pdf cannot be read`. Line 2 in plain words: `This file is not a PDF or an image.` and `No music was found on this page.` Below it one button, `Open another…`, in the same blue as Open. |
| 7 | `not_music_*`, `no_staves_*` | Toolbar and left strip | The screen still shows `Notes | Boxes`, a greyed-out `Export…` and an empty white strip. Three controls that do nothing, and an empty column. | On this screen hide the Notes/Boxes control, the Export button and the strip. Keep only the back arrow, the file name and the theme switch. Simpler still: show the message on the start screen under the drop area and never enter the document view. |
| 8 | `engine_stopped_*` | Line under the toolbar | `The engine stopped.` does not say what this means for the user. The page is still shown and looks fine, so the red-tinted line raises alarm without a reason. `Show log` is a developer's label and has the same weight as `Restart`. The line uses the same pink as doubtful bars: one colour, two meanings. | Text: `Reading stopped. Pages already read are kept.` `Restart` stays a button. `Show log` becomes a plain grey text link left of it. Background neutral grey with a thin amber or red left edge instead of a full pink fill. Show the line only when something still needs the engine (unread pages, export). |
| 9 | `preview_notes_*` | Engraved page, doubtful bars | The tint exists only on the scan. On the engraved side, which is what gets exported, nothing shows which bars are doubtful. | Draw the same soft tint behind the same bars on the engraved page. The hover highlight already links both sides; the tint should too. |
| 10 | `about_*` | Model lines | Each model takes three lines. The third repeats the second: `layout-pages-v1-inked-yolo26s-best` then `layout-pages-v1-inked-yolo26s after 59 epochs`. Two type styles for the same information. | One line per model: grey label, then the identifier in monospace. `Layout model  layout-pages-v1-inked-yolo26s-best` and `Symbol reader  reader-v2-a-e020-last`. Drop the "after N epochs" lines. |
| 11 | `about_*` | Toolbar, `Export…` button behind the panel | `Export…` shows a blue focus ring while About is open. Keyboard focus stayed behind the panel, so Return may open Export. | Move focus into the About panel when it opens. Return it to where it was on close. |
| 12 | `reading_*` | Toolbar right, strip thumbnails | `Export…` looks enabled while two pages are still unread. Count badges already appear on pages 1 and 2 during reading, so the first thing seen is red. | Grey out `Export…` until reading ends or is stopped. Show counts (in the new grey form) only when reading is finished. |
| 13 | `start_documents_*` | Document rows, right end | The page count and date end at x 956, the row ends at x 1040. An 84 pixel blank gap sits to the right of the date, reserved for the hover actions. The columns look misaligned with the card. | Right-align the date 16 pixels from the row edge, matching the 16 pixel left padding of the name. On hover, let rename and delete replace the date. |
| 14 | `export_*` | Format list | `Compressed MusicXML` is the default and first, `MusicXML` second. A musician may not know which to pick. | First row `MusicXML` with `.mxl` (default). Second row `MusicXML, uncompressed` with `.musicxml`. MIDI and PDF unchanged. |
| 15 | `preview_notes_*`, `reading_*` | Vertical grey bars at x 137 to 148, 785 to 795, 1430 to 1440 | Thick always-visible scrollbar tracks cut the window into strips. This is probably the Linux rendering; on a Mac with "always show scroll bars" it would look the same. | Style the scrollbars thin (about 8 pixels, rounded thumb, transparent track) so they look the same on every system. Check on a Mac. |

## Screen by screen

### Start, empty (`start_empty_light`, `start_empty_dark`)

- **Seen:** One white card with a dashed border, a file icon, `Drop PDF or images`, and one blue `Open…` button. Top right a moon or sun icon. Nothing else.
- **Judgement:** Clear in under two seconds. One primary action. This is the calmest screen of the app.
- **Seen:** `Drop PDF or images` has contrast 5.9 to 1 in light and 6.4 to 1 in dark. The white label on the blue button has 4.7 to 1. All readable.
- **Seen:** The dashed border is faint (1.7 to 1 in light, 2.7 to 1 in dark). **Judgement:** fine, the card fill carries the shape.
- **Judgement:** The screen carries no app name and no icon. On a Mac the name is in the menu bar, so this is acceptable. It is clean but anonymous; that is a matter of taste for the owner, not a fix.
- **Judgement:** No filler text. Three words and one button.

### Start with documents (`start_documents_light`, `start_documents_dark`)

- **Seen:** The drop card moves to the top. Below it a card `Documents` with two rows: name, page count, time or date.
- **Judgement:** Hierarchy is right. Names are dark, counts and dates grey (5.9 to 1 and 6.4 to 1).
- **Seen:** `16:20` for today and `4 Dec` for yesterday. `1 page` and `4 pages` use correct singular and plural.
- **Seen:** The gap right of the date (fix 13).
- **Judgement:** The drop card and the list card have the same width and corner radius. Good.
- Rename and delete appear on hover according to the README; no screenshot shows them.

### Reading (`reading_light`, `reading_dark`)

- **Seen:** Top of the strip: `Page 3 of 4`, `5 s left`, a thin blue progress bar, a small `Stop` button. Pages 1 and 2 have thumbnails, pages 3 and 4 are grey placeholders. The first page is already shown with its engraving.
- **Judgement:** Good idea: the user can look at finished pages while the rest is read. The progress block is small and calm.
- **Seen:** `1 / 2` in the toolbar contradicts `Page 3 of 4` (fix 3).
- **Seen:** `Export…` is not greyed out (fix 12).
- **Seen:** Red `7` badges on both read pages (fixes 1 and 12).
- **Seen:** `5 s left` is short and plain. Progress bar contrast against the dark strip is 3.6 to 1, enough for a bar.
- **Judgement:** In dark mode the empty lower part of the scan page is a large pure white area next to a black empty pane. It is the brightest and emptiest thing on the screen (fix 4).

### Preview, Notes (`preview_notes_light`, `preview_notes_dark`, `packaged_smoke_capture`)

- **Seen:** Toolbar: back arrow, bold title, page arrows around `1 / 4`, then right `Notes | Boxes`, `Export…`, theme switch. Strip of four thumbnails. Scan left, engraving right.
- **Judgement:** It is clear what the screen is. `Export…` is the one action, but it is an outlined button of the same weight as `Notes | Boxes`. Because the user can only look and export, `Export…` could be the filled blue button here. This is optional; a filled button in a toolbar is also less Mac-like.
- **Seen:** Text contrast is high everywhere: title and counters 14 to 18 to 1, unselected thumbnail numbers about 6 to 1. The disabled back-page arrow is 2.1 to 1, which is correct for a disabled control.
- **Seen:** In `1 / 4` the `1` is dark and `/ 4` is grey. Nice detail.
- **Seen:** The selected thumbnail has a 2 pixel blue border and a darker number. Clear.
- **Seen:** The selected segment of `Notes | Boxes` differs from the unselected one only by a slightly different grey (255 versus 241 in light, 27 versus 38 in dark). **Judgement:** readable but weak; a slightly stronger border on the selected segment would help. Not in the table.
- The comparison itself is in its own section below.

### Preview, Boxes (`preview_boxes_light`, `preview_boxes_dark`)

- **Seen:** The right page becomes the scan with the models' boxes: orange for symbols, green for text and dynamics, teal for staves, purple for bar lines, pink for flagged cells.
- **Judgement:** Five colours with no legend. It is a diagnostic view, off by default, and the owner is an ML researcher, so it is acceptable. A musician would not know what `Boxes` means; a tooltip `What the models found` would be enough.
- **Seen:** The left scan stays, so the same image is shown twice. **Judgement:** acceptable, the left side is the clean reference.
- **Seen:** In dark mode the right page is pure white here but off-white in Notes (fix 4).

### Export (`export_light`, `export_dark`)

- **Seen:** A sheet titled `Export` with four radio rows: `Compressed MusicXML .mxl`, `MusicXML .musicxml`, `MIDI .mid`, `PDF .pdf`. Buttons `Cancel` and blue `Export…`.
- **Judgement:** Calm and conventional. One blue button. The extensions in small grey monospace on the right are helpful (contrast 5.4 and 6.0 to 1).
- **Seen:** Paddings are even: 20 pixels around, rows 36 pixels high, buttons right-aligned with the default on the right, as on a Mac.
- **Judgement:** Order and wording of the first two rows (fix 14).
- **Seen:** The background is dimmed and the red badges stay visible through the dimming. They still pull the eye (fix 1).
- **Judgement:** The sheet has a soft shadow and 12 pixel corners. Not heavy.

### Not music, no staves (`not_music_*`, `no_staves_*`)

- **Seen:** Two centred lines. `notes.pdf cannot be read` / `not a readable PDF: Failed to open stream`. `letter.png cannot be read` / `no staff lines found`.
- **Judgement:** The first line is good: it names the file and says what happened. The second line is the engine talking (fix 6). Neither screen offers a next step except the back arrow.
- **Seen:** The toolbar keeps `Notes | Boxes` and a greyed `Export…`; the strip is an empty white column (fix 7).
- **Seen:** In `no_staves_*` the back arrow has a grey square behind it. **Judgement:** the pointer was resting on it; a hover state, not a defect.
- **Seen:** Contrast of the grey second line is 5.1 to 1 in light and 7.2 to 1 in dark.

### Engine stopped (`engine_stopped_light`, `engine_stopped_dark`)

- **Seen:** A full-width pink line under the toolbar: `The engine stopped.` on the left, `Show log` and `Restart` on the right. The preview below is intact.
- **Judgement:** The placement is right: one line, not a dialog. The wording and colour are not (fix 8). "Engine" is a builder's word; the user knows "reading".
- **Seen:** The two buttons are smaller (about 22 pixels high) than toolbar buttons (about 28). **Judgement:** fine for a secondary line.

### About (`about_light`, `about_dark`)

- **Seen:** App icon (five staff lines with one note head in a blue box), `Scorista`, `Version 0.1.0`, then `Layout model` and `Symbol reader`, each with a monospace identifier and a second grey line.
- **Judgement:** It says what was asked: app version and the two model versions. The duplicate lines are clutter (fix 10).
- **Seen:** The icon is an off-white tile in both modes. In dark mode it is the brightest object in the panel. **Judgement:** acceptable; app icons keep their own colours on a Mac.
- **Seen:** No close button. **Judgement:** fine if a click outside or Escape closes it; not visible in a screenshot.
- **Seen:** Focus ring on `Export…` behind the panel (fix 11).

## The preview: can a musician compare?

- **Seen (`preview_notes_light`, enlargements `scan_sys2`, `engr_sys2`, `scan_sys3`, `engr_sys3`):** The engraved side breaks systems at the same bars as the scan: 4, 4, 5 bars, with bar numbers 5, 9, 14 at the system starts. This is the most important thing for comparison and it is right.
- **Seen:** The bar under the pointer gets a blue box on the scan and blue notes on the engraving. **Judgement:** this works very well. It is quiet and exact. Do not change it.
- **Seen:** The systems are not at the same height on the two sides (fix 5). By the fourth system the engraving is half off screen while the scan still shows it.
- **Seen:** Engraved staves are about 10 pixels high at this window size, scan staves about 12. **Judgement:** readable on this capture, and it will be sharper on a Retina screen. At the minimum window width it will be too small; not shown.
- **Seen:** The engraving has no title, no instrument names, no tempo word and no dynamics, while the scan has all of them. **Judgement:** a musician will notice at once. If the reader does not produce these yet, that is a fact of this version, not a visual defect; but then the engraved page should not look "finished" where it is not.
- **Seen:** The engraving shows repeat signs inside systems 2 and 3 and a cancelling accidental at the end of each system that the scan does not have. The scan tint does not mark these bars as a whole. **Judgement:** this is reading quality, outside this inspection, but it weakens trust in "tinted means check here".

### Badges and tint: helpful or alarming?

- **Seen:** The badge red is (229, 37, 27) with white bold digits. The tint is (252, 233, 232) on white, about 1.2 to 1: very faint.
- **Judgement:** The two are out of balance. The badge shouts and the tint whispers. The badge says "43" in the colour of failure and the user cannot act on it. For someone with ADHD it is the first and last thing seen on every screen. It reads as alarming failure.
- **Judgement:** The tint on the scan is nearly right in strength. It is the wrong hue (red means broken) and on the wrong side only.

### Calmest presentation that still tells the truth

1. No red anywhere in the preview. Red is kept for things that actually failed.
2. Doubtful bars get a soft amber tint, on the scan and on the engraving, same bars on both.
3. Under each thumbnail one grey line: `2 · 43 to check`. The number is still there, honest and complete, but it is information, not an alarm.
4. A tooltip on a tinted bar: `Check this bar`. No legend, no panel.
5. Nothing else. No totals in the toolbar, no summary dialog before export.

## Colour

- **Seen:** One accent, blue (47, 111, 228), for the primary button, the selected thumbnail, the progress bar, the hover highlight and the radio dot. **Judgement:** consistent; blue always means "current" or "do this".
- **Seen:** Red is used for the badges, the bar tint and the engine line. **Judgement:** three meanings (count, doubt, fault). After fixes 1, 2 and 8 red would mean only "fault".
- **Seen:** Greys are cool and few. Light: window (236, 238, 241), surfaces white. Dark: window (16, 18, 21), surfaces (27, 30, 35).
- **Seen:** No text measured below 5 to 1 except disabled controls. Nothing is too faint to read.
- **Seen:** Dark mode whites (fix 4).

## Mac conventions

- **Seen:** No screenshot shows a title bar or traffic lights. The back arrow sits at x 30, where the traffic lights are on a Mac.
- **Seen in the source, not in a screenshot:** the main window uses a hidden inset title bar on the Mac and the toolbar gets 84 pixels of left padding there. So the collision is handled in code; the result is not shown.
- **Judgement:** A single 48 pixel toolbar that doubles as title bar, a thumbnail strip on the left, a segmented control and a sheet for export are all familiar Mac patterns.
- **Seen:** The theme switch is a moon or sun icon at the far right of the toolbar. **Judgement:** fine and small. The default is light, as asked.
- **Seen:** `Open…` and `Export…` carry the ellipsis that Mac uses for "a dialog follows". Correct.
- **Seen:** The font is a Linux fallback (wide, DejaVu-like). **Judgement:** on a Mac the system font will be narrower and lighter; spacing should be rechecked there.
- **Seen in the source:** minimum window 900 x 560. No screenshot at that size.

## "Typical AI look"

- **Seen:** No gradients, no emoji, no purple, no card grid, no slogans, no icons in coloured circles.
- **Seen:** The red pill badges are the one element that looks like a generic dashboard (fix 1).
- **Judgement:** The icons (file, moon, sun, chevrons) are from a common thin-line icon set. They are neutral, not a problem.
- **Judgement:** Rounded white cards on a pale grey window are common, but here there are at most two and they carry content. It does not read as generated.
- **Judgement:** What looks unfinished: the error screens with dead controls (fix 7), the counter mismatch while reading (fix 3), the two whites in dark mode (fix 4), the duplicate model lines in About (fix 10).

## Every word on every screen

Start: `Drop PDF or images`, `Open…`, `Documents`, `4 pages`, `1 page`, `16:20`, `4 Dec`. All plain.

Reading: `Page 3 of 4`, `5 s left`, `Stop`. All plain.

Preview: `Notes`, `Boxes`, `Export…`, `1 / 4`, the red numbers. `Boxes` is unclear to a musician. The red numbers have no label at all.

Export: `Export`, `Compressed MusicXML`, `MusicXML`, `MIDI`, `PDF`, the four extensions, `Cancel`, `Export…`. Plain; order see fix 14.

Errors: `notes.pdf cannot be read` (good), `not a readable PDF: Failed to open stream` (jargon), `letter.png cannot be read` (good), `no staff lines found` (terse, half jargon).

Engine: `The engine stopped.` (jargon, no consequence stated), `Show log` (developer label), `Restart` (good).

About: `Scorista`, `Version 0.1.0`, `Layout model`, `Symbol reader` (good); the two "after N epochs" lines (jargon and duplication).

No slogans and no filler text were found on any screen.

## What works well and should not be touched

- The start screen: three words, one button.
- The hover link between scan and engraving (blue box left, blue notes right).
- Systems broken at the same bars as the scan.
- One accent colour used with one meaning.
- Text contrast in both modes.
- Reading in the background while finished pages can already be viewed; the small progress block with time left and `Stop`.
- The export sheet layout and its extensions in grey monospace.
- The page counter with a dark current page and grey total.
- The first line of the error messages, which names the file.
- The engine notice as one line instead of a dialog.
- Light as the default, with a single small switch.

## What could not be judged from screenshots

- The real Mac window: traffic lights, the inset toolbar, system font, scrollbars, vibrancy, the native save dialog after `Export…`.
- Sharpness of the engraving and the scan on a Retina screen.
- The window at small sizes (minimum 900 x 560): whether two pages still fit and stay readable.
- Hover states: rename and delete on document rows, tooltips, button hover.
- Drag and drop: whether the drop area reacts when a file is dragged over it, also over the document view.
- The reading screen before the first page is done, and after `Stop`.
- Zoom and scroll in the two panes, and whether they move together.
- How About is opened and closed, and keyboard use in general.
- A document where nothing is flagged, and a page with very many flagged bars.
- Whether the count on a thumbnail counts bars or staves within bars. The smoke capture shows 15 and 24 for the same two pages that show 19 and 43 in the demo document; the two were read from different files, so this may be correct, but it should be checked.
- Whether the theme choice is remembered and whether the app follows the system setting on first start.
- Reading quality itself (missing dynamics and titles, extra repeat signs). That is outside a visual inspection.
