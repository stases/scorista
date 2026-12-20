// Fixed service responses of rendered pages. Edits live only in this test client's memory.
import {
  EditorError,
  type BarView,
  type CellInfo,
  type CommandRequest,
  type CommandResult,
  type Cursor,
  type DocumentModel,
  type EditorClient,
  type NoteView,
  type Op,
  type PlayView,
  type Settings,
  type VoiceView,
} from '../../src/shared/editor';
import type { Barline, Event, Polyline, Step } from '../../src/shared/stage';
import { divisionsFor, fraction, formatFraction, measureXml, scoreXml } from '../../src/shared/notes';
import { keyAlter, pitchAt } from '../../src/renderer/edit/bar';
import { duration, numberOf } from '../../src/renderer/review/music';

interface Page {
  staves: Record<string, Polyline[]>;
  edges: Record<string, Barline>;
  cells: Record<string, (string | null)[]>;
  marks: (BarView['cells'][number]['marks'][number] & { cell: string | null })[];
}
export interface Fixture {
  doc: DocumentModel;
  bars: BarView[];
  pages: Record<string, Page>;
}
const frac = (x: number) => formatFraction(fraction(Math.round(x * 6144), 6144));
const copy = <T>(v: T): T => structuredClone(v);
function engrave(bar: BarView) {
  let index = 0;
  const events: Event[] = bar.voices.flatMap((v) =>
    v.events.map((e) => {
      e.xml_index = index;
      index += Math.max(1, e.notes.length);
      return {
        ...e,
        id: e.key,
        visible: true,
        voice: v.voice,
        notes: e.notes.map((n) => ({ ...n, id: n.key, step: n.step as Step })),
      };
    }),
  );
  const time = bar.time && { beats: bar.time.beats, beatType: bar.time.beat_type };
  const measure = measureXml(
    bar.number,
    { clef: bar.clef[0], key: bar.key.fifths, time: time ?? undefined },
    events,
    divisionsFor(events),
  );
  bar.musicxml = scoreXml([{ id: bar.part, name: '', measures: [measure] }]);
}
function spell(bar: BarView, n: NoteView, staff: number) {
  const pos = pitchAt(bar.clef[staff - 1], n.position);
  Object.assign(n, pos);
  n.alter = n.accidental
    ? { sharp: 1, flat: -1, natural: 0, 'double-sharp': 2, 'flat-flat': -2 }[n.accidental]
    : keyAlter(pos.step, bar.key.fifths);
  n.midi = (n.octave + 1) * 12 + [0, 2, 4, 5, 7, 9, 11]['CDEFGAB'.indexOf(n.step)] + n.alter;
}
function added(id: string, position: number): NoteView {
  return {
    key: 'u:' + id,
    position,
    step: 'C',
    octave: 4,
    alter: 0,
    midi: 60,
    accidental: null,
    head: null,
    box: null,
    tie: false,
    by: 'user',
  };
}
function shift(voice: VoiceView, from: number, delta: number) {
  voice.events.slice(from).forEach((e) => {
    e.onset = frac(Math.max(0, numberOf(e.onset) + delta));
  });
}
function recalc(bar: BarView, cell: CellInfo) {
  bar.voices.forEach((v) => {
    v.total = frac(
      Math.max(0, ...v.events.filter((e) => !e.grace).map((e) => numberOf(e.onset) + numberOf(e.duration))),
    );
  });
  bar.total = frac(Math.max(0, ...bar.voices.map((v) => numberOf(v.total))));
  const sum = numberOf(bar.total),
    expected = bar.expected ? numberOf(bar.expected) : null,
    unit = bar.time?.beat_type ?? 4;
  bar.words =
    expected === null
      ? 'Time unknown'
      : (sum === expected ? 'Fits the bar · ' : '') +
        Number((sum * unit).toFixed(2)) +
        ' of ' +
        Number((expected * unit).toFixed(2)) +
        ' beats';
  cell.reasons = cell.reasons.filter((r) => r.kind !== 'bar_duration');
  if (expected !== null && sum !== expected)
    cell.reasons.unshift({
      kind: 'bar_duration',
      text:
        'This bar is ' +
        (sum < expected ? 'short' : 'too long') +
        ' by ' +
        frac(Math.abs(sum - expected) * unit) +
        ' beats.',
      marks: [],
    });
  cell.edited = true;
  if (cell.checked) {
    cell.checked = false;
    cell.expired = true;
  }
  engrave(bar);
}
function ranges(cells: CellInfo[], doc: DocumentModel) {
  const spans: number[][] = [];
  for (const n of [...new Set(cells.map((c) => c.bar))].sort((a, b) => a - b)) {
    const last = spans.at(-1);
    if (last && last[1] + 1 === n) last[1] = n;
    else spans.push([n, n]);
  }
  return spans.map(([a, b]) => doc.bars[a].number + (a === b ? '' : '–' + doc.bars[b].number));
}
export class StandinEditor implements EditorClient {
  private data: Fixture;
  private before: { label: string; data: Fixture }[] = [];
  private after: { label: string; data: Fixture }[] = [];
  private revision = 0;
  private acknowledgements = new Map<string, { body: string; result: CommandResult }>();
  private cursorValue: Cursor | null;
  readonly sent: CommandRequest[] = [];
  constructor(private readonly initial: Fixture) {
    this.data = copy(initial);
    this.cursorValue = initial.doc.cursor;
  }
  private check(n: number) {
    if (n !== this.revision) throw new EditorError('Stale revision', 409, this.revision);
  }
  async document(): Promise<DocumentModel> {
    const doc = copy(this.data.doc);
    return {
      ...doc,
      revision: this.revision,
      undo: this.before.length ? { label: this.before.at(-1)!.label } : null,
      redo: this.after.length ? { label: this.after.at(-1)!.label } : null,
      cursor: this.cursorValue,
      progress: { total: doc.cells.length, checked: doc.cells.filter((c) => c.checked).length },
    };
  }
  async bar(part: string, index: number, context: 0 | 1, original: 0 | 1 = 0): Promise<BarView> {
    const data = original ? this.initial : this.data;
    const source = data.bars.find((b) => b.part === part && b.bar === index);
    if (!source) throw Error('Missing fixture bar');
    const bar = copy(source);
    for (const c of bar.cells) {
      const page = data.pages[c.page],
        edges = page.cells[c.cell].map((id) => (id ? page.edges[id] : null));
      Object.assign(c, {
        box: data.doc.cells.find((o) => o.page === c.page && o.cell === c.cell)!.box,
        lines: page.staves[c.staff_id],
        edges: { left: edges[0], right: edges[1] },
        marks: page.marks
          .filter((m) => m.cell === c.cell)
          .map(({ id, box, cls, by }) => ({ id, box, cls, by: by === 'user' ? 'user' : 'model' })),
      });
    }
    const cells = data.doc.cells.filter((c) => c.part === part && c.bar === index);
    const current = this.data.bars.find((b) => b.part === part && b.bar === index)!;
    const baseline = this.initial.bars.find((b) => b.part === part && b.bar === index)!;
    bar.changed =
      current.musicxml !== baseline.musicxml ||
      current.cells.some((c) => {
        const now = this.data.pages[c.page],
          initial = this.initial.pages[c.page];
        return (
          JSON.stringify(now.marks.filter((m) => m.cell === c.cell)) !==
            JSON.stringify(initial.marks.filter((m) => m.cell === c.cell)) ||
          now.cells[c.cell].some((id) => id && JSON.stringify(now.edges[id]) !== JSON.stringify(initial.edges[id]))
        );
      });
    bar.reasons = cells.flatMap((c) => c.reasons);
    bar.review = { checked: cells.every((c) => c.checked), expired: cells.some((c) => c.expired) };
    if (context && index > 0) {
      const previous = data.bars
        .find((b) => b.part === part && b.bar === index - 1)
        ?.musicxml.match(/<measure\b[\s\S]*?<\/measure>/)?.[0];
      if (previous) {
        bar.musicxml = bar.musicxml.replace(/<measure\b/, previous + '<measure');
        bar.previous = true;
        const skip = (previous.match(/<note\b/g) ?? []).length;
        bar.voices.forEach((v) =>
          v.events.forEach((e) => {
            e.xml_index += skip;
          }),
        );
      }
    }
    return copy({ ...bar, revision: this.revision });
  }
  async play(part: string, first: number, last: number): Promise<PlayView> {
    const notes: PlayView['notes'] = [];
    let offset = 0;
    for (let i = first; i <= last; i++) {
      const bs = this.data.bars.filter((b) => b.bar === i);
      for (const b of bs.filter((b) => part === 'all' || b.part === part))
        for (const v of b.voices)
          for (const e of v.events) {
            if (!e.grace)
              e.notes.forEach((n) =>
                notes.push({
                  part: b.part,
                  key: n.key,
                  midi: n.midi,
                  start: frac(offset + numberOf(e.onset)),
                  duration: e.duration,
                }),
              );
          }
      offset += Math.max(0, ...bs.map((b) => numberOf(b.total)));
    }
    return { tempo: 84, tempo_source: 'assumed', length: frac(offset), notes };
  }
  private apply(op: Op) {
    const { doc, bars, pages } = this.data;
    if (op.op === 'review.set') {
      const c = doc.cells.find((c) => c.page === op.target.page && c.cell === op.target.cell)!;
      c.checked = op.value.checked;
      c.expired = false;
      return;
    }
    if (op.op === 'part.name') {
      doc.parts.find((p) => p.anchor.page === op.target.page && p.anchor.staff === op.target.staff)!.name = op.value;
      return;
    }
    if (op.op === 'score.change') {
      const c = doc.cells.find((c) => c.page === op.target.page && c.cell === op.target.cell)!;
      const b = bars.find((b) => b.part === c.part && b.bar === c.bar)!;
      const change = op.value,
        end = change.through === 'next' ? b.next_change?.[change.kind] : null;
      for (const bar of bars.filter(
        (other) => other.part === b.part && other.bar >= b.bar && (end == null || other.bar < end),
      )) {
        if (change.kind === 'clef') bar.clef[c.staff - 1] = change.value;
        else if (change.kind === 'time') {
          bar.time = change.value;
          bar.expected = frac(change.value.beats / change.value.beat_type);
        } else bar.key = change.value;
        for (const v of bar.voices) for (const e of v.events) e.notes.forEach((n) => spell(bar, n, v.staff));
        recalc(bar, doc.cells.find((c) => c.part === bar.part && c.bar === bar.bar)!);
      }
      return;
    }
    if (op.op === 'structure.assign' || op.op === 'structure.break')
      throw Error('Instrument rows and system changes use the structure fixture.');
    const pg = pages[op.page];
    if (op.op === 'cell.restore') {
      const cell = doc.cells.find((c) => c.page === op.page && c.cell === op.target)!;
      const bar = bars.find((b) => b.part === cell.part && b.bar === cell.bar)!;
      const source = this.initial.bars.find((b) => b.part === cell.part && b.bar === cell.bar)!;
      bar.voices = [
        ...bar.voices.filter((v) => v.staff !== cell.staff),
        ...copy(source.voices.filter((v) => v.staff === cell.staff)),
      ].sort((a, b) => a.staff - b.staff || a.voice - b.voice);
      recalc(bar, cell);
      if (JSON.stringify([bar.clef, bar.key]) !== JSON.stringify([source.clef, source.key]))
        for (const v of bar.voices.filter((v) => v.staff === cell.staff))
          for (const e of v.events) for (const n of e.notes) spell(bar, n, v.staff);
      const sameReading =
        JSON.stringify([bar.voices, bar.clef, bar.key, bar.time]) ===
        JSON.stringify([source.voices, source.clef, source.key, source.time]);
      if (sameReading) bar.musicxml = source.musicxml;
      else engrave(bar);
      cell.edited = !sameReading;
      return;
    }
    if (op.op === 'mark.add') {
      const v = op.value,
        c = doc.cells.find(
          (c) =>
            c.page === op.page &&
            c.staff_id === v.staff &&
            (v.box[0] + v.box[2]) / 2 >= c.box[0] &&
            (v.box[0] + v.box[2]) / 2 <= c.box[2],
        );
      pg.marks.push({ ...v, cell: c?.cell ?? null, by: 'user' });
      return;
    }
    if (op.op === 'mark.class' || op.op === 'mark.delete' || op.op === 'mark.move') {
      const m = pg.marks.find((m) => m.id === op.target);
      if (!m) return;
      if (op.op === 'mark.class') {
        m.cls = op.value;
        m.by = 'user';
      } else if (op.op === 'mark.move') m.box = op.value.box;
      else pg.marks = pg.marks.filter((m) => m.id !== op.target);
      return;
    }
    if (op.op === 'barline.move') {
      for (const crossing of op.value.crossings) {
        const edge = pg.edges[op.target].crossings.find((c) => c.staff === crossing.staff);
        if (edge) edge.x = crossing.x;
        for (const c of doc.cells.filter((c) => c.page === op.page && c.staff_id === crossing.staff)) {
          const side = pg.cells[c.cell].indexOf(op.target);
          if (side >= 0) c.box[side === 0 ? 0 : 2] = crossing.x;
        }
      }
      return;
    }
    for (const b of bars.filter((b) => b.cells.some((c) => c.page === op.page))) {
      if (op.op === 'event.insert') {
        const v = op.value,
          c = b.cells.find((c) => c.cell === v.cell && c.page === op.page);
        if (!c) continue;
        let voice = b.voices.find((w) => w.voice === v.voice && w.staff === c.staff);
        if (!voice) {
          voice = { voice: v.voice, staff: c.staff, total: '0', events: [] };
          b.voices.push(voice);
        }
        const i = v.before === null ? voice.events.length : voice.events.findIndex((e) => e.key === v.before);
        if (i < 0) throw Error('Insertion place disappeared');
        const onset = voice.events[i]?.onset ?? voice.total,
          length = v.whole_bar ? numberOf(b.expected ?? '1') : duration(v);
        shift(voice, i, length);
        const ns = v.notes.map((n) => added(n.id, n.position));
        ns.forEach((n) => spell(b, n, c.staff));
        voice.events.splice(i, 0, {
          key: 'u:' + v.id,
          kind: v.kind,
          onset,
          duration: frac(length),
          type: v.whole_bar ? null : v.type,
          dots: v.dots,
          tuplet: null,
          grace: false,
          articulations: [],
          notes: ns,
          box: null,
          by: 'user',
          edited: ['added'],
          xml_index: 0,
        });
        recalc(b, doc.cells.find((o) => o.page === op.page && o.cell === c.cell)!);
        return;
      }
      for (const v of b.voices) {
        const i = v.events.findIndex((e) => e.key === op.target || e.notes.some((n) => n.key === op.target));
        if (i < 0) continue;
        const e = v.events[i],
          n = e.notes.find((n) => n.key === op.target);
        let remove = false;
        switch (op.op) {
          case 'note.position':
            if (n) {
              n.position = op.value;
              spell(b, n, v.staff);
            }
            break;
          case 'note.accidental':
            if (n) {
              n.accidental = op.value;
              spell(b, n, v.staff);
            }
            break;
          case 'note.tie':
            if (n) n.tie = op.value;
            break;
          case 'note.delete':
            e.notes = e.notes.filter((n) => n.key !== op.target);
            remove = !e.notes.length;
            break;
          case 'note.add': {
            const addedNote = added(op.value.id, op.value.position);
            spell(b, addedNote, v.staff);
            e.notes.push(addedNote);
            break;
          }
          case 'event.fermata':
            e.fermata = op.value;
            break;
          case 'event.tremolo': {
            const { partner, strokes } = op.value;
            const group = v.events.filter((x) => x === e || x.key === partner);
            if (partner && group.length !== 2) throw Error('The other note is missing.');
            group.forEach((x, k) => {
              const paired = !!x.tremolo && x.tremolo.type !== 'single';
              const next = !!partner && !!strokes;
              if (paired !== next) {
                const before = numberOf(x.duration);
                const length = next ? before / 2 : before * 2;
                shift(v, v.events.indexOf(x) + 1, length - before);
                x.duration = frac(length);
              }
              x.tremolo = strokes ? { type: next ? (k ? 'stop' : 'start') : 'single', strokes,
                partner: next ? group[1 - k].key : null } : null;
            });
            break;
          }
          case 'event.articulation':
            e.articulations = e.articulations.filter((a) => a !== op.value.name);
            if (op.value.on) e.articulations.push(op.value.name);
            break;
          case 'event.duration': {
            const { type, dots, partner } = op.value;
            v.events.forEach((x, j) => {
              if (x !== e && x.key !== partner) return;
              const length = duration(op.value) * (x.tuplet ? x.tuplet.normal / x.tuplet.actual : 1)
                / (partner === undefined ? 1 : 2);
              if (!x.grace) shift(v, j + 1, length - numberOf(x.duration));
              Object.assign(x, { type, dots, duration: frac(length) });
            });
            break;
          }
          case 'event.rest':
            e.kind = 'rest';
            e.tremolo = null;
            e.notes = [];
            break;
          case 'event.delete':
            remove = true;
            break;
        }
        if (remove) {
          if (!e.grace) shift(v, i + 1, -numberOf(e.duration));
          v.events.splice(i, 1);
        }
        if (n) n.by = 'user';
        e.by = 'user';
        e.edited = [op.op.split('.')[1]];
        recalc(b, doc.cells.find((c) => c.part === b.part && c.bar === b.bar && c.staff === v.staff)!);
        return;
      }
    }
    throw Error('The fixture has no matching note.');
  }
  async command(req: CommandRequest) {
    const body = JSON.stringify(req);
    const previous = this.acknowledgements.get(req.request);
    if (previous) {
      if (previous.body !== body) throw new EditorError('Request ID used for another command', 409, this.revision);
      return copy(previous.result);
    }
    this.check(req.base_revision);
    const before = copy(this.data);
    try {
      req.ops.forEach((op) => this.apply(op));
    } catch (e) {
      this.data = before;
      throw e;
    }
    const changed = JSON.stringify(this.data) !== JSON.stringify(before);
    if (changed) {
      this.before.push({ data: before, label: req.label });
      this.after = [];
      this.revision++;
    }
    this.sent.push(copy(req));
    const result: CommandResult = {
      revision: this.revision,
      transaction: changed ? 't' + this.revision : null,
      label: req.label,
      pages: [],
      cells: [],
      created: [],
      reopened: [],
    };
    this.acknowledgements.set(req.request, { body, result });
    return copy(result);
  }
  private history(base: number, undo: boolean) {
    this.check(base);
    const step = (undo ? this.before : this.after).pop();
    if (!step) throw Error('No more steps');
    (undo ? this.after : this.before).push({ label: step.label, data: this.data });
    this.data = step.data;
    this.revision++;
    return { revision: this.revision, transaction: 't' + this.revision, label: step.label, pages: [] };
  }
  async undo(base: number) {
    return this.history(base, true);
  }
  async redo(base: number) {
    return this.history(base, false);
  }
  async cursor(c: Cursor) {
    this.cursorValue = copy(c);
  }
  async exportSummary() {
    const doc = await this.document(),
      cs = doc.cells;
    return {
      revision: this.revision,
      ...doc.progress,
      doubtful: cs.filter((c) => c.reasons.length && !c.checked).length,
      edited: cs.filter((c) => c.edited).length,
      questions: doc.questions,
      systems_joined: [],
      parts: doc.parts.map((p) => {
        const cells = cs.filter((c) => c.part === p.id);
        return {
          id: p.id,
          name: p.name,
          checked: ranges(
            cells.filter((c) => c.checked),
            doc,
          ),
          unchecked: ranges(
            cells.filter((c) => !c.checked),
            doc,
          ),
          doubtful: ranges(
            cells.filter((c) => c.reasons.length && !c.checked),
            doc,
          ),
        };
      }),
    };
  }
  async settings(settings: Settings, base: number) {
    this.check(base);
    this.data.doc.settings = settings;
    return { revision: ++this.revision };
  }
  async structure() {
    const d = await this.document();
    return { revision: this.revision, settings: d.settings, parts: d.parts, systems: [], questions: [] };
  }
  async match() {
    return [];
  }
}
