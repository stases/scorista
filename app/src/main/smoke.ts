// A scripted session for the smoke test of the built app (macOS CI and Linux here):
//
//   Scorista --smoke-open <file> --smoke-export <path.musicxml> [--smoke-screenshot <path.png>]
//
// opens the file into a new document, waits until it is read, writes the document's MusicXML (as the engine writes
// it) to the path and quits with code 0. With --smoke-screenshot the window is shown and its own capture of the
// preview is saved first (no screen recording permission needed). Any failure: one line on stderr, a non-zero code.
// The engine is stopped before the app exits (main.ts).

import { writeFile } from 'node:fs/promises';
import path from 'node:path';
import type { Engine } from './engine';
import type { Host } from './host';
import { active } from '../shared/flow';

export interface Smoke {
  open: string;
  export: string;
  screenshot: string | null;
  /** Whether the window is shown (for the screenshot). */
  show: boolean;
}

/** The smoke flags, or null when the app runs normally. Throws on an incomplete set. */
export function smokeArgs(argv: string[]): Smoke | null {
  const value = (flag: string) => {
    const i = argv.indexOf(flag);
    return i >= 0 ? argv[i + 1] ?? '' : null;
  };
  const open = value('--smoke-open'), out = value('--smoke-export'), screenshot = value('--smoke-screenshot');
  if (open === null && out === null && screenshot === null) return null;
  // A flag without its value (or with another flag in its place) is an error of the session, said by smokeSession.
  const given = (v: string | null) => (v === null || v.startsWith('--') ? '' : v);
  return { open: given(open), export: given(out), screenshot: screenshot === null ? null : given(screenshot), show: screenshot !== null };
}

const READ_MS = 30 * 60 * 1000;
const PREVIEW_MS = 60 * 1000;
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function smokeSession(s: Smoke, o: {
  host: Host;
  engine: Engine;
  capture(): Promise<Buffer>;
  createWindow(): void;
  showDocument(id: string): void;
  /** Whether the window shows the engraved preview. */
  previewReady?: () => Promise<boolean>;
}): Promise<number> {
  const fail = (reason: string) => {
    process.stderr.write(`smoke: ${reason.replace(/\s+/g, ' ')}\n`);
    return 1;
  };
  try {
    if (!s.open || !s.export) return fail('give --smoke-open <file> and --smoke-export <path>');
    if (s.screenshot === '') return fail('give --smoke-screenshot <path.png>');
    if (s.screenshot !== null && path.resolve(s.screenshot) === path.resolve(s.export)) return fail('the export and the screenshot need two paths');
    const { documents, refused } = await o.host.open([s.open]);
    if (refused.length || !documents.length) return fail(`not a PDF or image: ${s.open}`);
    const id = documents[0].id;
    const until = Date.now() + READ_MS;
    for (;;) {
      const r = o.host.currentReadings().find((x) => x.document === id);
      if (r && !active(r)) {
        if (r.errors.length) return fail(`${r.errors[0].file}: ${r.errors[0].message}`);
        if (r.state !== 'done') return fail(o.engine.state.state === 'failed' ? o.engine.state.message : `reading ${r.state}`);
        if (r.done < 1) return fail('no page was read');
        break;
      }
      if (Date.now() > until) return fail('reading took more than 30 minutes');
      await sleep(200);
    }
    await writeFile(s.export, await o.host.musicxml(id));
    if (s.screenshot) {
      o.createWindow();
      o.showDocument(id);
      const deadline = Date.now() + PREVIEW_MS;
      while (!(await o.previewReady?.().catch(() => false))) {
        if (Date.now() > deadline) return fail('the preview did not appear within a minute');
        await sleep(250);
      }
      await sleep(500);
      const png = await o.capture();
      if (!png.length) return fail('the window gave an empty capture');
      await writeFile(s.screenshot, png);
    }
    return 0;
  } catch (error) {
    return fail(error instanceof Error ? error.message : String(error));
  }
}
