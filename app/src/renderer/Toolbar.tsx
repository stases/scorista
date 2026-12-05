import type { CSSProperties } from 'react';
import type { Layer } from '../shared/bundle';
import { LAYER_COLOUR, type Layers } from './Marks';
import type { Show } from './model';

export const LAYERS: { key: keyof Layers; label: string; colour: string }[] = [
  { key: 'systems', label: 'Systems', colour: LAYER_COLOUR.systems },
  { key: 'staves', label: 'Staves', colour: LAYER_COLOUR.staves },
  { key: 'bars', label: 'Bars', colour: LAYER_COLOUR.bars },
  { key: 'barlines', label: 'Barlines', colour: LAYER_COLOUR.barlines },
  { key: 'text', label: 'Text', colour: LAYER_COLOUR.text },
  { key: 'symbols', label: 'Symbols', colour: LAYER_COLOUR.symbols },
  { key: 'positions', label: 'Positions', colour: 'var(--positions)' },
];

interface Props {
  title: string;
  source: string;
  /** The title bar is hidden and the traffic lights sit in the toolbar (macOS). */
  inset: boolean;
  page: number;
  pages: number;
  onPage(index: number): void;
  layers: Layers;
  onLayer(key: keyof Layers): void;
  zoomLabel: string;
  onZoom(step: 1 | -1): void;
  dark: boolean;
  onTheme(): void;
  /** The bundle's layers; the switches appear when it has both. */
  bundleLayers: Layer[];
  show: Show;
  onShow(key: keyof Show): void;
  /** The score threshold and its lowest value, when the bundle has predictions. */
  threshold: { value: number; min: number } | null;
  onThreshold(value: number): void;
  /** Whether the page has a reference picture, and whether it is shown. */
  hasReference: boolean;
  reference: boolean;
  onReference(reference: boolean): void;
}

export const icon = { 'aria-hidden': true, fill: 'none', stroke: 'currentColor', strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

/** Page k of n; `last` is the last page that can be shown, when pages are still to come. */
export function PageStepper({ page, pages, last = pages - 1, onPage }: { page: number; pages: number; last?: number; onPage(index: number): void }) {
  return (
    <div className="group">
      <button className="tb" aria-label="Previous page" disabled={page === 0} onClick={() => onPage(page - 1)}>
        <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
      </button>
      <span className="counter">{page + 1} <span className="of">/ {pages}</span></span>
      <button className="tb" aria-label="Next page" disabled={page >= last} onClick={() => onPage(page + 1)}>
        <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M5 2.5 9.5 7 5 11.5" /></svg>
      </button>
    </div>
  );
}

/** View (bundles) or Edit (a project of the service); the editor's toolbar has it, the viewer is left by File > Open Project. */
export function ModeSwitch({ edit, onMode }: { edit: boolean; onMode(edit: boolean): void }) {
  return (
    <div className="segmented" role="group" aria-label="Mode">
      <button className="seg" aria-pressed={!edit} onClick={() => onMode(false)}>View</button>
      <button className="seg" aria-pressed={edit} onClick={() => onMode(true)}>Edit</button>
    </div>
  );
}

export function LayerButtons<K extends string>({ layers, on, onLayer }: {
  layers: { key: K; label: string; colour: string }[];
  on: Record<K, boolean>;
  onLayer(key: K): void;
}) {
  return (
    <div className="group">
      {layers.map((l) => (
        <button key={l.key} className="tb layer" aria-pressed={on[l.key]} onClick={() => onLayer(l.key)}>
          <span className="swatch" aria-hidden="true" style={{ '--c': l.colour } as CSSProperties} />
          <span>{l.label}</span>
        </button>
      ))}
    </div>
  );
}

export function ZoomGroup({ label, onZoom }: { label: string; onZoom(step: 1 | -1): void }) {
  return (
    <div className="group">
      <button className="tb" aria-label="Zoom out" onClick={() => onZoom(-1)}>
        <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M3 7h8" /></svg>
      </button>
      <span className="zoom-label">{label}</span>
      <button className="tb" aria-label="Zoom in" onClick={() => onZoom(1)}>
        <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M3 7h8M7 3v8" /></svg>
      </button>
    </div>
  );
}

export function ThemeButton({ dark, onTheme }: { dark: boolean; onTheme(): void }) {
  return (
    <button className="tb" aria-label="Switch between light and dark" onClick={onTheme}>
      {dark ? (
        <svg {...icon} width="16" height="16" viewBox="0 0 16 16" strokeWidth="1.5">
          <circle cx="8" cy="8" r="3" />
          <path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1" />
        </svg>
      ) : (
        <svg {...icon} width="16" height="16" viewBox="0 0 16 16" strokeWidth="1.5">
          <path d="M13.5 9.6A5.8 5.8 0 0 1 6.4 2.5a5.8 5.8 0 1 0 7.1 7.1Z" />
        </svg>
      )}
    </button>
  );
}

export function Toolbar(p: Props) {
  return (
    <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
      <div className="title">
        <span className="name" title={p.title}>{p.title}</span>
        <span className="file" title={p.source}>{p.source}</span>
      </div>
      <PageStepper page={p.page} pages={p.pages} onPage={p.onPage} />
      <div className="spacer" />
      {p.hasReference && (
        <div className="segmented" role="group" aria-label="Picture">
          <button className="seg" aria-pressed={!p.reference} onClick={() => p.onReference(false)}>Scan</button>
          <button className="seg" aria-pressed={p.reference} onClick={() => p.onReference(true)}>Reference</button>
        </div>
      )}
      {p.bundleLayers.length === 2 && (
        <div className="segmented" role="group" aria-label="Layers">
          <button className="seg" aria-pressed={p.show.truth} onClick={() => p.onShow('truth')}>Truth</button>
          <button className="seg" aria-pressed={p.show.prediction} onClick={() => p.onShow('prediction')}>Prediction</button>
          <button className="seg" aria-pressed={p.show.compare} disabled={!p.show.truth || !p.show.prediction}
            onClick={() => p.onShow('compare')}>Compare</button>
        </div>
      )}
      {p.threshold && p.show.prediction && (
        <label className="threshold">
          <span>Score</span>
          <input type="range" min={p.threshold.min} max={1} step={0.01} value={p.threshold.value}
            onChange={(e) => p.onThreshold(Number(e.target.value))} onKeyDown={(e) => e.stopPropagation()} />
          <span className="value">{p.threshold.value.toFixed(2)}</span>
        </label>
      )}
      <LayerButtons layers={LAYERS} on={p.layers} onLayer={p.onLayer} />
      <ZoomGroup label={p.zoomLabel} onZoom={p.onZoom} />
      <ThemeButton dark={p.dark} onTheme={p.onTheme} />
    </div>
  );
}
