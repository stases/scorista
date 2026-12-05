// Undo and redo as the app mirrors them. The service keeps the log of edits (edits.json) and undoes its last entry
// on request; the app keeps, per step, what was done on which page and how many log entries it wrote, so that undo
// takes back that many entries and redo does the same thing again.

export interface Step<A> {
  page: string;
  action: A;
  /** Entries the step wrote to the service's log. */
  entries: number;
}

export interface History<A> {
  past: Step<A>[];
  future: Step<A>[];
}

export const emptyHistory = <A>(): History<A> => ({ past: [], future: [] });

/** A new step; what was undone before it can no longer be redone. */
export const record = <A>(h: History<A>, step: Step<A>): History<A> => ({ past: [...h.past, step], future: [] });

/** The step to take back, and the history after it; null when there is none. */
export function undo<A>(h: History<A>): { step: Step<A>; history: History<A> } | null {
  const step = h.past[h.past.length - 1];
  return step ? { step, history: { past: h.past.slice(0, -1), future: [step, ...h.future] } } : null;
}

/** The step to make again, and the history after it; null when there is none. */
export function redo<A>(h: History<A>): { step: Step<A>; history: History<A> } | null {
  const step = h.future[0];
  return step ? { step, history: { past: [...h.past, step], future: h.future.slice(1) } } : null;
}
