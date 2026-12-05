import { valueAt, type Ease, type Keyframe, type Transform } from './evaluate.ts';
import type { Camera, Clip, TextItem, Timeline } from './model';

/** Depths a layer can sit at: 1 is the main plane, 2 twice as far (moves half as much). Matches DEPTHS in camera.py. */
export const DEPTHS = { near: 0.6, main: 1, back: 2, far: 4 } as const;
export type DepthName = keyof typeof DEPTHS;
export const BLUR_PER_STOP = 0.008;
const SUBSTEP = 1;
const CAMERA_KEYS = ['x', 'y', 'zoom', 'focus'] as const;
const DEFAULTS = { x: 0, y: 0, zoom: 1, focus: 1 };
const REST: Transform = { x: 0.5, y: 0.5, scale: 1, opacity: 1 };
const round = (value: number) => Math.round(value * 1e6) / 1e6;

function cameraAt(camera: Camera, name: typeof CAMERA_KEYS[number], t: number): number {
  // The camera's keys read as a transform's: its own value where it has no keys.
  const curve = { ...DEFAULTS, ...camera, keyframes: camera.keyframes } as unknown as Transform;
  return valueAt(curve, name as 'x', t);
}

export function cameraMoving(camera?: Camera | null): camera is Camera {
  return Boolean(camera && (Object.keys(camera.keyframes ?? {}).length || (camera.x ?? 0) !== 0 || (camera.y ?? 0) !== 0 || (camera.zoom ?? 1) !== 1 || (camera.depth_blur ?? 0) > 0));
}

function skip(kind: 'video' | 'text', item: Clip | TextItem): boolean {
  if (kind !== 'text') return false;
  const text = item as TextItem;
  return text.graphic?.kind === 'source' || Boolean(text.pin || text.keep_clear || text.stay_with);
}

function times(camera: Camera, transform: Transform, start: number, length: number): number[] {
  const found = new Set<number>([0, round(length)]);
  for (const keys of Object.values(camera.keyframes ?? {})) for (const key of keys ?? []) if (key.t - start > 0 && key.t - start < length) found.add(round(key.t - start));
  const own = (['x', 'y', 'scale'] as const).flatMap((name) => (transform.keyframes?.[name] ?? []).map((key) => key.t));
  for (const t of own) if (t > 0 && t < length) found.add(round(t));
  if (own.length && Object.keys(camera.keyframes ?? {}).length) {
    const pieces = Math.ceil(length / SUBSTEP);
    for (let n = 1; n < pieces; n += 1) found.add(round((length * n) / pieces));
  }
  return [...found].sort((a, b) => a - b);
}

const DRIVEN_BY = { x: ['x', 'zoom'], y: ['y', 'zoom'], scale: ['zoom'], blur: ['focus'] } as const;
type Baked = keyof typeof DRIVEN_BY;

function easeAt(camera: Camera, transform: Transform, start: number, t: number, prop: Baked): Ease {
  for (const name of DRIVEN_BY[prop]) {
    const keys = camera.keyframes?.[name] ?? [];
    for (let i = 0; i + 1 < keys.length; i += 1) if (keys[i].t <= start + t && start + t < keys[i + 1].t && keys[i].v !== keys[i + 1].v) return keys[i].ease ?? 'linear';
  }
  const keys = transform.keyframes?.[prop] ?? [];
  for (let i = 0; i + 1 < keys.length; i += 1) if (keys[i].t <= t && t < keys[i + 1].t) return keys[i].ease ?? 'linear';
  return 'linear';
}

function soft(camera: Camera, depth: number, focus: number): number {
  return Math.min(0.1, (camera.depth_blur ?? 0) * BLUR_PER_STOP * Math.abs(Math.log2(depth / focus)));
}

function cover(camera: Camera, depth: number): number {
  const reach = Math.max(Math.abs(camera.x ?? 0), Math.abs(camera.y ?? 0), ...(['x', 'y'] as const).flatMap((name) => (camera.keyframes?.[name] ?? []).map((key) => Math.abs(key.v))));
  const focuses = [camera.focus ?? 1, ...(camera.keyframes?.focus ?? []).map((key) => key.v)];
  const most = Math.max(...focuses.map((focus) => soft(camera, depth, focus)));
  return (1 + (2 * reach) / depth) * (1 + 6 * most);
}

function bakeItem<T extends Clip | TextItem>(camera: Camera, kind: 'video' | 'text', depth: number, item: T): T {
  const factor = 1 / depth;
  const transform: Transform = item.transform ?? REST;
  const length = 'out' in item ? (item.out - item.in) / (item.speed || 1) : item.length;
  const picture = kind === 'video';
  const grow = picture ? cover(camera, depth) : 1;
  const keys: Record<'x' | 'y' | 'scale' | 'blur', Keyframe[]> = { x: [], y: [], scale: [], blur: [] };
  for (const t of times(camera, transform, item.start, length)) {
    const at = item.start + t;
    const zoom = 1 + (cameraAt(camera, 'zoom', at) - 1) * factor;
    const panX = cameraAt(camera, 'x', at) * factor, panY = cameraAt(camera, 'y', at) * factor;
    const ease = (prop: Baked) => easeAt(camera, transform, item.start, t, prop);
    keys.x.push({ t, v: round(0.5 + (valueAt(transform, 'x', t) - 0.5 - panX) * zoom), ease: ease('x') });
    keys.y.push({ t, v: round(0.5 + (valueAt(transform, 'y', t) - 0.5 - panY) * zoom), ease: ease('y') });
    keys.scale.push({ t, v: round(valueAt(transform, 'scale', t) * zoom * grow), ease: ease('scale') });
    if (picture) keys.blur.push({ t, v: round(Math.max(valueAt(transform, 'blur', t), soft(camera, depth, cameraAt(camera, 'focus', at)))), ease: ease('blur') });
  }
  const found: Partial<Record<string, Keyframe[]>> = {}, fixed: Record<string, number> = {};
  for (const [name, values] of Object.entries(keys)) {
    if (!values.length) continue;
    if (values.some((key) => key.v !== values[0].v)) found[name] = values; else fixed[name] = values[0].v;
  }
  const kept = Object.fromEntries(Object.entries(transform.keyframes ?? {}).filter(([name]) => !(name in keys)));
  return { ...item, transform: { ...transform, ...fixed, keyframes: { ...kept, ...found } } };
}

/** The timeline with its camera made into each item's moves, and no camera. Matches bake in camera.py. */
export function bakeCamera(timeline: Timeline): Timeline {
  const camera = timeline.camera;
  if (!camera) return timeline;
  if (!cameraMoving(camera)) return { ...timeline, camera: null };
  const layers = timeline.layers.map((layer) => {
    if ((layer.kind !== 'video' && layer.kind !== 'text') || layer.id.startsWith('__')) return layer;
    const depth = layer.depth ?? 1;
    if (layer.kind === 'video') return { ...layer, items: layer.items.map((item) => bakeItem(camera, 'video', depth, item)) };
    return { ...layer, items: layer.items.map((item) => (skip('text', item) ? item : bakeItem(camera, 'text', depth, item))) };
  });
  return { ...timeline, layers, camera: null };
}

export type CameraMove = 'push' | 'left' | 'right' | 'drift' | 'off';

/** One-click camera moves over `length` seconds. Matches preset in camera.py. */
export function cameraPreset(name: CameraMove, length: number, cuts: number[] = [], depthBlur = 0): Camera | null {
  if (name === 'off' || length <= 0) return null;
  const end = round(length);
  let keyframes: Camera['keyframes'];
  if (name === 'push') keyframes = { zoom: [{ t: 0, v: 1, ease: 'easeInOut' }, { t: end, v: 1.12, ease: 'linear' }] };
  else if (name === 'left' || name === 'right') {
    const sign = name === 'left' ? -1 : 1;
    keyframes = { x: [{ t: 0, v: -0.04 * sign, ease: 'easeInOut' }, { t: end, v: 0.04 * sign, ease: 'linear' }], zoom: [{ t: 0, v: 1.04, ease: 'linear' }, { t: end, v: 1.04, ease: 'linear' }] };
  } else {
    const marks = [...new Set([0, ...cuts.map(round).filter((c) => c > 2 && c < end - 2), end])].sort((a, b) => a - b);
    keyframes = { x: marks.map((t, n) => ({ t, v: 0.035 * (n % 2 === 0 ? -1 : 1), ease: 'easeInOut' as Ease })), zoom: marks.map((t, n) => ({ t, v: n % 2 === 0 ? 1.03 : 1.09, ease: 'easeInOut' as Ease })) };
  }
  return { move: name, zoom: 1, x: 0, y: 0, focus: 1, depth_blur: depthBlur, keyframes };
}

/** Main-track cut times, where a drift turns out of sight. */
export function mainCuts(timeline: Timeline): number[] {
  const main = timeline.layers.find((layer) => layer.kind === 'video');
  return main && main.kind === 'video' ? main.items.slice(1).map((clip) => clip.start) : [];
}

/** The depth name nearest a layer's depth, for its picker. */
export function depthName(depth = 1): DepthName {
  const gap = (name: DepthName) => Math.abs(Math.log(DEPTHS[name] / depth));
  return (Object.keys(DEPTHS) as DepthName[]).reduce<DepthName>((best, name) => (gap(name) < gap(best) ? name : best), 'main');
}
