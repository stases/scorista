import type { PlayView } from '../../shared/editor';
import { numberOf } from './music';

export function schedule(view: PlayView) {
  const seconds = 240 / view.tempo;
  return {
    length: numberOf(view.length) * seconds,
    notes: view.notes.map((n) => ({
      ...n,
      start: numberOf(n.start) * seconds,
      duration: numberOf(n.duration) * seconds,
      hz: 440 * 2 ** ((n.midi - 69) / 12),
    })),
  };
}

/** The audio clock drives both the oscillators and the ink cursor. */
export function sound(context: AudioContext, view: PlayView, light: (keys: string[]) => void, done: () => void) {
  const plan = schedule(view),
    start = context.currentTime + 0.035;
  const master = context.createGain();
  master.gain.value = 0.16 / Math.sqrt(Math.max(1, new Set(plan.notes.map((n) => n.part)).size));
  master.connect(context.destination);
  const oscs = plan.notes.map((n) => {
    const osc = context.createOscillator(),
      envelope = context.createGain();
    osc.type = 'triangle';
    osc.frequency.value = n.hz;
    osc.connect(envelope);
    envelope.connect(master);
    const t = start + n.start,
      end = t + n.duration,
      attack = Math.min(0.012, n.duration / 3);
    envelope.gain.setValueAtTime(0.0001, t);
    envelope.gain.exponentialRampToValueAtTime(0.8, t + attack);
    envelope.gain.exponentialRampToValueAtTime(0.45, end);
    envelope.gain.exponentialRampToValueAtTime(0.0001, end + 0.045);
    osc.start(t);
    osc.stop(end + 0.05);
    return osc;
  });
  let frame = 0,
    stopped = false,
    previous = '';
  const stop = () => {
    if (stopped) return;
    stopped = true;
    cancelAnimationFrame(frame);
    master.disconnect();
    oscs.forEach((o) => o.stop());
    light([]);
  };
  const tick = () => {
    const now = context.currentTime - start;
    if (now > plan.length + 0.06) {
      stop();
      done();
      return;
    }
    const keys = plan.notes.filter((n) => n.key && n.start <= now && now < n.start + n.duration).map((n) => n.key!);
    if (keys.join('|') !== previous) {
      light(keys);
      previous = keys.join('|');
    }
    frame = requestAnimationFrame(tick);
  };
  tick();
  return stop;
}
