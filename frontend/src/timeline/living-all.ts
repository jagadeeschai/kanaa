/** Bring all photos to life: every still on the main track becomes living pictures (living.ts), long ones as several
 *  shots with different moves, cut on the song's beat. Each scene keeps its exact place and length, so lyrics, titles
 *  and music stay where they are. Planned first, made one by one, then put on the timeline as one step. */
import { splitKeys } from './keyframes.ts';
import { livingSource, NO_LOOKS } from './living.ts';
import { clipLength, fittedSize, mainLayer, overlayLayers, type Clip, type LivingMove, type SourceFacts, type Timeline } from './model.ts';

export type ShotLength = 'short' | 'medium' | 'long';
/** Seconds a shot aims for; a scene up to half as long again stays one shot. */
export const SHOT_SECONDS: Record<ShotLength, number> = { short: 5, medium: 8, long: 12 };
export type LivingShot = { start: number; end: number; move: LivingMove; /** Framed nearer, on the people, so a cut within one picture reads as a new shot. */ close: boolean };
export type LivingScene = { clipId: string; picture: number; start: number; end: number; shots: LivingShot[]; skip?: string };
export type LivingAllOptions = { length: ShotLength; strength: number; dissolve: boolean; redo: boolean; dust: number };
export const LIVING_ALL_START: LivingAllOptions = { length: 'medium', strength: 1, dissolve: true, redo: false, dust: 0 };
/** Made longer than shown by this much at each end: the camera is already moving at the cut, transitions have frames
 *  to use, and a video a frame short never leaves a gap. */
export const HANDLE = 0.6;
export const DISSOLVE = 0.8;
const CLOSER = 1.3;
const BEAT_REACH = 1.2;  // At most this far a cut moves to meet a beat.
const LONGEST = 58;  // living_picture_service makes up to 60 s, handles included.
const WIDE: LivingMove[] = ['push-in', 'orbit-right', 'drift-left', 'rise', 'orbit-left', 'pull-out', 'drift-right'];
const CLOSE: LivingMove[] = ['orbit-left', 'drift-right', 'push-in', 'orbit-right', 'drift-left'];
const round = (value: number) => Math.round(value * 1000) / 1000;

/** Where a scene is cut, in timeline seconds on whole frames, its start and end included. */
function cuts(start: number, end: number, fps: number, aim: number, beats: number[]): number[] {
  const length = end - start;
  const count = Math.max(1, length <= aim * 1.5 ? 1 : Math.round(length / aim), Math.ceil(length / LONGEST));
  const least = Math.min(length / count, aim) * 0.6;
  const at = [start];
  for (let index = 1; index < count; index += 1) {
    const wanted = start + (length * index) / count;
    const near = beats.filter((beat) => Math.abs(beat - wanted) <= BEAT_REACH && beat - at[index - 1] >= least && end - beat >= least);
    const chosen = near.length ? near.reduce((best, beat) => (Math.abs(beat - wanted) < Math.abs(best - wanted) ? beat : best)) : wanted;
    at.push(round(Math.round(chosen * fps) / fps));
  }
  return [...at, end];
}

export function planLiving(timeline: Timeline, isPicture: (id: number) => boolean, beats: number[], options: LivingAllOptions): LivingScene[] {
  const fps = timeline.format.fps;
  let wide = 0, close = 0;
  let last: LivingMove | null = null;
  // People cut out of the same picture and laid over the lyrics would no longer line up with a picture that moves.
  const inFront = overlayLayers(timeline).filter((layer) => !layer.hidden).flatMap((layer) => layer.items).filter((item) => item.cutout === 'remove');
  return [...mainLayer(timeline).items].sort((a, b) => a.start - b.start).flatMap((clip): LivingScene[] => {
    const picture = livingSource(clip);
    if (!isPicture(picture) || clip.enabled === false) return [];
    const start = clip.start, end = clip.start + clipLength(clip);
    const scene = { clipId: clip.id, picture, start, end, shots: [] as LivingShot[] };
    if (clip.living && !options.redo) return [{ ...scene, skip: 'Already a living picture' }];
    if (clip.popout || clip.freeze != null || clip.freeze3d || clip.cutout === 'remove') return [{ ...scene, skip: 'Cut-outs and freeze frames stay as they are' }];
    if (inFront.some((item) => livingSource(item) === picture && item.start < end && item.start + clipLength(item) > start)) return [{ ...scene, skip: 'People from this picture stand in front of the words' }];
    if (end - start < 1) return [{ ...scene, skip: 'Too short for a camera move' }];
    const at = cuts(start, end, fps, SHOT_SECONDS[options.length], beats);
    scene.shots = at.slice(1).map((until, index) => {
      const near = index % 2 === 1;
      const next = () => (near ? CLOSE[close++ % CLOSE.length] : WIDE[wide++ % WIDE.length]);
      let move = next();
      if (move === last) move = next();
      last = move;
      return { start: at[index], end: until, move, close: near };
    });
    return [scene];
  });
}

/** How long a video to ask for: the shot and its handles, on hundredths as the maker rounds. */
export const askedSeconds = (shot: LivingShot) => Math.round((shot.end - shot.start + HANDLE * 2) * 100) / 100;

/** The still framing for a shot, without the old zoom: as the clip was, or nearer and towards the people, never showing past the picture's edge. */
function framed(clip: Clip, shot: LivingShot, aim: { x: number; y: number } | null, source: SourceFacts | undefined, timeline: Timeline): Clip['transform'] {
  const { x: _x, y: _y, scale: _s, rotation: _r, ...kept } = clip.transform.keyframes ?? {};
  const base = { ...clip.transform, keyframes: Object.keys(kept).length ? kept : undefined };
  if (!shot.close || !source?.width || !source.height) return base;
  const fitted = fittedSize({ width: source.width, height: source.height }, clip.adjust.rotation, timeline.format, clip.stretch ?? 1);
  const scale = Math.round(base.scale * CLOSER * 10000) / 10000;
  const place = (share: number, size: number, frame: number, now: number) => {
    const spare = Math.max(0, ((size * scale) / frame - 1) / 2);
    // Upright, unflipped pictures only: elsewhere the people are not where the finder says.
    const wanted = aim && !clip.adjust.rotation && !clip.adjust.flip_horizontal && !clip.adjust.flip_vertical ? 0.5 - ((share - 0.5) * size * scale) / frame : now;
    return Math.round(Math.min(0.5 + spare, Math.max(0.5 - spare, wanted)) * 10000) / 10000;
  };
  // Faces sit a little above the middle, as a camera operator would leave them.
  return { ...base, scale, x: place(aim?.x ?? 0.5, fitted.width, timeline.format.width, base.x), y: place(aim ? aim.y + 0.06 : 0.5, fitted.height, timeline.format.height, base.y) };
}

export type MadeScene = { scene: LivingScene; made: number[]; aim: { x: number; y: number } | null };

/** Puts the made videos in. A scene that was changed, moved or deleted since the plan is left alone and counted. */
export function applyLivingAll(timeline: Timeline, scenes: MadeScene[], options: LivingAllOptions, source: (id: number) => SourceFacts | undefined, newId: () => string): { timeline: Timeline; done: number; changed: number } {
  const main = mainLayer(timeline);
  const wanted = new Map(scenes.map((each) => [each.scene.clipId, each]));
  let done = 0;
  const items = main.items.flatMap((clip): Clip[] => {
    const plan = wanted.get(clip.id);
    if (!plan || livingSource(clip) !== plan.scene.picture || Math.abs(clip.start - plan.scene.start) > 0.002 || Math.abs(clip.start + clipLength(clip) - plan.scene.end) > 0.002) return [clip];
    done += 1;
    const { shots } = plan.scene;
    let rest = clip.transform;
    return shots.map((shot, index): Clip => {
      const first = index === 0, final = index === shots.length - 1;
      const length = shot.end - shot.start;
      const [now, later] = final ? [rest, rest] : splitKeys(rest, length);
      rest = later;
      return { ...clip, ...NO_LOOKS, id: first ? clip.id : newId(), media_id: plan.made[index], start: round(shot.start), in: HANDLE, out: HANDLE + length, speed: 1, ramp: null, reverse: false,
        transform: framed({ ...clip, transform: now }, shot, plan.aim, source(plan.scene.picture), timeline),
        enter: first ? clip.enter : null, fade_in: first ? clip.fade_in : 0, exit: final ? clip.exit : null, fade_out: final ? clip.fade_out : 0,
        transition_in: first ? clip.transition_in : options.dissolve ? { kind: 'crossfade', duration: DISSOLVE } : null,
        living: { original_media_id: plan.scene.picture, move: shot.move, strength: options.strength, dust: options.dust, mist: 0 } };
    });
  });
  return { timeline: done ? { ...timeline, layers: timeline.layers.map((layer) => (layer === main ? { ...main, items } : layer)) } : timeline, done, changed: scenes.length - done };
}

/** What making a plan takes, from measurements on this Mac: each new picture is read once, then drawn. */
export function livingCost(scenes: LivingScene[]): { shots: number; pictures: number; minutes: number; megabytes: number } {
  const making = scenes.filter((scene) => !scene.skip);
  const seconds = making.flatMap((scene) => scene.shots).reduce((sum, shot) => sum + askedSeconds(shot), 0);
  const pictures = new Set(making.map((scene) => scene.picture)).size;
  return { shots: making.reduce((sum, scene) => sum + scene.shots.length, 0), pictures, minutes: (pictures * 15 + seconds * 0.7) / 60, megabytes: seconds * 3.4 };
}
