// Flags in a few words. The checks write a sentence per flag (scorista.checks.flags); the lists show a short label
// by its kind and keep the sentence for the details.

import { flagSentence, type Flag } from '../../shared/stage';

const KINDS: Record<string, string> = {
  bar_duration: 'Duration', empty: 'Empty bar', low_score: 'Low score', overlap: 'Overlap', no_stem: 'No stem',
  no_head: 'No notehead', position: 'Between line and space', unattached: 'Unused mark', ambiguous: 'Ambiguous',
  staff_onset: 'Beat across staves', unused_note_mark: 'Unused stem or accidental',
  weak_notehead: 'Uncertain notehead', weak_beam: 'Uncertain beam', repaired: 'Repaired', unknown: 'Unknown mark',
};

export function flagLabel(f: Flag): string {
  if (f.kind === 'bar_duration' && /^(This bar lasts |Voice )/.test(f.text)) return f.text;
  return KINDS[f.kind] ?? f.kind.replace(/_/g, ' ');
}

/** One row per mark, including projects saved when a check emitted both its general and specific reason. */
export function editorFindings(flags: Flag[]): Flag[] {
  const groups = new Map<string, Flag[]>();
  const rows: Flag[][] = [];
  for (const flag of flags) {
    const id = flag.marks.length === 1 ? flag.marks[0] : undefined;
    const group = id === undefined ? undefined : groups.get(id);
    if (group) group.push(flag);
    else {
      const row = [flag];
      rows.push(row);
      if (id !== undefined) groups.set(id, row);
    }
  }
  return rows.map((row) => {
    if (row.length === 1) return { ...row[0], text: flagSentence(row[0]) };
    const kinds = new Set(row.map((f) => f.kind));
    const details = row.filter((f) =>
      !(f.kind === 'low_score' && (kinds.has('weak_notehead') || kinds.has('weak_beam'))) &&
      !(f.kind === 'unattached' && kinds.has('unused_note_mark')));
    const first = details[0];
    return { ...first, text: [...new Set(details.map(flagSentence))].join(' ') };
  });
}

/** Use the visible row itself. Several marks in one bar can have the same kind and sentence. */
export function nextFinding(list: Flag[], current: Flag | null, step: 1 | -1): Flag | undefined {
  const at = current ? list.indexOf(current) : -1;
  if (at < 0) return step === 1 ? list[0] : list.at(-1);
  return list[(at + step + list.length) % list.length];
}
