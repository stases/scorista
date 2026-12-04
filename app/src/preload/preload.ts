import { contextBridge, ipcRenderer, webUtils, type IpcRendererEvent } from 'electron';
import { CHANNELS, type Command, type ScoristaApi } from '../shared/api';
import type { LoadResult } from '../shared/bundle';

function subscribe<T>(channel: string, listener: (value: T) => void): () => void {
  const handler = (_event: IpcRendererEvent, value: T) => listener(value);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.off(channel, handler);
}

const api: ScoristaApi = {
  platform: process.platform,
  initial: () => ipcRenderer.invoke(CHANNELS.initial),
  openFolder: (path) => ipcRenderer.send(CHANNELS.open, String(path)),
  pathForFile: (file) => webUtils.getPathForFile(file) || null,
  onBundle: (listener) => subscribe<LoadResult>(CHANNELS.opened, listener),
  onCommand: (listener) => subscribe<Command>(CHANNELS.command, listener),
};

contextBridge.exposeInMainWorld('scorista', api);
