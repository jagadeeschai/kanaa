/**
 * Code graphic states, exactly as backend/app/services/code_graphics.py lists them: each step types its lines over
 * TYPE_STATES pictures (the last is the step complete). The preview asks for the same state the exports draw.
 */
import type { TextItem } from './model';

export const TYPE_SECONDS = 0.9, TYPE_STATES = 12, MAX_CODE_STEPS = 8;

function typedSteps(item: TextItem): number[] {
  const g = item.graphic!, total = (g.code_lines ?? []).length;
  if (g.code_steps?.length) return g.code_steps.slice(0, MAX_CODE_STEPS);
  const count = Math.min(MAX_CODE_STEPS, Math.max(1, total));
  return Array.from({ length: count }, (_, n) => roundHalfEven(total * (n + 1) / count));
}

/** The typing steps, then a result step (code_result) and a release step (focus_release), as code_graphics.code_steps. */
export function codeSteps(item: TextItem): number[] {
  const g = item.graphic!, ends = typedSteps(item);
  const extra = (g.code_result ? 1 : 0) + (g.focus_release ? 1 : 0);
  return [...ends, ...Array(extra).fill(ends[ends.length - 1])].slice(0, MAX_CODE_STEPS);
}

/** Python's round(): halves go to the even neighbour. */
function roundHalfEven(value: number): number {
  const floor = Math.floor(value), rest = value - floor;
  if (Math.abs(rest - 0.5) < 1e-9) return floor % 2 === 0 ? floor : floor + 1;
  return Math.round(value);
}

export function codeStarts(item: TextItem): number[] {
  const count = codeSteps(item).length, spacing = (item.length * 0.7) / count;
  const starts = (item.graphic!.step_times ?? []).filter((at) => at < item.length).slice(0, count);
  while (starts.length < count) starts.push(starts.length ? starts[starts.length - 1] + spacing : 0);
  return starts.map((at) => Math.min(at, Math.max(0, item.length - 1e-3)));
}

export const codeStateCount = (item: TextItem) => codeSteps(item).length * TYPE_STATES;

export function codeState(item: TextItem, local: number): number {
  const starts = codeStarts(item);
  const step = Math.max(0, starts.filter((at) => at <= local + 1e-9).length - 1);
  const since = Math.max(0, local - starts[step]);
  const q = since >= TYPE_SECONDS ? TYPE_STATES - 1 : Math.min(TYPE_STATES - 2, Math.floor(since / TYPE_SECONDS * (TYPE_STATES - 1) + 1e-9));
  return step * TYPE_STATES + q;
}
