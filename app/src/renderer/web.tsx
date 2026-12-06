// Browser-only entry for the Vite dev server (web.html): shows a bundle under app/sample/ over HTTP, so that the
// interface can be tried and tested without Electron: the one named by `?sample=<folder>`, else the first by name.
// `?service=<address>` opens the editor on that service instead, and `?host=<address>` the simple flow on the flow
// host of the browser test (e2e/flow-host.ts). Shortcuts that the Electron menu carries are read from the keyboard.

import { createRoot } from 'react-dom/client';
import type { Command, FlowApi, ScoristaApi } from '../shared/api';
import { loadBundle } from '../shared/bundle';
import { App } from './App';
import './styles.css';

const manifests = Object.keys(import.meta.glob('/sample/*/bundle.json')).sort();
const wanted = new URLSearchParams(location.search).get('sample');
const manifest = manifests.find((m) => m === `/sample/${wanted}/bundle.json`) ?? manifests[0];
const base = manifest?.replace(/bundle\.json$/, '');
// The Electron menu's shortcuts with a modifier, read from the keyboard here.
const KEYS: Record<string, Command> = {
  '=': 'zoom-in', '+': 'zoom-in', '-': 'zoom-out', '0': 'zoom-actual', z: 'undo', Enter: 'accept-page', e: 'export',
  '/': 'keys',
};
const url = (path: string) => base + path.split('/').map(encodeURIComponent).join('/');

function toBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let out = '';
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(out);
}
const fromBase64 = (text: string) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0)).buffer;

/** The flow's host over HTTP: calls as POSTs, events by long polling, dropped files uploaded. */
function webFlow(address: string): FlowApi {
  const call = async <T,>(name: string, ...args: unknown[]): Promise<T> => {
    const r = await fetch(`${address}/${name}`, { method: 'POST', body: JSON.stringify(args) });
    const value = await r.json();
    if (!r.ok) throw new Error(value.error);
    return value as T;
  };
  const listeners = new Map<string, Set<(value: never) => void>>();
  const on = (channel: string) => (listener: (value: never) => void) => {
    if (!listeners.has(channel)) listeners.set(channel, new Set());
    listeners.get(channel)!.add(listener);
    return () => void listeners.get(channel)!.delete(listener);
  };
  void (async () => {
    let since = 0;
    for (;;) {
      try {
        const events = (await (await fetch(`${address}/events?since=${since}`)).json()) as { n: number; channel: string; value: never }[];
        for (const e of events) {
          since = e.n;
          listeners.get(e.channel)?.forEach((l) => l(e.value));
        }
      } catch {
        await new Promise((r) => setTimeout(r, 500));
      }
    }
  })();
  const drop = async (files: File[]) => {
    const list = await Promise.all(files.map(async (f) => ({ name: f.name, data: toBase64(await f.arrayBuffer()) })));
    await fetch(`${address}/drop`, { method: 'POST', body: JSON.stringify(list) });
  };
  return {
    state: () => call('state'),
    open: () => {
      const input = Object.assign(document.createElement('input'), { type: 'file', multiple: true, accept: '.pdf,.png,.jpg,.jpeg,.tif,.tiff' });
      input.onchange = () => void drop([...(input.files ?? [])]);
      input.click();
    },
    drop: (files) => void drop(files),
    get: async (doc, route) => {
      const r = await call<{ status: number; type: string; body: string }>('get', doc, route);
      return { status: r.status, type: r.type, body: fromBase64(r.body) };
    },
    stop: (doc) => call('stop', doc),
    rename: (doc, name) => call('rename', doc, name),
    remove: (doc) => call('remove', doc),
    export: (doc, format, data) => call('export', doc, format, data),
    about: () => call('about'),
    showLog: async () => {},
    restartEngine: async () => {},
    onDocuments: on('documents'),
    onReading: on('reading'),
    onEngine: on('engine'),
    onShow: on('show'),
    onRefused: on('refused'),
  };
}

const flowHost = new URLSearchParams(location.search).get('host');

const api: ScoristaApi = {
  platform: 'web',
  initial: async () =>
    base === undefined
      ? null
      : loadBundle(base, {
          text: (path) => fetch(url(path)).then((r) => (r.ok ? r.text() : null)),
          head: (path, bytes) => fetch(url(path)).then(async (r) => (r.ok ? new Uint8Array(await r.arrayBuffer()).slice(0, bytes) : null)),
          imageUrl: (path) => url(path),
        }),
  openDroppedFolder: () => {},
  onBundle: () => () => {},
  onCommand: (listener) => {
    const down = (e: KeyboardEvent) => {
      // A field keeps its own keys (text undo in the class field).
      if ((e.target as HTMLElement).closest?.('input, select, textarea')) return;
      const command = (e.metaKey || e.ctrlKey) && (e.shiftKey ? (e.key.toLowerCase() === 'z' ? 'redo' : undefined) : KEYS[e.key]);
      if (!command) return;
      e.preventDefault();
      listener(command);
    };
    window.addEventListener('keydown', down);
    return () => window.removeEventListener('keydown', down);
  },
  saveFile: async (name, text) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/vnd.recordare.musicxml+xml' }));
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
    return true;
  },
  ...(flowHost ? { flow: webFlow(flowHost) } : {}),
};

createRoot(document.getElementById('root')!).render(<App api={api} />);
