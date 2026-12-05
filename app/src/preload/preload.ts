import { contextBridge, ipcRenderer, webUtils, type IpcRendererEvent } from 'electron';
import { CHANNELS, type Command, type ScoristaApi } from '../shared/api';
import type { LoadResult } from '../shared/bundle';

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
};

contextBridge.exposeInMainWorld('scorista', api);
