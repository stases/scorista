import type { CSSProperties } from 'react';
import type { Layers } from './Marks';
import type { View } from './model';

const VIEW_NAMES: Record<View, string> = { truth: 'Truth', prediction: 'Prediction', compare: 'Compare' };
/** The views in the order the switch shows them. */
const VIEW_ORDER: View[] = ['truth', 'prediction', 'compare'];

export const LAYERS: { key: keyof Layers; label: string; colour: string }[] = [
  { key: 'systems', label: 'Systems', colour: 'var(--systems)' },
  { key: 'bars', label: 'Bars', colour: 'var(--accent)' },
  { key: 'symbols', label: 'Symbols', colour: 'var(--symbols)' },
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
  /** The views the bundle offers; the switch appears when there is more than one. */
  views: View[];
  view: View;
  onView(view: View): void;
  /** The score threshold and its lowest value, when the bundle has predictions. */
  threshold: { value: number; min: number } | null;
  onThreshold(value: number): void;
}

const icon = { 'aria-hidden': true, fill: 'none', stroke: 'currentColor', strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

export function Toolbar(p: Props) {
  return (
    <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
      <div className="title">
        <span className="name" title={p.title}>{p.title}</span>
        <span className="file" title={p.source}>{p.source}</span>
      </div>
      <div className="group">
        <button className="tb" aria-label="Previous page" disabled={p.page === 0} onClick={() => p.onPage(p.page - 1)}>
          <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
        </button>
        <span className="counter">{p.page + 1} <span className="of">/ {p.pages}</span></span>
        <button className="tb" aria-label="Next page" disabled={p.page === p.pages - 1} onClick={() => p.onPage(p.page + 1)}>
          <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M5 2.5 9.5 7 5 11.5" /></svg>
        </button>
      </div>
      <div className="spacer" />
      {p.views.length > 1 && (
        <div className="segmented" role="group" aria-label="View">
          {VIEW_ORDER.filter((v) => p.views.includes(v)).map((v) => (
            <button key={v} className="seg" aria-pressed={p.view === v} onClick={() => p.onView(v)}>{VIEW_NAMES[v]}</button>
          ))}
        </div>
      )}
      {p.threshold && p.view !== 'truth' && (
        <label className="threshold">
          <span>Score</span>
          <input type="range" min={p.threshold.min} max={1} step={0.01} value={p.threshold.value}
            onChange={(e) => p.onThreshold(Number(e.target.value))} onKeyDown={(e) => e.stopPropagation()} />
          <span className="value">{p.threshold.value.toFixed(2)}</span>
        </label>
      )}
      <div className="group">
        {LAYERS.map((l) => (
          <button key={l.key} className="tb layer" aria-pressed={p.layers[l.key]} onClick={() => p.onLayer(l.key)}>
            <span className="swatch" aria-hidden="true" style={{ '--c': l.colour } as CSSProperties} />
            <span>{l.label}</span>
          </button>
        ))}
      </div>
      <div className="group">
        <button className="tb" aria-label="Zoom out" onClick={() => p.onZoom(-1)}>
          <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M3 7h8" /></svg>
        </button>
        <span className="zoom-label">{p.zoomLabel}</span>
        <button className="tb" aria-label="Zoom in" onClick={() => p.onZoom(1)}>
          <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M3 7h8M7 3v8" /></svg>
        </button>
      </div>
      <button className="tb" aria-label="Switch between light and dark" onClick={p.onTheme}>
        {p.dark ? (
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
    </div>
  );
}
