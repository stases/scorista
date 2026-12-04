// Entry of the Electron window: the host is the preload script.

import { createRoot } from 'react-dom/client';
import type { ScoristaApi } from '../shared/api';
import { App } from './App';
import './styles.css';

declare global {
  interface Window {
    scorista: ScoristaApi;
  }
}

createRoot(document.getElementById('root')!).render(<App api={window.scorista} />);
