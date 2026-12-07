import { useState } from 'react';
import type { LabelMatch, PartInfo, Question, StructureStaff, StructureSystem } from '../../../shared/editor';
import { Crop, partName, Picker, type Assignment, type Box, type PageSize } from './Rows';

export interface MatchProposal { source: Assignment; name: string; matches: LabelMatch[] }

export function MatchCard({ proposal, pages, pageImage, onConfirm, onCancel }: {
  proposal: MatchProposal; pages: PageSize[]; pageImage(page: string): string;
  onConfirm(rows: Assignment[]): void; onCancel(): void;
}) {
  const [omitted, setOmitted] = useState(new Set<number>());
  const { source, matches } = proposal;
  const systems = new Set(matches.map((m) => m.page + '/' + m.system)).size;
  return <section className="instrument-card">
    <h3>Found on {systems} more {systems === 1 ? 'system' : 'systems'}</h3>
    <p>Use {proposal.name} for the selected labels.</p>
    <div className="match-grid">{matches.map((m, i) => {
      const index = pages.findIndex((p) => p.id === m.page);
      const label = `Page ${index + 1}, label ${i + 1}`;
      return <label key={m.page + '/' + m.block} title={label}>
        <input type="checkbox" checked={!omitted.has(i)} aria-label={label} onChange={() => {
          const next = new Set(omitted);
          if (!next.delete(i)) next.add(i);
          setOmitted(next);
        }} />
        {pages[index] && <Crop page={pages[index]} image={pageImage(m.page)} box={m.box} label={label} />}
      </label>;
    })}</div>
    <div className="card-actions"><button onClick={onCancel}>Cancel</button><button className="solid" onClick={() =>
      onConfirm([source, ...matches.flatMap((m, i) => omitted.has(i) ? [] : [{ page: m.page, staff: m.staff, part_of: source.part_of }])])}>
      Confirm</button></div>
  </section>;
}

export function QuestionCard({ q, system, page, parts, image, onAssign, onLabel, onSkip, reference }: {
  q: Question; system: StructureSystem; page: PageSize; parts: PartInfo[]; image: string;
  onAssign(rows: Assignment[]): void; onLabel(staff: StructureStaff, part: PartInfo): void; onSkip(): void;
  reference(part: PartInfo): React.ReactNode;
}) {
  const rows = q.kind === 'fewer_staves' ? system.staves : q.staves.flatMap((id) => {
    const row = system.staves.find((s) => s.staff_id === id);
    return row ? [row] : [];
  });
  const [choices, setChoices] = useState(rows.map((s) => s.part));
  const select = (i: number, part: PartInfo) => setChoices((old) => old.map((id, j) => i === j ? part.id : id));
  const lookup = (id: string) => parts.find((p) => p.id === id)!;
  const assign = (ids: string[]) => onAssign(rows.map((s, i) => ({ page: q.page, staff: s.staff_id, part_of: lookup(ids[i]).anchor })));
  const first = rows[0], last = rows.at(-1);
  if (!first || !last) return <section className="instrument-card"><h3>{q.text}</h3></section>;
  const left = first.box[0], top = first.box[1], space = Math.max(1, (first.box[3] - top) / 4);
  const picture: Box = [left - space, top - 4 * space, Math.min(first.box[2], left + 44 * space), last.box[3] + 4 * space];
  return <section className="instrument-card">
    <h3>{q.text}</h3>
    {q.kind === 'two_fits' && <>
      <div className="question-picture"><Crop image={image} page={page} box={picture} label="Staves in question" /></div>
      <div className="fit-options">{q.options.map((ids, i) => <button key={i} onClick={() => assign(ids)}>
        {ids.map((id, j) => <span key={j}>{partName(lookup(id), parts)}{reference(lookup(id))}</span>)}
      </button>)}</div>
    </>}
    {q.kind === 'unread_label' && <>
      {first.label && <div className="question-picture label-detail"><Crop image={image} page={page}
        box={first.label.box} label="Printed label" /></div>}
      <label className="instrument-field">Instrument<Picker value={choices[0]} parts={parts} label="Instrument for printed label" onChange={(p) => select(0, p)} /></label>
      <button className="solid" onClick={() => onLabel(first, lookup(choices[0]))}>Use {partName(lookup(choices[0]), parts)}</button>
    </>}
    {q.kind === 'fewer_staves' && <>
      <div className="fewer-list">{rows.map((staff, i) => <div key={staff.staff_id}>
        <span>{i + 1}</span><Crop image={image} page={page} box={staff.label?.box ?? [staff.box[0], staff.box[1] - space,
          staff.box[0] + 12 * space, staff.box[3] + space]} label={`Staff ${i + 1}`} />
        <Picker parts={parts} label={`Instrument for staff ${i + 1}`} value={choices[i]} onChange={(p) => select(i, p)} />
      </div>)}</div>
      <button className="solid" onClick={() => assign(choices)}>Confirm these {rows.length} staves</button>
    </>}
    <button className="skip-question" onClick={onSkip}>Not sure</button>
  </section>;
}
