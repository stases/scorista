// Fixed editor responses for the structure screen. Screenshots can supply rows from a rendered score.
import type { CommandRequest, DocumentModel, EditorClient, LabelMatch, PartInfo, StructureStaff, StructureView } from '../src/shared/editor';

const part = (id: string, name: string | null, i: number): PartInfo =>
  ({ id, name, staves: 1, anchor: { page: '0001', staff: 'st' + (i + 1) } });
const parts = ['Flute', 'Oboe', null].map((name, i) => part('p' + i, name, i));
const rows: StructureStaff[] = parts.map((p, i) => ({ staff_id: p.anchor.staff, part: p.id, decided: 'clefs',
  box: [80, 60 + i * 70, 400, 80 + i * 70], label: { block: 't' + i, box: [15, 60 + i * 70, 65, 80 + i * 70], text: null } }));
export const sampleView: StructureView = {
  revision: 3, settings: { instrument_rows: 'ask' }, parts,
  systems: ['0001', '0002', '0003'].map((page) => ({ page, system: 'sy1', box: [80, 60, 400, 220], staves: rows })),
  questions: [
    { id: 'pairs', kind: 'two_fits', text: 'Which instruments play these two staves?', staves: ['st1', 'st2'], options: [['p0','p1'], ['p1','p2']] },
    { id: 'label', kind: 'unread_label', text: 'What does this label say?', staves: ['st1'], options: [] },
    { id: 'short', kind: 'fewer_staves', text: 'Which instruments play here?', staves: rows.map((r) => r.staff_id), options: [] },
  ].map((q) => ({ ...q, kind: q.kind as StructureView['questions'][number]['kind'], page: '0001', system: 'sy1' })),
};

export function structureClient(initial = sampleView, found?: LabelMatch[], structureFirst = true) {
  let view = structuredClone(initial);
  const writes: CommandRequest[] = [], lookups: { page: string; block: string }[] = [];
  const history: string[] = [];
  const unavailable = () => { throw new Error('Outside the structure fixture'); };
  const client: EditorClient = {
    structure: async () => ({ ...view, questions: view.settings.instrument_rows === 'auto' ? [] : view.questions }),
    document: async (): Promise<DocumentModel> => ({
      revision: view.revision, title: 'Symphony', settings: view.settings, undo: { label: 'Set instrument' }, redo: null,
      parts: view.parts, bars: [], cells: [], progress: { checked: 0, total: 0 }, questions: view.questions.length,
      structure_first: structureFirst && view.settings.instrument_rows === 'ask' && !!view.questions.length, classes: [], cursor: null,
    }),
    settings: async (settings) => { view = { ...view, settings, revision: view.revision + 1 }; return { revision: view.revision }; },
    match: async (page, block) => {
      lookups.push({ page, block });
      return found ?? view.systems.filter((s) => s.page !== page).map((s) => ({
        page: s.page, system: s.system, staff: s.staves[0].staff_id, block: 't0', box: rows[0].label!.box,
      }));
    },
    command: async (request) => {
      writes.push(request);
      for (const op of request.ops) {
        if (op.op === 'part.name') view = { ...view, parts: view.parts.map((p) =>
          p.anchor.page === op.target.page && p.anchor.staff === op.target.staff ? { ...p, name: op.value } : p) };
        if (op.op === 'structure.assign') view = { ...view, questions: view.questions.filter((q) =>
          !q.staves.every((id) => op.value.staves.some((s) => s.page === q.page && s.staff === id))) };
      }
      view = { ...view, revision: view.revision + 1 };
      return { revision: view.revision, label: request.label, transaction: 't1', pages: [], cells: [], reopened: [], created: [] };
    },
    undo: async () => { history.push('undo'); return { revision: ++view.revision, transaction: 't1', label: 'Set instrument', pages: [] }; },
    redo: unavailable, bar: unavailable, play: unavailable, cursor: unavailable, exportSummary: unavailable,
  };
  return { client, writes, lookups, history };
}
