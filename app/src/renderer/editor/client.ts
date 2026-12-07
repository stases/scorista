import type { FlowApi } from '../../shared/api';
import { EditorError, type DocumentModel, type EditorClient, type ExportSummary, type StructureView } from '../../shared/editor';
import type { ServiceRequest } from '../../shared/service';
import { shownDocument, shownStructure, shownSummary } from './names';

export function makeEditorClient(flow: Pick<FlowApi, 'editor'>, document: string): EditorClient {
  async function call<T>(method: ServiceRequest['method'], route: string, body?: unknown): Promise<T> {
    if (!flow.editor) throw new Error('The editor needs the desktop app.');
    const response = await flow.editor(document, method, '/editor/' + route, body);
    const text = new TextDecoder().decode(response.body);
    if (response.status < 200 || response.status >= 300) {
      let detail;
      try { detail = JSON.parse(text); } catch { /* A non-JSON refusal still has a status. */ }
      throw new EditorError(detail?.error ?? `The engine answered ${response.status}.`, response.status, detail?.revision);
    }
    return JSON.parse(text || '{}') as T;
  }
  const step = (route: 'undo' | 'redo', revision: number) =>
    call<Awaited<ReturnType<EditorClient['undo']>>>('POST', route, { request: crypto.randomUUID(), base_revision: revision });
  return {
    document: () => call<DocumentModel>('GET', 'document').then(shownDocument),
    bar: (part, bar, context, original) => call('GET', `bar?part=${encodeURIComponent(part)}&bar=${bar}&context=${context}${original === undefined ? '' : `&original=${original}`}`),
    play: (part, first, last) => call('GET', `play?part=${encodeURIComponent(part)}&first=${first}&last=${last}`),
    command: (request) => call('POST', 'commands', request),
    undo: (revision) => step('undo', revision),
    redo: (revision) => step('redo', revision),
    structure: () => call<StructureView>('GET', 'structure').then(shownStructure),
    match: (page, block) => call('POST', 'structure/match', { page, block }),
    settings: (settings, base_revision) => call('PUT', 'settings', { settings, base_revision }),
    cursor: async (cursor) => { await call('PUT', 'cursor', cursor); },
    exportSummary: () => call<ExportSummary>('GET', 'export-summary').then(shownSummary),
  };
}
