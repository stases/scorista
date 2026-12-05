// The editor's client of the local service, as docs/editor/service.md (branch m2/service) specifies its calls.
// Requests go through a transport: the browser's fetch in the browser entry, the main process in the Electron app
// (so that the window itself has no network access). Calls that run a model answer 202 with a job, which is polled
// until it is done. Every call either returns what the service sent or throws with the service's own message.

import type { EditResult, Events, Flag, Job, Layout, Mark, PageFiles, Project, Symbols, TextFile } from './stage';

export const DEFAULT_SERVICE = 'http://127.0.0.1:8765';

export interface ServiceRequest {
  method: 'GET' | 'PUT' | 'POST';
  url: string;
  body?: string | ArrayBuffer;
  type?: string;
}

export interface ServiceResponse {
  status: number;
  type: string;
  body: ArrayBuffer;
}

export type Transport = (request: ServiceRequest) => Promise<ServiceResponse>;

export const fetchTransport: Transport = async ({ method, url, body, type }) => {
  const r = await fetch(url, { method, body, headers: type ? { 'content-type': type } : undefined });
  return { status: r.status, type: r.headers.get('content-type') ?? '', body: await r.arrayBuffer() };
};

/** How far a model run is: what it does now, and how many of how many it has done. */
export type Progress = (job: Job) => void;

/** symbols.json as sent: a new mark has no id yet (the service gives it one). */
export type OutgoingSymbols = Omit<Symbols, 'marks'> & { marks: (Omit<Mark, 'id'> & { id: string | null })[] };

/** An answer other than 2xx: the service's message and, from its validator, what is wrong. */
export class ServiceError extends Error {
  constructor(message: string, readonly status: number, readonly problems: string[] = []) {
    super(problems.length ? `${message}: ${problems[0]}` : message);
  }
}

const text = (b: ArrayBuffer) => new TextDecoder().decode(b);
const POLL_MS = 250;

export class Service {
  constructor(readonly base: string, private readonly transport: Transport = fetchTransport) {}

  private async call(method: ServiceRequest['method'], path: string, body?: unknown, type?: string): Promise<ServiceResponse> {
    const request: ServiceRequest = { method, url: this.base.replace(/\/+$/, '') + path };
    if (body instanceof ArrayBuffer) [request.body, request.type] = [body, type];
    else if (body !== undefined) [request.body, request.type] = [JSON.stringify(body), 'application/json'];
    let r: ServiceResponse;
    try {
      r = await this.transport(request);
    } catch {
      throw new ServiceError(`No service at ${this.base}`, 0);
    }
    if (r.status < 200 || r.status >= 300) {
      let message = `${method} ${path}: ${r.status}`, problems: string[] = [];
      try {
        const e = JSON.parse(text(r.body));
        message = e.error ?? message;
        problems = e.problems ?? [];
      } catch { /* not JSON: keep the status */ }
      throw new ServiceError(message, r.status, problems);
    }
    return r;
  }

  /** A JSON call; a 202 answer is a job, polled until it is done, whose result is returned. */
  private async json<T>(method: ServiceRequest['method'], path: string, body?: unknown, progress?: Progress): Promise<T> {
    const r = await this.call(method, path, body);
    const answer = JSON.parse(text(r.body) || '{}');
    return (r.status === 202 ? await this.wait(answer.job, progress) : answer) as T;
  }

  /** Polls a job until it is done; a failed job throws with its error. */
  async wait(job: Job, progress?: Progress): Promise<unknown> {
    for (;;) {
      progress?.(job);
      if (job.state === 'done') return job.result;
      if (job.state === 'failed') throw new ServiceError(job.error?.message ?? `${job.what} failed`, 500, job.error?.problems);
      await new Promise((resolve) => setTimeout(resolve, POLL_MS));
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

  /** The edited layout; a staff whose geometry changed is read again (a job). */
  putLayout = (id: string, layout: Layout, progress?: Progress) =>
    this.json<EditResult>('PUT', `/pages/${encodeURIComponent(id)}/layout`, layout, progress);

  putSymbols = (id: string, symbols: OutgoingSymbols) =>
    this.json<EditResult>('PUT', `/pages/${encodeURIComponent(id)}/symbols`, symbols);

  reread = (id: string, staves: string[], progress?: Progress) =>
    this.json<EditResult>('POST', `/pages/${encodeURIComponent(id)}/reread`, { staves }, progress);

  // Without a body: the service's accept call reads none.
  accept = (id: string) => this.json<EditResult>('POST', `/pages/${encodeURIComponent(id)}/accept`);

  /** Undoes the last edit of the log (the service keeps no redo). */
  undo = () => this.json<{ undone: string; page: string; call: string; files: string[] }>('POST', '/undo', {});

  async musicxml(): Promise<string> {
    return text((await this.call('GET', '/musicxml')).body);
  }

  /** Sends an image or a PDF; the service reads its pages (a job) and returns their ids. */
  async addPages(file: File, progress?: Progress): Promise<string[]> {
    const r = await this.call('POST', `/pages?name=${encodeURIComponent(file.name)}`, await file.arrayBuffer(),
      file.type || 'application/octet-stream');
    const answer = JSON.parse(text(r.body));
    if (r.status === 202) await this.wait(answer.job, progress);
    return answer.pages;
  }
}
