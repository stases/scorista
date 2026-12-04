// The bundle a viewer opens (bundle format version 0, docs/bundle-format.md) as plain typed data, and the one loader
// that reads and checks it. The loader reads through a BundleReader, so the main process reads from disk and the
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

export interface Sym {
  id: string;
  cls: string;
  box: Box;
  cell: string | null;
  /** Measured from the staff lines; null for symbols that are not noteheads, or when it cannot be measured. */
  position: number | null;
  /** From pitch and clef; null for symbols that are not noteheads, or when it cannot be computed. */
  positionFromPitch: number | null;
}

export interface Page {
  /** URL the renderer can load the page image from. */
  image: string;
  width: number;
  height: number;
  staffSpace: number;
  systems: System[];
  cells: Cell[];
  symbols: Sym[];
}

export interface Bundle {
  /** Folder the bundle was read from. */
  folder: string;
  title: string;
  source: string;
  kind: string;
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
  /** URL under which the renderer loads the image of page `pageIndex`, once it has been checked. */
  imageUrl(path: string, pageIndex: number): string;
}

export const FORMAT = 'scorista-bundle';
export const VERSION = 0;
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
}

interface Manifest {
  title: string;
  source: string;
  kind: string;
  pageCountTotal: number;
  pages: PageEntry[];
}

export function parseManifest(raw: unknown): Manifest {
  const name = 'bundle.json';
  const m = fields(raw, ['format', 'version'], name);
  if (m.format !== FORMAT) throw new BundleError(`${name}: format is ${show(m.format)}, expected "${FORMAT}".`);
  if (m.version !== VERSION) {
    throw new BundleError(`Bundle version ${show(m.version)} is not supported. This app reads version ${VERSION}.`);
  }
  fields(m, ['title', 'source', 'kind', 'page_count_total', 'pages'], name);
  for (const key of ['title', 'source'] as const) {
    if (typeof m[key] !== 'string') throw new BundleError(`${name}: ${key} must be text.`);
  }
  if (typeof m.kind !== 'string' || !KINDS.includes(m.kind)) {
    throw new BundleError(`${name}: kind is ${show(m.kind)}, expected ${KINDS.map((k) => `"${k}"`).join(' or ')}.`);
  }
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
    const p = fields(entry, ['image', 'labels', 'width', 'height'], where);
    if (!isInteger(p.width) || !isInteger(p.height) || p.width < 1 || p.height < 1) {
      throw new BundleError(`${where} needs a width and height of at least one pixel.`);
    }
    return {
      image: unique(relativePath(p.image, `${where}.image`), `${where}.image`),
      labels: unique(relativePath(p.labels, `${where}.labels`), `${where}.labels`),
      width: p.width,
      height: p.height,
    };
  });
  return { title: m.title as string, source: m.source as string, kind: m.kind, pageCountTotal: m.page_count_total, pages };
}

export function parsePageLabels(raw: unknown, name: string, entry: PageEntry): Omit<Page, 'image'> {
  const { width, height } = entry;
  const page = fields(raw, ['width', 'height', 'staff_space', 'systems', 'cells', 'symbols'], name);
  if (page.width !== width || page.height !== height) {
    throw new BundleError(`${name}: size ${show(page.width)} × ${show(page.height)} differs from bundle.json (${width} × ${height}).`);
  }
  if (!isNumber(page.staff_space) || page.staff_space <= 0) throw new BundleError(`${name} needs a positive "staff_space".`);
  for (const key of ['systems', 'cells', 'symbols']) {
    if (!Array.isArray(page[key])) throw new BundleError(`${name}: "${key}" must be a list.`);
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
  const symbols = (page.symbols as unknown[]).map((v, i): Sym => {
    const where = `${name}: symbols[${i}]`;
    const s = fields(v, ['id', 'cls', 'box', 'cell', 'position', 'position_from_pitch'], where);
    const symId = id(s.id, where);
    if (typeof s.cls !== 'string' || s.cls === '') throw new BundleError(`${where}.cls must be a class name.`);
    if (s.cell !== null && (typeof s.cell !== 'string' || !cellIds.has(s.cell))) {
      throw new BundleError(`${where}.cell names a cell ${show(s.cell)} that is not on the page.`);
    }
    if (!isIntegerOrNull(s.position) || !isIntegerOrNull(s.position_from_pitch)) {
      throw new BundleError(`${where}: position and position_from_pitch must be whole numbers or null.`);
    }
    if (s.cls !== 'notehead' && (s.position !== null || s.position_from_pitch !== null)) {
      throw new BundleError(`${where}: only a notehead has a position; this is a ${show(s.cls)}.`);
    }
    return {
      id: symId,
      cls: s.cls,
      box: box(s.box, width, height, where),
      cell: s.cell,
      position: s.position,
      positionFromPitch: s.position_from_pitch,
    };
  });
  return { width, height, staffSpace: page.staff_space, systems, cells, symbols };
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

/** Checks that the header of a page image is an 8-bit greyscale PNG of the size bundle.json gives. */
export function checkPngHeader(bytes: Uint8Array, entry: PageEntry): void {
  const name = entry.image;
  const ihdr = String.fromCharCode(...bytes.subarray(12, 16));
  if (bytes.length < PNG_HEADER_BYTES || PNG_SIGNATURE.some((b, i) => bytes[i] !== b) || ihdr !== 'IHDR') {
    throw new BundleError(`${name} is not a PNG image.`);
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const width = view.getUint32(16);
  const height = view.getUint32(20);
  if (width !== entry.width || height !== entry.height) {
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
    const page = parsePageLabels(parseJson(labels, entry.labels), entry.labels, entry);
    pages.push({ image: reader.imageUrl(entry.image, i), ...page });
  }
  const { title, source, kind, pageCountTotal } = manifest;
  return { folder, title, source, kind, pageCountTotal, pages };
}

export async function loadBundle(folder: string, reader: BundleReader): Promise<LoadResult> {
  try {
    return { ok: true, bundle: await load(folder, reader) };
  } catch (error) {
    if (error instanceof BundleError) return { ok: false, folder, error: error.message };
    throw error;
  }
}
