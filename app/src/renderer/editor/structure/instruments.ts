import type { Op, PartInfo, StructureStaff, StructureSystem } from '../../../shared/editor';

export type Assignment = Extract<Op, { op: 'structure.assign' }>['value']['staves'][number];
export type Naming = { staff: StructureStaff; part: PartInfo; name?: string };
export const partName = (part: PartInfo, parts: PartInfo[]) => part.name || `Part ${parts.indexOf(part) + 1}`;
export const families = {
  Strings: ['Violin I', 'Violin II', 'Viola', 'Violoncello', 'Double bass'],
  Woodwinds: ['Flute', 'Oboe', 'Clarinet', 'Bassoon'],
  Brass: ['Horn', 'Trumpet', 'Trombone', 'Tuba'],
  Percussion: ['Timpani', 'Snare drum', 'Bass drum', 'Cymbals'],
};
export type Family = keyof typeof families;
export const familyNames = Object.keys(families) as Family[];
function instrumentWord(name: string) {
  return name.toLowerCase().replace(/contrabass/g, 'double bass')
    .replace(/^cello\b/, 'violoncello').replace(/\b1\b/g, 'i').replace(/\b2\b/g, 'ii');
}
export function familyOf(name: string) {
  const words = instrumentWord(name);
  if (/\b(fl|picc|ob|cl|clar|bsn|fg|cbsn)\b/.test(words)) return 'Woodwinds';
  if (/\b(hn|tpt|tbn|trb)\b/.test(words)) return 'Brass';
  if (/\btimp\b/.test(words)) return 'Percussion';
  if (/\b(vln|vn|vl|vla|va|vc|vlc|cb|db)\b/.test(words)) return 'Strings';
  return familyNames.find((family) => families[family].some((instrument) =>
    words.includes(instrumentWord(instrument).replace(/ ii?$/, ''))));
}
export function likelyParts(staff: StructureStaff, parts: PartInfo[]) {
  const index = parts.findIndex((part) => part.id === staff.part);
  return [...parts].sort((a, b) => Math.abs(parts.indexOf(a) - index) - Math.abs(parts.indexOf(b) - index));
}
export function groupNames(rows: StructureStaff[], names: string[], parts: PartInfo[]): Naming[] {
  // Reserve existing named parts first, then use each selected row's current part for a new name.
  const targets = names.map((name) => parts.find((p) => p.name && instrumentWord(p.name) === instrumentWord(name)));
  const reserved = new Set(targets.filter(Boolean));
  return rows.map((staff, i) => {
    const part = targets[i] ?? likelyParts(staff, parts).find((p) => !reserved.has(p))!;
    reserved.add(part);
    return { staff, part, name: names[i] };
  });
}
export function namingOps(system: StructureSystem, choices: Naming[]): Op[] {
  const staves = choices.map(({ staff, part }) => ({ page: system.page, staff: staff.staff_id, part_of: part.anchor }));
  const names = new Map(choices.filter((c) => c.name && c.name !== c.part.name).map((c) => [c.part.id, c]));
  return [{ op: 'structure.assign', value: { staves } },
    ...Array.from(names.values(), (c): Op => ({ op: 'part.name', target: c.part.anchor, value: c.name! }))];
}
