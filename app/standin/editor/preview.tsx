import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { NotesPass } from '../../src/renderer/review/NotesPass';
import { StandinEditor, type Fixture } from './client';
import '../../src/renderer/styles.css';

const query = new URLSearchParams(location.search);
const fixture = query.get('fixture') ?? 'trio';
const folder = './fixtures/' + encodeURIComponent(fixture) + '/';
const titles: Record<string, string> = {
  trio: 'String trio',
  'beethoven21-p1': 'Symphony No. 1 in C major',
  beethoven21h: 'Symphony No. 1 · two-page reading',
  'orchestra-smoke': 'Orchestral excerpt',
};
const data: Fixture = await (await fetch(folder + 'reading.json')).json();
if (query.has('part') || query.has('bar'))
  data.doc.cursor = {
    part: query.get('part') ?? data.doc.parts[0].id,
    bar: Number(query.get('bar') ?? 0),
    order: 'part',
  };
// Optional engine extras for the window tests: a two-step rhythm fix on every bar, and warnings about the whole score.
if (query.has('suggest'))
  for (const bar of data.bars) {
    const first = bar.voices[0]?.events[0];
    // Both steps always change the bar: another value, and the staccato turned the other way.
    const eighth = first?.type !== 'eighth';
    if (first)
      bar.suggestions = [
        {
          label: 'Make the first note ' + (eighth ? 'an eighth' : 'a quarter'),
          reason: 'The bar does not add up, and the print shows this value.',
          ops: [
            {
              op: 'event.duration',
              page: bar.cells[0].page,
              target: first.key,
              value: { type: eighth ? 'eighth' : 'quarter', dots: 0 },
            },
            {
              op: 'event.articulation',
              page: bar.cells[0].page,
              target: first.key,
              value: { name: 'staccato', on: !first.articulations.includes('staccato') },
            },
          ],
        },
      ];
  }
if (query.has('notices'))
  data.doc.notices = [{ kind: 'transposition', text: 'The parts are shown at written pitch.', marks: [] }];
const client = new StandinEditor(data);
const listeners = new Set<(c: 'undo' | 'redo' | 'export') => void>();
const commands = {
  on: (listener: (c: 'undo' | 'redo' | 'export') => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
};
Object.assign(window, {
  reviewFixture: { client, dispatch: (c: 'undo' | 'redo' | 'export') => listeners.forEach((f) => f(c)), exported: 0 },
});
function Preview() {
  const [dark, theme] = useState(query.get('theme') === 'dark');
  return (
    <NotesPass
      client={client}
      title={titles[fixture]}
      dark={dark}
      pageImage={(page) => folder + page + '.png'}
      commands={commands}
      onTheme={() => theme(!dark)}
      onBack={() => history.back()}
      onStructure={() => {
        document.title = 'Instrument rows';
      }}
      onExport={async () => {
        document.dispatchEvent(new Event('fixture-export'));
      }}
    />
  );
}
createRoot(document.getElementById('root')!).render(<Preview />);
