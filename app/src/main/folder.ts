// Reads a bundle from a folder on disk. Every file the bundle names must be a regular file whose real path, after
// following links, lies inside the real path of the folder. Kept free of Electron so that the tests can run it.

import { open, readFile, realpath, stat } from 'node:fs/promises';
import path from 'node:path';
import { BundleError, loadBundle, type LoadResult } from '../shared/bundle';

export interface FolderLoad {
  result: LoadResult;
  /** Real paths of the page images, by page index, for the image protocol to serve. */
  images: string[];
}

const missing = (error: unknown) => (error as NodeJS.ErrnoException).code === 'ENOENT';

async function readHead(file: string, bytes: number): Promise<Uint8Array> {
  const handle = await open(file, 'r');
  try {
    const buffer = new Uint8Array(bytes);
    const { bytesRead } = await handle.read(buffer, 0, bytes, 0);
    return buffer.subarray(0, bytesRead);
  } finally {
    await handle.close();
  }
}

export async function loadFolder(folder: string, imageUrl: (pageIndex: number) => string): Promise<FolderLoad> {
  const images: string[] = [];
  const fail = (error: string): FolderLoad => ({ result: { ok: false, folder, error }, images });
  const root = await realpath(folder).catch(() => null);
  if (root === null) return fail('The folder does not exist.');
  if (!(await stat(root)).isDirectory()) return fail(`“${path.basename(folder)}” is not a folder.`);

  const resolved = new Map<string, string>();
  /** Real path of a file of the bundle, or null when it does not exist. */
  const resolve = async (file: string): Promise<string | null> => {
    let real: string;
    try {
      real = await realpath(path.join(root, file));
    } catch (error) {
      if (missing(error)) return null;
      throw new BundleError(`${file} cannot be read.`);
    }
    if (!real.startsWith(root + path.sep)) throw new BundleError(`${file} leads outside the bundle folder.`);
    if (!(await stat(real)).isFile()) throw new BundleError(`${file} is not a file.`);
    resolved.set(file, real);
    return real;
  };
  const unreadable = (file: string) => () => {
    throw new BundleError(`${file} cannot be read.`);
  };
  const result = await loadBundle(folder, {
    text: async (file) => {
      const real = await resolve(file);
      return real === null ? null : readFile(real, 'utf8').catch(unreadable(file));
    },
    head: async (file, bytes) => {
      const real = await resolve(file);
      return real === null ? null : readHead(real, bytes).catch(unreadable(file));
    },
    imageUrl: (file, index) => {
      images[index] = resolved.get(file)!;
      return imageUrl(index);
    },
  });
  return { result, images };
}
