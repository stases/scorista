// Flags in a few words. The checks write a sentence per flag (scorista.checks.flags); the lists show a short label
// by its kind and keep the sentence for the details.

import type { Flag } from '../../shared/stage';

const KINDS: Record<string, string> = {
  bar_duration: 'Duration', empty: 'Empty bar', low_score: 'Low score', overlap: 'Overlap', no_stem: 'No stem',
  no_head: 'No notehead', position: 'Between line and space', unattached: 'Unused mark', ambiguous: 'Ambiguous',
  staff_onset: 'Beat across staves', unused_note_mark: 'Unused stem or accidental',
  weak_notehead: 'Uncertain notehead', weak_beam: 'Uncertain beam', repaired: 'Repaired', unknown: 'Unknown mark',
};

export function flagLabel(f: Flag): string {
  if (f.kind === 'bar_duration') {
    const voice = /voice (\d+) runs past/.exec(f.text);
    if (voice) return `Voice ${voice[1]} too long`;
    const n = f.text.match(/\d+(?:\/\d+)?/g);
    if (n && n.length >= 2) return `Duration ${n[0]} · Expected ${n[n.length - 1]}`;
  }
  if (f.kind === 'low_score') {
    const score = /\b(0\.\d+|1\.0+)\b/.exec(f.text);
    if (score) return `Low score ${Number(score[1]).toFixed(2)}`;
  }
  return KINDS[f.kind] ?? f.kind.replace(/_/g, ' ');
}
