// The bundle a viewer opens (bundle format version 0) as plain typed data, and the one loader that reads and
// checks it. The loader reads through a BundleReader, so the main process reads from disk and the browser entry
// over HTTP with the same checks and the same messages.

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
  /** Measured from the staff lines; null for symbols that are not noteheads. */
  position: number | null;
  /** From pitch and clef; null for symbols that are not noteheads. */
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
  pages: Page[];
}

export type LoadResult = { ok: true; bundle: Bundle } | { ok: false; folder: string; error: string };

export interface BundleReader {
  /** Text of a file relative to the bundle folder, or null when it does not exist. */
  text(path: string): Promise<string | null>;
  exists(path: string): Promise<boolean>;
  /** URL under which the renderer loads an image of this bundle. */
  imageUrl(path: string, pageIndex: number): string;
}

export const FORMAT = 'scorista-bundle';
export const VERSION = 0;

export class BundleError extends Error {}

type Json = Record<string, unknown>;

const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v);
const isNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const isBox = (v: unknown): v is Box => Array.isArray(v) && v.length === 4 && v.every(isNumber);

function parseJson(text: string, name: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    throw new BundleError(`${name} is not valid JSON.`);
  }
}

/** A path inside the bundle folder: relative, with no `..` part. */
function relativePath(v: unknown, where: string): string {
  if (typeof v !== 'string' || v === '') throw new BundleError(`${where} must be a file path.`);
  const parts = v.split(/[\\/]/);
  if (v.startsWith('/') || /^[a-zA-Z]:/.test(v) || parts.includes('..')) {
    throw new BundleError(`${where} must be a path inside the bundle folder, not "${v}".`);
  }
  return v;
}

interface PageEntry {
  image: string;
  labels: string;
  width: number;
  height: number;
}

interface Manifest {
  title: string;
  source: string;
  kind: string;
  pages: PageEntry[];
}

/** Checks that an object has every key the format requires, and says which one is missing. */
function fields(v: unknown, keys: string[], where: string): Json {
  if (!isObject(v)) throw new BundleError(`${where} must be a JSON object.`);
  for (const key of keys) if (!(key in v)) throw new BundleError(`${where} has no "${key}" field.`);
  return v;
}

const isInteger = (v: unknown): v is number => Number.isInteger(v);
const isIntegerOrNull = (v: unknown): v is number | null => v === null || isInteger(v);
export const KINDS = ['ground-truth', 'prediction'];

export function parseManifest(raw: unknown): Manifest {
  const name = 'bundle.json';
  const m = fields(raw, ['format', 'version'], name);
  if (m.format !== FORMAT) throw new BundleError(`${name}: format is "${String(m.format)}", expected "${FORMAT}".`);
  if (m.version !== VERSION) {
    throw new BundleError(`Bundle version ${JSON.stringify(m.version)} is not supported. This app reads version ${VERSION}.`);
  }
  fields(m, ['title', 'source', 'kind', 'page_count_total', 'pages'], name);
  for (const key of ['title', 'source'] as const) {
    if (typeof m[key] !== 'string') throw new BundleError(`${name}: ${key} must be text.`);
  }
  if (!KINDS.includes(m.kind as string)) {
    throw new BundleError(`${name}: kind is "${String(m.kind)}", expected ${KINDS.map((k) => `"${k}"`).join(' or ')}.`);
  }
  if (!Array.isArray(m.pages) || m.pages.length === 0) throw new BundleError(`${name} lists no pages.`);
  if (!isInteger(m.page_count_total) || m.page_count_total < m.pages.length) {
    throw new BundleError(`${name}: page_count_total must be a whole number of at least ${m.pages.length}.`);
  }
  const pages = m.pages.map((entry, i): PageEntry => {
    const where = `${name}: pages[${i}]`;
    const p = fields(entry, ['image', 'labels', 'width', 'height'], where);
    if (!isInteger(p.width) || !isInteger(p.height) || p.width < 1 || p.height < 1) {
      throw new BundleError(`${where} needs a width and height of at least one pixel.`);
    }
    return {
      image: relativePath(p.image, `${where}.image`),
      labels: relativePath(p.labels, `${where}.labels`),
      width: p.width,
      height: p.height,
    };
  });
  return { title: m.title as string, source: m.source as string, kind: m.kind as string, pages };
}

export function parsePageLabels(raw: unknown, name: string, entry: PageEntry): Omit<Page, 'image'> {
  const page = fields(raw, ['width', 'height', 'staff_space', 'systems', 'cells', 'symbols'], name);
  if (page.width !== entry.width || page.height !== entry.height) {
    throw new BundleError(`${name}: size ${String(page.width)} × ${String(page.height)} differs from bundle.json (${entry.width} × ${entry.height}).`);
  }
  if (!isNumber(page.staff_space) || page.staff_space <= 0) throw new BundleError(`${name} needs a positive "staff_space".`);
  for (const key of ['systems', 'cells', 'symbols']) {
    if (!Array.isArray(page[key])) throw new BundleError(`${name}: "${key}" must be a list.`);
  }
  const ids = new Set<string>();
  const id = (v: unknown, where: string): string => {
    if (typeof v !== 'string' || v === '') throw new BundleError(`${where}.id must be non-empty text.`);
    if (ids.has(v)) throw new BundleError(`${name}: id "${v}" is used twice.`);
    ids.add(v);
    return v;
  };
  const systems = (page.systems as unknown[]).map((v, i): System => {
    const s = fields(v, ['box'], `${name}: systems[${i}]`);
    if (!isBox(s.box)) throw new BundleError(`${name}: systems[${i}].box must be four numbers.`);
    return { box: s.box };
  });
  const cells = (page.cells as unknown[]).map((v, i): Cell => {
    const where = `${name}: cells[${i}]`;
    const c = fields(v, ['id', 'part', 'part_name', 'bar', 'system', 'box', 'line_ys'], where);
    const cell: Cell = {
      id: id(c.id, where),
      part: c.part as number,
      partName: c.part_name as string,
      bar: c.bar as string,
      system: c.system as number,
      box: c.box as Box,
      lineYs: c.line_ys as number[],
    };
    if (!isInteger(cell.part)) throw new BundleError(`${where}.part must be a whole number.`);
    if (typeof cell.partName !== 'string') throw new BundleError(`${where}.part_name must be text.`);
    if (typeof cell.bar !== 'string') throw new BundleError(`${where}.bar must be text.`);
    if (!isInteger(cell.system) || cell.system < 0 || cell.system >= systems.length) {
      throw new BundleError(`${where}.system must be the index of one of the page's ${systems.length} systems.`);
    }
    if (!isBox(cell.box)) throw new BundleError(`${where}.box must be four numbers.`);
    if (!Array.isArray(cell.lineYs) || cell.lineYs.length !== 5 || !cell.lineYs.every(isNumber)) {
      throw new BundleError(`${where}.line_ys must be five numbers.`);
    }
    return cell;
  });
  const cellIds = new Set(cells.map((c) => c.id));
  const symbols = (page.symbols as unknown[]).map((v, i): Sym => {
    const where = `${name}: symbols[${i}]`;
    const s = fields(v, ['id', 'cls', 'box', 'cell', 'position', 'position_from_pitch'], where);
    const sym: Sym = {
      id: id(s.id, where),
      cls: s.cls as string,
      box: s.box as Box,
      cell: s.cell as string | null,
      position: s.position as number | null,
      positionFromPitch: s.position_from_pitch as number | null,
    };
    if (typeof sym.cls !== 'string' || sym.cls === '') throw new BundleError(`${where}.cls must be a class name.`);
    if (!isBox(sym.box)) throw new BundleError(`${where}.box must be four numbers.`);
    if (sym.cell !== null && !cellIds.has(sym.cell)) throw new BundleError(`${where}.cell names a cell "${String(sym.cell)}" that is not on the page.`);
    if (!isIntegerOrNull(sym.position) || !isIntegerOrNull(sym.positionFromPitch)) {
      throw new BundleError(`${where}: position and position_from_pitch must be whole numbers or null.`);
    }
    return sym;
  });
  return { width: entry.width, height: entry.height, staffSpace: page.staff_space, systems, cells, symbols };
}

async function load(folder: string, reader: BundleReader): Promise<Bundle> {
  const manifestText = await reader.text('bundle.json');
  if (manifestText === null) throw new BundleError('bundle.json is missing.');
  const manifest = parseManifest(parseJson(manifestText, 'bundle.json'));
  const pages: Page[] = [];
  for (const [i, entry] of manifest.pages.entries()) {
    const labels = await reader.text(entry.labels);
    if (labels === null) throw new BundleError(`${entry.labels} is missing.`);
    if (!(await reader.exists(entry.image))) throw new BundleError(`${entry.image} is missing.`);
    const page = parsePageLabels(parseJson(labels, entry.labels), entry.labels, entry);
    pages.push({ image: reader.imageUrl(entry.image, i), ...page });
  }
  return { folder, title: manifest.title, source: manifest.source, kind: manifest.kind, pages };
}

export async function loadBundle(folder: string, reader: BundleReader): Promise<LoadResult> {
  try {
    return { ok: true, bundle: await load(folder, reader) };
  } catch (error) {
    if (error instanceof BundleError) return { ok: false, folder, error: error.message };
    throw error;
  }
}
