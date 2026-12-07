// Browser fixture for the preview and frame. Menu events enter through the same subscription as the preload.
import { createRoot } from 'react-dom/client';
import type { Command, FlowApi, ScoristaApi } from '../src/shared/api';
import type { Reading } from '../src/shared/flow';
import type { Settings } from '../src/shared/editor';
import { DocumentView } from '../src/renderer/flow/DocumentView';
import '../src/renderer/styles.css';
import { structureClient } from './editor-standin';

const params = new URLSearchParams(location.search);
const { client, writes, lookups, history } = structureClient(undefined, undefined, !params.has('notes'));
Object.assign(window, { writes, lookups, historyCalls: history });
const api = {
  platform: 'linux',
  onCommand(listener: (c: Command) => void) {
    const on = (event: Event) => listener((event as CustomEvent<Command>).detail);
    window.addEventListener('test-menu', on);
    return () => window.removeEventListener('test-menu', on);
  },
} as ScoristaApi;
const reply = (data: unknown, status = 200) =>
  ({ type: 'application/json', status, body: new TextEncoder().encode(JSON.stringify(data)).buffer });
const pages = ['0001', '0002', '0003'].map((id) => ({ id, page: id, width: 420, height: 300, state: 'read' }));
const flow = {
  get: async (_id, route) => route === '/project' ? reply({ pages }) : route.endsWith('/layout') ?
    reply({ systems: [], text_blocks: [], cells: [] }) : route.endsWith('/flags') ? reply({ flags: [] }) : reply({}, 404),
  editor: async (_id, _method, route, body) => {
    switch (route) {
      case '/editor/document': return reply(await client.document());
      case '/editor/structure': return reply(await client.structure());
      case '/editor/structure/match': {
        const { page, block } = body as { page: string; block: string };
        return reply(await client.match(page, block));
      }
      case '/editor/settings': {
        const { settings, base_revision } = body as { settings: Settings; base_revision: number };
        return reply(await client.settings(settings, base_revision));
      }
      case '/editor/commands': return reply(await client.command(body as Parameters<typeof client.command>[0]));
      case '/editor/undo': return reply(await client.undo((body as { base_revision: number }).base_revision));
      default: throw new Error(route);
    }
  },
} as FlowApi;
const reading = params.has('reading') ? { state: 'reading', before: 0, done: 1, total: 3, errors: [] } as unknown as Reading : null;
createRoot(document.getElementById('root')!).render(<div className="sv flow t-light"><DocumentView api={api} flow={flow}
  doc={{ id: 'd123456', name: 'Symphony', sources: [], created: '', pages: 3 }} reading={reading} engine={{ state: 'ready' }}
  othersReading={false} inset={false} dark={false} onTheme={() => {}} onBack={() => {}} banner={null} /></div>);
