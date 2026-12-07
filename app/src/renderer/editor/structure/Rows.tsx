import type { CSSProperties } from 'react';
import type { PartInfo, StructureStaff, StructureSystem } from '../../../shared/editor';
import type { PageSummary } from '../../../shared/stage';
import { icon } from '../../Toolbar';

export type PageSize = Pick<PageSummary, 'id' | 'width' | 'height'>;
export type Box = StructureStaff['box'];
export type Assignment = { page: string; staff: string; part_of: PartInfo['anchor'] };

export const partName = (part: PartInfo, parts: PartInfo[]) => part.name || `Part ${parts.indexOf(part) + 1}`;

export function Crop({ image, page, box, label }: { image: string; page: PageSize; box: Box; label: string }) {
  const [x, y, right, bottom] = box;
  return <svg className="row-crop" viewBox={`${x - 3} ${y - 3} ${right - x + 6} ${bottom - y + 6}`} role="img" aria-label={label}>
    <svg x={x - 3} y={y - 3} width={right - x + 6} height={bottom - y + 6} overflow="hidden">
      <image href={image} x={3 - x} y={3 - y} width={page.width} height={page.height} />
    </svg>
  </svg>;
}

export function Picker({ parts, value, label, onChange, disabled }: {
  parts: PartInfo[]; value: string; label: string; onChange(part: PartInfo): void; disabled?: boolean;
}) {
  return <select value={value} aria-label={label} disabled={disabled} onChange={(e) => {
    const part = parts.find((p) => p.id === e.target.value);
    if (part) onChange(part);
  }}>{parts.map((p) => <option key={p.id} value={p.id}>{partName(p, parts)}</option>)}</select>;
}

export function Rows({ page, systems, parts, image, unsure, disabled, automatic, onPick, onName }: {
  page: PageSize; systems: StructureSystem[]; parts: PartInfo[]; image: string; unsure: Set<string>; disabled: boolean;
  automatic: boolean; onPick(system: StructureSystem, staff: StructureStaff, part: PartInfo): void; onName(part: PartInfo): void;
}) {
  const middle = (box: Box) => (box[1] + box[3]) / 2;
  const centers = systems.flatMap((sys) => sys.staves.map((staff) => middle(staff.box))).sort((a, b) => a - b);
  const gaps = centers.slice(1).map((y, i) => y - centers[i]).filter((gap) => gap > 0);
  // Dense systems scroll with their names, keeping each control at the height of its own staff.
  const minHeight = gaps.length ? Math.ceil(page.height * 22 / Math.min(...gaps)) : 300;
  return <div className="row-desk"><div className="row-spread">
    <div className="row-page" style={{ '--ratio': page.width / page.height, '--min-height': `${minHeight}px` } as CSSProperties}>
      <img src={image} alt="Printed score" draggable={false} />
      {systems.map((sys, index) => <div key={sys.system}>
        <div className="system-bracket" style={{ top: `${100 * sys.box[1] / page.height}%`,
          height: `${100 * (sys.box[3] - sys.box[1]) / page.height}%` }} title={`System ${index + 1}`}><span>{index + 1}</span></div>
        {sys.staves.map((staff, i) => {
          const part = parts.find((p) => p.id === staff.part);
          const doubtful = unsure.has(staff.staff_id) && staff.decided !== 'label' && staff.decided !== 'user';
          return <div className="staff-row" key={staff.staff_id} style={{ top: `${100 * middle(staff.box) / page.height}%` }}>
            <div className={`staff-choice ${doubtful ? 'unsure' : staff.decided}`}>
              {doubtful && <span aria-label="Doubtful">?</span>}
              <Picker parts={parts} value={staff.part} label={`System ${index + 1}, staff ${i + 1}`}
                onChange={(p) => onPick(sys, staff, p)} disabled={disabled || automatic} />
              {part && <button className="row-pencil" title={`Rename ${partName(part, parts)}`} disabled={disabled}
                onClick={() => onName(part)}><svg {...icon} width="12" height="12" viewBox="0 0 16 16" strokeWidth="1.5">
                  <path d="m3 10 7.8-7.8 3 3L6 13l-3.8.8z M9.5 3.5l3 3" /></svg></button>}
            </div>
            <div className="staff-label">{staff.label && <Crop image={image} page={page} box={staff.label.box}
              label={staff.label.text || 'Printed label'} />}</div>
          </div>;
        })}
      </div>)}
    </div>
  </div></div>;
}
