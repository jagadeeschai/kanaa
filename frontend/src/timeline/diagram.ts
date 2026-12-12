/**
 * Diagram states, exactly as backend/app/services/diagram_graphics.py lists them: each step builds over BUILD_STATES
 * pictures, then rests on one, or loops FLOW_PHASES pictures while a shown arrow flows. The preview asks for the same
 * state the exports draw at each moment.
 */
import type { TextItem } from './model';

export const BUILD_SECONDS = 0.6, BUILD_STATES = 10, FLOW_PHASES = 8, FLOW_PERIOD = 0.8, MAX_STEPS = 8;
type State = [step: number, build: number, phase: number];

/** Steps up to the last part's (or reveal's) step, as diagram_graphics._base_steps counts them. */
function baseSteps(item: TextItem): number {
  const g = item.graphic!, nodes = g.diagram_nodes ?? [];
  const used = [g.spread_step ?? 0, ...nodes.map((n) => n.step ?? 0), ...(g.diagram_edges ?? []).map((e) => e.step ?? 0), ...(g.diagram_groups ?? []).map((x) => x.step ?? 0),
    ...nodes.filter((n) => n.resolve_step != null).map((n) => n.resolve_step as number)];
  return Math.min(MAX_STEPS, Math.max(0, ...used) + 1);
}

/** Plus a closing step that lights everything again when focus_release is on. */
export function diagramSteps(item: TextItem): number {
  if (Object.keys(item.graphic!.comparison_labels ?? {}).length) return (item.graphic!.step_times?.length ?? 0) > 1 ? 2 : 1;
  return Math.min(MAX_STEPS, baseSteps(item) + (item.graphic!.focus_release ? 1 : 0));
}

export function diagramStarts(item: TextItem): number[] {
  const count = diagramSteps(item), spacing = (item.length * 0.7) / count;
  const starts = (item.graphic!.step_times ?? []).filter((at) => at < item.length).slice(0, count);
  while (starts.length < count) starts.push(starts.length ? starts[starts.length - 1] + spacing : 0);
  return starts.map((at) => Math.min(at, Math.max(0, item.length - 1e-3)));
}

const flowsBy = (item: TextItem, step: number) => (item.graphic!.diagram_edges ?? []).some((e) => e.flow && (e.step ?? 0) <= step);

export function diagramStates(item: TextItem): State[] {
  const table: State[] = [];
  for (let step = 0; step < diagramSteps(item); step += 1) {
    for (let q = 0; q < BUILD_STATES - 1; q += 1) table.push([step, q, -1]);
    if (flowsBy(item, step)) for (let phase = 0; phase < FLOW_PHASES; phase += 1) table.push([step, BUILD_STATES - 1, phase]);
    else table.push([step, BUILD_STATES - 1, -1]);
  }
  return table;
}

export function diagramState(item: TextItem, local: number): number {
  const starts = diagramStarts(item);
  const step = Math.max(0, starts.filter((at) => at <= local + 1e-9).length - 1);
  const since = Math.max(0, local - starts[step]);
  let key: State;
  const until = starts[step + 1] ?? item.length;
  const buildSeconds = item.scene_anchor ? Math.min(BUILD_SECONDS, Math.max(1e-6, (until - starts[step]) * .7)) : BUILD_SECONDS;
  if (since < buildSeconds) key = [step, Math.min(BUILD_STATES - 2, Math.floor(since / buildSeconds * (BUILD_STATES - 1) + 1e-9)), -1];
  else if (flowsBy(item, step)) key = [step, BUILD_STATES - 1, Math.floor((since - buildSeconds) / FLOW_PERIOD * FLOW_PHASES + 1e-9) % FLOW_PHASES];
  else key = [step, BUILD_STATES - 1, -1];
  return diagramStates(item).findIndex((s) => s[0] === key[0] && s[1] === key[1] && s[2] === key[2]);
}
