// Browser-only entry for the Vite dev server (web.html): shows a bundle under app/sample/ over HTTP, so that the
// interface can be tried and tested without Electron: the one named by `?sample=<folder>`, else the first by name.
// `?service=<address>` opens the editor on that service instead. Shortcuts that the Electron menu carries are read
// from the keyboard.

import { createRoot } from 'react-dom/client';
import type { Command, ScoristaApi } from '../shared/api';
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
};

createRoot(document.getElementById('root')!).render(<App api={api} />);
