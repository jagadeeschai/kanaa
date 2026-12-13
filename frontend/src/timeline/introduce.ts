/** Introduce a person: the moment at the playhead holds, everything but the chosen person drains to grey (or darkens)
 *  while the camera eases in, and their name and what they do slide in beside them; then the clip carries on.
 *  Built from what Kanaa already draws: a freeze frame on the main track, the same still in colour on a layer above
 *  that fades out and back, the chosen person cut out of it (cutout_pick) on top, and a Name card title. ⌘Z undoes it all. */
import { clipLength, findClip, freezeFrame, mainLayer, MAX_VIDEO_LAYERS, type Clip, type TextItem, type Timeline } from './model.ts';
import { TEMPLATES, fromTemplate } from './templates.ts';

export type IntroduceStyle = 'grey' | 'dark';
export const INTRODUCE_STYLES: { id: IntroduceStyle; label: string; about: string }[] = [
  { id: 'grey', label: 'Grey', about: 'Everyone else turns black and white' },
  { id: 'dark', label: 'Dark', about: 'Everyone else falls into shadow' },
];
export const INTRODUCE_LENGTHS = [2, 3, 4] as const;
const DRAIN = 0.4;   // Seconds for the colour to leave everyone else, and to come back at the end.
const PUSH = 1.06;   // How far the camera eases in over the hold.
const round = (value: number) => Math.round(value * 1000) / 1000;

export type Introduction = { person: number; centre: [number, number] | null; name: string; role: string; seconds: number; style: IntroduceStyle };

/** Why the moment at `t` cannot be introduced, or null. */
export function cannotIntroduce(timeline: Timeline, t: number, mediaType: (id: number) => 'video' | 'image' | null): string | null {
  const clip = mainLayer(timeline).items.find((item) => t >= item.start && t < item.start + clipLength(item));
  if (!clip) return 'Move the playhead onto a video on the main track.';
  if (clip.freeze != null || clip.freeze3d) return 'This clip is already a still frame.';
  if (mediaType(clip.media_id) !== 'video') return 'Introduce works on videos, where Kanaa can follow each person.';
  if (timeline.layers.filter((layer) => layer.kind === 'video').length + 2 > MAX_VIDEO_LAYERS) return `It needs two more video layers; a video has up to ${MAX_VIDEO_LAYERS}.`;
  return null;
}

/** The person introduced at `t`. `ids`: the still, the clip's second half, the two layers, their two clips, the title
 *  layer and the title. */
export function introducePerson(timeline: Timeline, t: number, intro: Introduction, ids: string[]): Timeline {
  const [stillId, afterId, colourLayer, colourId, personLayer, personId, titleLayer, titleId] = ids;
  const seconds = Math.max(2, intro.seconds);
  const held = freezeFrame(timeline, t, [stillId, afterId], seconds);
  if (held === timeline) return timeline;
  const still = findClip(held, stillId)!;
  const scale = still.transform.scale;
  const push = [{ t: 0, v: scale, ease: 'easeOut' as const }, { t: seconds, v: round(scale * PUSH) }];
  const posed = (clip: Clip): Clip => ({ ...clip, transform: { ...clip.transform, keyframes: { ...(clip.transform.keyframes ?? {}), scale: push } } });
  // Under: the moment with everyone in grey or shadow. Above it: the same moment in colour, which fades away and back.
  const drained: Clip = posed({ ...still, adjust: intro.style === 'grey' ? { ...still.adjust, saturation: 0, brightness: Math.max(0.25, still.adjust.brightness * 0.85) }
    : { ...still.adjust, saturation: still.adjust.saturation * 0.6, brightness: Math.max(0.25, still.adjust.brightness * 0.45) } });
  const colour: Clip = posed({ ...still, id: colourId, transition_in: null });
  colour.transform = { ...colour.transform, keyframes: { ...colour.transform.keyframes, opacity: [{ t: 0, v: 1, ease: 'easeInOut' }, { t: DRAIN, v: 0 }, { t: round(seconds - DRAIN), v: 0, ease: 'easeInOut' }, { t: seconds, v: 1 }] } };
  // On top: only the chosen person, in colour, cut out of the same moment.
  const person: Clip = posed({ ...still, id: personId, transition_in: null, cutout: 'remove', cutout_pick: { kind: 'people', ids: [intro.person] } });
  // The name on the side away from them, sliding in from that side.
  const left = (intro.centre?.[0] ?? 0.5) >= 0.5;
  const card = TEMPLATES.find((template) => template.id === 'name-card')!;
  const title: TextItem = { ...fromTemplate(card, titleId, round(still.start + 0.3), round(seconds - 0.45)), text: intro.name.trim(), subtitle: intro.role.trim() || null,
    align: left ? 'left' : 'right', enter: { preset: left ? 'slide-right' : 'slide-left', duration: 0.5 } };
  const main = mainLayer(held);
  const at = held.layers.findIndex((layer) => layer.id === main.id) + 1;
  return { ...held, layers: [
    ...held.layers.slice(0, at).map((layer) => (layer.id === main.id ? { ...main, items: main.items.map((clip) => (clip.id === stillId ? drained : clip)) } : layer)),
    { id: colourLayer, kind: 'video', name: 'Introduce: colour', items: [colour] },
    { id: personLayer, kind: 'video', name: 'Introduce: person', items: [person] },
    { id: titleLayer, kind: 'text', name: 'Introduce: name', items: [title] },
    ...held.layers.slice(at),
  ] };
}
