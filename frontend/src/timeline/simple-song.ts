/** The simple editor's song: which sound it is, another one in its place, and what becomes of the lyrics. */
import { needsLoop, pictureEnd } from './loop.ts';
import { audioLayers, findSound, isEffectSounds, MUSIC_VOLUME, removeSound, updateSound, type Sound, type Timeline } from './model.ts';
import { allLyrics } from './simple-words.ts';
import { themeMusic } from './themes.ts';

const round = (value: number) => Math.round(value * 1000) / 1000;
const LEAST_SONG = 20;  // Seconds: anything shorter is an effect, not the video's music.
const FADE_OUT = 2.5;
export type NewSong = { asset_id: string; duration: number; name: string };

/** The video's song: a lyric video's own, a theme's music, or the longest music there is. Narration has a voice of its own. */
export function songOf(timeline: Timeline): Sound | null {
  const own = audioLayers(timeline).find((layer) => layer.id === 'song')?.items.find((sound) => sound.asset_id);
  if (own) return own;
  const music = audioLayers(timeline).filter((layer) => !isEffectSounds(layer) && !/narrat|voice/i.test(layer.name ?? '')).flatMap((layer) => layer.items)
    .filter((sound) => sound.asset_id && !/narrat|voice/i.test(sound.name) && (sound.out - sound.in) / sound.speed >= LEAST_SONG);
  return themeMusic(timeline) ?? music.sort((a, b) => (b.out - b.in) / b.speed - (a.out - a.in) / a.speed)[0] ?? null;
}
/** A song repeated to the end is several sounds of the same file. */
const pieces = (timeline: Timeline, song: Sound) => audioLayers(timeline).flatMap((layer) => layer.items).filter((sound) => sound.asset_id === song.asset_id);
export const songVolume = (timeline: Timeline, volume: number): Timeline => {
  const song = songOf(timeline);
  return song ? pieces(timeline, song).reduce((next, sound) => updateSound(next, sound.id, { volume, muted: false }), timeline) : timeline;
};

/** How many seconds before the video the song ends; 0 when it lasts. */
export function songEndsEarly(timeline: Timeline): number {
  const song = songOf(timeline);
  if (!song) return 0;
  const last = pieces(timeline, song).sort((a, b) => b.start - a.start)[0];
  return needsLoop(timeline, last) ? Math.max(0, pictureEnd(timeline) - last.start - (last.out - last.in) / last.speed) : 0;
}

/**
 * `song` where the old one was, from its start to the end of the pictures at most, as loud as before. The pictures
 * keep their times. `lyrics`: 'keep' for another recording of the same song, 'remove' for a different song.
 */
export function changeSong(timeline: Timeline, song: NewSong, lyrics: 'keep' | 'remove', newId: () => string): Timeline {
  const old = songOf(timeline), end = pictureEnd(timeline);
  const start = old?.start ?? 0, length = round(end - start > 1 ? Math.min(song.duration, end - start) : song.duration);
  const sound: Sound = { id: newId(), asset_id: song.asset_id, start, in: 0, out: length, speed: 1, volume: old?.volume ?? MUSIC_VOLUME, muted: false, fade_in: 0, fade_out: Math.min(FADE_OUT, length / 4), duck: old?.duck ?? true, name: song.name.slice(0, 120), source_length: song.duration };
  let next = timeline;
  if (old) {
    // Kept on its own layer: a lyric video's pictures and words follow the layer called song.
    const layer = findSound(timeline, old.id)!.layer, gone = new Set(pieces(timeline, old).map((item) => item.id));
    for (const id of gone) if (!layer.items.some((item) => item.id === id)) next = removeSound(next, id);
    next = { ...next, layers: next.layers.map((item) => (item.id === layer.id ? { ...layer, items: [...layer.items.filter((entry) => !gone.has(entry.id)), sound].sort((a, b) => a.start - b.start) } : item)) };
  } else next = { ...next, layers: [...next.layers, { id: newId(), kind: 'audio', name: 'Music', items: [sound] }] };
  if (lyrics === 'keep') return next;
  const words = new Set(allLyrics(next).map((line) => line.id));
  return { ...next, layers: next.layers.map((layer) => (layer.kind === 'text' ? { ...layer, items: layer.items.filter((item) => !words.has(item.id)) } : layer)) };
}
