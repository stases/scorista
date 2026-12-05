// A bar's notes in words and as MusicXML.

import { describe, expect, it } from 'vitest';
import { divisionsFor, durationName, eventText, measureXml } from '../src/shared/notes';
import type { Event } from '../src/shared/stage';

const ev = (over: Partial<Event>): Event => ({
  id: 'e1', kind: 'note', onset: '0', duration: '1/4', voice: 1, grace: false, visible: true, notes: [], articulations: [], ...over,
});
const note = (step: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G', octave: number, alter = 0, tie = false) => ({ id: `n${step}${octave}`, step, alter, octave, tie });

describe('notes in words', () => {
  it('names note values, dots and triplets', () => {
    expect(['1', '1/2', '3/8', '7/16', '1/12', '1/16', '5/16'].map(durationName)).toEqual(
      ['whole', 'half', 'dotted quarter', 'double-dotted quarter', 'triplet eighth', '16th', '5/16 of a whole']);
  });

  it('writes notes, chords, ties, rests and articulations', () => {
    expect(eventText(ev({ duration: '1/8', notes: [note('A', 4, 0, true)] }))).toBe('A4 eighth, tied');
    expect(eventText(ev({ duration: '1/2', notes: [note('G', 4), note('F', 5, 1)], articulations: ['staccato'] }))).toBe('G4 F♯5 half, staccato');
    expect(eventText(ev({ kind: 'rest', duration: '1/4' }))).toBe('quarter rest');
    expect(eventText(ev({ notes: [note('B', 3, -1)], grace: true, duration: '1/8' }))).toBe('grace B♭3 eighth');
  });
});

describe('MusicXML of a bar', () => {
  it('counts in divisions that make every onset and duration whole, and backs up between voices', () => {
    const events = [
      ev({ id: 'a', duration: '1/2', notes: [note('C', 5)] }),
      ev({ id: 'b', onset: '1/2', duration: '1/12', notes: [note('D', 5)] }),
      ev({ id: 'c', voice: 2, duration: '3/4', notes: [note('E', 4)] }),
    ];
    expect(divisionsFor(events)).toBe(3);
    const xml = measureXml('7', { clef: { sign: 'G', line: 2, octave: 0 } }, events, 3, true);
    expect(xml).toContain('<measure number="7">');
    expect(xml).toContain('<backup><duration>7</duration></backup>');
    expect(xml).toContain('<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>');
    expect(xml).toContain('<type>half</type><dot/>');
  });
});
