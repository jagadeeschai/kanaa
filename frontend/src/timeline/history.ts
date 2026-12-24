import type { Timeline } from './model';
export type History<T> = { past: T[]; present: T; future: T[]; group: string | null };

const LIMIT = 200;

export const startHistory = <T>(present: T): History<T> => ({ past: [], present, future: [], group: null });

/** Records a change. Changes sharing a group, like one drag, undo as a single step. */
export function commit<T>(history: History<T>, next: T, group: string | null = null): History<T> {
  if (next === history.present) return history;
  if (group && group === history.group) return { ...history, present: next, future: [] };
  return { past: [...history.past, history.present].slice(-LIMIT), present: next, future: [], group };
}

export function undo<T>(history: History<T>): History<T> {
  const previous = history.past[history.past.length - 1];
  if (previous === undefined) return history;
  return { past: history.past.slice(0, -1), present: previous, future: [history.present, ...history.future], group: null };
}

export function redo<T>(history: History<T>): History<T> {
  const [next, ...rest] = history.future;
  if (next === undefined) return history;
  return { past: [...history.past, history.present], present: next, future: rest, group: null };
}

type Action = { type: 'load'; timeline: Timeline } | { type: 'change'; timeline: Timeline; group?: string | null } | { type: 'amend'; timeline: Timeline } | { type: 'undo' } | { type: 'redo' };
export const EMPTY_TIMELINE_HISTORY = startHistory<Timeline | null>(null);
export function timelineReducer(state: History<Timeline | null>, action: Action): History<Timeline | null> {
  if (action.type === 'load') return startHistory(action.timeline);
  if (action.type === 'change') return commit(state, action.timeline, action.group ?? null);
  if (action.type === 'amend') return state.present === null ? state : { ...state, present: action.timeline };  // What Kanaa puts right by itself: no step of its own to undo.
  const next = action.type === 'undo' ? undo(state) : redo(state);
  return next.present === null ? state : next;
}
