import type { BarView, Clef, Key, VoiceView } from '../../shared/editor';
import { numberOf, type Place } from './music';

interface SignsAt {
  onset: number;
  staff: number | null;
  clef?: Clef;
  key?: Key;
}
/** Walk the XML clock, including backups between voices. The bar view gives the starting signs. */
export function printedSigns(xml: string): SignsAt[] {
  const part = new DOMParser().parseFromString(xml, 'application/xml').querySelector('part');
  const measure = part?.querySelector(':scope > measure:last-of-type');
  if (!measure) return [];
  let divisions = 1,
    at = 0;
  const changes: SignsAt[] = [];
  for (const el of measure.children) {
    if (el.tagName === 'attributes') {
      divisions = Number(el.querySelector('divisions')?.textContent) || divisions;
      for (const sign of el.querySelectorAll('clef,key')) {
        const staff = sign.hasAttribute('number') ? Number(sign.getAttribute('number')) : null;
        if (sign.tagName === 'key') {
          changes.push({ onset: at, staff, key: { fifths: Number(sign.querySelector('fifths')?.textContent ?? 0) } });
        } else {
          const shape = sign.querySelector('sign')?.textContent;
          if (shape === 'G' || shape === 'F' || shape === 'C' || shape === 'percussion')
            changes.push({
              onset: at,
              staff: staff ?? 1,
              clef: {
                sign: shape,
                line: Number(sign.querySelector('line')?.textContent ?? 2),
                octave: Number(sign.querySelector('clef-octave-change')?.textContent ?? 0),
              },
            });
        }
      }
    } else if (!el.querySelector('chord,grace')) {
      const length = Number(el.querySelector(':scope > duration')?.textContent ?? 0) / (4 * divisions);
      if (el.tagName === 'backup') at -= length;
      else if (el.tagName === 'forward' || el.tagName === 'note') at += length;
    }
  }
  return changes.sort((a, b) => a.onset - b.onset);
}
export function insertionSigns(
  bar: BarView,
  voice: VoiceView | undefined,
  staff: number,
  place: Place | null,
  signs: SignsAt[],
) {
  const anchor = voice?.events.find((e) => e.key === (place?.chord ?? place?.before));
  const onset = numberOf(anchor?.onset ?? voice?.total ?? '0');
  let clef = bar.clef[staff - 1] ?? bar.clef[0],
    key = bar.key;
  for (const sign of signs) {
    if (sign.onset > onset) break;
    if (sign.staff !== null && sign.staff !== staff) continue;
    if (sign.clef) clef = sign.clef;
    if (sign.key) key = sign.key;
  }
  return { clef, key };
}
