import { useCallback, useEffect, useRef, useState } from 'react';
import { EditorError, type DocumentModel, type EditorClient, type Op, type Question, type StructureSystem, type StructureView } from '../../../shared/editor';
import { icon, ThemeButton } from '../../Toolbar';
import type { Commands, EditorCommand } from '../Editor';
import { Rows, type PageSize } from './Rows';
import { MatchCard, QuestionCard, questionTitle, unsureStaves, type MatchProposal } from './Questions';
import { namingOps, partName, systemGaps, type Assignment, type Family, type Naming, type SystemGap } from './instruments';
import './structure.css';

interface Props {
  client: EditorClient; title: string; pages: PageSize[]; pageImage(page: string): string;
  dark: boolean; inset: boolean; onTheme(): void; onContinue(): void; onSkip(): void; onBack(): void; onExport(): Promise<void>;
  commands: Commands; settingsVersion?: number;
}
type Data = { view: StructureView; doc: DocumentModel };
type Answer = { q: Question; text: string };
type Draft = { ops: Op[]; saved: boolean };
type MatchStep = { cards: MatchProposal[]; ops: Op[]; label: string; source?: Question; answer: string };
const PROPOSAL = 'proposal';
const count = (n: number, singular: string, plural = singular+'s') => `${n} ${n === 1 ? singular : plural}`;

export function Structure(p: Props) {
  const { client } = p;
  const [data,setData] = useState<Data | null>(null);
  const [busy,setBusy] = useState(false);
  const locked = useRef(false);
  const [error,setError] = useState('');
  const retry = useRef<(() => Promise<void>) | null>(null);
  const [draft,setDraft] = useState<Draft | null>(null);
  const [status,setStatus] = useState('');
  const [index,setIndex] = useState(0);
  const [systemId,setSystemId] = useState('');
  const [active,setActive] = useState<string | null>(PROPOSAL);
  const [approved,approve] = useState(false);
  const [answers,setAnswers] = useState<Answer[]>([]);
  const [deferred,defer] = useState<Record<string,string>>({});
  const [match,setMatch] = useState<MatchStep | null>(null);
  const [menu,setMenu] = useState(false);
  const [restAutomatic,setRestAutomatic] = useState(false);
  // Changing which staves form a system: offered whatever the setting and whether or not questions are open.
  const [systemsMode,setSystemsMode] = useState(false);
  const tabbed = useRef(false);
  const panel = useRef<HTMLElement>(null);

  const read = useCallback(async () => {
    const [view, doc] = await Promise.all([client.structure(),client.document()]);
    return { view, doc };
  },[client]);
  const fullest = (v: StructureView) => v.systems.reduce<StructureSystem | undefined>((a,b) => !a || b.staves.length>a.staves.length ? b : a, undefined);
  const pageIndex = (id: string) => p.pages.findIndex((pg) => pg.id === id);
  function show(id: string | null, v: StructureView, question?: Question) {
    setActive(id);
    const target = id === PROPOSAL ? fullest(v) : question ?? v.questions.find((item) => item.id === id);
    if (target) { setIndex(Math.max(0,pageIndex(target.page))); setSystemId(target.system); }
  }
  useEffect(() => {
    let current = true;
    const init = async () => {
      const next = await read();
      if (!current) return;
      setData(next); setMatch(null); setDraft(null); setMenu(false); setRestAutomatic(false); setSystemsMode(false); setError('');
      show(PROPOSAL,next.view);
    };
    retry.current = init;
    init().catch((e: Error) => current && setError(e.message));
    return () => { current = false; };
  },[read,p.settingsVersion]);

  async function run(action: () => Promise<void>) {
    if (locked.current) return;
    locked.current = true; setBusy(true); setError(''); retry.current = action;
    try { await action(); }
    catch (e) {
      if (e instanceof EditorError && e.status === 409) {
        setMatch(null); setDraft(null); setAnswers([]); defer({}); approve(false);
        try { const next = await read(); setData(next); show(PROPOSAL,next.view); setStatus('The score changed. The instruments are up to date.'); }
        catch (err) { setError(String(err)); }
      } else setError(e instanceof Error ? e.message : String(e));
    } finally { locked.current = false; setBusy(false); }
  }

  const view = data?.view;
  const page = p.pages[index];
  const pendingRows = draft?.ops.flatMap((op) => op.op === 'structure.assign' ? op.value.staves : []) ?? [];
  const displayParts = view?.parts.map((part) => {
    const name = draft?.ops.find((op) => op.op === 'part.name' && op.target.page === part.anchor.page && op.target.staff === part.anchor.staff);
    return name?.op === 'part.name' ? { ...part, name:name.value } : part;
  }) ?? [];
  const systems = view?.systems.filter((s) => s.page === page?.id) ?? [];
  // Every resulting system carries the same report for its split.
  const systemNotes = new Map<string, string>();
  for (const { joined } of systems) {
    if (!joined || systemNotes.has(joined.text)) continue;
    const reading = joined.kind === 'joined' ? 'these staves as one system' :
      count(systems.filter((s) => s.joined?.text === joined.text).length, 'system') + ' here';
    systemNotes.set(joined.text, `Page ${index+1}: the app reads ${reading}.`);
  }
  const displaySystems = pendingRows.length ? systems.map((sys) => ({ ...sys, staves:sys.staves.map((staff) => {
    const row = pendingRows.find((r) => r.page === sys.page && r.staff === staff.staff_id);
    const part = row && displayParts.find((p) => p.anchor.page === row.part_of.page && p.anchor.staff === row.part_of.staff);
    return part ? { ...staff, part:part.id, decided:'user' as const } : staff;
  }) })) : systems;
  const automatic = view?.settings.instrument_rows === 'auto';
  const questions = automatic || restAutomatic ? [] : view?.questions ?? [];
  const questionCount = questions.length ? count(questions.length,'question') : 'No questions';
  const full = view && fullest(view);
  const q = questions.find((item) => item.id === active) ?? answers.find((a) => a.q.id === active)?.q;
  const system = q && systems.find((s) => s.system === q.system && s.page === q.page);
  const proposal = !!full && active === PROPOSAL && !automatic && !restAutomatic;
  const done = !restAutomatic && !automatic && !proposal && !q && !match && !questions.length;
  const location = (item: Question) => {
    const sys = view!.systems.filter((s) => s.page === item.page);
    const n = sys.findIndex((s) => s.system === item.system);
    return `Page ${pageIndex(item.page)+1}, ` + (item.kind === 'unread_label' ?
      `staff ${(sys[n]?.staves.findIndex((s) => s.staff_id === item.staves[0]) ?? -1)+1}` : `system ${n+1}`);
  };
  function advance(v: StructureView, skip = deferred) {
    show(v.questions.find((item) => !skip[item.id])?.id ?? null,v);
  }
  function finishProposal() { approve(true); advance(view!); }

  function write(ops: Op[], label: string, source?: Question, answer = label, message = '') {
    // Reuse the request ID if the response or subsequent refresh fails.
    const request = { request:crypto.randomUUID(), base_revision:view!.revision, ops,label };
    let saved = false;
    return async () => {
      let next: Data;
      try {
        if (!saved) { await client.command(request); saved = true; }
        next = await read();
      } catch (e) {
        if (!(e instanceof EditorError && e.status === 409)) setDraft({ ops, saved });
        throw e;
      }
      setDraft(null);
      const resolved = questions.filter((item) => !next.view.questions.some((current) => current.id === item.id));
      if (source && !resolved.some((item) => item.id === source.id)) resolved.push(source);
      const records = resolved.map((item) => {
        const sys = next.view.systems.find((s) => s.system === item.system && s.page === item.page);
        const names = sys?.staves.filter((s) => item.staves.includes(s.staff_id)).map((s) => {
          const part = next.view.parts.find((p) => p.id === s.part); return part && partName(part,next.view.parts);
        }).filter(Boolean);
        return { q:item, text:item.id === source?.id ? answer : names?.join(', ') || answer };
      });
      setAnswers((old) => [...old.filter((a) => !records.some((r) => a.q.id === r.q.id)), ...records]);
      setData(next); setStatus(message); setMatch(null);
      if (active !== PROPOSAL || approved) advance(next.view);
    };
  }
  function assign(rows: Assignment[], answer: string) {
    const staves = [...rows];
    let systemsUsed = 1;
    // Carry a choice only across consecutive systems with the same unresolved alternative and score order.
    if (q && q.kind !== 'unread_label' && system && view) {
      for (const later of view.systems.slice(view.systems.indexOf(system)+1)) {
        const other = questions.find((item) => item.page === later.page && item.system === later.system && item.kind === q.kind);
        if (!other || later.staves.length !== system.staves.length || JSON.stringify(other.options) !== JSON.stringify(q.options) ||
          later.staves.some((r,i) => r.part !== system.staves[i].part || r.decided !== system.staves[i].decided) ||
          other.staves.length !== q.staves.length || q.staves.some((id,i) =>
            later.staves[system.staves.findIndex((r) => r.staff_id === id)]?.staff_id !== other.staves[i])) break;
        staves.push(...rows.map((r) => ({ ...r, page:later.page, staff:later.staves[system.staves.findIndex((s) => s.staff_id === r.staff)].staff_id })));
        systemsUsed++;
      }
    }
    void run(write([{ op:'structure.assign',value:{ staves } }], 'Set instruments',q,
      answer+(systemsUsed>1 ? ` · used for ${systemsUsed} systems` : '')));
  }
  function name(sys: StructureSystem, choices: Naming[], family?: Family, source?: Question) {
    const ops = namingOps(sys, choices);
    const first = choices[0];
    const answer = first.name || partName(first.part,view!.parts);
    const label = family ? `Name ${family.toLowerCase()}` : `Set instrument to ${answer}`;
    const group = choices.length > 1;
    const save = write(ops,label,source,answer,family ? `${family} set on page ${pageIndex(sys.page)+1}.` : '');
    void run(async () => {
      if (group) await save();
      const lists = await Promise.all(choices.map(async (c) => ({
        name:c.name || partName(c.part,view!.parts), anchor:c.part.anchor,
        matches:c.staff.label ? await client.match(sys.page,c.staff.label.block) : [],
      })));
      const cards = lists.filter((card) => card.matches.length);
      if (!group && !cards.length) await save();
      if (cards.length) setMatch({ cards,ops:group ? [] : ops,label,source:group ? undefined : source,answer });
    });
  }
  function finishMatches(rows: Assignment[]) {
    if (!match) return;
    const ops = [...match.ops];
    if (rows.length) {
      const assignment = ops.find((op) => op.op === 'structure.assign');
      if (assignment) ops[ops.indexOf(assignment)] = { op:'structure.assign', value:{ staves:[...assignment.value.staves,...rows] } };
      else ops.unshift({ op:'structure.assign', value:{ staves:rows } });
    }
    const save = ops.length && write(ops,match.label,match.source,match.answer);
    void run(async () => {
      if (save) await save();
      setMatch(match.cards.length > 1 ? { ...match,cards:match.cards.slice(1),ops:[],source:undefined } : null);
    });
  }
  function skipQuestion(text = 'Not sure') {
    if (!q || !view) return;
    const next = { ...deferred,[q.id]:text }; defer(next); advance(view,next);
  }
  /** Split a system before a staff or join a system with the one above, as one command (one undo step). Nothing is
   * shown as changed before the engine has the new grouping; a refusal leaves the page as it was, with its message. */
  function restructure(gap: SystemGap) {
    if (!view) return;
    const split = gap.kind === 'split';
    const request = { request:crypto.randomUUID(), base_revision:view.revision, label:split ? 'Split system' : 'Join systems', ops:[gap.op] };
    const message = `${split ? 'New system' : 'Systems joined'} on page ${index+1}.`;
    let result: Awaited<ReturnType<EditorClient['command']>> | undefined;
    void run(async () => {
      // Retrying after a failed refresh sends nothing again.
      result ??= await client.command(request);
      const next = await read();
      // Systems, staves and parts may be numbered anew: earlier answers and skipped questions no longer point anywhere.
      setData(next); setMatch(null); setAnswers([]); defer({}); setSystemId('');
      setStatus(result.transaction ? message : 'No change.');
    });
  }
  function leaveSystems() {
    setSystemsMode(false);
    if (view && active !== null && active !== PROPOSAL && !questions.some((item) => item.id === active) &&
      !answers.some((a) => a.q.id === active)) advance(view);
  }
  function history(cmd: EditorCommand) {
    if (document.querySelector('[role=dialog]')) return;
    if (cmd === 'export') { void p.onExport(); return; }
    if (!data?.doc[cmd] || draft) return;
    let step: Awaited<ReturnType<EditorClient['undo']>> | undefined;
    void run(async () => {
      step ??= await client[cmd](data.view.revision);
      const next = await read(); setData(next); setMatch(null); defer({});
      // While changing systems, stay on this page.
      if (systemsMode) setSystemId('');
      else if (approved) advance(next.view); else show(PROPOSAL,next.view);
      setStatus(`${cmd === 'undo' ? 'Undid' : 'Redid'}: ${step.label}`);
    });
  }
  useEffect(() => p.commands.on(history));
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (busy || draft || e.defaultPrevented || e.repeat || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('[role=dialog]') ||
          (e.target as Element)?.closest?.('input,textarea,select')) return;
      if (menu) { if (e.key === 'Escape') setMenu(false); return; }
      if (systemsMode && e.key === 'Escape') { leaveSystems(); return; }
      if (e.key === 'Tab') tabbed.current = true;
      if (!['Enter','1','2','3'].includes(e.key)) return;
      // Preserve keyboard activation of a deliberately focused control.
      if (e.key === 'Enter' && tabbed.current && (e.target as Element)?.closest?.('button')) return;
      const button = panel.current?.querySelector<HTMLButtonElement>(`[data-key="${e.key}"]`);
      if (button && !button.disabled) { e.preventDefault(); button.click(); }
    }
    window.addEventListener('keydown',key); return () => window.removeEventListener('keydown',key);
  });
  const switchSetting = () => {
    setMenu(false);
    if (!view) return;
    void run(async () => {
      await client.settings({ instrument_rows:automatic ? 'ask' : 'auto' },view.revision);
      const next = await read(); setData(next); setMatch(null); setRestAutomatic(false); show(PROPOSAL,next.view);
      setStatus('');
    });
  };
  function go(i: number) {
    const question = questions.find((item) => item.page === p.pages[i].id);
    setIndex(i); setSystemId(''); setMatch(null);
    setActive(!approved && p.pages[i].id === full?.page ? PROPOSAL : question?.id ?? null);
  }
  const skip = () => { p.onSkip(); p.onContinue(); };
  const doneButton = <button className="solid" data-key="Enter" onClick={restAutomatic || (questions.length && !q && !proposal) ? skip : p.onContinue}>Correct the notes <kbd>↵</kbd></button>;
  const fault = error && <div className={draft && !draft.saved ? 'instrument-error unsaved' : 'instrument-error'} role="alert" title={error}>
      {draft ? <><strong>{draft.saved ? 'Saved.' : 'Not saved.'}</strong> {draft.saved ? 'The drawing is not ready.' : 'Your change is still on screen.'}</> : error}
      <button onClick={() => retry.current && void run(retry.current)}>Try again</button>
      {draft && !draft.saved && <button onClick={() => { setError(''); setDraft(null); setMatch(null); }}>Discard</button>}</div>;
  return <div className="instruments" onPointerDownCapture={() => { tabbed.current = false; }}>
    <header className={p.inset ? 'toolbar inset' : 'toolbar'}>
      <button className="tb" aria-label="Back to preview" title="Back to preview" onClick={p.onBack} disabled={busy || !!draft}>
        <svg {...icon} width="16" height="16" viewBox="0 0 16 16" strokeWidth="1.5"><path d="m10 2-6 6 6 6" /></svg></button>
      <div className="title"><span className="name">{p.title}</span><span className="toolbar-location muted">
        <select aria-label="Score page" value={index} disabled={busy || !!draft || !!match} onChange={(e) => go(Number(e.target.value))}>
          {p.pages.map((pg,i) => <option value={i} key={pg.id}>Page {i+1}</option>)}</select>
        <span>Page {index+1}{systems.length > 0 && ` · System ${Math.max(0,systems.findIndex((s) => s.system === systemId))+1}`}</span></span></div>
      <div className="spacer" /><small role="status">{busy ? 'Saving' : error ? '' : 'Saved'}</small>
      {(['undo','redo'] as const).map((cmd) => <button key={cmd} className="tb" aria-label={cmd === 'undo' ? 'Undo' : 'Redo'}
        title={cmd === 'undo' ? 'Undo  ⌘Z' : 'Redo  ⇧⌘Z'} disabled={busy || !!draft || !data?.doc[cmd]} onClick={() => history(cmd)}>
        <svg {...icon} width="16" height="16" viewBox="0 0 16 16" strokeWidth="1.5" style={{ transform:cmd === 'redo' ? 'scaleX(-1)' : undefined }}>
          <path d="M2 5v4h4 M2 9c2-7 11-7 12 0" /></svg></button>)}
      <span title={p.dark ? 'Use light theme' : 'Use dark theme'}><ThemeButton dark={p.dark} onTheme={p.onTheme} /></span><button className="tb text outlined" onClick={p.onExport}>Export…</button>
    </header>
    {!view && fault}
    {!data && !error && <div className="empty" role="status">Opening the instruments…</div>}
    {view && page && <div className="instrument-body" data-matching={match ? true : undefined}>
      <nav className="instrument-pages" aria-label="Score pages">{p.pages.map((pg,i) =>
        <button key={pg.id} aria-label={`Page ${i+1}`} aria-current={index === i ? 'page' : undefined} onClick={() => go(i)} disabled={busy || !!draft || !!match}>
          <span className="thumb-paper"><img loading="lazy" src={p.pageImage(pg.id)} width={pg.width} height={pg.height} alt="" /></span><span>{i+1}
          {questions.some((item) => item.page === pg.id) && <i className="doubt-dot" title="Open questions" />}</span>
        </button>)}</nav>
      <Rows key={page.id+'/'+view.revision} page={page} systems={displaySystems} image={p.pageImage(page.id)} parts={displayParts}
        disabled={busy || !!draft || automatic || restAutomatic || !!match || systemsMode}
        unsure={new Set(questions.filter((item) => item.page === page.id).flatMap(unsureStaves))} onName={name} onSystem={setSystemId}
        gaps={systemsMode ? systemGaps(systems) : undefined} gapsDisabled={busy || !!draft} onGap={restructure} />
      <aside className="question-panel" ref={panel}>
        {fault}
        <div className="panel-title"><h1>Instruments</h1><button className="quiet" disabled={busy || !!draft} onClick={skip}>Skip</button>
          <button className="quiet more" title="Instrument options" aria-label="Instrument options" aria-expanded={menu} disabled={busy || !!draft} onClick={() => setMenu(!menu)}>…</button>
          {menu && <><div className="menu-dismiss" onClick={() => setMenu(false)} /><div className="instrument-options">
            <button onClick={switchSetting}>{automatic ? 'Ask when unsure' : 'Decide automatically from now on'}</button>
            {!automatic && !restAutomatic && <button onClick={() => { setMenu(false); p.onSkip(); setRestAutomatic(true); setMatch(null); setActive(null);
              setStatus(''); }}>Decide the rest automatically</button>}</div></>}
        </div>
        <p className="question-count">{questionCount}</p>
        <fieldset disabled={busy || !!draft}>
          {systemsMode ? <section className="instrument-card systems-card">
            <h3>Systems on page {index+1}</h3>
            <p>Staves in one system play together. A new system holds the next bars.</p>
            <p>Split starts a new system at the staff below. Join puts a system together with the one above.</p>
            <button className="solid" data-key="Enter" onClick={leaveSystems}>Done <kbd>↵</kbd></button>
          </section> : match ? <MatchCard key={match.cards[0].name+'/'+match.cards[0].matches[0].block} proposal={match.cards[0]} pages={p.pages} pageImage={p.pageImage}
            confirm={finishMatches} skip={() => finishMatches([])} /> : proposal ? <section className="instrument-card proposal">
            <h3>Is page {pageIndex(full.page)+1} right?</h3><p>{count(full.staves.length,'staff','staves')} · {count(systems.length,'system')}</p>
            <p>Click a name to change it.<br />Drag over staves to name a group.</p>
            <button className="solid" data-key="Enter" onClick={finishProposal}>Yes <kbd>↵</kbd></button>
          </section> : q && system ? <QuestionCard key={q.id+'/'+view.revision} {...{ q,system,view,location:location(q),pages:p.pages,pageImage:p.pageImage }}
            cells={data!.doc.cells} onAssign={assign} onLabel={(choice) => name(system,[choice],undefined,q)} onSkip={skipQuestion} /> : done ?
            <div className="done-message"><h3>✓ &nbsp;All instruments are set.</h3><p>{count(view.parts.length,'instrument')} · {count(p.pages.length,'page')}</p></div> :
            (automatic || restAutomatic) && <p>The app decides the instrument rows. Change this in Settings.</p>}
          {!automatic && !restAutomatic && !systemsMode && <>
            {questions.filter((item) => item.id !== q?.id || !!match).map((item) =>
              <button key={item.id} className="waiting-question" title={questionTitle(item)} disabled={!!match} onClick={() => show(item.id,view,item)}>
                <i className="doubt-dot" /><span>{questionTitle(item)}</span><small>{deferred[item.id] || `Page ${pageIndex(item.page)+1}`}</small></button>)}
            {!proposal && approved && full && <button className="answer-line" onClick={() => show(PROPOSAL,view)} disabled={!!match}>
              <i />Page {pageIndex(full.page)+1} · Looks right<small>Change</small></button>}
            {answers.filter((a) => a.q.id !== q?.id && !questions.some((item) => item.id === a.q.id)).map((a) =>
              <button key={a.q.id} className="answer-line" title={location(a.q)+' · '+a.text} disabled={!!match} onClick={() => show(a.q.id,view,a.q)}>
                <i /><span>{location(a.q)} · {a.text}</span><small>Change</small></button>)}
          </>}
          {[...systemNotes].map(([report, text]) => <p key={report} className="joined-note">{text}</p>)}
          {!systemsMode && <button className="quiet systems-entry" disabled={!!match} onClick={() => { setMenu(false); setSystemsMode(true); }}>
            Split or join systems…</button>}
        </fieldset>
        {!systemsMode && (done || automatic || (!match && !q && !proposal)) && <div className="panel-foot">{doneButton}
          {done && <button className="quiet" onClick={() => show(PROPOSAL,view)}>Look again</button>}</div>}
      </aside>
    </div>}
    <footer><span>{questionCount} · {count(p.pages.length,'page')}</span>
      <span role="status">{status}</span>{/ set on page |^New system on page |^Systems joined on page /.test(status) &&
        <button className="quiet" onClick={() => history('undo')}>Undo</button>}</footer>
  </div>;
}
