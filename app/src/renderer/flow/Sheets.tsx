// Small sheets over the window (About, a confirmation, Export) and the line that says the engine has stopped.

import { useEffect, useState, type ReactNode } from 'react';
import type { FlowApi } from '../../shared/api';
import { EXPORTS, type AboutInfo, type EngineState, type ExportFormat } from '../../shared/flow';
import { Mark } from './Mark';

export function Sheet({ label, onClose, children, className = '' }: { label: string; onClose(): void; children: ReactNode; className?: string }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [onClose]);
  return (
    <div className="keys" role="dialog" aria-label={label} onMouseDown={onClose}>
      <div className={`sheet ${className}`} onMouseDown={(e) => e.stopPropagation()}>{children}</div>
    </div>
  );
}

export function About({ flow, onClose }: { flow: FlowApi; onClose(): void }) {
  const [info, setInfo] = useState<AboutInfo | null>(null);
  useEffect(() => {
    void flow.about().then(setInfo);
  }, [flow]);
  return (
    <Sheet label="About Scorista" onClose={onClose} className="about">
      <Mark size={64} />
      <div className="about-name">Scorista</div>
      <div className="muted">{info ? `Version ${info.version}` : ''}</div>
      <div className="about-models">
        {(['layout', 'reader'] as const).map((k) => (
          <div key={k} className="about-model">
            <span className="muted">{k === 'layout' ? 'Layout model' : 'Symbol reader'}</span>
            <span className="model-name">{info ? info.models?.[k].name ?? 'Not found' : ''}</span>
            {info?.models && <span className="muted model-version">{info.models[k].version}</span>}
          </div>
        ))}
      </div>
    </Sheet>
  );
}

export function Confirm({ title, action, onConfirm, onClose }: { title: string; action: string; onConfirm(): void; onClose(): void }) {
  return (
    <Sheet label={title} onClose={onClose} className="confirm">
      <div className="label">{title}</div>
      <div className="buttons">
        <button className="tb text" onClick={onClose}>Cancel</button>
        <button className="tb text danger" autoFocus onClick={onConfirm}>{action}</button>
      </div>
    </Sheet>
  );
}

export function ExportSheet({ onExport, onClose, busy, error, engraved }: {
  onExport(format: ExportFormat): void;
  onClose(): void;
  busy: boolean;
  error: string | null;
  /** MIDI and PDF come from the engraving; without it they cannot be made. */
  engraved: boolean;
}) {
  const [format, setFormat] = useState<ExportFormat>('mxl');
  return (
    <Sheet label="Export" onClose={onClose} className="export">
      <div className="label">Export</div>
      <div className="choices-list" role="radiogroup" aria-label="Format">
        {EXPORTS.map((e) => {
          const disabled = !engraved && (e.format === 'midi' || e.format === 'pdf');
          return (
            <button key={e.format} role="radio" aria-checked={format === e.format} className="choice" disabled={disabled}
              onClick={() => setFormat(e.format)}>
              <span className="radio" aria-hidden="true" />
              <span>{e.label}</span>
              <span className="muted ext">.{e.extension}</span>
            </button>
          );
        })}
      </div>
      {error && <div className="flagged sheet-error">{error}</div>}
      <div className="buttons">
        <button className="tb text" onClick={onClose}>Cancel</button>
        <button className="tb text primary" disabled={busy} onClick={() => onExport(format)}>{busy ? 'Exporting' : 'Export…'}</button>
      </div>
    </Sheet>
  );
}

export function EngineBanner({ engine, flow }: { engine: EngineState; flow: FlowApi }) {
  if (engine.state !== 'failed') return null;
  return (
    <div className="banner" role="alert">
      <span>{engine.message}</span>
      <span className="spacer" />
      <button className="tb text small" onClick={() => void flow.showLog()}>Show log</button>
      <button className="tb text small" onClick={() => void flow.restartEngine()}>Restart</button>
    </div>
  );
}
