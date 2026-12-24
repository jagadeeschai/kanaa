/** Which videos can have a tall version made (backend kanaa_mcp/tall_version.py makes it and checks again). */
import type { Timeline } from './model.ts';

export function canBeTall(timeline: Timeline): boolean {
  if (timeline.format.width <= timeline.format.height) return false;
  const pictures = timeline.layers.some((layer) => layer.kind === 'video' && layer.items.length > 0);
  return pictures && timeline.layers.some((layer) => layer.kind === 'text' && layer.items.some((item) => item.id.startsWith('lyric-line') || (layer.id === 'lyric-titles' || layer.id === 'lyrics-answer')));
}

/** A picture to show the video by: its first scene, not the intro. */
export function pictureOf(timeline: Timeline): number | null {
  const clips = timeline.layers.flatMap((layer) => (layer.kind === 'video' ? layer.items : []));
  return (clips.find((clip) => clip.id.startsWith('lyric-scene')) ?? clips.find((clip) => !clip.id.startsWith('brand-intro')))?.media_id ?? null;
}

/** What the making reports (tall_version.turn): each is a count. */
export type TallMade = { project_id: number; name: string; shots: number; framed: number; lines: number; moved: number; remade: number; plain: number; let_go: number; kept_whole: number; graphics: number; lights_out: number };

/** What is worth looking at in the new video, in plain words: nothing when all of it came along as it was. */
export function worthALook(made: Partial<TallMade>): { text: string; count: number }[] {
  const notes: [number | undefined, string, string][] = [
    [made.plain, '1 moving picture is now a slow zoom: its cut-out was not clean.', '{count} moving pictures are now a slow zoom: their cut-outs were not clean.'],
    [made.kept_whole, '1 card is shown whole, with black above and below it.', '{count} cards are shown whole, with black above and below them.'],
    [made.let_go, '1 title no longer follows somebody.', '{count} titles no longer follow somebody.'],
    [made.graphics, '1 graphic kept its place.', '{count} graphics kept their places.'],
    [made.lights_out, '1 soft light was left out, as it covered a face.', '{count} soft lights were left out, as they covered faces.'],
  ];
  return notes.filter(([count]) => Boolean(count)).map(([count, one, many]) => ({ text: count === 1 ? one : many, count: count! }));
}
