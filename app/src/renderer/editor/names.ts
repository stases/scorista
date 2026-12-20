import type { DocumentModel, ExportSummary, Reason, StructureView } from '../../shared/editor';

/** The warnings about the whole score, each said once: without empty texts and repeats. An engine that sends none
 * (an older one) gives an empty list. */
export function shownNotices(notices: Reason[] | null | undefined): Reason[] {
  if (!Array.isArray(notices)) return [];
  const seen = new Set<string>();
  return notices.filter((n) => {
    const text = typeof n?.text === 'string' ? n.text.trim() : '';
    if (!text || seen.has(text)) return false;
    seen.add(text);
    return true;
  });
}

// A printed name with its key in front ("A Clarinet 2", "D Horn 1", "Bb Trumpet") reads as
// "Clarinet 2 in A" in the window; an instrument in C gets no key. The export keeps the printed name.
const KEYED = /^([A-H])(b|♭|#|♯| flat| sharp)? ((?:bass )?clarinet|horn|trumpet|cornet)\b(.*)$/i;

export function shownName(name: string): string;
export function shownName(name: string | null): string | null;
export function shownName(name: string | null) {
  const match = name && !/\bin [A-H]\b/i.test(name) ? KEYED.exec(name.trim()) : null;
  if (!match) return name;
  const [, letter, sign, instrument, rest] = match;
  const key = letter.toUpperCase() + (!sign ? '' : /b|♭|flat/i.test(sign) ? '♭' : '♯');
  return instrument + rest + (key === 'C' ? '' : ' in ' + key);
}

const shownParts = <T extends { name: string | null }>(parts: T[]) =>
  parts.map((part) => ({ ...part, name: shownName(part.name) }));

export const shownDocument = (doc: DocumentModel): DocumentModel => ({ ...doc, parts: doc.parts && shownParts(doc.parts) });
export const shownStructure = (view: StructureView): StructureView => ({ ...view, parts: view.parts && shownParts(view.parts) });
export const shownSummary = (summary: ExportSummary): ExportSummary => ({ ...summary, parts: summary.parts && shownParts(summary.parts) });
