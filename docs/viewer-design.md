# Viewer and review tool: design requirements

The viewer is built in milestone M1 and becomes the editable review tool later. It runs locally on the owner's Mac (see `PLAN.md` section 1). This file records what the owner asked for; every agent that touches the interface reads it first.

## The owner's requirements (2026-12-04)

In the owner's words: "simple, yet very aesthetically pleasing, with light and dark mode, defaults to light, beautiful design, not the typical 'claudesthetics'", and no "lingering 'slop' text like 'one button. two designs'".

- Simple. Few controls, each with an obvious purpose.
- Beautiful. The look matters as much as the function; the owner will judge it on the Mac.
- Light and dark mode. Light is the default.
- Not the look that AI tools produce by default.
- No filler text anywhere in the interface: no taglines, slogans, marketing lines, or sentences that describe the interface to its user.

## The orchestrator's reading of these (to be confirmed by the owner on a mockup)

These are interpretations, not the owner's words.

- The score page is the interface. It takes nearly all of the window; controls stay at the edge and out of the way.
- Text in the interface is labels and values only: a file name, a bar number, a class name, a count. If a sentence is needed to explain a control, the control is wrong.
- Avoid the default AI look: no purple or indigo gradients, no glass blur, no glowing accents, no emoji as icons, no large rounded cards with drop shadows around everything, no hero header, no centred slogan.
- One accent colour, plus a small fixed set of overlay colours with one meaning each across the whole tool (for example staff, bar, symbol, flag). Overlay colours must stay readable on a scanned page in both modes; the page itself keeps its paper colour in dark mode and is not inverted.
- Native feel on macOS: system font, standard keyboard shortcuts, trackpad zoom and pan that feel like Preview.
- Overlays can be switched off per layer, and the page without overlays is one key away, because the point is to compare labels with ink.

## How it gets approved

A static mockup on a real page with real labels comes before the viewer is built. The owner looks at it in light and dark mode and corrects it. The viewer follows the approved mockup.

## Decisions (2026-12-04)

- The owner accepted the first mockup as the base "for now": https://claude.ai/artifact/2hrLv9PoK4nr2ouLufkpbk (private to the owner). Its sources are in `~/.cache/scorista-agents/mockup/` on the cluster. The M1 viewer copies its colours, spacing, type and layout; an M1 exit test compares a screenshot of the app with the mockup on the same page, in light and dark mode.
- The app is built as HTML and CSS shown in a native Mac window (WebKit), so that it renders like the mockup. This is the orchestrator's proposal, not yet confirmed by the owner.
- Edit before export. In the owner's words, the model's output is the "ansatz that we can accept or fix manually and export". The app must let the owner correct what the pipeline proposes (boxes, symbols, notes) and then export MusicXML from the corrected state. This is the editable review tool planned in M6; the M1 viewer is read-only, but its data model and layout must not block editing: every drawn mark is a selectable object with an identity, and the exporter reads the same files the editor writes.
