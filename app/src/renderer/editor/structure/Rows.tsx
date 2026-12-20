import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react';
import { createPortal } from 'react-dom';
import type { PartInfo, StructureStaff, StructureSystem } from '../../../shared/editor';
import type { PageSummary } from '../../../shared/stage';
import { families, familyNames, familyOf, groupNames, likelyParts, partName, type Family, type Naming, type SystemGap } from './instruments';

export type PageSize = Pick<PageSummary, 'id' | 'width' | 'height'>;
export type Box = StructureStaff['box'];
const center = (b: Box) => (b[1] + b[3]) / 2;

export function Crop({ image, page, box, label, bracket, outline, fadeAbove, align, frame }: {
  image: string; page: PageSize; box: Box; label: string; bracket?: Box; outline?: Box; fadeAbove?: number; align?: string; frame?: [number, number];
}) {
  const [x, y, right, bottom] = box;
  const width = Math.max(1, right-x), height = Math.max(1, bottom-y);
  const [fw, fh] = frame ?? [width, height];
  return <svg className="row-crop" preserveAspectRatio={align} viewBox={`${x-(fw-width)/2} ${y-(fh-height)/2} ${fw} ${fh}`} role="img" aria-label={label}>
    <svg x={x} y={y} width={right-x} height={bottom-y} viewBox={`${x} ${y} ${right-x} ${bottom-y}`} overflow="hidden">
      <rect x={x} y={y} width={width} height={height} fill="var(--paper)" />
      <image href={image} width={page.width} height={page.height} />
      {fadeAbove !== undefined && <rect x={x} y={y} width={right-x} height={Math.max(0, fadeAbove-y)} fill="var(--paper)" opacity=".6" />}
      {outline && <rect x={outline[0]} y={outline[1]} width={outline[2]-outline[0]} height={outline[3]-outline[1]} fill="none"
        stroke="#885600" rx="3" vectorEffect="non-scaling-stroke" strokeWidth="1.5" />}
      {bracket && <path d={`M${bracket[0]+5} ${bracket[1]}h-5V${bracket[3]}h5`} fill="none" stroke="#885600" strokeWidth="2" vectorEffect="non-scaling-stroke" />}
    </svg>
  </svg>;
}

type Selection = { system: StructureSystem; start: number; end: number; x: number; y: number };
function chosen(s: Selection) { return s.system.staves.slice(Math.min(s.start,s.end), Math.max(s.start,s.end)+1); }

function NameMenu({ selection, parts, onName, close }: {
  selection: Selection; parts: PartInfo[]; onName(choices: Naming[], group?: Family): void; close(): void;
}) {
  const menu = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: selection.x, top: selection.y });
  const rows = chosen(selection);
  function instruments(family: Family) {
    const known = parts.flatMap((p) => p.name && familyOf(p.name) === family ? [p.name] : []);
    if (family !== 'Strings' && known.length >= rows.length) return [...new Set(known)];
    const list = [...families[family]];
    if (list.length >= rows.length) return list;
    // Give repeated desks separate names when this score has a larger section.
    return list.flatMap((name) => Array.from({ length: Math.ceil(rows.length/list.length) },(_,i) => name+' '+(i+1)));
  }
  const [mode, setMode] = useState<'groups' | 'one' | Family>(rows.length === 1 ? 'one' : 'groups');
  const [names, setNames] = useState<string[]>([]);
  const [typed, setTyped] = useState('');
  useLayoutEffect(() => {
    const rect = menu.current!.getBoundingClientRect();
    const lastTop = window.innerHeight - rect.height - 8;
    const above = selection.y - rect.height - 30;
    const group = selection.start !== selection.end;
    const top = group && selection.y > lastTop && above >= 8 ? above : Math.min(selection.y, lastTop);
    // When neither side fits vertically, keep the count beside the menu.
    const left = group && top < selection.y && top + rect.height > selection.y - 24
      ? selection.x + 86 : selection.x;
    setPosition({ left: Math.max(8, Math.min(left, window.innerWidth - rect.width - 8)), top: Math.max(8, top) });
    menu.current!.focus();
  }, [selection, mode]);
  useEffect(() => {
    const dismiss = (e: globalThis.PointerEvent) => { if (!menu.current?.contains(e.target as Node)) close(); };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [close]);
  function useFamily(family: Family, selected: string[]) {
    onName(groupNames(rows, selected, parts), family);
  }
  function useOne(part: PartInfo, name?: string) { onName(rows.map((staff) => ({ staff, part, name }))); }
  return createPortal(<div ref={menu} className="name-menu" role="dialog" aria-label="Name instruments" tabIndex={-1} style={position}
    onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); }
      if (e.key === 'Enter' && mode !== 'one' && mode !== 'groups' && e.target === menu.current && names.length === rows.length) {
        e.preventDefault(); useFamily(mode, instruments(mode).filter((n) => names.includes(n)));
      } }}>
    {mode === 'groups' && <>
      {[...familyNames].sort((a,b) => Number(instruments(b).length === rows.length)-Number(instruments(a).length === rows.length))
        .map((family) => <button key={family} disabled={rows.length > parts.length}
          onClick={() => {
            if (rows.length === instruments(family).length) useFamily(family, instruments(family));
            else { setMode(family); setNames(instruments(family).slice(0, rows.length)); }
          }}>{family}{instruments(family).length === rows.length && <small>{rows.length}</small>}</button>)}
      <button onClick={() => setMode('one')}>One instrument…</button>
    </>}
    {mode === 'one' ? <>
      <div className="name-choices">{likelyParts(rows[0], parts).filter((part) => part.name).map((part) =>
        <button key={part.id} onClick={() => useOne(part)}>{part.name}</button>)}</div>
      <form onSubmit={(e) => { e.preventDefault(); if (typed.trim()) useOne(parts.find((p) => p.name?.toLowerCase() === typed.trim().toLowerCase()) ?? likelyParts(rows[0], parts)[0], typed.trim()); }}>
        <input aria-label="Type a name" placeholder="Type a name" value={typed} onChange={(e) => setTyped(e.target.value)} />
      </form>
    </> : mode !== 'groups' && <>
      {instruments(mode).map((name) => <label key={name}><input type="checkbox" checked={names.includes(name)} onChange={() =>
        setNames(names.includes(name) ? names.filter((n) => n !== name) : [...names, name])} />{name}</label>)}
      <button className="solid" disabled={names.length !== rows.length} onClick={() => useFamily(mode, instruments(mode).filter((n) => names.includes(n)))}>Use ↵</button>
    </>}
  </div>, document.querySelector('.instruments')!);
}

export function Rows({ page, systems, parts, image, unsure, disabled, onName, onSystem, gaps, gapsDisabled, onGap }: {
  page: PageSize; systems: StructureSystem[]; parts: PartInfo[]; image: string; unsure: Set<string>; disabled: boolean;
  onName(system: StructureSystem, choices: Naming[], group?: Family): void; onSystem(system: string): void;
  /** While the user changes systems: a Split or Join button in each gap of the page. */
  gaps?: SystemGap[]; gapsDisabled?: boolean; onGap?(gap: SystemGap): void;
}) {
  const paper = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<Selection | null>(null);
  const [menu, setMenu] = useState<Selection | null>(null);
  const pct = (y: number) => `${100*y/page.height}%`;
  function yAt(clientY: number) {
    const rect = paper.current!.getBoundingClientRect();
    return (clientY-rect.top)*page.height/rect.height;
  }
  function nearest(sys: StructureSystem, y: number) {
    return sys.staves.reduce((best, row, i) => Math.abs(center(row.box)-y) < Math.abs(center(sys.staves[best].box)-y) ? i : best, 0);
  }
  function start(e: PointerEvent<HTMLDivElement>) {
    if (disabled || menu || e.button !== 0 || (e.target as Element).closest('.system-sign,.system-gap')) return;
    const y = yAt(e.clientY);
    const system = systems.find((s) => y >= s.box[1]-(s.staves[0]?.box[3]-s.box[1]) && y <= s.box[3]+(s.box[3]-s.staves.at(-1)!.box[1]));
    if (!system?.staves.length) return;
    const index = nearest(system,y);
    onSystem(system.system);
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ system, start: index, end: index, x: e.clientX, y: e.clientY });
  }
  function move(e: PointerEvent<HTMLDivElement>, ended = false) {
    if (!drag) return;
    const next = { ...drag, end: nearest(drag.system,yAt(e.clientY)), x: e.clientX, y: e.clientY };
    if (ended) { setDrag(null); setMenu(next); } else setDrag(next);
  }
  const selection = menu ?? drag;
  const band = selection && chosen(selection);
  return <div className="row-desk"><div className="row-spread" onPointerDown={start} onPointerMove={(e) => move(e)}
    onPointerUp={(e) => move(e,true)} onPointerCancel={() => setDrag(null)}>
    <div className="row-page" ref={paper} style={{ '--ratio': page.width/page.height } as CSSProperties}>
      <img src={image} alt="Printed score" draggable={false} />
      {systems.filter(s => s.staves.length).map((sys, index) => {
        const first = sys.staves[0].box, last = sys.staves.at(-1)!.box;
        const groups: { name: Family; top: number; bottom: number }[] = [];
        let previous: Family | undefined;
        for (const row of sys.staves) {
          const instrument = parts.find((p) => p.id === row.part)?.name ?? row.label?.text;
          if (!instrument) continue;
          const name = familyOf(instrument);
          if (name && name === previous) groups.at(-1)!.bottom = row.box[3];
          else if (name) groups.push({ name, top: row.box[1], bottom: row.box[3] });
          previous = name;
        }
        const sign = sys.joined?.kind === 'split' ? 'The app split this system' : 'The app joined these systems';
        return <div key={sys.system}>
          <div className="system-bracket" style={{ top:pct(first[1]), height:pct(last[3]-first[1]) }}>
            <span>{index+1}</span>{sys.joined && <button className="system-sign" title={sign} aria-label={sign}
              onClick={() => onSystem(sys.system)}><svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true"
                style={{ transform: sys.joined.kind === 'split' ? 'rotate(180deg)' : undefined }}>
                <path d="M2 3h3l4 5h5 M2 13h3l4-5" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg></button>}</div>
          {groups.map((g,i) => <div key={i} className="staff-group" style={{ top:pct(g.top),height:pct(g.bottom-g.top) }}><span>{g.name}</span></div>)}
          {sys.staves.map((staff,i) => {
            const part = parts.find((p) => p.id === staff.part);
            const unsureRow = unsure.has(staff.staff_id) && staff.decided !== 'user' && staff.decided !== 'label';
            const name = part && partName(part, parts);
            return <button key={staff.staff_id} className={`staff-chip ${unsureRow ? 'unsure' : staff.decided}`}
              style={{ top:pct(center(staff.box)) }} aria-label={`System ${index+1}, staff ${i+1}: ${name ?? '?'}`}
              title={staff.decided === 'user' ? 'Set by you' : name} disabled={disabled}
              onClick={(e) => { if (e.detail !== 0) return;
                const r = e.currentTarget.getBoundingClientRect(); onSystem(sys.system);
                setMenu({ system:sys, start:i, end:i, x:r.left, y:r.bottom }); }}>
              {unsureRow ? (part?.name ? name+' ?' : '?') : name ?? '?'}</button>;
          })}
        </div>;
      })}
      {gaps?.map((gap) => <div key={gap.kind+'/'+gap.op.target.staff} className={'system-gap '+gap.kind} style={{ top:pct(gap.y) }}>
        <button aria-label={gap.label} title={gap.kind === 'split' ? 'Start a new system here' : 'Join with the system above'}
          disabled={gapsDisabled} onClick={() => onGap?.(gap)}>{gap.kind === 'split' ? 'Split' : 'Join'}</button></div>)}
      {band && selection && band.length > 1 && <div className="staff-band" style={{ top:pct(band[0].box[1]),height:pct(band.at(-1)!.box[3]-band[0].box[1]) }}>
        {createPortal(<span className="band-count" style={{ left:Math.min(window.innerWidth-86, Math.max(selection.x+10, paper.current!.getBoundingClientRect().left+6)),
          top:Math.max(4, selection.y-24) }}>{band.length} staves</span>, document.querySelector('.instruments')!)}</div>}
    </div>
  </div>{menu && <NameMenu selection={menu} parts={parts} close={() => setMenu(null)} onName={(choices, family) => {
    setMenu(null); onName(menu.system, choices, family);
  }} />}</div>;
}
