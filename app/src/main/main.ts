import { app, BrowserWindow, dialog, ipcMain, Menu, protocol, type IpcMainEvent, type IpcMainInvokeEvent, type MenuItemConstructorOptions } from 'electron';
import { readdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { CHANNELS, type Command } from '../shared/api';
import type { ServiceRequest, ServiceResponse } from '../shared/service';
import type { LoadResult } from '../shared/bundle';
import { loadFolder } from './folder';

// The page is served from scorista://app/ and the open bundle's page images from scorista://page/<n>/<index>, so
// the renderer reaches no file on disk except the checked images of the bundle it was given. One window is the
// supported case.
const SCHEME = 'scorista';
const APP_ORIGIN = `${SCHEME}://app/`;
const root = path.join(__dirname, '..');
const dist = path.join(root, 'dist');
// Whatever bundles app/sample/ holds at build time; the app starts with the first folder by name.
const samples = app.isPackaged ? path.join(process.resourcesPath, 'sample') : path.join(root, 'sample');
const recentsFile = () => path.join(app.getPath('userData'), 'recent-bundles.json');
const MAX_RECENTS = 10;
const mac = process.platform === 'darwin';

let win: BrowserWindow | null = null;
let recents: string[] = [];
/** Folder chosen with Open while no window was open; the next window starts with it. */
let pending: string | null = null;
/** Number of the latest load; only its result is shown. */
let latest = 0;
/** The load whose page images are served, and their real paths by page index. */
let shown = { request: 0, images: [] as string[] };

protocol.registerSchemesAsPrivileged([
  { scheme: SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);

const TYPES: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };

async function file(absolute: string, type: string): Promise<Response> {
  try {
    return new Response(await readFile(absolute), { headers: { 'content-type': type } });
  } catch {
    return new Response('Not found', { status: 404 });
  }
}

function serve(request: Request): Promise<Response> | Response {
  const url = new URL(request.url);
  if (url.host === 'app') {
    let pathname: string;
    try {
      pathname = decodeURIComponent(url.pathname);
    } catch {
      return new Response('Bad request', { status: 400 });
    }
    const target = path.normalize(path.join(dist, pathname));
    const type = TYPES[path.extname(target)];
    if (!target.startsWith(dist + path.sep) || !type) return new Response('Not found', { status: 404 });
    return file(target, type);
  }
  const match = url.host === 'page' && /^\/(\d+)\/(\d+)$/.exec(url.pathname);
  const image = match && Number(match[1]) === shown.request ? shown.images[Number(match[2])] : undefined;
  return image ? file(image, 'image/png') : new Response('Not found', { status: 404 });
}

async function readRecents(): Promise<string[]> {
  try {
    const list: unknown = JSON.parse(await readFile(recentsFile(), 'utf8'));
    return Array.isArray(list) ? list.filter((p): p is string => typeof p === 'string').slice(0, MAX_RECENTS) : [];
  } catch {
    return [];
  }
}

let writing = Promise.resolve();

function setRecents(list: string[]) {
  recents = list.slice(0, MAX_RECENTS);
  // One write after another, each to a temporary file that then replaces the list, so the list is never half written.
  const text = JSON.stringify(recents, null, 1);
  writing = writing.then(async () => {
    const temporary = `${recentsFile()}.tmp`;
    await writeFile(temporary, text);
    await rename(temporary, recentsFile());
  }).catch(() => {});
  setMenu();
}

/**
 * Loads a folder. The request number is taken before any file is read, and the result is kept, together with its
 * image table, only if no later load has started meanwhile; otherwise the result is null.
 */
async function load(folder: string): Promise<LoadResult | null> {
  const request = ++latest;
  const loaded = await loadFolder(folder, (index) => `${SCHEME}://page/${request}/${index}`).catch(
    (error: unknown): Awaited<ReturnType<typeof loadFolder>> => ({
      result: { ok: false, folder, error: error instanceof Error ? error.message : 'The folder cannot be read.' },
      images: [],
    }),
  );
  if (request !== latest) return null;
  if (loaded.result.ok) shown = { request, images: loaded.images };
  return loaded.result;
}

function remember(folder: string) {
  if (path.dirname(folder) !== samples) setRecents([folder, ...recents.filter((p) => p !== folder)]);
}

async function tell(folder: string, error: string) {
  const options = { type: 'warning' as const, message: `“${path.basename(folder)}” cannot be opened`, detail: error };
  await (win ? dialog.showMessageBox(win, options) : dialog.showMessageBox(options));
}

/** Opens a folder at the user's request: shows it, or says plainly why it cannot. */
async function open(folder: string) {
  const result = await load(folder);
  if (result === null) return;
  if (!result.ok) return tell(folder, result.error);
  remember(folder);
  if (win && !win.isDestroyed()) win.webContents.send(CHANNELS.opened, result);
}

async function firstSample(): Promise<string | undefined> {
  const entries = await readdir(samples, { withFileTypes: true }).catch(() => []);
  const first = entries.filter((e) => e.isDirectory()).map((e) => e.name).sort()[0];
  return first === undefined ? undefined : path.join(samples, first);
}

/** The folder chosen before the window existed, else the last bundle opened, else the sample. */
async function initial(): Promise<LoadResult | null> {
  const chosen = pending;
  pending = null;
  for (const folder of [chosen, recents[0], await firstSample()]) {
    if (!folder) continue;
    const result = await load(folder);
    // Null: a later open has taken over and is delivered on its own.
    if (result === null) return null;
    if (result.ok) {
      if (folder === chosen) remember(folder);
      return result;
    }
    if (folder === chosen) void tell(folder, result.error);
  }
  return null;
}

async function chooseFolder() {
  const options = { properties: ['openDirectory' as const], buttonLabel: 'Open' };
  const choice = await (win ? dialog.showOpenDialog(win, options) : dialog.showOpenDialog(options));
  const folder = choice.canceled ? undefined : choice.filePaths[0];
  if (!folder) return;
  if (win) return open(folder);
  pending = folder;
  createWindow();
}

const command = (name: Command) => () => win?.webContents.send(CHANNELS.command, name);

function setMenu() {
  const recentItems: MenuItemConstructorOptions[] = recents.length
    ? [
        ...recents.map((folder) => ({ label: folder, click: () => void open(folder) })),
        { type: 'separator' },
        { label: 'Clear Menu', click: () => setRecents([]) },
      ]
    : [{ label: 'Clear Menu', enabled: false }];
  const template: MenuItemConstructorOptions[] = [
    ...(mac ? [{ role: 'appMenu' } as MenuItemConstructorOptions] : []),
    {
      label: 'File',
      submenu: [
        { label: 'Open Bundle…', accelerator: 'CmdOrCtrl+O', click: () => void chooseFolder() },
        { label: 'Open Recent', submenu: recentItems },
        { label: 'Open Project', accelerator: 'Shift+CmdOrCtrl+O', click: command('edit-mode') },
        { type: 'separator' },
        { label: 'Export MusicXML…', accelerator: 'CmdOrCtrl+E', click: command('export') },
        { type: 'separator' },
        mac ? { role: 'close' } : { role: 'quit' },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        { label: 'Undo', accelerator: 'CmdOrCtrl+Z', click: command('undo') },
        { label: 'Redo', accelerator: 'Shift+CmdOrCtrl+Z', click: command('redo') },
        { type: 'separator' },
        { role: 'cut' },
        { role: 'copy' },
        { role: 'paste' },
        { role: 'selectAll' },
        { type: 'separator' },
        // Keys without a modifier are read by the window, so that they never reach a menu while a field has focus.
        { label: 'Delete', click: command('delete') },
        { label: 'Next Flag', click: command('next-flag') },
        { label: 'Previous Flag', click: command('previous-flag') },
        { label: 'Mark Bar Right', click: command('mark-right') },
        { type: 'separator' },
        { label: 'Accept Page', accelerator: 'CmdOrCtrl+Enter', click: command('accept-page') },
      ],
    },
    {
      label: 'View',
      submenu: [
        { label: 'Zoom In', accelerator: 'CmdOrCtrl+=', click: command('zoom-in') },
        { label: 'Zoom In', accelerator: 'CmdOrCtrl+Plus', click: command('zoom-in'), visible: false, acceleratorWorksWhenHidden: true },
        { label: 'Zoom Out', accelerator: 'CmdOrCtrl+-', click: command('zoom-out') },
        { label: 'Actual Size', accelerator: 'CmdOrCtrl+0', click: command('zoom-actual') },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        ...(app.isPackaged ? [] : [{ role: 'toggleDevTools' } as MenuItemConstructorOptions]),
      ],
    },
    { role: 'windowMenu' },
    { role: 'help', submenu: [{ label: 'Keyboard Shortcuts', accelerator: 'CmdOrCtrl+/', click: command('keys') }] },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

/** A request of the editor to its service: plain HTTP to the address the person set, nothing else. */
async function serviceRequest(r: ServiceRequest): Promise<ServiceResponse> {
  const url = new URL(r.url);
  if (!['http:', 'https:'].includes(url.protocol) || !['GET', 'PUT', 'POST'].includes(r.method)) throw new Error('Not a service request');
  const response = await fetch(url, { method: r.method, body: r.body, headers: r.type ? { 'content-type': r.type } : undefined });
  return { status: response.status, type: response.headers.get('content-type') ?? '', body: await response.arrayBuffer() };
}

function trusted(event: IpcMainEvent | IpcMainInvokeEvent): boolean {
  return !!win && event.sender === win.webContents && event.senderFrame === win.webContents.mainFrame
    && !!event.senderFrame?.url.startsWith(APP_ORIGIN);
}

function createWindow() {
  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 900,
    minHeight: 560,
    title: 'Scorista',
    backgroundColor: '#FFFFFF',
    show: false,
    ...(mac ? { titleBarStyle: 'hiddenInset' as const, trafficLightPosition: { x: 16, y: 17 } } : {}),
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  win.once('ready-to-show', () => win?.show());
  win.on('closed', () => { win = null; });
  // The page never navigates; links and dropped files must not replace it.
  win.webContents.on('will-navigate', (event) => event.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  void win.loadURL(`${APP_ORIGIN}index.html`);
}

app.whenReady().then(async () => {
  protocol.handle(SCHEME, serve);
  recents = await readRecents();
  ipcMain.handle(CHANNELS.initial, (event) => {
    if (!trusted(event)) throw new Error('Untrusted sender');
    return initial();
  });
  ipcMain.on(CHANNELS.choose, (event) => {
    if (trusted(event)) void chooseFolder();
  });
  ipcMain.on(CHANNELS.drop, (event, folder: unknown) => {
    if (trusted(event) && typeof folder === 'string' && folder !== '') void open(folder);
  });
  ipcMain.handle(CHANNELS.request, (event, request: ServiceRequest) => {
    if (!trusted(event)) throw new Error('Untrusted sender');
    return serviceRequest(request);
  });
  ipcMain.handle(CHANNELS.save, async (event, name: unknown, text: unknown) => {
    if (!trusted(event) || typeof name !== 'string' || typeof text !== 'string') throw new Error('Untrusted sender');
    const options = { defaultPath: name, filters: [{ name: 'MusicXML', extensions: ['musicxml', 'xml'] }] };
    const choice = await (win ? dialog.showSaveDialog(win, options) : dialog.showSaveDialog(options));
    if (choice.canceled || !choice.filePath) return false;
    await writeFile(choice.filePath, text, 'utf8');
    return true;
  });
  setMenu();
  createWindow();
  app.on('activate', () => { if (!win) createWindow(); });
});

app.on('window-all-closed', () => { if (!mac) app.quit(); });
