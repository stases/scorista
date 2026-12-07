import { contextBridge, ipcRenderer, webUtils, type IpcRendererEvent } from 'electron';
import { CHANNELS, type Command, type ScoristaApi } from '../shared/api';
import type { LoadResult } from '../shared/bundle';
import type { DocumentInfo, EngineState, Reading } from '../shared/flow';
import type { UpdateStatus } from '../shared/update';

function subscribe<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_event: IpcRendererEvent, value: T) => listener(value);
  ipcRenderer.on(channel, handler);
  return () => {
    ipcRenderer.off(channel, handler);
  };
}

const api: ScoristaApi = {
  platform: process.platform,
  initial: () => ipcRenderer.invoke(CHANNELS.initial),
  openBundle: () => ipcRenderer.send(CHANNELS.choose),
  // The path comes from the dropped file itself, so page code cannot name a folder of its own choosing.
  openDroppedFolder: (file) => {
    const path = webUtils.getPathForFile(file);
    if (path) ipcRenderer.send(CHANNELS.drop, path);
  },
  onBundle: (listener) => subscribe<LoadResult>(CHANNELS.opened, listener),
  onCommand: (listener) => subscribe<Command>(CHANNELS.command, listener),
  // The window has no network access of its own; the main process makes the service's requests.
  useService: (address) => ipcRenderer.invoke(CHANNELS.service, address),
  request: (request) => ipcRenderer.invoke(CHANNELS.request, request),
  saveFile: (name, text) => ipcRenderer.invoke(CHANNELS.save, name, text),
  setMode: (mode) => ipcRenderer.send(CHANNELS.mode, mode),
  flow: {
    state: () => ipcRenderer.invoke(CHANNELS.flowState),
    open: () => ipcRenderer.send(CHANNELS.flowOpen),
    // The paths come from the dropped files themselves, so page code cannot name files of its own choosing.
    drop: (files) => {
      if (!Array.isArray(files)) return;
      const paths = files.filter((f) => f instanceof File).map((f) => webUtils.getPathForFile(f)).filter(Boolean);
      if (paths.length) ipcRenderer.send(CHANNELS.flowDrop, paths);
    },
    get: (document, route) => ipcRenderer.invoke(CHANNELS.flowGet, document, route),
    editor: (document, method, route, body) => ipcRenderer.invoke(CHANNELS.flowEditor, document, method, route, body),
    stop: (document) => ipcRenderer.invoke(CHANNELS.flowStop, document),
    rename: (document, name) => ipcRenderer.invoke(CHANNELS.flowRename, document, name),
    remove: (document) => ipcRenderer.invoke(CHANNELS.flowRemove, document),
    export: (document, format, data) => ipcRenderer.invoke(CHANNELS.flowExport, document, format, data),
    about: () => ipcRenderer.invoke(CHANNELS.flowAbout),
    showLog: () => ipcRenderer.invoke(CHANNELS.flowLog),
    restartEngine: () => ipcRenderer.invoke(CHANNELS.flowRestart),
    onDocuments: (listener) => subscribe<DocumentInfo[]>(CHANNELS.flowDocuments, listener),
    onReading: (listener) => subscribe<Reading>(CHANNELS.flowReading, listener),
    onEngine: (listener) => subscribe<EngineState>(CHANNELS.flowEngine, listener),
    onShow: (listener) => subscribe<string>(CHANNELS.flowShow, listener),
    onRefused: (listener) => subscribe<string[]>(CHANNELS.flowRefused, listener),
  },
  updates: {
    status: () => ipcRenderer.invoke(CHANNELS.updateStatus),
    check: () => ipcRenderer.invoke(CHANNELS.updateCheck),
    update: () => ipcRenderer.invoke(CHANNELS.updateRun),
    restart: () => ipcRenderer.send(CHANNELS.updateRestart),
    showLog: () => ipcRenderer.send(CHANNELS.updateLog),
    onStatus: (listener) => subscribe<UpdateStatus>(CHANNELS.updateChanged, listener),
  },
};

contextBridge.exposeInMainWorld('scorista', api);
