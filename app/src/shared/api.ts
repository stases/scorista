// What the renderer may ask of its host: the Electron preload script or, in the browser entry, plain HTTP.

import type { LoadResult } from './bundle';

export type Command = 'zoom-in' | 'zoom-out' | 'zoom-actual';

export interface ScoristaApi {
  /** `darwin`, `linux`, `win32`, or `web` for the browser entry. */
  platform: string;
  /**
   * The bundle to show at start: the last one opened, or the bundled sample. Null when there is neither, or when a
   * later open has already been delivered through onBundle.
   */
  initial(): Promise<LoadResult | null>;
  /** Shows the folder picker; absent where there is none. The result arrives through onBundle. */
  openBundle?: () => void;
  /** Opens a folder dropped on the window; the result arrives through onBundle, an error as a native message. */
  openDroppedFolder(file: File): void;
  /** Bundles opened from the menu, the picker or by a drop. Returns the function that unsubscribes. */
  onBundle(listener: (result: LoadResult) => void): () => void;
  /** Menu commands. Returns the function that unsubscribes. */
  onCommand(listener: (command: Command) => void): () => void;
}

export const CHANNELS = {
  initial: 'bundle:initial',
  choose: 'bundle:choose',
  drop: 'bundle:drop',
  opened: 'bundle:opened',
  command: 'command',
} as const;
