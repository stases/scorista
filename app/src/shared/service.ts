// The editor's client of the local service (docs/editor/PLAN.md, "The service"). Requests go through a transport:
// the browser's fetch in the browser entry, the main process in the Electron app (so that the window itself has no
// network access). Every call either returns what the service sent or throws with the service's own message.

import type { Events, Flag, Layout, PageFiles, Project, Symbols } from './stage';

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

/** Where an addition of pages stands: sending the file (with the share sent, when known), then the models read it. */
export type Upload = { phase: 'sending'; sent: number | null } | { phase: 'reading' };

export interface PutResult {
  /** Staves read again by this call. */
  reread: string[];
  /** Staves whose geometry changed and that have not been read again. */
  stale: string[];
}

const text = (b: ArrayBuffer) => new TextDecoder().decode(b);

export class Service {
  constructor(readonly base: string, private readonly transport: Transport = fetchTransport) {}

  private async call(method: ServiceRequest['method'], path: string, body?: unknown): Promise<ServiceResponse> {
    const request: ServiceRequest = { method, url: this.base.replace(/\/+$/, '') + path };
    if (body instanceof ArrayBuffer) request.body = body;
    else if (body !== undefined) [request.body, request.type] = [JSON.stringify(body), 'application/json'];
    let r: ServiceResponse;
    try {
      r = await this.transport(request);
    } catch {
      throw new Error(`No service at ${this.base}`);
    }
    if (r.status < 200 || r.status >= 300) {
      let message = `${method} ${path}: ${r.status}`;
      try {
        message = JSON.parse(text(r.body)).error ?? message;
      } catch { /* not JSON: keep the status */ }
      throw new Error(message);
    }
    return r;
  }

  private async json<T>(method: ServiceRequest['method'], path: string, body?: unknown): Promise<T> {
    const r = await this.call(method, path, body);
    const t = text(r.body);
    return (t ? JSON.parse(t) : {}) as T;
  }

  project = () => this.json<Project>('GET', '/project');

  async page(id: string): Promise<PageFiles> {
    const at = `/pages/${encodeURIComponent(id)}`;
    const [layout, symbols, events, flags] = await Promise.all([
      this.json<Layout>('GET', `${at}/layout`),
      this.json<Symbols>('GET', `${at}/symbols`),
      this.json<Events>('GET', `${at}/events`),
      this.json<Flag[]>('GET', `${at}/flags`),
    ]);
    return { layout, symbols, events, flags };
  }

  /** A URL the window can show the page image from. */
  async image(id: string): Promise<string> {
    const r = await this.call('GET', `/pages/${encodeURIComponent(id)}/image`);
    return URL.createObjectURL(new Blob([r.body], { type: r.type || 'image/png' }));
  }

  putLayout = (id: string, layout: Layout, reread: boolean) =>
    this.json<PutResult>('PUT', `/pages/${encodeURIComponent(id)}/layout?reread=${reread}`, layout);

  putSymbols = (id: string, symbols: Symbols) => this.json<object>('PUT', `/pages/${encodeURIComponent(id)}/symbols`, symbols);

  reread = (id: string, staves?: string[]) =>
    this.json<{ reread: string[] }>('POST', `/pages/${encodeURIComponent(id)}/reread`, staves ? { staves } : {});

  accept = (id: string) => this.json<object>('POST', `/pages/${encodeURIComponent(id)}/accept`, {});

  /** Marks a cell as right as it stands: its flags go away. */
  right = (id: string, cell: string) => this.json<object>('POST', `/pages/${encodeURIComponent(id)}/right`, { cell });

  undo = () => this.json<{ page: string }>('POST', '/undo', {});

  async musicxml(): Promise<string> {
    return text((await this.call('GET', '/musicxml')).body);
  }

  /** Sends an image or a PDF; the service reads its pages and returns their ids. */
  async addPages(file: File, progress: (u: Upload) => void): Promise<string[]> {
    progress({ phase: 'sending', sent: 0 });
    const bytes = await file.arrayBuffer();
    const path = `/pages?name=${encodeURIComponent(file.name)}`;
    const request: ServiceRequest = { method: 'POST', url: this.base.replace(/\/+$/, '') + path, body: bytes, type: file.type || 'application/octet-stream' };
    // The share sent is only known where the transport is the browser's.
    const done = this.transport === fetchTransport ? xhr(request, progress) : this.transport(request);
    if (this.transport !== fetchTransport) progress({ phase: 'reading' });
    const r = await done.catch(() => {
      throw new Error(`No service at ${this.base}`);
    });
    if (r.status < 200 || r.status >= 300) throw new Error(`Adding ${file.name}: ${r.status}`);
    return (JSON.parse(text(r.body)) as { pages: string[] }).pages;
  }
}

function xhr(request: ServiceRequest, progress: (u: Upload) => void): Promise<ServiceResponse> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open(request.method, request.url);
    x.responseType = 'arraybuffer';
    if (request.type) x.setRequestHeader('content-type', request.type);
    x.upload.onprogress = (e) => progress({ phase: 'sending', sent: e.lengthComputable ? e.loaded / e.total : null });
    x.upload.onload = () => progress({ phase: 'reading' });
    x.onload = () => resolve({ status: x.status, type: x.getResponseHeader('content-type') ?? '', body: x.response });
    x.onerror = () => reject(new Error('network'));
    x.send(request.body ?? null);
  });
}
