import { describe, expect, it } from 'vitest';
import { shownName } from '../src/renderer/editor/names';

describe('instrument names in the editor', () => {
  it('puts the key after the name and drops the key C', () => {
    expect(shownName('A Clarinet 2')).toBe('Clarinet 2 in A');
    expect(shownName('D Horn 1')).toBe('Horn 1 in D');
    expect(shownName('Bb Trumpet')).toBe('Trumpet in B♭');
    expect(shownName('C Clarinet 1')).toBe('Clarinet 1');
    expect(shownName('Bb Bass Clarinet')).toBe('Bass Clarinet in B♭');
  });
  it('keeps every other name as printed', () => {
    for (const name of ['Violin 1', 'Clarinet in A', 'Cl 2', 'A2', 'Oboe 1', 'Horn in F 1'])
      expect(shownName(name)).toBe(name);
    expect(shownName(null)).toBe(null);
  });
});
