import { useState } from 'react';
import type { CellInfo, LabelMatch, PartInfo, Question, StructureStaff, StructureSystem, StructureView } from '../../../shared/editor';
import { Crop, type Box, type PageSize } from './Rows';
import { likelyParts, partName, type Assignment, type Naming } from './instruments';

function ambiguousRows(q: Question) {
  return q.staves.map((_,i) => i).filter((i) => q.options.some((option) => option[i] !== q.options[0]?.[i]));
}

export function unsureStaves(q: Question) {
  const differing = q.kind === 'two_fits' ? ambiguousRows(q) : [];
  return differing.length ? differing.map((i) => q.staves[i]) : q.staves;
}

export function questionTitle(q: Question) {
  if (q.kind === 'unread_label') return 'What does this label say?';
  if (q.kind === 'fewer_staves') return `Which ${q.staves.length} instruments play here?`;
  const n = unsureStaves(q).length;
  return n === 1 ? 'Which instrument plays this staff?' : `Which instruments are these ${n} staves?`;
}
export interface MatchProposal { name: string; matches: LabelMatch[]; anchor: PartInfo['anchor'] }
export function MatchCard({ proposal, pages, pageImage, confirm, skip }: {
  proposal: MatchProposal; pages: PageSize[]; pageImage(page: string): string; confirm(rows: Assignment[]): void; skip(): void;
}) {
  const [omitted, setOmitted] = useState(new Set<number>());
  const matches = proposal.matches;
  const selected = matches.length - omitted.size;
  const frame: [number, number] = [
    Math.max(1, ...matches.map(({ box }) => box[2]-box[0])),
    Math.max(1, ...matches.map(({ box }) => box[3]-box[1])),
  ];
  return <section className="instrument-card">
    <h3>The same label in {matches.length} more {matches.length === 1 ? 'place' : 'places'}</h3>
    <p>{selected === 0 ? 'No other label changes.' : selected === 1 ? `It becomes ${proposal.name}.` : `All become ${proposal.name}.`}</p>
    <div className="match-grid">{matches.map((m, i) => {
      const index = pages.findIndex((p) => p.id === m.page);
      const label = `Page ${index+1}, label ${i+1}`;
      return <button key={m.page+'/'+m.block} aria-pressed={!omitted.has(i)} aria-label={label} title={label} onClick={() => {
        const next = new Set(omitted); if (!next.delete(i)) next.add(i); setOmitted(next);
      }}>{pages[index] && <Crop page={pages[index]} image={pageImage(m.page)} box={m.box} frame={frame} label={label} />}</button>;
    })}</div>
    <p>Click a picture that is different.</p>
    <button className="solid" data-key="Enter" onClick={() => confirm(matches.flatMap((m,i) =>
      omitted.has(i) ? [] : [{ page:m.page, staff:m.staff, part_of:proposal.anchor }]))}>{selected === 0 ? 'None of them' : selected === 1 ? 'Yes' : `Yes, all ${selected}`} <kbd>↵</kbd></button>
    <button className="quiet end" onClick={skip}>Not sure</button>
  </section>;
}

function excerpt(rows: StructureStaff[], includeLabel = false): Box {
  const first = rows[0], last = rows.at(-1)!;
  const [x,y,right,bottom] = first.box, height = Math.max(1,bottom-y);
  const left = includeLabel ? Math.min(x,first.label?.box[0] ?? x) : x;
  return [left-height/3, Math.min(y, first.label?.box[1] ?? y)-height*.9,
    Math.min(right, x+height*(includeLabel ? 5 : 12)), last.box[3]+height*.9];
}

interface Pictures { view: StructureView; pages: PageSize[]; pageImage(page: string): string }
function Mapping({ system, parts, pages, view, pageImage, confirm }: Pictures & {
  system: StructureSystem; parts: PartInfo[]; confirm(ids: string[]): void;
}) {
  // A braced part can own two staves. Keep each printed row as a separate slot.
  const full = view.systems.reduce((a,b) => a.staves.length >= b.staves.length ? a : b);
  const slots = full.staves.map((staff) => ({ staff, page: full.page }));
  for (const part of parts.filter((p) => !slots.some((s) => s.staff.part === p.id))) {
    const row = view.systems.filter((s) => s.page === part.anchor.page).flatMap((s) => s.staves).find((s) => s.staff_id === part.anchor.staff);
    if (row) {
      const after = slots.findIndex(({staff}) => parts.findIndex((p) => p.id === staff.part) > parts.indexOf(part));
      slots.splice(after < 0 ? slots.length : after, 0, { staff:row, page:part.anchor.page });
    }
  }
  const [selected, setSelected] = useState(() => {
    const pending = system.staves.map((r) => r.part);
    return slots.map(({ staff }) => {
      const i = pending.indexOf(staff.part);
      if (i === -1) return false;
      pending.splice(i,1); return true;
    });
  });
  const selectedIds = slots.flatMap((s,i) => selected[i] ? [s.staff.part] : []);
  const page = pages.find((p) => p.id === system.page)!;
  let to = 0;
  return <>
    <div className="mapping" style={{ height: Math.min(290, Math.max(140, slots.length*16)) }}>
      <div className="mapping-labels">{slots.map(({staff,page:source},i) => {
        const part = parts.find((p) => p.id === staff.part)!;
        const name = partName(part,parts);
        return <button key={i} title={name} aria-label={`Include ${name}, row ${i+1}`} aria-pressed={selected[i]} onClick={() =>
          setSelected(selected.map((value,j) => i === j ? !value : value))}>
          {staff.label ? <Crop image={pageImage(source)} page={pages.find((p) => p.id === source)!} box={staff.label.box} align="xMaxYMid meet" label={name} /> : name}
        </button>;
      })}</div>
      <svg className="mapping-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {slots.map((_,i) => {
          if (!selected[i] || to >= system.staves.length) return null;
          const dest = to++, staff = system.staves[dest];
          return <line key={i} x1="0" x2="100" y1={100*(i+.5)/slots.length} y2={100*(dest+.5)/system.staves.length}
            stroke={staff.decided === 'clefs' ? '#885600' : '#5e6570'} vectorEffect="non-scaling-stroke" />;
        })}</svg>
      <div className="mapping-staves">{system.staves.map((s,i) => <Crop key={s.staff_id} image={pageImage(page.id)} page={page}
        box={[s.box[0], s.box[1]-(s.box[3]-s.box[1])*.6, s.box[0]+(s.box[3]-s.box[1])*10, s.box[3]+(s.box[3]-s.box[1])*.6]} align="xMinYMid meet" label={`Staff ${i+1}`} />)}</div>
    </div>
    <button className="solid" data-key="Enter" disabled={selectedIds.length !== system.staves.length} onClick={() => confirm(selectedIds)}>
      These {selectedIds.length} are right <kbd>↵</kbd></button>
    <p>Click a name to add or remove it.</p>
  </>;
}

export function QuestionCard({ q, system, view, pages, pageImage, location, onAssign, onLabel, onSkip, cells }: Pictures & {
  q: Question; system: StructureSystem; location: string; cells: CellInfo[];
  onAssign(rows: Assignment[], answer: string): void; onLabel(c: Naming): void; onSkip(): void;
}) {
  const [typed, setTyped] = useState('');
  const [another, setAnother] = useState(false);
  const parts = view.parts;
  const rows = q.staves.flatMap((id) => system.staves.filter((s) => s.staff_id === id));
  const indices = q.kind === 'two_fits' ? ambiguousRows(q) : [];
  const visible = indices.length ? indices.map((i) => rows[i]).filter(Boolean) : rows;
  const first = visible[0], last = visible.at(-1);
  const page = pages.find((p) => p.id === q.page)!;
  const lookup = (id: string) => parts.find((p) => p.id === id)!;
  const assign = (ids: string[]) => {
    const targetRows = q.kind === 'fewer_staves' || another ? system.staves : rows;
    onAssign(targetRows.map((s,i) => ({ page:q.page, staff:s.staff_id, part_of:lookup(ids[i]).anchor })),
      q.kind === 'fewer_staves' ? `${ids.length} instruments` :
        (indices.length && !another ? indices.map((i) => ids[i]) : ids).map((id) => partName(lookup(id),parts)).join(', '));
  };
  if (!first || !last) return <section className="instrument-card"><h3>{q.text}</h3><button onClick={() => onSkip()}>Not sure</button></section>;
  const suggestions = likelyParts(first,parts).filter((part) => part.name);
  const picture = excerpt(visible, q.kind === 'unread_label');
  const above = system.staves[system.staves.indexOf(first)-1];
  if (above && q.kind === 'two_fits') picture[1] = above.box[1];
  if (q.kind === 'two_fits') {
    const bars = cells.filter((c) => c.page === q.page && c.system_id === q.system && c.staff_id === first.staff_id).sort((a,b) => a.bar-b.bar);
    picture[2] = bars[Math.min(1,bars.length-1)]?.box[2] ?? Math.min(first.box[2], picture[0]+(picture[3]-picture[1])*2.24);
  }
  return <section className="instrument-card">
    <h3>{another ? 'Which instruments play here?' : questionTitle(q)}</h3>
    <p>{location}{q.kind === 'fewer_staves' && ` shows ${system.staves.length} of ${Math.max(...view.systems.map((s) => s.staves.length))} staves.`}</p>
    {q.kind === 'fewer_staves' || another ? <Mapping {...{ system, parts, view, pages, pageImage }} confirm={assign} /> : <>
      <div className="question-picture"><Crop image={pageImage(page.id)} page={page} box={picture} label="Staves in question"
        fadeAbove={q.kind === 'two_fits' && above ? (above.box[3]+first.box[1])/2 : undefined}
        outline={q.kind === 'unread_label' ? first.label?.box : undefined}
        bracket={q.kind === 'two_fits' || !first.label ? [picture[0]+2, first.box[1], first.box[2], last.box[3]] : undefined} /></div>
      {q.kind === 'two_fits' ? <div className="fit-options">{q.options.slice(0,3).map((ids,i) => {
        const shown = indices.length ? indices.map((j) => ids[j]) : ids;
        const target = lookup(shown[0]);
        const sys = view.systems.find((s) => s.page === target.anchor.page && s.staves.some((r) => r.staff_id === target.anchor.staff));
        const ref = sys?.staves.filter((r) => shown.includes(r.part));
        return <button key={i} data-key={i+1} onClick={() => assign(ids)}>
          <span>{shown.map((id) => partName(lookup(id),parts)).join(', ')} <small>as on page {pages.findIndex((p) => p.id === target.anchor.page)+1}</small><kbd>{i+1}</kbd></span>
          {ref?.length && <div className="fit-reference">{ref.map((row) => {
            const h = row.box[3]-row.box[1];
            const left = Math.min(row.label?.box[0] ?? row.box[0],row.box[0])-h*.25;
            return <Crop key={row.staff_id} page={pages.find((p) => p.id === sys!.page)!} image={pageImage(sys!.page)}
              box={[left,row.box[1]-.5*h,Math.min(row.box[2],left+13*h),row.box[3]+.5*h]} align="xMinYMid meet" label="Compare the printed instruments" />;
          })}</div>}
        </button>;
      })}</div> : <>
        <div className="label-options">{suggestions.slice(0,3).map((part,i) =>
          <button key={part.id} data-key={i+1} onClick={() => onLabel({ staff:first,part })}>{partName(part,parts)}<kbd>{i+1}</kbd></button>)}</div>
        <form onSubmit={(e) => { e.preventDefault(); if (typed.trim()) onLabel({ staff:first, part:lookup(first.part), name:typed.trim() }); }}>
          <input aria-label="Type a name" placeholder="Type a name" value={typed} onChange={(e) => setTyped(e.target.value)} />
        </form></>}
    </>}
    <div className="card-actions">
      {q.kind === 'two_fits' && !another && <button className="quiet" onClick={() => setAnother(true)}>Another…</button>}
      {q.kind === 'unread_label' && <button className="quiet" onClick={() => onAssign([{ page:q.page, staff:first.staff_id, part_of:lookup(first.part).anchor }], 'Not a name')}>Not a name</button>}
      <button className="quiet end" onClick={() => onSkip()}>Not sure</button>
    </div>
  </section>;
}
