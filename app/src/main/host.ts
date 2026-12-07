// The app's side of the simple flow, behind the window: documents, readings and what the window asks of the engine.
// Files opened together become documents (shared/flow.ts, groupFiles); their files are sent to the engine one at a
// time, so that the pages of a document of images appear one by one; a PDF's pages appear when the whole PDF is read
// (the engine publishes them together). Progress goes to the window as `Reading`s. Stopping a reading cancels the
// engine's job between pages; the files read before stay.
//
// The engine serves one project at a time (docs/editor/service.md, "As the engine of the Mac app"): before a call about
// a document its project is opened (`POST /project/open`, or `POST /projects` for a new one), and calls of different
// documents never overlap. While a reading runs, the engine opens no other project: the window is told so and asks
// again when the reading ends. Kept free of Electron so that the tests can run it.

import { readFile, stat } from 'node:fs/promises';
import { isEditorRoute } from '../shared/editor';
import type { Engine } from './engine';
import type { Library } from './library';
import { active, baseName, contentType, groupFiles, pageOfJob, secondsLeft, type DocumentInfo, type Reading } from '../shared/flow';
import type { ServiceRequest, ServiceResponse } from '../shared/service';
import type { Job, Project } from '../shared/stage';

const POLL_MS = 300;
/** The engine takes bodies up to 512 MB (docs/editor/service.md); larger files are refused before they are read. */
const MAX_FILE = 512 * 1024 * 1024;

export interface HostEvents {
  documents(list: DocumentInfo[]): void;
  reading(reading: Reading): void;
}

const text = (b: ArrayBuffer) => new TextDecoder().decode(b);

/** The engine's message of a refused request, or its status. */
function refusal(r: ServiceResponse): string {
  try {
    const e = JSON.parse(text(r.body));
    if (typeof e.error === 'string') return e.error;
  } catch { /* not JSON */ }
  return `the engine answered ${r.status}`;
}

/** A call about another document while one is being read. */
export class BusyError extends Error {}

interface Queued {
  document: string;
  files: string[];
}

/** The calls the preview makes (docs/editor/service.md): the project, a page's image and stage files, a job, the
 * MusicXML. */
const PREVIEW = /^\/(project|musicxml|jobs\/j\d+|pages\/\d{4}\/(image|layout|symbols|events|flags|text))$/;

const toBuffer = (b: Buffer) => b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer;

export class Host {
  private queue: Queued[] = [];
  private running: Promise<void> | null = null;
  private readings = new Map<string, Reading>();
  private stopRequested = new Set<string>();
  /** The engine's open project, null when none is or it is not known. */
  private current: string | null = null;
  /** Calls under way on the open project, and the switch to another one (which waits for them). */
  private inflight = 0;
  private idle: (() => void)[] = [];
  private switching: Promise<void> | null = null;
  private job: { document: string; id: string } | null = null;

  constructor(private readonly library: Library, private readonly engine: Engine, private readonly events: HostEvents,
    private readonly read: (file: string) => Promise<Buffer> = readFile) {
    // A started engine has no project open.
    engine.on('state', () => {
      this.current = null;
    });
  }

  list = () => this.library.list();

  /** Tells the window the documents; when they cannot be read the window keeps the list it has. */
  private async announce() {
    const list = await this.library.list().catch(() => null);
    if (list) this.events.documents(list);
  }

  /** The current or last reading of each document. */
  currentReadings = () => [...this.readings.values()];

  /** Files opened together: new documents, read in the background. Returns them, and the files of other kinds. */
  async open(paths: string[]): Promise<{ documents: DocumentInfo[]; refused: string[] }> {
    const { documents, refused } = groupFiles(paths);
    const made: DocumentInfo[] = [];
    for (const d of documents) {
      const info = await this.library.create(d.name, d.files.map(baseName));
      made.push(info);
      this.queue.push({ document: info.id, files: d.files });
      this.update({ document: info.id, state: 'waiting', file: baseName(d.files[0]), fileIndex: 0, files: d.files.length, before: 0, done: 0,
        total: d.files.length, stage: null, secondsLeft: null, errors: [] });
    }
    await this.announce();
    this.running ??= this.work().finally(() => {
      this.running = null;
    });
    return { documents: made, refused };
  }

  private update(reading: Reading) {
    this.readings.set(reading.document, reading);
    this.events.reading(reading);
  }

  private async work() {
    for (let next = this.queue.shift(); next; next = this.queue.shift()) await this.readDocument(next);
  }

  /** Opens a document's project in the engine, making it when it is new. */
  private async openProject(id: string) {
    const info = await this.library.get(id);
    if (!info) throw new Error('The document does not exist.');
    const body = (o: object) => ({ method: 'POST' as const, body: JSON.stringify(o), type: 'application/json' });
    let r = await this.engine.request({ path: '/project/open', ...body({ folder: id }) });
    if (r.status === 404) r = await this.engine.request({ path: '/projects', ...body({ folder: id, title: info.name }) });
    if (r.status === 409 && this.job && this.job.document !== id) {
      const reading = await this.library.get(this.job.document);
      throw new BusyError(`This document opens when the reading of “${reading?.name ?? 'another document'}” has finished.`);
    }
    // Held by another process, or a folder the engine refuses: said plainly, the engine's words stay in its log.
    if (r.status === 409) throw new Error('This document is open in another Scorista.');
    if (r.status !== 200) throw new Error('This document cannot be opened.');
    this.current = id;
  }

  /** One call about a document: its project is opened first; calls of different documents never overlap. */
  private async request(id: string, r: ServiceRequest): Promise<ServiceResponse> {
    for (;;) {
      if (this.switching) {
        await this.switching.catch(() => {});
        continue;
      }
      if (this.current === id) {
        this.inflight += 1;
        try {
          return await this.engine.request(r);
        } finally {
          this.inflight -= 1;
          if (!this.inflight) this.idle.splice(0).forEach((f) => f());
        }
      }
      const drained = this.inflight ? new Promise<void>((resolve) => this.idle.push(resolve)) : Promise.resolve();
      this.switching = drained.then(() => this.openProject(id)).finally(() => {
        this.switching = null;
      });
      await this.switching;
    }
  }

  private async json<T>(id: string, route: string): Promise<T> {
    const r = await this.request(id, { method: 'GET', path: route });
    if (r.status !== 200) throw new Error(refusal(r));
    return JSON.parse(text(r.body)) as T;
  }

  private async readDocument({ document, files }: Queued) {
    const started = Date.now();
    let reading = this.readings.get(document)!;
    // Changes start from the reading as it is now: Stop may have changed it meanwhile.
    const set = (change: Partial<Reading>) => {
      reading = { ...(this.readings.get(document) ?? reading), ...change };
      this.update(reading);
    };
    const engineDown = () => this.engine.state.state === 'failed';
    set({ state: 'reading' });
    const pagesBefore = await this.pageCount(document).catch(() => 0);
    set({ before: pagesBefore });
    let done = 0;
    for (let k = 0; k < files.length; k++) {
      if (this.stopRequested.has(document)) break;
      const file = files[k];
      const name = baseName(file);
      const fail = (message: string) => set({ errors: [...reading.errors, { file: name, message }] });
      set({ file: name, fileIndex: k, stage: null });
      let bytes: Buffer;
      try {
        const info = await stat(file);
        if (!info.isFile()) throw new Error('not a file');
        if (info.size > MAX_FILE) {
          fail('The file is too large to read.');
          continue;
        }
        bytes = await this.read(file);
      } catch {
        fail('The file cannot be opened.');
        continue;
      }
      if (this.stopRequested.has(document)) break;
      let job: Job;
      let pages: number;
      try {
        const answer = await this.request(document, {
          method: 'POST', path: `/pages?name=${encodeURIComponent(name)}`, body: toBuffer(bytes), type: contentType(file),
        });
        if (answer.status !== 202) {
          fail(refusal(answer));
          continue;
        }
        const posted = JSON.parse(text(answer.body)) as { job: Job; pages: string[] };
        job = posted.job;
        pages = posted.pages.length;
        this.job = { document, id: job.id };
        // Stopped while the file was being sent: the job is cancelled at once.
        if (this.stopRequested.has(document)) await this.cancel(document, job.id);
        // Pages of the files after this one: one each (only images share a document).
        set({ total: done + pages + (files.length - k - 1) });
        for (;;) {
          const at = pageOfJob(job);
          const current = done + (at ? at.page - 1 : 0);
          set({ done: current, stage: at?.stage ?? null, secondsLeft: secondsLeft((Date.now() - started) / 1000, current, reading.total) });
          if (job.state !== 'running') break;
          await new Promise((resolve) => setTimeout(resolve, POLL_MS));
          job = await this.json<Job>(document, `/jobs/${encodeURIComponent(job.id)}`);
        }
      } catch {
        const state = this.engine.state;
        if (!this.stopRequested.has(document)) fail(state.state === 'failed' ? state.message : 'The engine stopped while reading it.');
        if (engineDown()) break;
        continue;
      } finally {
        this.job = null;
      }
      if (job.state === 'cancelled' || this.stopRequested.has(document)) break;
      if (job.state === 'failed') {
        fail(job.error?.message ?? 'The engine could not read it.');
        set({ total: reading.total - pages });
        continue;
      }
      done += pages;
      const count = await this.pageCount(document).catch(() => pagesBefore + done);
      await this.library.update(document, { pages: count }).catch(() => {});
      set({ done, secondsLeft: secondsLeft((Date.now() - started) / 1000, done, reading.total) });
      await this.announce();
    }
    const stopped = this.stopRequested.delete(document);
    const count = await this.pageCount(document).catch(() => null);
    if (count !== null) await this.library.update(document, { pages: count }).catch(() => {});
    set({
      state: stopped ? 'stopped' : engineDown() ? 'failed' : 'done',
      done: count === null ? reading.done : count - pagesBefore, stage: null, secondsLeft: null,
    });
    await this.announce();
  }

  private async pageCount(id: string): Promise<number> {
    return (await this.json<Project>(id, '/project')).pages.length;
  }

  private cancel(id: string, job: string) {
    return this.request(id, { method: 'POST', path: `/jobs/${encodeURIComponent(job)}/cancel` }).catch(() => {});
  }

  /** Stops the reading of a document: one still waiting ends at once; for the one being read, files not yet sent are
   * dropped and the engine's job is cancelled (it stops between pages and keeps none of that file's pages). */
  async stop(id: string): Promise<void> {
    const reading = this.readings.get(id);
    if (!reading) return;
    if (reading.state === 'waiting') {
      this.queue = this.queue.filter((q) => q.document !== id);
      this.update({ ...reading, state: 'stopped' });
      return;
    }
    if (reading.state !== 'reading') return;
    this.stopRequested.add(id);
    this.update({ ...reading, state: 'stopping' });
    if (this.job?.document === id) await this.cancel(id, this.job.id);
  }

  /** Whether a document is being read or waits to be. */
  busy = (id: string) => active(this.readings.get(id));

  async editor(id: string, method: unknown, route: unknown, body?: unknown): Promise<ServiceResponse> {
    if ((method !== 'GET' && method !== 'POST' && method !== 'PUT') || typeof route !== 'string' || !isEditorRoute(method, route)) {
      throw new Error('Not a route of the editor.');
    }
    this.library.folder(id);
    return this.request(id, { method, path: route,
      ...(body === undefined ? {} : { type: 'application/json', body: JSON.stringify(body) }) });
  }

  /** A GET of the window on a document's project: a route of the preview only. The page count of the list is set
   * from the project whenever the window reads it (it may lag after a quit in the middle of a reading). */
  async get(id: string, route: string): Promise<ServiceResponse> {
    if (!PREVIEW.test(route)) throw new Error(`Not a route of the preview: ${route}`);
    this.library.folder(id);
    const r = await this.request(id, { method: 'GET', path: route });
    if (route === '/project' && r.status === 200 && !this.busy(id)) {
      const pages = (JSON.parse(text(r.body)) as Project).pages.length;
      const info = await this.library.get(id);
      if (info && info.pages !== pages) {
        await this.library.update(id, { pages });
        await this.announce();
      }
    }
    return r;
  }

  /** The document's MusicXML, the engine's bytes as they came. */
  async musicxml(id: string): Promise<Buffer> {
    const r = await this.get(id, '/musicxml');
    if (r.status !== 200) throw new Error(refusal(r));
    return Buffer.from(r.body);
  }

  async rename(id: string, name: string) {
    await this.library.update(id, { name });
    await this.announce();
  }

  async remove(id: string) {
    await this.stop(id);
    while (this.busy(id)) await new Promise((resolve) => setTimeout(resolve, 50));
    this.queue = this.queue.filter((q) => q.document !== id);
    this.readings.delete(id);
    if (this.current === id) this.current = null;
    await this.library.remove(id);
    await this.announce();
  }
}
