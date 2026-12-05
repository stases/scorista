// What the renderer may ask of its host: the Electron preload script or, in the browser entry, plain HTTP.

import type { LoadResult } from './bundle';
import type { Transport } from './service';

/** Menu commands. The editor's carry their shortcut in the menu, but the window reads the keys itself. */
export const EDIT_COMMANDS = [
  'edit-mode', 'undo', 'redo', 'delete', 'next-flag', 'previous-flag', 'mark-right', 'accept-page', 'export', 'keys',
] as const;
export type Command = 'zoom-in' | 'zoom-out' | 'zoom-actual' | (typeof EDIT_COMMANDS)[number];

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
  /**
   * The editor's service in the Electron app: `useService` sets its address, which the main process accepts only on
   * this computer; `request` sends a route to it. Absent in the browser entry, which uses fetch.
   */
  useService?: (address: string) => Promise<void>;
  request?: Transport;
  /** Asks where to save a file and writes it there; false when the person cancels. */
  saveFile(name: string, text: string): Promise<boolean>;
}

export const CHANNELS = {
  initial: 'bundle:initial',
  choose: 'bundle:choose',
  drop: 'bundle:drop',
  opened: 'bundle:opened',
  command: 'command',
  request: 'service:request',
  service: 'service:address',
  save: 'file:save',
} as const;
