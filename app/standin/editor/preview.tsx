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
