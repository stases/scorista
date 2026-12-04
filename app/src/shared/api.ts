// What the renderer may ask of its host: the Electron preload script or, in the browser entry, plain HTTP.

import type { LoadResult } from './bundle';

export type Command = 'zoom-in' | 'zoom-out' | 'zoom-actual';

export interface ScoristaApi {
  /** `darwin`, `linux`, `win32`, or `web` for the browser entry. */
  platform: string;
  /** The bundle to show at start: the last one opened, or the bundled sample. */
  initial(): Promise<LoadResult>;
  /** Asks the host to open a bundle folder; the result arrives through onBundle, an error as a native message. */
  openFolder(path: string): void;
  /** Folder path of a file or folder dropped on the window, or null where there is none. */
  pathForFile(file: File): string | null;
  /** Bundles opened from the menu or by a drop. Returns the function that unsubscribes. */
  onBundle(listener: (result: LoadResult) => void): () => void;
  /** Menu commands. Returns the function that unsubscribes. */
  onCommand(listener: (command: Command) => void): () => void;
}

export const CHANNELS = {
  initial: 'bundle:initial',
  open: 'bundle:open',
  opened: 'bundle:opened',
  command: 'command',
} as const;
