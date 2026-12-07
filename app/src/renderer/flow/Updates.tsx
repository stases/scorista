// Check for Updates: the sheet (what is new, the update's progress and log, restart) and the quiet line in the window
// while an update is there, running or ready. The work happens in the main process (src/main/update.ts).

import { useEffect, useRef, useState } from 'react';
import { HOW_TO_UPDATE, type UpdatesApi, type UpdateStatus } from '../../shared/update';
import { Sheet } from './Sheets';

export function useUpdateStatus(api: UpdatesApi | undefined): UpdateStatus | null {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  useEffect(() => {
    if (!api) return;
    let current = true;
    void api.status().then((s) => current && setStatus(s));
    const off = api.onStatus(setStatus);
    return () => {
      current = false;
      off();
    };
  }, [api]);
  return status;
}

const plural = (n: number) => `${n} ${n === 1 ? 'change' : 'changes'}`;

export function UpdateLine({ status, onOpen }: { status: UpdateStatus; onOpen(): void }) {
  let text: string;
  if (status.state === 'idle' && status.check?.state === 'available') text = `An update is available: ${plural(status.check.changes.length)}.`;
  else if (status.state === 'updating') text = `Updating: ${status.steps[status.step].toLowerCase()}.`;
  else if (status.state === 'ready') text = 'The new version is ready and opens after a restart.';
  else if (status.state === 'failed') text = 'The update stopped. This version is unchanged.';
  else return null;
  return (
    <div className="update-line">
      <span>{text}</span>
      <button className="link" onClick={onOpen}>{status.state === 'ready' ? 'Restart…' : 'Details'}</button>
    </div>
  );
}

function Changes({ list }: { list: string[] }) {
  return <ul className="update-changes">{list.map((c, i) => <li key={i}>{c}</li>)}</ul>;
}

function Log({ lines }: { lines: string[] }) {
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);
  return <pre ref={box} className="update-log">{lines.join('\n')}</pre>;
}

export function UpdateSheet({ api, status, onClose }: { api: UpdatesApi | undefined; status: UpdateStatus | null; onClose(): void }) {
  // Opening the sheet asks again, unless an update is running or ready.
  useEffect(() => {
    void api?.check();
  }, [api]);
  const close = <button className="tb text" onClick={onClose}>Close</button>;
  let body;
  let buttons = close;
  if (!api || !status || status.state === 'off') {
    body = <div>{HOW_TO_UPDATE}</div>;
  } else if (status.state === 'checking' || (status.state === 'idle' && !status.check)) {
    body = <div className="muted">Checking…</div>;
  } else if (status.state === 'failed-check') {
    body = <div className="flagged sheet-error">{status.message}</div>;
  } else if (status.state === 'idle' && status.check) {
    const c = status.check;
    if (c.state === 'current') {
      body = <><div>Scorista is up to date.</div><div className="muted">Built from {c.current}.</div></>;
    } else {
      body = (
        <>
          <div>{plural(c.changes.length)} since this version ({c.current} to {c.latest}):</div>
          <Changes list={c.changes} />
          {c.reason && <div className="flagged sheet-error">{c.reason}</div>}
        </>
      );
      if (c.state === 'available') {
        buttons = (
          <>
            <button className="tb text" onClick={onClose}>Later</button>
            <button className="tb text primary" autoFocus onClick={() => void api.update()}>Update</button>
          </>
        );
      }
    }
  } else if (status.state === 'updating') {
    body = (
      <>
        <div className="progress">
          <div>{status.steps[status.step]}</div>
          <div className="bar"><div style={{ width: `${((status.step + 0.5) / status.steps.length) * 100}%` }} /></div>
        </div>
        <Log lines={status.log} />
      </>
    );
    buttons = <button className="tb text" onClick={onClose}>Hide</button>;
  } else if (status.state === 'failed') {
    body = (
      <>
        <div className="flagged sheet-error">{status.message}</div>
        <div className="muted">The installed version is unchanged.</div>
        <Log lines={status.log} />
      </>
    );
    buttons = <><button className="tb text" onClick={() => api.showLog()}>Show Log</button>{close}</>;
  } else if (status.state === 'ready') {
    body = <div>Version {status.commit} is ready. Scorista quits and opens it again.</div>;
    buttons = (
      <>
        <button className="tb text" onClick={onClose}>Later</button>
        <button className="tb text primary" autoFocus onClick={() => api.restart()}>Restart</button>
      </>
    );
  }
  return (
    <Sheet label="Updates" onClose={onClose} className="updates">
      <div className="label">Updates</div>
      {body}
      <div className="buttons">{buttons}</div>
    </Sheet>
  );
}
