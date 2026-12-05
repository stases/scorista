// The editor's client of the local service, as docs/editor/service.md (branch m2/service) specifies its calls.
// Requests name a route of the service ("/pages/0001/layout"), never a full address: in the browser entry the
// transport puts the address in front; in the Electron app the main process does, from the address it approved, so
// the window itself has no network access. Calls that run a model answer 202 with a job, which is polled until it is
// done, until a deadline, or until the person stops waiting. Every call either returns what the service sent or
// throws with the service's own message.

import type { EditResult, Events, Flag, Job, Layout, Mark, PageFiles, Project, Symbols, TextFile } from './stage';

export const DEFAULT_SERVICE = 'http://127.0.0.1:8765';

export interface ServiceRequest {
  method: 'GET' | 'PUT' | 'POST';
  /** A route of the service, starting with one "/". */
  path: string;
  body?: string | ArrayBuffer;
  type?: string;
}

export interface ServiceResponse {
  status: number;
  type: string;
  body: ArrayBuffer;
}

export type Transport = (request: ServiceRequest) => Promise<ServiceResponse>;

/** The browser's fetch, at an address; it follows no redirect. */
export const webTransport = (base: string): Transport => async ({ method, path, body, type }) => {
  const r = await fetch(base.replace(/\/+$/, '') + path, { method, body, headers: type ? { 'content-type': type } : undefined, redirect: 'error' });
  return { status: r.status, type: r.headers.get('content-type') ?? '', body: await r.arrayBuffer() };
};

/** How far a model run is. */
export type Progress = (job: Job) => void;

/** symbols.json as sent: a mark the service has not seen yet goes without an id. */
export type OutgoingSymbols = Omit<Symbols, 'marks'> & { marks: (Omit<Mark, 'id'> & { id: string | null })[] };

/** An answer other than 2xx: the service's message, what its validator found, and the job that holds the page. */
export class ServiceError extends Error {
  status: number;
  problems: string[];
  job: Job | null;
  constructor(message: string, status: number, problems: string[] = [], job: Job | null = null) {
    super(problems.length ? `${message}: ${problems[0]}` : message);
    this.status = status;
    this.problems = problems;
    this.job = job;
  }
}

/** How long a model run may take before the client stops waiting for it. */
export const JOB_DEADLINE_MS = 30 * 60 * 1000;
const POLL_MS = 250;

const text = (b: ArrayBuffer) => new TextDecoder().decode(b);

/** Options of a call that may start a model run: its progress, and a signal to stop waiting for it. */
export interface Waiting {
  progress?: Progress;
  signal?: AbortSignal;
}

export class Service {
  constructor(readonly base: string, private readonly transport: Transport) {}

  private async call(method: ServiceRequest['method'], path: string, body?: unknown, type?: string): Promise<ServiceResponse> {
    const request: ServiceRequest = { method, path };
    if (body instanceof ArrayBuffer) [request.body, request.type] = [body, type];
    else if (body !== undefined) [request.body, request.type] = [JSON.stringify(body), 'application/json'];
    let r: ServiceResponse;
    try {
      r = await this.transport(request);
    } catch {
      throw new ServiceError(`No service at ${this.base}`, 0);
    }
    if (r.status < 200 || r.status >= 300) {
      let message = `${method} ${path}: ${r.status}`, problems: string[] = [], job: Job | null = null;
      try {
        const e = JSON.parse(text(r.body));
        message = e.error ?? message;
        problems = e.problems ?? [];
        job = e.job ?? null;
      } catch { /* not JSON: keep the status */ }
      throw new ServiceError(message, r.status, problems, job);
    }
    return r;
  }

  /** A JSON call; a 202 answer is a job, polled until it is done, whose result is returned. */
  private async json<T>(method: ServiceRequest['method'], path: string, body?: unknown, waiting: Waiting = {}): Promise<T> {
    const r = await this.call(method, path, body);
    const answer = JSON.parse(text(r.body) || '{}');
    return (r.status === 202 ? await this.wait(answer.job, waiting) : answer) as T;
  }

  /** Polls a job until it is done; a failed job, the deadline, or the signal throws. */
  async wait(job: Job, { progress, signal }: Waiting = {}, deadline = Date.now() + JOB_DEADLINE_MS): Promise<unknown> {
    for (;;) {
      progress?.(job);
      if (job.state === 'done') return job.result;
      if (job.state === 'failed') throw new ServiceError(job.error?.message ?? `${job.what} failed`, 500, job.error?.problems);
      if (signal?.aborted) throw new ServiceError(`Stopped waiting for: ${job.what}`, 0, [], job);
      if (Date.now() > deadline) throw new ServiceError(`Still running after ${Math.round(JOB_DEADLINE_MS / 60000)} minutes: ${job.what}`, 0, [], job);
      await new Promise<void>((resolve) => {
        const t = setTimeout(resolve, POLL_MS);
        signal?.addEventListener('abort', () => {
          clearTimeout(t);
          resolve();
        }, { once: true });
      });
      if (signal?.aborted) continue;
      job = await this.json<Job>('GET', `/jobs/${encodeURIComponent(job.id)}`);
    }
  }

  project = () => this.json<Project>('GET', '/project');

  /** A stage file, or null where its stage has not run (404). */
  private async optional<T>(path: string): Promise<T | null> {
    try {
      return await this.json<T>('GET', path);
    } catch (e) {
      if (e instanceof ServiceError && e.status === 404) return null;
      throw e;
    }
  }

  async page(id: string): Promise<PageFiles> {
    const at = `/pages/${encodeURIComponent(id)}`;
    const [layout, symbols, events, flags, textFile] = await Promise.all([
      this.json<Layout>('GET', `${at}/layout`),
      this.json<Symbols>('GET', `${at}/symbols`),
      this.optional<Events>(`${at}/events`),
      this.optional<{ page: string; flags: Flag[] }>(`${at}/flags`),
      this.optional<TextFile>(`${at}/text`),
    ]);
    return { layout, symbols, events, flags: flags?.flags ?? null, text: textFile };
  }

  /** A URL the window can show the page image from. */
  async image(id: string): Promise<string> {
    const r = await this.call('GET', `/pages/${encodeURIComponent(id)}/image`);
    return URL.createObjectURL(new Blob([r.body], { type: r.type || 'image/png' }));
  }

  /** The edited layout; a staff whose geometry changed is read again (a job) unless `reread` is false. */
  putLayout = (id: string, layout: Layout, reread: boolean, waiting?: Waiting) =>
    this.json<EditResult>('PUT', `/pages/${encodeURIComponent(id)}/layout?reread=${reread}`, layout, waiting);

  putSymbols = (id: string, symbols: OutgoingSymbols) =>
    this.json<EditResult>('PUT', `/pages/${encodeURIComponent(id)}/symbols`, symbols);

  reread = (id: string, staves: string[], waiting?: Waiting) =>
    this.json<EditResult>('POST', `/pages/${encodeURIComponent(id)}/reread`, { staves }, waiting);

  accept = (id: string) => this.json<EditResult>('POST', `/pages/${encodeURIComponent(id)}/accept`);

  /** Marks a cell as right (its flags go), or takes that back. */
  right = (id: string, cell: string, right: boolean) =>
    this.json<EditResult>('POST', `/pages/${encodeURIComponent(id)}/right`, { cell, right });

  /** Undoes the edit `edit`, which must be the next one to undo (a retried request then answers 409). */
  undo = (edit: string) => this.json<{ undone: string; page: string }>('POST', '/undo', { edit });

  redo = (edit: string) => this.json<{ redone: string; page: string }>('POST', '/redo', { edit });

  async musicxml(): Promise<string> {
    return text((await this.call('GET', '/musicxml')).body);
  }

  /** Sends an image or a PDF; the service reads its pages (a job) and returns their ids. */
  async addPages(file: File, waiting?: Waiting): Promise<string[]> {
    const r = await this.call('POST', `/pages?name=${encodeURIComponent(file.name)}`, await file.arrayBuffer(),
      file.type || 'application/octet-stream');
    const answer = JSON.parse(text(r.body));
    if (r.status !== 202) return answer.pages;
    const result = (await this.wait(answer.job, waiting)) as { pages?: string[] } | null;
    return result?.pages ?? answer.pages;
  }
}

/** A project title as a file name: letters, digits, spaces, dots, dashes and underscores, at most 80 characters. */
export function safeFileName(title: string, extension: string): string {
  const base = title.normalize('NFKD').replace(/[^\w .-]+/g, '-').replace(/^[\s.-]+|[\s.-]+$/g, '').slice(0, 80).trim();
  return `${base || 'score'}.${extension}`;
}
