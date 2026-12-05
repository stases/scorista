// The app's side of the simple flow, behind the window: documents, readings and what the window asks of the engine.
// Files opened together become documents (shared/flow.ts, groupFiles); their files are sent to the engine one at a
// time, so that the pages of a document of images appear one by one; a PDF's pages appear when the whole PDF is read
// (the engine publishes them together). Progress goes to the window as `Reading`s. Stopping a reading restarts the
// engine, which ends its job; the pages already read stay. Kept free of Electron so that the tests can run it.

import { readFile } from 'node:fs/promises';
import type { Engine } from './engine';
import type { Library } from './library';
import { baseName, contentType, groupFiles, pageOfJob, secondsLeft, type DocumentInfo, type Reading } from '../shared/flow';
import type { ServiceRequest, ServiceResponse } from '../shared/service';
import type { Job, Project } from '../shared/stage';

const POLL_MS = 300;

export interface HostEvents {
  documents(list: DocumentInfo[]): void;
  reading(reading: Reading): void;
}

/** The route of a call of docs/editor/service.md on a document's project. */
export const projectRoute = (id: string, route: string) => `/projects/${encodeURIComponent(id)}${route}`;

const text = (b: ArrayBuffer) => new TextDecoder().decode(b);

/** The engine's message of a refused request, or its status. */
function refusal(r: ServiceResponse): string {
  try {
    const e = JSON.parse(text(r.body));
    if (typeof e.error === 'string') return e.error;
  } catch { /* not JSON */ }
  return `the engine answered ${r.status}`;
}

interface Queued {
  document: string;
  files: string[];
}

export class Host {
  private queue: Queued[] = [];
  private running: Promise<void> | null = null;
  private readings = new Map<string, Reading>();
  private stopRequested = new Set<string>();

  constructor(private readonly library: Library, private readonly engine: Engine, private readonly events: HostEvents,
    private readonly read: (file: string) => Promise<Buffer> = readFile) {}

  list = () => this.library.list();

  private async announce() {
    this.events.documents(await this.library.list());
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
      this.update({ document: info.id, state: 'reading', file: baseName(d.files[0]), fileIndex: 0, files: d.files.length, before: 0, done: 0,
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

  private async request(id: string, r: ServiceRequest): Promise<ServiceResponse> {
    return this.engine.request({ ...r, path: projectRoute(id, r.path) });
  }

  private async json<T>(id: string, route: string): Promise<T> {
    const r = await this.request(id, { method: 'GET', path: route });
    if (r.status !== 200) throw new Error(refusal(r));
    return JSON.parse(text(r.body)) as T;
  }

  private async readDocument({ document, files }: Queued) {
    const started = Date.now();
    let reading = this.readings.get(document)!;
    const set = (change: Partial<Reading>) => {
      reading = { ...reading, ...change };
      this.update(reading);
    };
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
        bytes = await this.read(file);
      } catch {
        fail('The file cannot be opened.');
        continue;
      }
      let answer: ServiceResponse;
      try {
        answer = await this.request(document, {
          method: 'POST', path: `/pages?name=${encodeURIComponent(name)}`,
          body: bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer, type: contentType(file),
        });
      } catch {
        if (this.stopRequested.has(document)) break;
        fail('The engine stopped while reading it.');
        if (this.engine.state.state === 'failed') break;
        continue;
      }
      if (answer.status !== 202) {
        fail(refusal(answer));
        continue;
      }
      const posted = JSON.parse(text(answer.body)) as { job: Job; pages: string[] };
      const pages = posted.pages.length;
      // Pages of the files after this one: one each (only images share a document).
      set({ total: done + pages + (files.length - k - 1) });
      let job = posted.job;
      try {
        for (;;) {
          const at = pageOfJob(job);
          const current = done + (at ? at.page - 1 : 0);
          set({ done: current, stage: at?.stage ?? null, secondsLeft: secondsLeft((Date.now() - started) / 1000, current, reading.total) });
          if (job.state !== 'running') break;
          if (this.stopRequested.has(document)) break;
          await new Promise((resolve) => setTimeout(resolve, POLL_MS));
          job = await this.json<Job>(document, `/jobs/${encodeURIComponent(job.id)}`);
        }
      } catch {
        if (this.stopRequested.has(document)) break;
        fail('The engine stopped while reading it.');
        if (this.engine.state.state === 'failed') break;
        continue;
      }
      if (this.stopRequested.has(document)) break;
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
      state: stopped ? 'stopped' : this.engine.state.state === 'failed' ? 'failed' : 'done',
      done: count === null ? reading.done : count - pagesBefore, stage: null, secondsLeft: null,
    });
    await this.announce();
  }

  private async pageCount(id: string): Promise<number> {
    return (await this.json<Project>(id, '/project')).pages.length;
  }

  /** Stops the reading of a document: files not yet sent are dropped, and the engine is started again, which ends the
   * job it was running. */
  async stop(id: string): Promise<void> {
    const reading = this.readings.get(id);
    if (!reading || reading.state !== 'reading') return;
    this.queue = this.queue.filter((q) => q.document !== id);
    this.stopRequested.add(id);
    this.update({ ...reading, state: 'stopping' });
    await this.engine.restart().catch(() => {});
  }

  /** Whether a document is being read or waits to be. */
  busy = (id: string) => this.readings.get(id)?.state === 'reading' || this.readings.get(id)?.state === 'stopping';

  /** A GET of the window on a document's project. */
  get(id: string, route: string): Promise<ServiceResponse> {
    this.library.folder(id);
    return this.request(id, { method: 'GET', path: route });
  }

  /** The document's MusicXML, as the engine writes it. */
  async musicxml(id: string): Promise<string> {
    const r = await this.get(id, '/musicxml');
    if (r.status !== 200) throw new Error(refusal(r));
    return text(r.body);
  }

  async rename(id: string, name: string) {
    await this.library.update(id, { name });
    await this.announce();
  }

  async remove(id: string) {
    if (this.busy(id)) await this.stop(id);
    while (this.running && this.readings.get(id)?.state === 'stopping') await new Promise((resolve) => setTimeout(resolve, 50));
    this.readings.delete(id);
    await this.library.remove(id);
    await this.announce();
  }
}
