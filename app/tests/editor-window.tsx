// Browser fixture for the preview and frame. Menu events enter through the same subscription as the preload.
import { createRoot } from 'react-dom/client';
import type { Command, FlowApi, ScoristaApi } from '../src/shared/api';
import type { Reading } from '../src/shared/flow';
import type { CommandRequest, Settings } from '../src/shared/editor';
import { DocumentView } from '../src/renderer/flow/DocumentView';
import '../src/renderer/styles.css';
import { sampleView, structureClient } from './editor-standin';

const params = new URLSearchParams(location.search);
const fixture = structuredClone(sampleView);
if (params.has('nine')) {
  const full = fixture.systems[0];
  for (let i=full.staves.length; i<18; i++) {
    const staff = 'st'+(i+1), id = 'p'+i;
    fixture.parts.push({ id,name:null,staves:1,anchor:{ page:full.page,staff } });
    full.staves.push({ ...full.staves[0],staff_id:staff,part:id,label:null,box:[80,i*12,400,i*12+6] });
  }
  const short = fixture.systems.find((s) => s.page === fixture.questions[2].page)!;
  short.staves = full.staves.slice(0,9);
  fixture.questions = [{ ...fixture.questions[2],staves:short.staves.map((s) => s.staff_id) }];
}
if (params.has('auto')) fixture.settings = { instrument_rows: 'auto' };
const notices = params.has('notices') ? [
  { kind: 'transposition', text: 'Clarinet in A: written pitch is shown; it sounds a minor third lower.', marks: [] },
  { kind: 'parts', text: 'Two staves may be one part. Check the instruments.', marks: [] },
] : undefined;
const { client, writes, lookups, history } = structureClient(fixture, undefined, !params.has('notes'), notices);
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
if (params.has('later-full')) pages.reverse();
const flow = {
  export: async (_id,format) => { Object.assign(window,{ exported:format }); return { ok:true }; },
  get: async (_id, route) => route === '/project' ? reply({ pages }) : route.endsWith('/layout') ?
    reply({ systems: [], text_blocks: [], cells: [] }) : route.endsWith('/flags') ? reply({ flags: [] }) : reply({}, 404),
  editor: async (_id, _method, route, body) => {
    switch (route) {
      case '/editor/export-summary': return reply(await client.exportSummary());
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
      case '/editor/commands':
        if (params.has('refuse-once')) { params.delete('refuse-once'); return reply({ error:'Could not write changes.' },500); }
        if (params.has('refuse-break') && (body as CommandRequest).ops.some((op) => op.op === 'structure.break'))
          return reply({ error:'This staff cannot start a system.' },422);
        return reply(await client.command(body as Parameters<typeof client.command>[0]));
      case '/editor/redo': return reply(await client.redo((body as { base_revision: number }).base_revision));
      case '/editor/undo': return reply(await client.undo((body as { base_revision: number }).base_revision));
      default: throw new Error(route);
    }
  },
} as FlowApi;
const reading = params.has('reading') ? { state: 'reading', before: 0, done: 1, total: 3, errors: [] } as unknown as Reading : null;
createRoot(document.getElementById('root')!).render(<div className="sv flow t-light"><DocumentView api={api} flow={flow}
  doc={{ id: 'd123456', name: 'Symphony', sources: [], created: '', pages: 3 }} reading={reading} engine={{ state: 'ready' }}
  othersReading={false} inset={false} dark={false} onTheme={() => {}} onBack={() => {}} banner={null} /></div>);
