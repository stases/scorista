// Browser-only entry for the Vite dev server (web.html): shows the sample bundle over HTTP, so that the interface
// can be tried and tested without Electron. Shortcuts that the Electron menu carries are read from the keyboard.

import { createRoot } from 'react-dom/client';
import type { Command, ScoristaApi } from '../shared/api';
import { loadBundle } from '../shared/bundle';
import { App } from './App';
import './styles.css';

// The first bundle under app/sample/, served by Vite.
const base = Object.keys(import.meta.glob('/sample/*/bundle.json')).sort()[0].replace(/bundle\.json$/, '');
const KEYS: Record<string, Command> = { '=': 'zoom-in', '+': 'zoom-in', '-': 'zoom-out', '0': 'zoom-actual' };

const api: ScoristaApi = {
  platform: 'web',
  initial: () =>
    loadBundle(base, {
      text: (path) => fetch(base + path).then((r) => (r.ok ? r.text() : null)),
      exists: (path) => fetch(base + path, { method: 'HEAD' }).then((r) => r.ok),
      imageUrl: (path) => base + path,
    }),
  openFolder: () => {},
  pathForFile: () => null,
  onBundle: () => () => {},
  onCommand: (listener) => {
    const down = (e: KeyboardEvent) => {
      const command = (e.metaKey || e.ctrlKey) && KEYS[e.key];
      if (!command) return;
      e.preventDefault();
      listener(command);
    };
    window.addEventListener('keydown', down);
    return () => window.removeEventListener('keydown', down);
  },
};

createRoot(document.getElementById('root')!).render(<App api={api} />);
