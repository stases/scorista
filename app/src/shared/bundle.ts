// The bundle a viewer opens (bundle format version 0 or 1, docs/bundle-format.md) as plain typed data, and the one
// loader that reads and checks it. The loader reads through a BundleReader, so the main process reads from disk and the
// browser entry over HTTP with the same checks and the same messages.

export type Box = [number, number, number, number];

export interface System {
  box: Box;
}

export interface Cell {
  id: string;
  part: number;
  partName: string;
  bar: string;
  system: number;
  /** Spans the five staff lines only. */
  box: Box;
  lineYs: number[];
}

/** The true symbols of a page, or the reader's predictions. */
export type Layer = 'truth' | 'prediction';
export const LAYERS: Layer[] = ['truth', 'prediction'];

/** How a symbol compares with the other layer (docs/bundle-format.md, "Match status"). */
export type Status = 'correct' | 'missed' | 'extra' | 'wrong-class' | 'wrong-position' | 'not-comparable';
export const STATUSES: Status[] = ['correct', 'missed', 'extra', 'wrong-class', 'wrong-position', 'not-comparable'];
const TRUTH_STATUSES: Status[] = ['correct', 'wrong-class', 'wrong-position', 'missed', 'not-comparable'];
const PREDICTION_STATUSES: Status[] = ['correct', 'wrong-class', 'wrong-position', 'extra', 'not-comparable'];

export interface Sym {
  id: string;
  cls: string;
  box: Box;
  cell: string | null;
  /** Measured from the staff lines (true symbols) or read from the class (predictions); null for symbols that are not
   * noteheads, or when it is not known. */
  position: number | null;
  /** From pitch and clef; null for symbols that are not noteheads, for predictions, or when it cannot be computed. */
  positionFromPitch: number | null;
  layer: Layer;
  /** The reader's score of a prediction; null for true symbols. */
  score: number | null;
  /** Id of the symbol of the other layer it is paired with, on pages with both layers. */
  match: string | null;
  /** On pages with both layers, at the reader's lowest score; null otherwise. */
  status: Status | null;
}

/** The layout detector's classes; a v0 bundle's systems and cells are given as system and bar boxes. */
export const LAYOUT_CLASSES = [
  'system', 'staff', 'bar', 'barline', 'bracket', 'brace', 'text_title', 'text_composer', 'text_tempo',
  'text_instrument', 'text_expression', 'text_lyric', 'text_bar_number', 'text_other',
];

/** A box of the page's layout: a system, staff, bar, barline, bracket, brace or text. */
export interface LayoutBox {
  id: string;
  cls: string;
  box: Box;
  layer: Layer;
  score: number | null;
  match: string | null;
  status: Status | null;
}

export interface Page {
  /** URL the renderer can load the page image from. */
  image: string;
  /** URL of another picture of the same page (the clean engraving of a scanned page), or null. */
  reference: string | null;
  width: number;
  height: number;
  staffSpace: number;
  systems: System[];
  cells: Cell[];
  /** The symbols of every layer, true symbols first. Ids are unique across layers. */
  symbols: Sym[];
  /** The layout boxes of every layer, true boxes first. */
  layout: LayoutBox[];
}

export interface Models {
  /** Names of the symbol reader's and the layout detector's checkpoints, or null. */
  reader: string | null;
  layout: string | null;
  /** The lowest score of the predictions in the bundle. */
  scoreMin: number;
}

export interface Bundle {
  /** Folder the bundle was read from. */
  folder: string;
  title: string;
  source: string;
  /** The format version the bundle was read from. */
  version: number;
  /** The layers every page has, in the order of LAYERS. Version 0: truth for ground truth, else prediction. */
  layers: Layer[];
  models: Models | null;
  /** What the truth layer covers: layout classes and "symbols"; null without truth. */
  truthCovers: string[] | null;
  /** Pages of the whole score; the bundle may hold fewer. */
  pageCountTotal: number;
  pages: Page[];
}

export type LoadResult = { ok: true; bundle: Bundle } | { ok: false; folder: string; error: string };

/** Bytes of a PNG file the loader needs: the signature and the IHDR chunk. */
export const PNG_HEADER_BYTES = 26;

export interface BundleReader {
  /**
   * Text of a file given by its path relative to the bundle folder, or null when there is no such file. A reader
   * that can tell throws a BundleError when the path leads outside the bundle folder or to something other than a
   * regular file.
   */
  text(path: string): Promise<string | null>;
  /** The first `bytes` bytes of a file, under the same rules as `text`. */
  head(path: string, bytes: number): Promise<Uint8Array | null>;
  /**
   * URL under which the renderer loads an image once it has been checked: page `index`'s image, or for an index past
   * the pages, the reference picture of page `index - pages`.
   */
  imageUrl(path: string, index: number): string;
}

export const FORMAT = 'scorista-bundle';
export const VERSIONS = [0, 1];
export const KINDS = ['ground-truth', 'prediction'];

export class BundleError extends Error {}

type Json = Record<string, unknown>;

const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v);
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const isInteger = (v: unknown): v is number => Number.isInteger(v);
const isIntegerOrNull = (v: unknown): v is number | null => v === null || isInteger(v);

/** A JSON value as it may appear in a message: short, and safe for any parsed value. */
export function show(v: unknown): string {
  const text = v === undefined ? 'nothing' : JSON.stringify(v);
  return text.length > 40 ? `${text.slice(0, 39)}…` : text;
}

function parseJson(text: string, name: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new BundleError(`${name} is not valid JSON.`);
  }
}

/** Checks that an object has every key the format requires, and says which one is missing. */
function fields(v: unknown, keys: string[], where: string): Json {
  if (!isObject(v)) throw new BundleError(`${where} must be a JSON object.`);
  for (const key of keys) if (!Object.hasOwn(v, key)) throw new BundleError(`${where} has no "${key}" field.`);
  return v;
}

/** A path inside the bundle folder: relative, `/` as separator, with no `..` part. */
function relativePath(v: unknown, where: string): string {
  if (typeof v !== 'string' || v === '') throw new BundleError(`${where} must be a file path.`);
  if (v.startsWith('/') || v.includes('\\') || /^[a-zA-Z]:/.test(v) || v.split('/').includes('..')) {
    throw new BundleError(`${where} must be a path inside the bundle folder, not ${show(v)}.`);
  }
  return v;
}

/** A box `[x0, y0, x1, y1]` with its corners in order and inside a page of the given size. */
function box(v: unknown, width: number, height: number, where: string): Box {
  if (!Array.isArray(v) || v.length !== 4 || !v.every(isNumber)) throw new BundleError(`${where}.box must be four numbers.`);
  const [x0, y0, x1, y1] = v;
  if (!(0 <= x0 && x0 <= x1 && x1 <= width && 0 <= y0 && y0 <= y1 && y1 <= height)) {
    throw new BundleError(`${where}.box ${show(v)} must have x0 ≤ x1 and y0 ≤ y1 and lie inside the ${width} × ${height} page.`);
  }
  return [x0, y0, x1, y1];
}

export interface PageEntry {
  image: string;
  labels: string;
  width: number;
  height: number;
  /** Version 1: another picture of the page, or null. */
  reference: string | null;
}

interface Manifest {
  title: string;
  source: string;
  version: number;
  layers: Layer[];
  models: Models | null;
  truthCovers: string[] | null;
  pageCountTotal: number;
  pages: PageEntry[];
}

function parseLayers(m: Json, name: string): Pick<Manifest, 'layers' | 'models' | 'truthCovers'> {
  if (m.version === 0) {
    fields(m, ['kind'], name);
    if (typeof m.kind !== 'string' || !KINDS.includes(m.kind)) {
      throw new BundleError(`${name}: kind is ${show(m.kind)}, expected ${KINDS.map((k) => `"${k}"`).join(' or ')}.`);
    }
    const truth = m.kind !== 'prediction';
    return { layers: [truth ? 'truth' : 'prediction'], models: null, truthCovers: truth ? ['system', 'bar', 'symbols'] : null };
  }
  fields(m, ['layers', 'models', 'truth_covers'], name);
  const layers = m.layers;
  if (!Array.isArray(layers) || layers.length === 0 || layers.join() !== LAYERS.filter((l) => layers.includes(l)).join()) {
    throw new BundleError(`${name}: layers must be "truth", "prediction" or both, in that order.`);
  }
  let models: Models | null = null;
  if (layers.includes('prediction')) {
    const r = fields(m.models, ['reader', 'layout', 'score_min'], `${name}: models`);
    const nameOrNull = (v: unknown) => v === null || typeof v === 'string';
    if (!nameOrNull(r.reader) || !nameOrNull(r.layout) || !isNumber(r.score_min) || r.score_min < 0 || r.score_min > 1) {
      throw new BundleError(`${name}: models needs reader and layout names and a score_min from 0 to 1.`);
    }
    models = { reader: r.reader as string | null, layout: r.layout as string | null, scoreMin: r.score_min };
  }
  let truthCovers: string[] | null = null;
  if (layers.includes('truth')) {
    const c = m.truth_covers;
    if (!Array.isArray(c) || !c.every((v) => typeof v === 'string')) {
      throw new BundleError(`${name}: truth_covers must be a list of names.`);
    }
    truthCovers = c;
  }
  return { layers, models, truthCovers };
}

export function parseManifest(raw: unknown): Manifest {
  const name = 'bundle.json';
  const m = fields(raw, ['format', 'version'], name);
  if (m.format !== FORMAT) throw new BundleError(`${name}: format is ${show(m.format)}, expected "${FORMAT}".`);
  if (!VERSIONS.includes(m.version as number)) {
    throw new BundleError(`Bundle version ${show(m.version)} is not supported. This app reads versions ${VERSIONS.join(' and ')}.`);
  }
  fields(m, ['title', 'source', 'page_count_total', 'pages'], name);
  for (const key of ['title', 'source'] as const) {
    if (typeof m[key] !== 'string') throw new BundleError(`${name}: ${key} must be text.`);
  }
  const { layers, models, truthCovers } = parseLayers(m, name);
  if (!Array.isArray(m.pages) || m.pages.length === 0) throw new BundleError(`${name} lists no pages.`);
  if (!isInteger(m.page_count_total) || m.page_count_total < m.pages.length) {
    throw new BundleError(`${name}: page_count_total must be a whole number of at least ${m.pages.length}.`);
  }
  const paths = new Set<string>();
  const unique = (p: string, where: string) => {
    if (paths.has(p)) throw new BundleError(`${where}: ${show(p)} is listed twice.`);
    paths.add(p);
    return p;
  };
  const pages = m.pages.map((entry, i): PageEntry => {
    const where = `${name}: pages[${i}]`;
    const p = fields(entry, ['image', 'labels', 'width', 'height', ...(m.version === 0 ? [] : ['reference'])], where);
    if (!isInteger(p.width) || !isInteger(p.height) || p.width < 1 || p.height < 1) {
      throw new BundleError(`${where} needs a width and height of at least one pixel.`);
    }
    const reference = p.reference ?? null;
    return {
      image: unique(relativePath(p.image, `${where}.image`), `${where}.image`),
      labels: unique(relativePath(p.labels, `${where}.labels`), `${where}.labels`),
      width: p.width,
      height: p.height,
      reference: reference === null ? null : unique(relativePath(reference, `${where}.reference`), `${where}.reference`),
    };
  });
  return {
    title: m.title as string,
    source: m.source as string,
    version: m.version as number,
    layers,
    models,
    truthCovers,
    pageCountTotal: m.page_count_total,
    pages,
  };
}

/** Whether a class is a notehead: the generator's `notehead`, or a DeepScoresV2 type such as `noteheadBlack`. */
export const isNoteheadClass = (cls: string) => /^notehead([A-Z].*)?$/.test(cls);

export function parsePageLabels(
  raw: unknown,
  name: string,
  entry: PageEntry,
  version = 0,
  layers: Layer[] = ['truth'],
): Omit<Page, 'image' | 'reference'> {
  const { width, height } = entry;
  const lists = version === 0 ? ['systems', 'cells', 'symbols'] : ['systems', 'cells'];
  const layoutKeys = LAYERS.map((l) => `layout_${l}`);
  const page = fields(raw, ['width', 'height', 'staff_space', ...lists, ...(version === 0 ? [] : [...LAYERS, ...layoutKeys])], name);
  if (page.width !== width || page.height !== height) {
    throw new BundleError(`${name}: size ${show(page.width)} × ${show(page.height)} differs from bundle.json (${width} × ${height}).`);
  }
  if (!isNumber(page.staff_space) || page.staff_space <= 0) throw new BundleError(`${name} needs a positive "staff_space".`);
  for (const key of lists) {
    if (!Array.isArray(page[key])) throw new BundleError(`${name}: "${key}" must be a list.`);
  }
  if (version > 0) {
    for (const layer of LAYERS) {
      for (const key of [layer, `layout_${layer}`]) {
        if (layers.includes(layer) && !Array.isArray(page[key])) throw new BundleError(`${name}: "${key}" must be a list.`);
        if (!layers.includes(layer) && page[key] !== null) throw new BundleError(`${name}: "${key}" must be null.`);
      }
    }
  }
  const ids = new Set<string>();
  const id = (v: unknown, where: string): string => {
    if (typeof v !== 'string' || v === '') throw new BundleError(`${where}.id must be non-empty text.`);
    if (ids.has(v)) throw new BundleError(`${name}: id ${show(v)} is used twice.`);
    ids.add(v);
    return v;
  };
  const systems = (page.systems as unknown[]).map((v, i): System => {
    const where = `${name}: systems[${i}]`;
    return { box: box(fields(v, ['box'], where).box, width, height, where) };
  });
  const cells = (page.cells as unknown[]).map((v, i): Cell => {
    const where = `${name}: cells[${i}]`;
    const c = fields(v, ['id', 'part', 'part_name', 'bar', 'system', 'box', 'line_ys'], where);
    const cellId = id(c.id, where);
    if (!isInteger(c.part) || c.part < 1) throw new BundleError(`${where}.part must be a whole number from 1.`);
    if (typeof c.part_name !== 'string') throw new BundleError(`${where}.part_name must be text.`);
    if (typeof c.bar !== 'string') throw new BundleError(`${where}.bar must be text.`);
    if (!isInteger(c.system) || c.system < 0 || c.system >= systems.length) {
      throw new BundleError(`${where}.system must be the index of one of the page's ${systems.length} systems.`);
    }
    const lines = c.line_ys;
    if (!Array.isArray(lines) || lines.length !== 5 || !lines.every(isNumber) || lines.some((y, k) => k > 0 && y < lines[k - 1])) {
      throw new BundleError(`${where}.line_ys must be five numbers from top to bottom.`);
    }
    return {
      id: cellId,
      part: c.part,
      partName: c.part_name,
      bar: c.bar,
      system: c.system,
      box: box(c.box, width, height, where),
      lineYs: lines as number[],
    };
  });
  const cellIds = new Set(cells.map((c) => c.id));
  const compared = version > 0 && layers.length === 2;
  const symbol = (layer: Layer, key: string) => (v: unknown, i: number): Sym => {
    const where = `${name}: ${key}[${i}]`;
    const extra = version === 0 ? [] : layer === 'truth' ? ['match', 'status'] : ['score', 'match', 'status'];
    const own = layer === 'truth' ? ['position_from_pitch'] : [];
    const s = fields(v, ['id', 'cls', 'box', 'cell', 'position', ...own, ...extra], where);
    const symId = id(s.id, where);
    if (typeof s.cls !== 'string' || s.cls === '') throw new BundleError(`${where}.cls must be a class name.`);
    if (s.cell !== null && (typeof s.cell !== 'string' || !cellIds.has(s.cell))) {
      throw new BundleError(`${where}.cell names a cell ${show(s.cell)} that is not on the page.`);
    }
    const fromPitch = layer === 'truth' ? s.position_from_pitch : null;
    if (!isIntegerOrNull(s.position) || !isIntegerOrNull(fromPitch)) {
      throw new BundleError(`${where}: position and position_from_pitch must be whole numbers or null.`);
    }
    const notehead = version === 0 ? s.cls === 'notehead' : isNoteheadClass(s.cls);
    if (!notehead && (s.position !== null || fromPitch !== null)) {
      throw new BundleError(`${where}: only a notehead has a position; this is a ${show(s.cls)}.`);
    }
    let score: number | null = null;
    if (layer === 'prediction' && version > 0) {
      if (!isNumber(s.score) || s.score < 0 || s.score > 1) throw new BundleError(`${where}.score must be a number from 0 to 1.`);
      score = s.score;
    }
    const allowed = layer === 'truth' ? TRUTH_STATUSES : PREDICTION_STATUSES;
    const status = (s.status ?? null) as Status | null;
    const match = (s.match ?? null) as string | null;
    if (compared ? !allowed.includes(status as Status) : status !== null) {
      throw new BundleError(`${where}.status ${show(s.status)} is not a status this page can have.`);
    }
    if (match !== null && typeof match !== 'string') throw new BundleError(`${where}.match must be an id or null.`);
    return {
      id: symId,
      cls: s.cls,
      box: box(s.box, width, height, where),
      cell: s.cell,
      position: s.position,
      positionFromPitch: fromPitch,
      layer,
      score,
      match,
      status,
    };
  };
  const symbols =
    version === 0
      ? (page.symbols as unknown[]).map(symbol(layers[0], 'symbols'))
      : LAYERS.flatMap((layer) => (layers.includes(layer) ? (page[layer] as unknown[]).map(symbol(layer, layer)) : []));
  const layoutBox = (layer: Layer, key: string) => (v: unknown, i: number): LayoutBox => {
    const where = `${name}: ${key}[${i}]`;
    const b = fields(v, ['id', 'cls', 'box', 'score', 'match', 'status'], where);
    const boxId = id(b.id, where);
    if (typeof b.cls !== 'string' || !LAYOUT_CLASSES.includes(b.cls)) throw new BundleError(`${where}.cls ${show(b.cls)} is not a layout class.`);
    if (layer === 'truth' ? b.score !== null : !isNumber(b.score) || b.score < 0 || b.score > 1) {
      throw new BundleError(`${where}.score must be ${layer === 'truth' ? 'null' : 'a number from 0 to 1'}.`);
    }
    const allowed = layer === 'truth' ? TRUTH_STATUSES : PREDICTION_STATUSES;
    if (compared ? !allowed.includes(b.status as Status) : b.status !== null) {
      throw new BundleError(`${where}.status ${show(b.status)} is not a status this page can have.`);
    }
    if (b.match !== null && typeof b.match !== 'string') throw new BundleError(`${where}.match must be an id or null.`);
    return {
      id: boxId, cls: b.cls, box: box(b.box, width, height, where), layer, score: b.score as number | null,
      match: b.match as string | null, status: b.status as Status | null,
    };
  };
  let layout: LayoutBox[];
  if (version === 0) {
    // The systems and the drawn areas of the cells, as the Systems and Bars layers always drew them.
    const pad = 1.75 * (page.staff_space as number);
    const bars = cells.map((c): LayoutBox => ({
      id: `${c.id}#bar`, cls: 'bar', layer: layers[0], score: null, match: null, status: null,
      box: [c.box[0], Math.max(0, c.box[1] - pad), c.box[2], Math.min(height, c.box[3] + pad)] as Box,
    }));
    layout = [
      ...systems.map((s, i): LayoutBox => ({ id: `system#${i}`, cls: 'system', box: s.box, layer: layers[0], score: null, match: null, status: null })),
      ...bars,
    ];
  } else {
    layout = LAYERS.flatMap((layer) =>
      layers.includes(layer) ? (page[`layout_${layer}`] as unknown[]).map(layoutBox(layer, `layout_${layer}`)) : []);
  }
  if (compared) {
    for (const items of [symbols, layout] as { id: string; layer: Layer; match: string | null; status: Status | null }[][]) {
      const byId = new Map(items.map((s) => [s.id, s]));
      for (const s of items) {
        const partner = s.match === null ? undefined : byId.get(s.match);
        const paired = s.status === 'correct' || s.status === 'wrong-class' || s.status === 'wrong-position';
        const ok = s.match === null
          ? !paired
          : partner !== undefined && partner.layer !== s.layer && partner.match === s.id && partner.status === s.status;
        if (!ok) throw new BundleError(`${name}: ${show(s.id)} and its match ${show(s.match)} do not pair up.`);
      }
    }
  }
  return { width, height, staffSpace: page.staff_space, systems, cells, symbols, layout };
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

/** Checks that the header of a page image is an 8-bit greyscale PNG of the size bundle.json gives. */
export function checkPngHeader(bytes: Uint8Array, entry: PageEntry, name = entry.image, anySize = false): void {
  const ihdr = String.fromCharCode(...bytes.subarray(12, 16));
  if (bytes.length < PNG_HEADER_BYTES || PNG_SIGNATURE.some((b, i) => bytes[i] !== b) || ihdr !== 'IHDR') {
    throw new BundleError(`${name} is not a PNG image.`);
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const width = view.getUint32(16);
  const height = view.getUint32(20);
  if (!anySize && (width !== entry.width || height !== entry.height)) {
    throw new BundleError(`${name} is ${width} × ${height} pixels; bundle.json says ${entry.width} × ${entry.height}.`);
  }
  if (bytes[24] !== 8 || bytes[25] !== 0) throw new BundleError(`${name} must be an 8-bit greyscale PNG.`);
}

async function load(folder: string, reader: BundleReader): Promise<Bundle> {
  const manifestText = await reader.text('bundle.json');
  if (manifestText === null) throw new BundleError('bundle.json is missing.');
  const manifest = parseManifest(parseJson(manifestText, 'bundle.json'));
  const pages: Page[] = [];
  for (const [i, entry] of manifest.pages.entries()) {
    const labels = await reader.text(entry.labels);
    if (labels === null) throw new BundleError(`${entry.labels} is missing.`);
    const header = await reader.head(entry.image, PNG_HEADER_BYTES);
    if (header === null) throw new BundleError(`${entry.image} is missing.`);
    checkPngHeader(header, entry);
    let reference: string | null = null;
    if (entry.reference !== null) {
      const head = await reader.head(entry.reference, PNG_HEADER_BYTES);
      if (head === null) throw new BundleError(`${entry.reference} is missing.`);
      checkPngHeader(head, entry, entry.reference, true);
      // Reference images are numbered after the pages.
      reference = reader.imageUrl(entry.reference, manifest.pages.length + i);
    }
    const page = parsePageLabels(parseJson(labels, entry.labels), entry.labels, entry, manifest.version, manifest.layers);
    pages.push({ image: reader.imageUrl(entry.image, i), reference, ...page });
  }
  const { title, source, version, layers, models, truthCovers, pageCountTotal } = manifest;
  return { folder, title, source, version, layers, models, truthCovers, pageCountTotal, pages };
}

export async function loadBundle(folder: string, reader: BundleReader): Promise<LoadResult> {
  try {
    return { ok: true, bundle: await load(folder, reader) };
  } catch (error) {
    if (error instanceof BundleError) return { ok: false, folder, error: error.message };
    throw error;
  }
}
