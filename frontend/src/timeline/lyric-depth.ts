/**
 * Cinematic depth: lyrics take turns, one from far behind the person and one from in front of the camera. The backend
 * (lyric_depth.py) says which way each line comes and where it rests, having looked at the people in every picture;
 * this writes it as ordinary keys, entrances and a layer of people cut out in front, all in one step. Each line keeps
 * what it was before, so Off puts it back.
 */
import type { TextItem, Timeline } from './model.ts';
import { clipLength, findText, mainLayer, REST_TRANSFORM, updateText } from './model.ts';
import type { Keyframe } from './evaluate.ts';
import { allLyrics, isBehindPerson, setBehindPerson } from './simple-words.ts';

export type DepthLine = { id: string; way: 'behind' | 'front'; x: number; y: number; scale: number; arrive: number; from_x: number | null; until: number | null; /** Seconds their picture is still arriving as the line begins. */ joins?: number | null };
const round = (value: number) => Math.round(value * 10000) / 10000;
const GROWS = 1.07;  // As lyric_depth.py: a line at rest keeps coming nearer, this much by its end.
const FAR = 0.12, LEAVES = 0.4, PAST = 0.45;  // How small a line starts behind them; how long one takes to go back, or past the camera.
const OWN = ['transform', 'enter', 'exit', 'position'];

export const deepLyrics = (timeline: Timeline) => allLyrics(timeline).filter((line) => line.lyric_depth);
/** What the plan was made for: a line changed since then is left as it is. */
const same = (now: TextItem | undefined, then: TextItem | undefined) => Boolean(now && then && now.text === then.text && Math.abs(now.start - then.start) < 0.01 && Math.abs(now.length - then.length) < 0.01);

function moved(line: TextItem, plan: DepthLine): Partial<TextItem> {
  const key = (t: number, v: number, ease: Keyframe['ease'] = 'linear'): Keyframe => ({ t: Math.round(t * 1000) / 1000, v: round(v), ease });
  const rest = { ...REST_TRANSFORM, x: plan.x, y: plan.y, scale: plan.scale };
  const { length } = line, leave = Math.min(LEAVES, length / 4), past = Math.min(PAST, length / 4);
  if (plan.way === 'behind') {
    const grown = (at: number) => plan.scale * (1 + (GROWS - 1) * (at / length));
    return { position: 'center', transform: { ...rest, keyframes: {
      x: [key(0, plan.from_x ?? plan.x, 'easeOut'), key(plan.arrive, plan.x)],
      scale: [key(0, plan.scale * FAR, 'easeOut'), key(plan.arrive, grown(plan.arrive)), key(length - leave, grown(length - leave)), key(length, plan.scale * 0.8)],
    } }, enter: { preset: 'blur', duration: plan.arrive }, exit: { preset: 'blur', duration: round(leave) } };
  }
  return { position: 'center', transform: { ...rest, keyframes: { scale: [key(0, plan.scale), key(length, plan.scale * GROWS)] } },
    enter: { preset: 'fly-through', duration: plan.arrive }, exit: { preset: 'fly-through', duration: round(past) } };
}

/** The people in front of this line come with their picture and go no later than it: its last moment belongs to the next one. */
function coverFitted(timeline: Timeline, before: Timeline, until: number, joins: number): Timeline {
  const had = new Set(before.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items.map((clip) => clip.id) : [])));
  return { ...timeline, layers: timeline.layers.map((layer) => (layer.kind !== 'video' || layer === mainLayer(timeline) ? layer : { ...layer, items: layer.items.flatMap((clip) => {
    if (had.has(clip.id)) return [clip];
    const length = Math.min(clipLength(clip), until - clip.start);
    return length < 0.05 ? [] : [{ ...clip, out: Math.round((clip.in + length * clip.speed) * 1000) / 1000, enter: joins ? { preset: 'fade' as const, duration: round(Math.min(joins, length)) } : null }];
  }) })) };
}

/** Puts the lines back as they were, and takes away the people cut out in front of them. */
export function removeDepth(timeline: Timeline, ids: string[], newId: () => string): Timeline {
  let next = timeline;
  for (const id of ids) {
    const text = findText(next, id)?.text;
    if (!text?.lyric_depth) continue;
    const { own: had = [], ...before } = text.lyric_depth.before;
    const own = (text.own ?? []).filter((key) => !OWN.includes(key) || had.includes(key));
    if (text.lyric_depth.way === 'behind' && isBehindPerson(next, text)) next = setBehindPerson(next, id, false, newId);
    next = updateText(next, id, { ...before, transform: before.transform ?? { ...REST_TRANSFORM }, enter: before.enter ?? null, exit: before.exit ?? null, own, lyric_depth: null });
  }
  return next;
}

/** Every line as planned, in one change. Lines changed since the plan was asked for are left alone and counted. */
export function landDepth(timeline: Timeline, asked: Timeline, plans: DepthLine[], newId: () => string): { timeline: Timeline; behind: number; front: number; left: number } {
  let next = timeline, behind = 0, front = 0, left = 0;
  for (const plan of [...plans].sort((a, b) => (findText(timeline, a.id)?.text.start ?? 0) - (findText(timeline, b.id)?.text.start ?? 0))) {
    if (!same(findText(timeline, plan.id)?.text, findText(asked, plan.id)?.text)) { left += 1; continue; }
    next = removeDepth(next, [plan.id], newId);
    const line = findText(next, plan.id)!.text;
    let way = plan.way;
    // A line the person had put behind somebody by hand, but which now comes from the front, has nobody before it.
    if (isBehindPerson(next, line)) next = setBehindPerson(next, plan.id, false, newId);
    if (way === 'behind') {
      const covered = setBehindPerson(next, plan.id, true, newId);
      if (covered === next) way = 'front'; else next = coverFitted(covered, next, plan.until ?? line.start + line.length, plan.joins ?? 0);
    }
    const changes = moved(line, { ...plan, way });
    next = updateText(next, plan.id, { ...changes, pin: null, keep_clear: null, stay_with: null, own: [...new Set([...(line.own ?? []), ...OWN])],
      lyric_depth: { way, before: { transform: line.transform ?? { ...REST_TRANSFORM }, enter: line.enter ?? null, exit: line.exit ?? null, position: line.position, own: line.own ?? [] } } });
    if (way === 'behind') behind += 1; else front += 1;
  }
  return { timeline: next, behind, front, left };
}
