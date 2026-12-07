import {
  app, BrowserWindow, dialog, ipcMain, Menu, protocol, session, shell, type IpcMainEvent, type IpcMainInvokeEvent, type MenuItemConstructorOptions,
} from 'electron';
import { existsSync } from 'node:fs';
import { readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { CHANNELS, type Command, type Mode } from '../shared/api';
import { DEFAULT_SERVICE, type ServiceRequest } from '../shared/service';
import { contentType, EXPORTS, type AboutInfo, type DocumentInfo, type ExportFormat, type ModelInfo, type Reading } from '../shared/flow';
import { dialogName, loopbackBase, serviceFetch } from './service-proxy';
import type { LoadResult } from '../shared/bundle';
import { loadFolder } from './folder';
import { Engine, engineCommand, modelsFolder } from './engine';
import { Host } from './host';
import { Library } from './library';
import { mxl } from './mxl';
import { smokeArgs, smokeSession } from './smoke';
import { bundleOf, readInstall, swapAfterExit, Updates } from './update';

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
const updateLog = () => path.join(app.getPath('userData'), 'logs', 'update.log');
const MAX_RECENTS = 10;
const mac = process.platform === 'darwin';
const smoke = smokeArgs(process.argv);

// Documents, the engine and the readings (the simple flow). The projects live in
// ~/Library/Application Support/Scorista/projects/ on the Mac.
const where = { packaged: app.isPackaged, resources: process.resourcesPath, repo: path.join(root, '..'), env: process.env };
const models = modelsFolder(where);
let library: Library;
let engine: Engine;
let host: Host;
let updates: Updates;
/** Quit to put the new version in place and open it (Restart after an update). */
let reopen = false;
// Updates exist for an app built from a checkout on a Mac (src/main/update.ts); checked at start and every six hours.
const CHECK_EVERY = 6 * 3600 * 1000;

// The CI test of an update from a checkout (packaging/smoke/mac.sh update): check, update, quit and reopen.
const smokeUpdate = process.argv.includes('--smoke-update');

if (!smoke && !smokeUpdate && !app.requestSingleInstanceLock()) app.exit(0);

let win: BrowserWindow | null = null;
let recents: string[] = [];
/** Folder chosen with Open while no window was open; the next window starts with it. */
let pending: string | null = null;
/** Number of the latest load; only its result is shown. */
let latest = 0;
/** The load whose page images are served, and their real paths by page index. */
let shown = { request: 0, images: [] as string[] };
/** Documents to show once the window is there. */
let toShow: string | null = null;
let documents: DocumentInfo[] = [];

protocol.registerSchemesAsPrivileged([
  { scheme: SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);

const TYPES: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm' };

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
  const page = url.host === 'page' && /^\/document\/([\w-]+)\/(\d{4})$/.exec(url.pathname);
  if (page && request.method === 'GET') {
    return host.get(page[1], `/pages/${page[2]}/image`).then(
      (r) => new Response(r.body, { status: r.status, headers: { 'content-type': 'image/png' } }),
      () => new Response('Page unavailable', { status: 404 }),
    );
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

/** Opens a bundle folder at the user's request: shows it, or says plainly why it cannot. */
async function open(folder: string) {
  const result = await load(folder);
  if (result === null) return;
  if (!result.ok) return tell(folder, result.error);
  remember(folder);
  send(CHANNELS.command, 'bundle-viewer');
  send(CHANNELS.opened, result);
}

async function firstSample(): Promise<string | undefined> {
  const entries = await readdir(samples, { withFileTypes: true }).catch(() => []);
  const first = entries.filter((e) => e.isDirectory()).map((e) => e.name).sort()[0];
  return first === undefined ? undefined : path.join(samples, first);
}

/** The bundle folder chosen before the window existed, else the last bundle opened, else the sample. */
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

function send(channel: string, value: unknown) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, value);
}

const command = (name: Command) => () => {
  if (!win) createWindow();
  send(CHANNELS.command, name);
};

// ---- documents ----

/** Files opened in any way (dialog, drop, Dock, Finder's Open With): new documents, the first one shown. */
async function openFiles(paths: string[]) {
  if (!paths.length) return;
  const { documents: made, refused } = await host.open(paths);
  if (made.length) showDocument(made[0].id);
  if (refused.length) send(CHANNELS.flowRefused, refused.map((p) => path.basename(p)));
}

function showDocument(id: string) {
  // Taken by a window that is still loading; sent to one that has loaded.
  toShow = id;
  if (!win) {
    createWindow();
    return;
  }
  send(CHANNELS.command, 'documents');
  send(CHANNELS.flowShow, id);
}

/** Files named on the command line (Open With on Linux and Windows): absolute paths of the kinds the app reads. */
const fileArgs = (argv: string[]) => argv.slice(1).filter((a) => path.isAbsolute(a) && contentType(a) !== undefined);

async function chooseFiles() {
  const options = {
    properties: ['openFile' as const, 'multiSelections' as const],
    filters: [{ name: 'PDF and images', extensions: ['pdf', 'png', 'jpg', 'jpeg', 'tif', 'tiff'] }],
  };
  const choice = await (win ? dialog.showOpenDialog(win, options) : dialog.showOpenDialog(options));
  if (!choice.canceled) await openFiles(choice.filePaths);
}

// Files given by the system before the app is ready, and files of one Dock drop, which arrive one event each.
let arriving: string[] = [];
let arrivingTimer: NodeJS.Timeout | null = null;
function arrive(file: string) {
  arriving.push(file);
  if (arrivingTimer) clearTimeout(arrivingTimer);
  arrivingTimer = setTimeout(() => {
    arrivingTimer = null;
    const files = arriving;
    arriving = [];
    if (app.isReady() && host) void openFiles(files);
    else arriving = files;
  }, 150);
}
app.on('open-file', (event, file) => {
  event.preventDefault();
  arrive(file);
});
// Files given to a second launch (Open With on Linux and Windows) come here, also while this one still starts.
app.on('second-instance', (_event, argv) => {
  fileArgs(argv).forEach(arrive);
  if (win) {
    if (win.isMinimized()) win.restore();
    win.focus();
  }
});

/** The engine's own log (requests, jobs, faults), or, before it has written one, what its process printed. */
const engineLog = () => {
  const own = path.join(library.projects, 'logs', 'engine.log');
  return existsSync(own) ? own : engine.logFile;
};

async function readManifest(): Promise<AboutInfo['models']> {
  try {
    const m = JSON.parse(await readFile(path.join(models, 'manifest.json'), 'utf8'));
    const model = (x: { name?: unknown; version?: unknown }): ModelInfo => ({ name: String(x.name), version: String(x.version) });
    return { layout: model(m.layout), reader: model(m.reader) };
  } catch {
    return null;
  }
}

/** Writes a file where the person chooses; false when they cancel. A file there is replaced only by a complete one. */
async function saveAs(name: string, extension: string, label: string, data: Buffer): Promise<boolean> {
  const options = { defaultPath: dialogName(`${name}.${extension}`), filters: [{ name: label, extensions: [extension] }] };
  const choice = await (win ? dialog.showSaveDialog(win, options) : dialog.showSaveDialog(options));
  if (choice.canceled || !choice.filePath) return false;
  const temporary = path.join(path.dirname(choice.filePath), `.${path.basename(choice.filePath)}.${process.pid}.tmp`);
  try {
    await writeFile(temporary, data);
    await rename(temporary, choice.filePath);
  } catch (error) {
    await rm(temporary, { force: true });
    throw error;
  }
  return true;
}

/** The engraved pages as one PDF, printed by a hidden window from Verovio's SVG pages. */
async function pdfOf(pages: string[]): Promise<Buffer> {
  const page = new BrowserWindow({ show: false, webPreferences: { sandbox: true, javascript: false } });
  try {
    const html = `<!doctype html><meta charset="utf-8"><style>@page{size:A4;margin:12mm}body{margin:0}
      div{page-break-after:always;break-after:page}div:last-child{page-break-after:auto}svg{width:100%;height:auto;display:block}</style>
      ${pages.map((svg) => `<div>${svg}</div>`).join('')}`;
    await page.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
    return await page.webContents.printToPDF({ pageSize: 'A4', printBackground: false });
  } finally {
    page.destroy();
  }
}

async function exportDocument(id: string, format: ExportFormat, data: unknown): Promise<{ ok: boolean; error?: string }> {
  const doc = documents.find((d) => d.id === id) ?? (await library.get(id));
  const kind = EXPORTS.find((e) => e.format === format);
  if (!doc || !kind) return { ok: false, error: 'The export could not be made.' };
  try {
    let bytes: Buffer;
    if (format === 'mxl') bytes = mxl(await host.musicxml(id));
    else if (format === 'musicxml') bytes = await host.musicxml(id);
    else if (format === 'midi' && typeof data === 'string') bytes = Buffer.from(data, 'base64');
    else if (format === 'pdf' && Array.isArray(data) && data.every((p) => typeof p === 'string')) bytes = await pdfOf(data);
    else return { ok: false, error: 'The export could not be made.' };
    return { ok: await saveAs(doc.name, kind.extension, kind.label, bytes) };
  } catch (error) {
    console.error('export failed:', error);
    return { ok: false, error: 'The export could not be made.' };
  }
}

function setMenu() {
  const recentItems: MenuItemConstructorOptions[] = documents.length
    ? documents.slice(0, MAX_RECENTS).map((d) => ({ label: d.name, click: () => showDocument(d.id) }))
    : [{ label: 'No Documents', enabled: false }];
  const bundleItems: MenuItemConstructorOptions[] = recents.length
    ? [
        ...recents.map((folder) => ({ label: folder, click: () => void open(folder) })),
        { type: 'separator' },
        { label: 'Clear Menu', click: () => setRecents([]) },
      ]
    : [{ label: 'Clear Menu', enabled: false }];
  const template: MenuItemConstructorOptions[] = [
    ...(mac ? [{
      label: app.name,
      submenu: [
        { label: `About ${app.name}`, click: command('about') },
        { label: 'Check for Updates…', click: command('updates') },
        { type: 'separator' }, { role: 'services' }, { type: 'separator' }, { role: 'hide' }, { role: 'hideOthers' },
        { role: 'unhide' }, { type: 'separator' }, { role: 'quit' },
      ],
    } as MenuItemConstructorOptions] : []),
    {
      label: 'File',
      submenu: [
        { label: 'Open…', accelerator: 'CmdOrCtrl+O', click: () => void chooseFiles() },
        { label: 'Open Recent', submenu: recentItems },
        { label: 'Documents', accelerator: 'Shift+CmdOrCtrl+D', click: command('documents') },
        { type: 'separator' },
        { label: 'Export…', accelerator: 'CmdOrCtrl+E', click: command('export') },
        { type: 'separator' },
        { label: 'Open Bundle…', click: () => void chooseFolder() },
        { label: 'Open Recent Bundle', submenu: bundleItems },
        { label: 'Open Project', accelerator: 'Shift+CmdOrCtrl+O', click: command('edit-mode') },
        { type: 'separator' },
        mac ? { role: 'close' } : { role: 'quit' },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        // The editor's undo is the service's; elsewhere the fields' own.
        ...(mode === 'edit' || mode === 'review'
          ? [{ label: 'Undo', accelerator: 'CmdOrCtrl+Z', click: command('undo') }, { label: 'Redo', accelerator: 'Shift+CmdOrCtrl+Z', click: command('redo') }]
          : [{ role: 'undo' }, { role: 'redo' }]) as MenuItemConstructorOptions[],
        { type: 'separator' },
        { role: 'cut' },
        { role: 'copy' },
        { role: 'paste' },
        { role: 'selectAll' },
        // The editor's commands, only in the editor. Keys without a modifier are read by the window, so that they never
        // reach a menu while a field has focus.
        ...(mode === 'edit' ? [
          { type: 'separator' },
          { label: 'Delete', click: command('delete') },
          { label: 'Next Flag', click: command('next-flag') },
          { label: 'Previous Flag', click: command('previous-flag') },
          { label: 'Mark Bar Right', click: command('mark-right') },
          { type: 'separator' },
          { label: 'Accept Page', accelerator: 'CmdOrCtrl+Enter', click: command('accept-page') },
        ] : []) as MenuItemConstructorOptions[],
      ],
    },
    {
      label: 'View',
      submenu: [
        { label: 'Notes', accelerator: 'CmdOrCtrl+1', click: command('show-notes') },
        { label: 'Boxes', accelerator: 'CmdOrCtrl+2', click: command('show-boxes') },
        { type: 'separator' },
        { label: 'Zoom In', accelerator: 'CmdOrCtrl+=', click: command('zoom-in') },
        { label: 'Zoom In', accelerator: 'CmdOrCtrl+Plus', click: command('zoom-in'), visible: false, acceleratorWorksWhenHidden: true },
        { label: 'Zoom Out', accelerator: 'CmdOrCtrl+-', click: command('zoom-out') },
        { label: 'Actual Size', accelerator: 'CmdOrCtrl+0', click: command('zoom-actual') },
        { type: 'separator' },
        { label: 'Bundle Viewer', click: command('bundle-viewer') },
        { label: 'Editor', click: command('edit-mode') },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        ...(app.isPackaged ? [] : [{ role: 'toggleDevTools' } as MenuItemConstructorOptions]),
      ],
    },
    { role: 'windowMenu' },
    {
      role: 'help',
      submenu: [
        { label: 'Engine Log', click: () => void shell.openPath(engineLog()) },
        ...(mode === 'edit' ? [{ label: 'Keyboard Shortcuts', accelerator: 'CmdOrCtrl+/', click: command('keys') }] : []),
        ...(mac ? [] : [{ label: 'About Scorista', click: command('about') }]),
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

/** What the window shows: the flow, the bundle viewer or the editor; the menu holds the commands of that one. */
let mode: Mode = 'flow';

/** The service the editor may reach: an address on this computer, set by the window and checked here. */
let serviceBase = DEFAULT_SERVICE;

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
  const current = win;
  // Consume the accelerator before either Chromium or the native menu handles the same key.
  win.webContents.on('before-input-event', (event, input) => {
    if (mode !== 'review' || input.type !== 'keyDown' || input.alt || input.isComposing
      || !(mac ? input.meta && !input.control : input.control && !input.meta)) return;
    const key = input.key.toLowerCase();
    const name = key === 'z' ? (input.shift ? 'redo' : 'undo') : key === 'e' && !input.shift ? 'export' : null;
    if (!name) return;
    event.preventDefault();
    if (!input.isAutoRepeat) command(name)();
  });
  win.once('ready-to-show', () => {
    if (!smoke || smoke.show) current.show();
  });
  win.on('closed', () => { if (win === current) win = null; });
  // The page never navigates; links and dropped files must not replace it.
  win.webContents.on('will-navigate', (event) => event.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  // A crashed window is loaded again; the engine and the readings go on in this process.
  win.webContents.on('render-process-gone', (_event, details) => {
    if (details.reason !== 'clean-exit' && !current.isDestroyed()) void current.reload();
  });
  void win.loadURL(`${APP_ORIGIN}index.html`);
}

function ipc() {
  const handle = (channel: string, fn: (...args: unknown[]) => unknown) => ipcMain.handle(channel, (event, ...args) => {
    if (!trusted(event)) throw new Error('Untrusted sender');
    return fn(...args);
  });
  const id = (value: unknown) => {
    if (typeof value !== 'string') throw new Error('Not a document');
    library.folder(value);
    return value;
  };
  handle(CHANNELS.initial, () => initial());
  ipcMain.on(CHANNELS.choose, (event) => {
    if (trusted(event)) void chooseFolder();
  });
  ipcMain.on(CHANNELS.drop, (event, folder: unknown) => {
    if (trusted(event) && typeof folder === 'string' && folder !== '') void open(folder);
  });
  handle(CHANNELS.service, (address) => {
    if (typeof address !== 'string') throw new Error('Not an address');
    serviceBase = loopbackBase(address);
  });
  handle(CHANNELS.request, (request) => serviceFetch(serviceBase, request as ServiceRequest));
  handle(CHANNELS.save, async (name, text) => {
    if (typeof name !== 'string' || typeof text !== 'string') throw new Error('Nothing to save');
    const options = { defaultPath: dialogName(name), filters: [{ name: 'MusicXML', extensions: ['musicxml', 'xml'] }] };
    const choice = await (win ? dialog.showSaveDialog(win, options) : dialog.showSaveDialog(options));
    if (choice.canceled || !choice.filePath) return false;
    await writeFile(choice.filePath, text, 'utf8');
    return true;
  });

  handle(CHANNELS.flowState, async () => {
    const shown = toShow;
    toShow = null;
    return { documents: await host.list(), readings: host.currentReadings(), engine: engine.state, show: shown };
  });
  ipcMain.on(CHANNELS.mode, (event, value: unknown) => {
    if (!trusted(event) || (value !== 'flow' && value !== 'view' && value !== 'edit' && value !== 'review') || value === mode) return;
    mode = value;
    setMenu();
  });
  ipcMain.on(CHANNELS.flowOpen, (event) => {
    if (trusted(event)) void chooseFiles();
  });
  ipcMain.on(CHANNELS.flowDrop, (event, paths: unknown) => {
    if (trusted(event) && Array.isArray(paths)) void openFiles(paths.filter((p): p is string => typeof p === 'string' && p !== ''));
  });
  handle(CHANNELS.flowGet, (doc, route) => {
    if (typeof route !== 'string' || !route.startsWith('/')) throw new Error('Not a route');
    return host.get(id(doc), route);
  });
  handle(CHANNELS.flowEditor, (doc, method, route, body) => host.editor(id(doc), method, route, body));
  handle(CHANNELS.flowStop, (doc) => host.stop(id(doc)));
  handle(CHANNELS.flowRename, (doc, name) => host.rename(id(doc), String(name)));
  handle(CHANNELS.flowRemove, (doc) => host.remove(id(doc)));
  handle(CHANNELS.flowExport, (doc, format, data) => exportDocument(id(doc), format as ExportFormat, data));
  handle(CHANNELS.flowAbout, async (): Promise<AboutInfo> => ({ version: app.getVersion(), models: await readManifest() }));
  handle(CHANNELS.flowLog, () => shell.openPath(engineLog()));
  handle(CHANNELS.flowRestart, () => engine.restart().catch(() => {}));

  handle(CHANNELS.updateStatus, () => updates.status);
  handle(CHANNELS.updateCheck, () => updates.check());
  handle(CHANNELS.updateRun, () => updates.update());
  ipcMain.on(CHANNELS.updateRestart, (event) => {
    if (!trusted(event) || updates.status.state !== 'ready') return;
    reopen = true;
    app.quit();
  });
  ipcMain.on(CHANNELS.updateLog, (event) => {
    if (trusted(event)) void shell.openPath(updateLog());
  });
}

app.whenReady().then(async () => {
  protocol.handle(SCHEME, serve);
  // The windows reach nothing on the network: only the app's own pages, the page images it hands them, and data the
  // window made itself. (The main process talks to the engine on 127.0.0.1 only; it has no crash reporter or
  // spell-check dictionary to download; an app built from a checkout runs git fetch and pull in that checkout, to its
  // own remote, and nothing else.)
  // Chromium's spell checker would download its dictionaries (measured on Linux: redirector.gvt1.com at start).
  session.defaultSession.setSpellCheckerEnabled(false);
  if (!mac) session.defaultSession.setSpellCheckerLanguages([]);
  session.defaultSession.webRequest.onBeforeRequest((details, callback) => {
    const allowed = /^(scorista|blob|data|devtools):/.test(details.url);
    if (!allowed) console.error(`blocked request: ${details.url.slice(0, 200)}`);
    callback({ cancel: !allowed });
  });
  const data = app.getPath('userData');
  library = new Library(data);
  const bundle = mac && app.isPackaged ? bundleOf(app.getPath('exe')) : null;
  updates = new Updates(app.isPackaged ? readInstall(process.resourcesPath) : null, bundle, updateLog(),
    (status) => send(CHANNELS.updateChanged, status));
  engine = new Engine((token) => engineCommand(where, { projects: library.projects, models }, token, process.pid),
    path.join(data, 'logs', 'engine-process.log'));
  host = new Host(library, engine, {
    documents: (list) => {
      documents = list;
      setMenu();
      send(CHANNELS.flowDocuments, list);
    },
    reading: (reading: Reading) => send(CHANNELS.flowReading, reading),
  });
  engine.on('state', (state) => send(CHANNELS.flowEngine, state));
  void engine.start().catch(() => {});
  documents = await library.list();
  recents = await readRecents();
  ipc();
  setMenu();
  if (smokeUpdate) {
    await updates.check();
    console.log(JSON.stringify(updates.status));
    if (updates.status.state === 'idle' && updates.status.check?.state === 'available') await updates.update();
    const done = updates.status;
    console.log(JSON.stringify(done.state === 'failed' ? { ...done, log: done.log.slice(-30) } : done));
    if (done.state !== 'ready') {
      await engine.stop();
      app.exit(1);
      return;
    }
    reopen = true;
    app.quit();
    return;
  }
  if (smoke) {
    const code = await smokeSession(smoke, {
      host, engine, createWindow, showDocument,
      capture: async () => (await win!.webContents.capturePage()).toPNG(),
      previewReady: async () => !!win && !win.webContents.isLoading()
        && await win.webContents.executeJavaScript('!!document.querySelector(".score svg")') === true,
    });
    await engine.stop();
    app.exit(code);
    return;
  }
  createWindow();
  if (updates.status.state !== 'off') {
    setTimeout(() => void updates.check(true), 10_000);
    setInterval(() => void updates.check(true), CHECK_EVERY);
  }
  // Files given at launch: by the system before ready (macOS), or as arguments (Open With on other systems).
  const given = [...arriving, ...fileArgs(process.argv)];
  arriving = [];
  void openFiles(given);
  app.on('activate', () => { if (!win) createWindow(); });
});

app.on('window-all-closed', () => { if (!mac && !smoke) app.quit(); });

// The engine stops with the app: on quit it is asked to stop and given a few seconds; on any exit it is killed. When
// the app itself is killed, the engine notices that its parent is gone and exits.
let quitting = false;
app.on('before-quit', (event) => {
  if (quitting || !engine) return;
  quitting = true;
  event.preventDefault();
  void engine.stop().finally(() => app.quit());
});
// A prepared update takes the installed app's place once this one has exited: opened again after Restart, else at the
// next start.
app.on('will-quit', () => {
  const staged = updates?.staged;
  const bundle = mac && app.isPackaged ? bundleOf(app.getPath('exe')) : null;
  if (staged && bundle) swapAfterExit(process.pid, staged, bundle, reopen);
});
process.on('exit', () => engine?.killNow());
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP'] as const) {
  process.on(signal, () => {
    engine?.killNow();
    process.exit(128);
  });
}
