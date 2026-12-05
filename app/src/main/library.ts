// The documents on disk. Each document is a project folder of the engine, `<root>/projects/<id>/`, and a small file of
// the app, `<root>/documents/<id>.json`, with its name, when it was made, how many pages it has and the files it was
// read from. A document without its file is not listed; deleting removes both. Kept free of Electron so that the tests
// can run it.

import { randomBytes } from 'node:crypto';
import { mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import type { DocumentInfo } from '../shared/flow';

const ID = /^d[0-9a-z]{6,}$/;

export class Library {
  readonly projects: string;
  private readonly documents: string;
  private writes = 0;
  private pending = new Map<string, Promise<DocumentInfo>>();

  constructor(root: string) {
    this.projects = path.join(root, 'projects');
    this.documents = path.join(root, 'documents');
  }

  private file(id: string): string {
    if (!ID.test(id)) throw new Error(`Not a document: ${id}`);
    return path.join(this.documents, `${id}.json`);
  }

  /** The engine's project folder of a document. */
  folder(id: string): string {
    if (!ID.test(id)) throw new Error(`Not a document: ${id}`);
    return path.join(this.projects, id);
  }

  /** All documents, newest first. A document whose file cannot be read is skipped; a folder that cannot be read is an
   * error, never an empty list. */
  async list(): Promise<DocumentInfo[]> {
    const names = await readdir(this.documents).catch((error: NodeJS.ErrnoException) => {
      if (error.code === 'ENOENT') return [] as string[];
      throw error;
    });
    const out: DocumentInfo[] = [];
    for (const name of names) {
      const id = name.replace(/\.json$/, '');
      if (!ID.test(id) || !name.endsWith('.json')) continue;
      const info = await this.get(id);
      if (info) out.push(info);
    }
    return out.sort((a, b) => b.created.localeCompare(a.created) || b.id.localeCompare(a.id));
  }

  async get(id: string): Promise<DocumentInfo | null> {
    try {
      const d = JSON.parse(await readFile(this.file(id), 'utf8'));
      if (typeof d.name !== 'string' || typeof d.created !== 'string' || !Number.isInteger(d.pages) || !Array.isArray(d.sources)) return null;
      return { id, name: d.name, created: d.created, pages: d.pages, sources: d.sources.filter((s: unknown) => typeof s === 'string') };
    } catch {
      return null;
    }
  }

  private async write(info: DocumentInfo) {
    await mkdir(this.documents, { recursive: true });
    const target = this.file(info.id);
    const temporary = `${target}.${process.pid}.${++this.writes}.tmp`;
    const { id: _, ...rest } = info;
    await writeFile(temporary, JSON.stringify(rest, null, 1));
    await rename(temporary, target);
  }

  /** Changes of one document, one after another, so that none is lost. */
  private chain(id: string, change: () => Promise<DocumentInfo>): Promise<DocumentInfo> {
    const next = (this.pending.get(id) ?? Promise.resolve()).catch(() => {}).then(change);
    this.pending.set(id, next);
    return next;
  }

  async create(name: string, sources: string[], now = new Date()): Promise<DocumentInfo> {
    const id = `d${now.getTime().toString(36)}${randomBytes(3).toString('hex')}`;
    const info: DocumentInfo = { id, name: cleanName(name), created: now.toISOString(), pages: 0, sources };
    await this.write(info);
    return info;
  }

  update(id: string, change: Partial<Pick<DocumentInfo, 'name' | 'pages' | 'sources'>>): Promise<DocumentInfo> {
    return this.chain(id, async () => {
      const info = await this.get(id);
      if (!info) throw new Error('The document does not exist.');
      const next = { ...info, ...change, ...(change.name !== undefined ? { name: cleanName(change.name) } : {}) };
      await this.write(next);
      return next;
    });
  }

  /** Removes the project folder, then the document's file: a folder that cannot be removed leaves the document listed. */
  async remove(id: string): Promise<void> {
    await this.chain(id, async () => {
      await rm(this.folder(id), { recursive: true, force: true });
      await rm(this.file(id), { force: true });
      return { id, name: '', created: '', pages: 0, sources: [] };
    });
    this.pending.delete(id);
  }
}

/** A name as typed: one line, no surrounding space, at most 120 characters; "Untitled" when empty. */
export function cleanName(name: string): string {
  return name.replace(/\s+/g, ' ').trim().slice(0, 120) || 'Untitled';
}
