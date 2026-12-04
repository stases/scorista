import { app, BrowserWindow, dialog, ipcMain, Menu, protocol, type IpcMainEvent, type IpcMainInvokeEvent, type MenuItemConstructorOptions } from 'electron';
import { readdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { CHANNELS, type Command } from '../shared/api';
import type { LoadResult } from '../shared/bundle';
import { loadFolder } from './folder';

// The page is served from scorista://app/ and the open bundle's page images from scorista://page/<n>/<index>, so
// the renderer reaches no file on disk except the images of the bundle it was given.
const SCHEME = 'scorista';
const root = path.join(__dirname, '..');
const dist = path.join(root, 'dist');
// Whatever bundle app/sample/ holds at build time; the first folder by name.
const samples = app.isPackaged ? path.join(process.resourcesPath, 'sample') : path.join(root, 'sample');
const recentsFile = () => path.join(app.getPath('userData'), 'recent-bundles.json');
const MAX_RECENTS = 10;
const mac = process.platform === 'darwin';

let win: BrowserWindow | null = null;
let recents: string[] = [];
let generation = 0;
let images: string[] = [];

protocol.registerSchemesAsPrivileged([
  { scheme: SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);

const TYPES: Record<string, string> = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png',
  '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.svg': 'image/svg+xml', '.json': 'application/json',
};

async function file(absolute: string): Promise<Response> {
  try {
    const type = TYPES[path.extname(absolute).toLowerCase()] ?? 'application/octet-stream';
    return new Response(await readFile(absolute), { headers: { 'content-type': type } });
  } catch {
    return new Response('Not found', { status: 404 });
  }
}

function serve(request: Request): Promise<Response> | Response {
  const url = new URL(request.url);
  if (url.host === 'app') {
    const target = path.normalize(path.join(dist, decodeURIComponent(url.pathname)));
    if (!target.startsWith(dist + path.sep)) return new Response('Not found', { status: 404 });
    return file(target);
  }
  const match = url.host === 'page' && /^\/(\d+)\/(\d+)$/.exec(url.pathname);
  if (match && Number(match[1]) === generation && images[Number(match[2])]) return file(images[Number(match[2])]);
  return new Response('Not found', { status: 404 });
}

async function readRecents(): Promise<string[]> {
  try {
    const list: unknown = JSON.parse(await readFile(recentsFile(), 'utf8'));
    return Array.isArray(list) ? list.filter((p): p is string => typeof p === 'string').slice(0, MAX_RECENTS) : [];
  } catch {
    return [];
  }
}

function setRecents(list: string[]) {
  recents = list.slice(0, MAX_RECENTS);
  void writeFile(recentsFile(), JSON.stringify(recents, null, 1)).catch(() => {});
  setMenu();
}

async function load(folder: string): Promise<LoadResult> {
  const next = generation + 1;
  const loaded = await loadFolder(folder, (index) => `${SCHEME}://page/${next}/${index}`);
  if (loaded.result.ok) {
    generation = next;
    images = loaded.images;
  }
  return loaded.result;
}

/** Opens a folder at the user's request: shows it, or says plainly why it cannot. */
async function open(folder: string) {
  const result = await load(folder);
  if (!win || win.isDestroyed()) return;
  if (result.ok) {
    win.webContents.send(CHANNELS.opened, result);
    if (path.dirname(folder) !== samples) setRecents([folder, ...recents.filter((p) => p !== folder)]);
    return;
  }
  await dialog.showMessageBox(win, {
    type: 'warning',
    message: `“${path.basename(folder)}” cannot be opened`,
    detail: result.error,
  });
}

async function initial(): Promise<LoadResult> {
  if (recents[0]) {
    const result = await load(recents[0]);
    if (result.ok) return result;
  }
  const folders = await readdir(samples, { withFileTypes: true }).catch(() => []);
  const first = folders.filter((f) => f.isDirectory()).map((f) => f.name).sort()[0];
  return load(path.join(samples, first ?? ''));
}

async function chooseFolder() {
  if (!win) return;
  const choice = await dialog.showOpenDialog(win, { properties: ['openDirectory'], buttonLabel: 'Open' });
  if (!choice.canceled && choice.filePaths[0]) await open(choice.filePaths[0]);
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
        { type: 'separator' },
        mac ? { role: 'close' } : { role: 'quit' },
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
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function trusted(event: IpcMainEvent | IpcMainInvokeEvent): boolean {
  return !!win && event.sender === win.webContents && event.senderFrame === win.webContents.mainFrame;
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
  void win.loadURL(`${SCHEME}://app/index.html`);
}

app.whenReady().then(async () => {
  protocol.handle(SCHEME, serve);
  recents = await readRecents();
  ipcMain.handle(CHANNELS.initial, (event) => {
    if (!trusted(event)) throw new Error('Untrusted sender');
    return initial();
  });
  ipcMain.on(CHANNELS.open, (event, folder: unknown) => {
    if (trusted(event) && typeof folder === 'string' && folder !== '') void open(folder);
  });
  setMenu();
  createWindow();
  app.on('activate', () => { if (!win) createWindow(); });
});

app.on('window-all-closed', () => { if (!mac) app.quit(); });
