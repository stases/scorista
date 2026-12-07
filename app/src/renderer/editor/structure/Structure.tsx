import { useCallback, useEffect, useRef, useState } from 'react';
import { EditorError, type DocumentModel, type EditorClient, type Op, type PartInfo, type StructureStaff,
  type StructureSystem, type StructureView } from '../../../shared/editor';
import { ThemeButton } from '../../Toolbar';
import { Sheet } from '../../flow/Sheets';
import type { Commands, EditorCommand } from '../Editor';
import { Crop, partName, Rows, type Assignment, type PageSize } from './Rows';
import { MatchCard, QuestionCard, type MatchProposal } from './Questions';
import './structure.css';

interface Props {
  client: EditorClient; title: string; pages: PageSize[]; pageImage(page: string): string;
  dark: boolean; inset: boolean; onTheme(): void; onContinue(): void; onBack(): void; onExport(): Promise<void>; commands: Commands;
}

export function Structure(p: Props) {
  const { client } = p;
  const [data, setData] = useState<{ view: StructureView; doc: DocumentModel } | null>(null);
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [index, setIndex] = useState(0);
  const [active, setActive] = useState<string | null>(null);
  const [matches, setMatches] = useState<MatchProposal | null>(null);
  const [rename, setRename] = useState<PartInfo | null>(null);
  const [name, setName] = useState('');
  const load = useCallback(async () => {
    const [view, doc] = await Promise.all([client.structure(), client.document()]);
    return { view, doc };
  }, [client]);
  useEffect(() => {
    let current = true;
    load().then((next) => current && setData(next), (e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [load]);

  // One gesture at a time, including the refresh of its revision. Discard a stale proposal on conflict.
  async function run(action: () => Promise<void>) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e) {
      if (e instanceof EditorError && e.status === 409) {
        setMatches(null);
        setRename(null);
        setData(null);
        try {
          setData(await load());
          setStatus('The score changed. The instrument rows are up to date.');
        } catch (reloadError) { setError(String(reloadError)); }
      } else setError(e instanceof Error ? e.message : String(e));
    } finally { locked.current = false; setBusy(false); }
  }
  async function refresh(message: string) {
    setMatches(null);
    setRename(null);
    try { setData(await load()); }
    catch (e) { setData(null); throw e; }
    setStatus(message);
  }
  async function commit(label: string, op: Op) {
    if (!data) return;
    const result = await client.command({ request: crypto.randomUUID(), base_revision: data.view.revision, label, ops: [op] });
    await refresh(result.transaction ? 'Saved' : 'Already set');
  }
  function assign(staves: Assignment[]) {
    const label = staves.length === 1 ? 'Set instrument row' : `Set ${staves.length} instrument rows`;
    void run(() => commit(label, { op: 'structure.assign', value: { staves } }));
  }
  function pick(system: StructureSystem, staff: StructureStaff, part: PartInfo) {
    const source = { page: system.page, staff: staff.staff_id, part_of: part.anchor };
    const label = staff.label;
    if (!label) return assign([source]);
    void run(async () => {
      const found = await client.match(system.page, label.block);
      setMatches({ source, name: partName(part, data!.view.parts), matches: found });
    });
  }
  const action = (c: EditorCommand) => {
    if (!data || locked.current || rename) return;
    if (c === 'export') { void p.onExport(); return; }
    if (data.doc[c]) void run(async () => {
      const step = await client[c](data.view.revision);
      await refresh(`${c === 'undo' ? 'Undid' : 'Redid'}: ${step.label}`);
    });
  };
  useEffect(() => p.commands.on(action));

  const page = p.pages[index];
  const view = data?.view;
  const systems = view?.systems.filter((s) => s.page === page?.id) ?? [];
  const automatic = view?.settings.instrument_rows === 'auto';
  const allQuestions = automatic ? [] : view?.questions ?? [];
  const questions = allQuestions.filter((q) => q.page === page?.id);
  const q = questions.find((item) => item.id === active) ?? (active === '' ? undefined : questions[0]);
  const system = q && systems.find((s) => s.system === q.system);
  const go = (i: number) => {
    setIndex(i); setMatches(null); setActive(null);
  };
  const reference = (part: PartInfo) => {
    const pg = p.pages.find((pg) => pg.id === part.anchor.page);
    const staff = view?.systems.filter((s) => s.page === pg?.id).flatMap((s) => s.staves).find((s) => s.staff_id === part.anchor.staff);
    return pg && staff?.label ? <Crop image={p.pageImage(pg.id)} page={pg} box={staff.label.box} label="Printed part name" /> : null;
  };
  return <div className="instruments">
    <header className={p.inset ? 'toolbar inset' : 'toolbar'}>
      <button className="tb text" onClick={p.onBack} disabled={busy}>Back to preview</button>
      <div className="title"><span className="name">{p.title}</span></div><div className="spacer" />
      {(['undo', 'redo'] as const).map((cmd) => <button key={cmd} className="tb text" disabled={busy || !data?.doc[cmd]}
        title={data?.doc[cmd]?.label} onClick={() => action(cmd)}>{cmd === 'undo' ? 'Undo' : 'Redo'}</button>)}
      <ThemeButton dark={p.dark} onTheme={p.onTheme} />
      <button className="tb text" disabled={busy} onClick={() => action('export')}>Export…</button>
    </header>
    <div className="instrument-heading"><h1>Instrument rows</h1>
      {view && <div className="segmented" role="group" aria-label="Instrument rows">
        {(['ask', 'auto'] as const).map((setting) => <button key={setting} className="seg"
          disabled={busy} aria-pressed={view.settings.instrument_rows === setting}
          onClick={() => { if (view.settings.instrument_rows !== setting) void run(async () => {
            await client.settings({ instrument_rows: setting }, view.revision);
            await refresh(setting === 'auto' ? 'The app decides the instrument rows.' : 'The app asks when unsure.');
          }); }}>{setting === 'ask' ? 'Ask when unsure' : 'Decide automatically'}</button>)}
      </div>}
      <button className="solid" disabled={busy} onClick={p.onContinue}>Continue to notes</button>
    </div>
    {error && <div className="instrument-error" role="alert">{error} <button onClick={() => void run(() => refresh(''))}>Try again</button></div>}
    {!data && !error && <div className="empty" role="status">Opening the instrument rows…</div>}
    {view && page && <div className="instrument-body">
      <nav className="instrument-pages" aria-label="Score pages">{p.pages.map((pg, i) =>
        <button key={pg.id} aria-current={index === i ? 'page' : undefined} onClick={() => go(i)} disabled={busy}>
          <img loading="lazy" src={p.pageImage(pg.id)} width={pg.width} height={pg.height} alt="" />
          <span>Page {i + 1}{allQuestions.some((q) => q.page === pg.id) && <b title="Open questions"> ?</b>}</span>
        </button>)}</nav>
      <Rows page={page} systems={systems} image={p.pageImage(page.id)} parts={view.parts} disabled={busy} automatic={automatic}
        unsure={new Set(questions.flatMap((q) => q.staves))} onPick={pick} onName={(part) => { setRename(part); setName(part.name || ''); }} />
      <aside className="question-panel">
        <h2>{questions.length ? `${questions.length} ${questions.length === 1 ? 'question' : 'questions'}` : 'Instruments'}</h2>
        <div className="question-location">Page {index + 1}{system ? ` · System ${systems.indexOf(system) + 1}` :
          ` · ${systems.length} ${systems.length === 1 ? 'system' : 'systems'}`}</div>
        <fieldset disabled={busy}>
          {matches ? <MatchCard key={matches.source.page + matches.source.staff + matches.source.part_of.page + matches.source.part_of.staff} proposal={matches} pages={p.pages} pageImage={p.pageImage} onCancel={() => setMatches(null)} onConfirm={assign} />
            : <>
              {q && system && <QuestionCard key={q.id + '/' + view.revision} q={q} page={page} system={system} parts={view.parts}
                image={p.pageImage(page.id)} onAssign={assign} onLabel={(staff, part) => pick(system, staff, part)} reference={reference}
                onSkip={() => setActive(questions[questions.indexOf(q) + 1]?.id ?? '')} />}
              {questions.filter((item) => item !== q).map((item) =>
                <button key={item.id} className="waiting-question" onClick={() => setActive(item.id)}>{item.text}</button>)}
              {!questions.length && <div className="instrument-card"><h3>{automatic ? 'The app decides the instrument rows.' : 'No questions on this page.'}</h3>
                <p>{view.parts.length} instruments · {systems.reduce((n, s) => n + s.staves.length, 0)} staves</p>
                {allQuestions.length > 0 && <button onClick={() => go(p.pages.findIndex((pg) => pg.id === allQuestions[0].page))}>Next question</button>}
              </div>}
            </>}
        </fieldset>
      </aside>
    </div>}
    <footer><span>Page {index + 1} of {p.pages.length}</span><span>{allQuestions.length} open {allQuestions.length === 1 ? 'question' : 'questions'}</span>
      <span role="status">{busy ? 'Working…' : status}</span></footer>
    {rename && view && <Sheet label="Rename instrument" onClose={() => setRename(null)}>
      <form className="instrument-rename" onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) void run(() => commit(`Name instrument ${name.trim()}`, { op: 'part.name', target: rename.anchor, value: name.trim() }));
      }}>
        <label>Instrument name<input autoFocus placeholder={partName(rename, view.parts)} value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div className="card-actions"><button type="button" onClick={() => setRename(null)}>Cancel</button>
          <button className="solid" disabled={busy || !name.trim()}>Save name</button></div>
      </form></Sheet>}
  </div>;
}
