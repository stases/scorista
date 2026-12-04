// Reads a bundle from a folder on disk. Kept free of Electron so that the tests can run it.

import { access, readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import { loadBundle, type LoadResult } from '../shared/bundle';

export interface FolderLoad {
  result: LoadResult;
  /** Absolute paths of the page images, by page index, for the image protocol to serve. */
  images: string[];
}

export async function loadFolder(folder: string, imageUrl: (pageIndex: number) => string): Promise<FolderLoad> {
  const images: string[] = [];
  const info = await stat(folder).catch(() => null);
  if (!info) return { result: { ok: false, folder, error: 'The folder does not exist.' }, images };
  if (!info.isDirectory()) return { result: { ok: false, folder, error: `“${path.basename(folder)}” is not a folder.` }, images };
  const result = await loadBundle(folder, {
    text: (file) => readFile(path.join(folder, file), 'utf8').catch(() => null),
    exists: (file) => access(path.join(folder, file)).then(() => true, () => false),
    imageUrl: (file, index) => {
      images[index] = path.join(folder, file);
      return imageUrl(index);
    },
  });
  return { result, images };
}
