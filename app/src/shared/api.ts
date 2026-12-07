// What the renderer may ask of its host: the Electron preload script or, in the browser entry, plain HTTP.

import type { LoadResult } from './bundle';
import type { AboutInfo, DocumentInfo, EngineState, ExportFormat, Reading } from './flow';
import type { ServiceRequest, ServiceResponse, Transport } from './service';
import type { UpdatesApi } from './update';

/** Menu commands. The editor's carry their shortcut in the menu, but the window reads the keys itself. */
export const EDIT_COMMANDS = [
  'edit-mode', 'undo', 'redo', 'delete', 'next-flag', 'previous-flag', 'mark-right', 'accept-page', 'export', 'keys',
] as const;
export type Command = 'zoom-in' | 'zoom-out' | 'zoom-actual' | 'documents' | 'bundle-viewer' | 'about' | 'updates' | 'show-notes' | 'show-boxes'
  | (typeof EDIT_COMMANDS)[number];

/** What the window starts from: the documents, the readings, the engine, and a document to show. */
export interface FlowState {
  documents: DocumentInfo[];
  readings: Reading[];
  engine: EngineState;
  show: string | null;
}

/** The simple flow's host: documents, their readings and the engine, all in the main process. */
export interface FlowApi {
  state(): Promise<FlowState>;
  /** Shows the open dialog; new documents arrive through onDocuments and onShow. */
  open(): void;
  /** Files dropped on the window. */
  drop(files: File[]): void;
  /** A GET of the calls of docs/editor/service.md on a document's project. */
  get(document: string, route: string): Promise<ServiceResponse>;
  /** The correcting editor, in the Electron host. The browser preview host has no editor. */
  editor?(document: string, method: ServiceRequest['method'], route: string, body?: unknown): Promise<ServiceResponse>;
  stop(document: string): Promise<void>;
  rename(document: string, name: string): Promise<void>;
  remove(document: string): Promise<void>;
  /** Asks where to save and writes the export; MIDI comes as base64, the PDF as engraved SVG pages. */
  export(document: string, format: ExportFormat, data?: string | string[]): Promise<{ ok: boolean; error?: string }>;
  about(): Promise<AboutInfo>;
  showLog(): Promise<void>;
  restartEngine(): Promise<void>;
  onDocuments(listener: (list: DocumentInfo[]) => void): () => void;
  onReading(listener: (reading: Reading) => void): () => void;
  onEngine(listener: (state: EngineState) => void): () => void;
  /** A document to show (opened from the menu, the Dock, or just made). */
  onShow(listener: (document: string) => void): () => void;
  /** Files of kinds the app does not read. */
  onRefused(listener: (files: string[]) => void): () => void;
}

export type Mode = 'flow' | 'view' | 'edit' | 'review';

export interface ScoristaApi {
  /** Tells the host what the window shows, so that the menu holds its commands; absent in the browser entry. */
  setMode?: (mode: Mode) => void;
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
  /** The simple flow; absent in the browser entry without a host. */
  flow?: FlowApi;
  /** Check for Updates (src/main/update.ts); absent in the browser entry. */
  updates?: UpdatesApi;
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
  mode: 'app:mode',
  flowState: 'flow:state',
  flowOpen: 'flow:open',
  flowDrop: 'flow:drop',
  flowGet: 'flow:get',
  flowEditor: 'flow:editor',
  flowStop: 'flow:stop',
  flowRename: 'flow:rename',
  flowRemove: 'flow:remove',
  flowExport: 'flow:export',
  flowAbout: 'flow:about',
  flowLog: 'flow:log',
  flowRestart: 'flow:restart',
  flowDocuments: 'flow:documents',
  flowReading: 'flow:reading',
  flowEngine: 'flow:engine',
  flowShow: 'flow:show',
  flowRefused: 'flow:refused',
  updateStatus: 'update:status',
  updateCheck: 'update:check',
  updateRun: 'update:run',
  updateRestart: 'update:restart',
  updateLog: 'update:log',
  updateChanged: 'update:changed',
} as const;
