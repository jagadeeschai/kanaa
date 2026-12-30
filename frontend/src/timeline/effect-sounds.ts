/**
 * Sounds of the film effects: glass for a shatter, a rush of air for a flight, rain for rain. `soundCues` reads which
 * effects the video has and when each begins, breaks or lands; `withEffectSounds` puts a sound on every one, on layers of
 * their own, quieter while somebody is singing. The sounds are made on this Mac (backend effect_sounds.py).
 *
 * They follow their effects: run again after any edit, it moves, shortens or takes away what no longer fits, and keeps
 * how loud each one was set. `timeline.effect_sounds` remembers every effect that was given a sound, so one that the
 * person took off is not put back; without that list the video has none.
 */
import { bookTimes, isBook, kindOf, pullsBack } from './gallery.ts';
import { livingSource } from './living.ts';
import { pictureEnd } from './loop.ts';
import { clipLength, isEffectSounds, EFFECT_SOUNDS, mainLayer, textLayers, transitionHalf, type AudioLayer, type Clip, type MusicDip, type Sound, type TextItem, type Timeline } from './model.ts';
import { allLyrics } from './simple-words.ts';
import { sequenceOf } from './title-sequence.ts';
import { stopTimes } from './video-magic.ts';

export type SoundKind = 'titles' | 'flight' | 'glass' | 'gather' | 'shimmer' | 'sand' | 'ribbons' | 'energy' | 'rain' | 'breeze' | 'night' | 'page' | 'shut' | 'pour' | 'thunder' | 'petals' | 'portal' | 'teleport' | 'halt' | 'resume';
/** What is asked of the backend: `lands` is when, in the sound, its moment comes. */
export type SoundOrder = { kind: SoundKind; seconds: number; lands: number };
export type MadeSound = { asset_id: string; duration: number };
/** One effect with a sound: from when, for how long when it is a steady one, and how loud. */
export type SoundCue = SoundOrder & { id: string; start: number; length: number | null; volume: number; name: string };

const round = (value: number, places = 3) => Math.round(value * 10 ** places) / 10 ** places;
const PREFIX = 'fx-';
const TITLE = 3.4, FLIES_BEFORE = 0.4, PARTS = 0.65;  // title_sequence_service TITLE; how far into a flight the people pass the lens.
const CRACKS = 0.2;  // As shatter.ts: this share of the time the picture only cracks.
const THROUGH = 0.74;  // Of a portal, when the camera goes through it: as portal.glsl.
const DUST_SECONDS = 3.8, DUST_SHARE = 0.65, DUST_REST = 0.9;  // As living_picture_service.py.
const RING_SECONDS = 2.7, RING_SHARE = 0.8, RING_REST = 0.35, RING_PASSES = 0.59;  // As teleport.py; when it is half way over them.
const NIGHT_FALLS = 0.5;  // Of the shot, as in day_night_service.py, by when it is dark enough for crickets.
const FADE = 1, STEADY_MOST = 120, STEADY_LEAST = 1;
const STRIKES = 0.66, GOES = 0.22;  // As title_magic.py: how far in the great bolt falls, coming and going.
const LYRICS_APART = 12;  // Seconds between lyrics that sound: one on every line would wear thin.
const LAYERS = 6;
// The steady ones come to about -23 dB, some 10 dB under a finished song and 16 while it is sung: heard, never in its way.
const VOLUME: Record<SoundKind, number> = { titles: 0.9, flight: 0.75, glass: 0.75, gather: 0.55, shimmer: 0.5, sand: 0.9, ribbons: 0.6, energy: 0.42, rain: 0.6, breeze: 0.6, night: 0.8, page: 0.7, shut: 0.75, pour: 0.6, thunder: 0.8, petals: 0.55, portal: 0.7, teleport: 0.7, halt: 0.75, resume: 0.75 };
export const SOUND_NAMES: Record<SoundKind, string> = { titles: 'Title sequence', flight: 'Flying into the picture', glass: 'Breaking glass', portal: 'Portal', teleport: 'Teleporting', halt: 'Time stopping', resume: 'Time running again', gather: 'Pieces coming together', shimmer: 'Writing in light', sand: 'Turning to dust', ribbons: 'Ribbons of light', energy: 'Energy', rain: 'Rain', breeze: 'Breeze', night: 'Night', page: 'Turning a page', shut: 'Closing the book', pour: 'Pouring gold', thunder: 'Thunder', petals: 'Flowers on the wind' };
const AIR: Record<string, SoundKind> = { rain: 'rain', snow: 'breeze', petals: 'breeze', leaves: 'breeze', fireflies: 'night' };
const isFlower = (preset: string) => preset === 'marigold' || preset === 'roses' || preset === 'jasmine';
export const orderKey = ({ kind, seconds, lands }: SoundOrder) => `${kind} ${seconds} ${lands}`;

/** What falls, shines or blows away in a clip: a living picture's own, or the movie magic laid in a video. */
function inIt(clip: Clip): { weather: string; amount: number; energy: string; dust: string } {
  const { living, magic } = clip, or = (...found: (string | undefined)[]) => found.find((each) => each && each !== 'none') ?? 'none', weather = or(living?.weather, magic?.weather);
  return { weather, amount: (living?.weather === weather ? living.weather_amount : magic?.amount) ?? 0.6, energy: or(living?.energy, magic?.energy), dust: or(living?.to_dust, magic?.to_dust) };
}

/** Every effect with a sound, in time order. `madeLength`: how long a clip's own video is, when known. */
export function soundCues(timeline: Timeline, madeLength: (mediaId: number) => number | null | undefined = () => null): SoundCue[] {
  const { fps } = timeline.format, main = mainLayer(timeline).items.filter((clip) => clip.enabled !== false), cues: SoundCue[] = [];
  /** `lands` seconds into itself at `at`, or from `at` for `length` seconds when it is a steady one. */
  const add = (kind: SoundKind, id: string, at: number, seconds: number, lands = 0, volume = 1, length: number | null = null) => {
    cues.push({ id: PREFIX + kind + '-' + id.slice(-44), kind, seconds: round(seconds, 1), lands: round(lands, 2), start: round(at - lands), length: length === null ? null : round(length), volume: round(VOLUME[kind] * volume, 2), name: SOUND_NAMES[kind] });
  };

  const opening = sequenceOf(timeline);
  if (opening && opening.enabled !== false) { const length = clipLength(opening), lands = Math.max(1, length - TITLE + 0.45); add('titles', opening.id, opening.start + lands, length, lands); }

  /** When this shot's people start to go, or have all come, in its own seconds. As dusted in living_picture_service.py. */
  const dust = (clip: Clip): { from: number; lasts: number; away: boolean; ring: boolean } | null => {
    const kind = inIt(clip).dust, slower = clip.slowmo?.factor ?? 1;  // Slow motion is made after the dust, so it stretches it.
    if (kind === 'none') return null;
    const own = (madeLength(clip.media_id) ?? clip.in + clip.out) / slower, fly = clip.living?.fly, away = kind.startsWith('away'), ring = kind.endsWith('ring');
    const whole = away && fly ? Math.min(own, fly.at - fly.lasts + DUST_REST) : own;
    const lasts = ring ? Math.min(RING_SECONDS, whole * RING_SHARE) : Math.min(DUST_SECONDS, whole * DUST_SHARE), rest = ring ? Math.min(RING_REST, whole * 0.1) : Math.min(DUST_REST, whole * 0.15);
    return { from: clip.start + ((away ? whole - rest - lasts : rest) * slower - clip.in) / clip.speed, lasts: (lasts * slower) / clip.speed, away, ring };
  };
  /** When the world round somebody comes to a stand, when it stands, and when it runs again (null: not in this shot), on the timeline. */
  const still = (clip: Clip): { from: number; stands: number; runs: number | null } | null => {
    const { freeze, original_in: start, original_out: end } = clip.magic ?? {};
    if (!freeze) return null;
    const times = stopTimes(freeze[0] - start!, freeze[1], end! - start!), here = (own: number) => clip.start + (own * (clip.slowmo?.factor ?? 1) - clip.in) / clip.speed;
    return { from: here(times.from), stands: here(times.stands), runs: times.runs === null ? null : here(times.runs) };
  };
  for (const [at, clip] of main.entries()) {
    const stops = still(clip), inside = (when: number) => when >= clip.start && when < clip.start + clipLength(clip);
    if (stops) {
      const before = Math.max(0.05, (stops.stands - stops.from) * 0.75), lands = stops.from + before;
      if (inside(lands)) add('halt', clip.id, lands, before + 2, before);
      if (stops.runs !== null && inside(stops.runs)) add('resume', clip.id, stops.runs, 2, 0.5);
    }
    const end = clip.start + clipLength(clip), fly = clip.living?.fly, before = main[at - 1], going = dust(clip);
    if (going && going.from < end - 0.5 && going.from + going.lasts > clip.start + 0.5) { if (going.ring) add('teleport', clip.id, going.from + going.lasts * RING_PASSES, going.lasts + 0.6, going.lasts * RING_PASSES); else add('sand', clip.id, going.from, going.lasts + 0.4); }
    if (fly && clip.out > fly.at - fly.lasts + 0.02) {
      const lasts = fly.lasts / clip.speed, opens = lasts * PARTS + FLIES_BEFORE;
      add('flight', clip.id, clip.start + (fly.at - clip.in) / clip.speed - lasts * (1 - PARTS), opens + 1.3, opens);
    }
    const half = before && clip.transition_in ? transitionHalf(before, clip, fps) / fps : 0;
    if (half && clip.transition_in!.kind === 'shatter') { const breaks = 2 * half * CRACKS + 0.05; add('glass', clip.id, clip.start - half + breaks, Math.max(2.2, 2 * half + 1), breaks); }
    if (half && clip.transition_in!.kind === 'portal') { const through = 2 * half * THROUGH; add('portal', clip.id, clip.start - half + through, 2 * half + 0.8, through); }
  }

  for (const clip of main) {
    if (!clip.gallery) continue;
    if (kindOf(clip.gallery.style) === 'letters') { const when = pullsBack(clip.gallery, madeLength(clip.media_id) ?? clip.out); if (when > clip.in && when < clip.out) add('flight', clip.id, clip.start + (when - clip.in) / clip.speed, 2.6, 1.2); continue; }  // Drawing back from the wall.
    if (!isBook(clip.gallery.style)) { add('night', clip.id, clip.start, Math.ceil(clipLength(clip)), 0, 1, clipLength(clip)); continue; }  // Out over the water.
    const { turns, lasts, back, closed } = bookTimes(clip.gallery, madeLength(clip.media_id) ?? clip.out), at = (when: number) => clip.start + (when - clip.in) / clip.speed, here = (when: number) => when > clip.in && when < clip.out;
    for (const [n, when] of turns.entries()) if (here(when)) add('page', `${clip.id}-${n}`, at(when), lasts / clip.speed);
    if (here(closed)) add('shut', clip.id, at(closed), (closed - back) / clip.speed + 0.9, (closed - back) / clip.speed);
  }

  /** Neighbouring shots with the same thing in them are one sound, from the first to the last. */
  const steady = (kindOf: (clip: Clip) => [SoundKind, number] | null, together: (a: Clip, b: Clip) => boolean) => {
    let run: { kind: SoundKind; loud: number; clips: Clip[] } | null = null;
    const close = () => {
      if (!run) return;
      const first = run.clips[0], last = run.clips[run.clips.length - 1], going = dust(last);
      // Light round somebody goes as they do.
      const end = (run.kind === 'ribbons' || run.kind === 'energy') && going?.away ? Math.min(going.from + going.lasts * 0.6, last.start + clipLength(last)) : last.start + clipLength(last);
      // Rain that hangs in the air, while time stands still, is not heard.
      const quiet = run.clips.flatMap((clip): [number, number][] => {
        const stops = run!.kind === 'ribbons' || run!.kind === 'energy' ? null : still(clip), over = clip.start + clipLength(clip), kept = (when: number) => Math.min(over, Math.max(clip.start, when));
        return stops ? [[kept(stops.stands), kept(stops.runs ?? over)]] : [];
      });
      let from = first.start;
      for (const [n, [until, again]] of [...quiet, [end, end]].entries()) {
        const length = Math.min(STEADY_MOST, until - from);
        if (length >= STEADY_LEAST) add(run.kind, n ? `${first.id}-${n}` : first.id, from, Math.ceil(length), 0, run.loud, length);
        from = again;
      }
      run = null;
    };
    for (const clip of main) {
      const found = kindOf(clip), last = run?.clips[run.clips.length - 1];
      if (run && (!found || found[0] !== run.kind || !together(last!, clip) || Math.abs(last!.start + clipLength(last!) - clip.start) > 0.05)) close();
      if (found) { if (run) run.clips.push(clip); else run = { kind: found[0], loud: found[1], clips: [clip] }; }
    }
    close();
  };
  steady((clip) => { const { weather, amount } = inIt(clip), kind = AIR[weather]; return kind ? [kind, 0.7 + 0.5 * amount] : null; }, () => true);
  steady((clip) => { const { energy } = inIt(clip); return energy === 'none' ? null : [energy.startsWith('energy') ? 'energy' : 'ribbons', 1]; }, (a, b) => livingSource(a) === livingSource(b));

  // Crickets, from when night has fallen in a picture until morning comes. Weather has a sound of its own.
  let dark: { id: string; from: number; to: number } | null = null;
  const nights = [...main.filter((clip) => clip.living?.day && clip.living.day !== 'none' && clip.living.day !== 'alive' && !AIR[clip.living.weather ?? 'none']), null];
  for (const clip of nights) {
    const day = clip?.living!.day, turns = clip ? clip.start + ((madeLength(clip.media_id) ?? clip.in + clip.out) * NIGHT_FALLS - clip.in) / clip.speed : 0, end = clip ? clip.start + clipLength(clip) : 0;
    const from = clip ? (day === 'to-night' ? Math.max(clip.start, turns) : clip.start) : Infinity, to = day === 'to-day' ? Math.min(end, turns) : end;
    if (dark && from - dark.to < 0.05) { dark.to = to; continue; }
    if (dark && dark.to - dark.from >= STEADY_LEAST) { const length = Math.min(STEADY_MOST, dark.to - dark.from); add('night', dark.id, dark.from, Math.ceil(length), 0, 1, length); }
    dark = clip && { id: clip.id, from, to };
  }

  const lyrics = new Set(allLyrics(timeline).map((line) => line.id)), lastSung = new Map<string, number>();
  const words = textLayers(timeline).filter((layer) => !layer.hidden).flatMap((layer) => layer.items).filter((text) => !text.graphic && text.text.trim()).sort((a, b) => a.start - b.start);
  const rests = (kind: SoundKind, text: TextItem, at: number) => {
    if (!lyrics.has(text.id)) return true;
    if (at - (lastSung.get(kind) ?? -Infinity) < LYRICS_APART) return false;
    lastSung.set(kind, at);
    return true;
  };
  for (const text of words) {
    const end = text.start + text.length, { enter, exit } = text, small = lyrics.has(text.id) ? 0.7 : 1;
    if (enter?.preset === 'light-write' && rests('shimmer', text, text.start)) {
      const sung = text.karaoke?.words ?? [];  // The pen keeps time with the singing.
      add('shimmer', text.id, text.start, Math.max(0.6, sung.length > 1 ? Math.min(text.length, sung[sung.length - 1] + 0.4) : enter.duration), 0, small);
    }
    const sung = text.karaoke?.words ?? [], sungFrom = sung[0] ?? null, sungTo = sung[sung.length - 1] ?? 0;  // A sung line is made as it is sung.
    if (enter?.preset === 'molten-gold' && rests('pour', text, text.start)) add('pour', text.id, text.start + (sungFrom ?? 0), sungFrom === null ? enter.duration : Math.max(0.6, sungTo - sungFrom + 0.7), 0, small);
    if (enter?.preset === 'lightning' && rests('thunder', text, text.start)) { const strikes = sungFrom ?? enter.duration * STRIKES, before = sungFrom === null ? strikes : 0.05; add('thunder', text.id, text.start + strikes, before + 3, before, small); }
    if (enter && isFlower(enter.preset) && rests('petals', text, text.start)) add('petals', `in-${text.id}`, text.start + (sungFrom ?? 0), sungFrom === null ? enter.duration : Math.max(0.6, sungTo - sungFrom + 0.7), 0, small);
    if (exit?.preset === 'molten-gold' && rests('pour', text, end)) add('pour', `out-${text.id}`, end - exit.duration, exit.duration, 0, 0.7 * small);
    if (exit?.preset === 'lightning' && rests('thunder', text, end)) add('thunder', `out-${text.id}`, end - exit.duration * (1 - GOES), 0.05 + 2.6, 0.05, 0.8 * small);
    if (exit && isFlower(exit.preset) && rests('petals', text, end)) add('petals', `out-${text.id}`, end - exit.duration, exit.duration, 0, 0.8 * small);
    if (enter?.preset === 'shatter' && rests('gather', text, text.start)) add('gather', text.id, text.start, Math.max(0.5, enter.duration), 0, small);
    if (enter?.preset === 'dust' && rests('sand', text, text.start)) add('sand', `in-${text.id}`, text.start, enter.duration + 0.5, 0, 0.8 * small);
    if (exit?.preset === 'shatter' && rests('glass', text, end)) { const breaks = exit.duration * CRACKS + 0.03; add('glass', text.id, end - exit.duration + breaks, Math.max(1.8, exit.duration + 0.8), breaks, 0.7 * small); }
    if (exit?.preset === 'dust' && rests('sand', text, end)) add('sand', `out-${text.id}`, end - exit.duration, exit.duration + 0.5, 0, 0.8 * small);
  }
  const seen = new Set<string>();
  return cues.filter((cue) => !seen.has(cue.id) && seen.add(cue.id)).sort((a, b) => a.start - b.start || a.id.localeCompare(b.id));
}

/** When somebody is singing, lines close together as one. */
export function sungTimes(timeline: Timeline): [number, number][] {
  const sung: [number, number][] = [];
  for (const line of allLyrics(timeline)) {
    const last = sung[sung.length - 1], end = line.start + line.length;
    if (last && line.start - last[1] < 0.8) last[1] = Math.max(last[1], end); else sung.push([line.start, end]);
  }
  return sung;
}

export const effectSounds = (timeline: Timeline): Sound[] => timeline.layers.filter(isEffectSounds).flatMap((layer) => layer.items).filter((sound) => sound.id.startsWith(PREFIX)).sort((a, b) => a.start - b.start);
export const soundsOn = (timeline: Timeline) => Array.isArray(timeline.effect_sounds);
/** How loud they all are together. */
export const effectVolume = (timeline: Timeline) => timeline.layers.find(isEffectSounds)?.volume ?? 1;
export const setEffectVolume = (timeline: Timeline, volume: number): Timeline => ({ ...timeline, layers: timeline.layers.map((layer) => (isEffectSounds(layer) ? { ...layer, volume } : layer)) });

function laid(timeline: Timeline, sounds: Sound[]): Timeline {
  const old = timeline.layers.filter(isEffectSounds), volume = old[0]?.volume ?? 1;
  // What the person put on these layers stays where it is.
  const rows = old.map((layer): AudioLayer => ({ ...layer, items: layer.items.filter((sound) => !sound.id.startsWith(PREFIX)) }));
  const end = (sound: Sound) => sound.start + (sound.out - sound.in) / sound.speed;
  for (const sound of sounds) {
    let row = rows.find((layer) => !layer.locked && layer.items.every((other) => end(other) <= sound.start + 1e-6 || end(sound) <= other.start + 1e-6));
    if (!row) {
      if (rows.length >= LAYERS) continue;
      const taken = new Set(timeline.layers.concat(rows).map((layer) => layer.id));
      let n = 1;
      while (taken.has(n === 1 ? EFFECT_SOUNDS : `${EFFECT_SOUNDS}-${n}`)) n += 1;
      rows.push(row = { id: n === 1 ? EFFECT_SOUNDS : `${EFFECT_SOUNDS}-${n}`, kind: 'audio', name: 'Effect sounds', ripple: false, muted: old[0]?.muted ?? false, volume, items: [] });
    }
    row.items.push(sound);
  }
  const kept = new Map(rows.map((row) => [row.id, { ...row, items: row.items.sort((a, b) => a.start - b.start) }]));
  const layers = timeline.layers.flatMap((layer): Timeline['layers'] => { if (!isEffectSounds(layer)) return [layer]; const row = kept.get(layer.id); kept.delete(layer.id); return row?.items.length ? [row] : []; });
  return { ...timeline, layers: [...layers, ...[...kept.values()].filter((row) => row.items.length)] };
}

/** The sounds that still have to be asked for: those of new effects, and of effects that now last longer or shorter. */
export const ordersFor = (timeline: Timeline, cues: SoundCue[]): SoundOrder[] => {
  const there = new Set(effectSounds(timeline).map((sound) => sound.id)), known = new Set(timeline.effect_sounds ?? []);
  return cues.filter((cue) => there.has(cue.id) || !known.has(cue.id)).map(({ kind, seconds, lands }) => ({ kind, seconds, lands }));
};

/** The video with a sound on each effect; the very same timeline when nothing had to change. `made`: by orderKey. */
export function withEffectSounds(timeline: Timeline, cues: SoundCue[], made: ReadonlyMap<string, MadeSound>): Timeline {
  if (!soundsOn(timeline)) return timeline;
  const was = new Map(effectSounds(timeline).map((sound) => [sound.id, sound])), known = new Set(timeline.effect_sounds), end = pictureEnd(timeline), sung = sungTimes(timeline);
  const sounds: Sound[] = [], given: string[] = [];
  for (const cue of cues) {
    const old = was.get(cue.id), sound = made.get(orderKey(cue));
    if (!old && known.has(cue.id)) { given.push(cue.id); continue; }  // Taken off by the person.
    if (!sound) { if (old) { sounds.push(old); given.push(cue.id); } continue; }
    const from = Math.max(0, -cue.start), start = round(cue.start + from), steady = cue.length !== null;
    const out = round(Math.min(sound.duration, cue.length === null ? sound.duration : cue.length, from + end - start)), lasts = out - from;
    if (lasts < 0.2) continue;
    const cut = out < sound.duration - 0.01, fade = Math.min(FADE, lasts / 3);
    const dips = sung.map(([a, b]): MusicDip => ({ start: round(Math.max(from, a - start + from)), end: round(Math.min(out, b - start + from)) })).filter((dip) => dip.end - dip.start > 0.2);
    // Ducked like the music, so an effect never pulls the song down, and gives way to anyone speaking.
    const { music_dips: _, ...kept } = old ?? { volume: cue.volume, muted: false };
    sounds.push({ ...kept, id: cue.id, asset_id: sound.asset_id, start, in: round(from), out, speed: 1, fade_in: steady ? round(fade) : 0, fade_out: steady || cut ? round(fade) : 0, duck: true, name: cue.name, source_length: sound.duration, ...(dips.length ? { music_dips: dips } : {}) });
    given.push(cue.id);
  }
  const same = given.length === timeline.effect_sounds!.length && given.every((id, n) => timeline.effect_sounds![n] === id) && sounds.length === was.size && sounds.every((sound) => alike(sound, was.get(sound.id)));
  return same ? timeline : { ...laid(timeline, sounds), effect_sounds: given };
}
const alike = (a: Sound, b: Sound | undefined) => Boolean(b) && a.asset_id === b!.asset_id && (['start', 'in', 'out', 'fade_in', 'fade_out'] as const).every((key) => Math.abs(a[key] - b![key]) < 0.002)
  && (a.music_dips ?? []).length === (b!.music_dips ?? []).length && (a.music_dips ?? []).every((dip, n) => Math.abs(dip.start - b!.music_dips![n].start) < 0.002 && Math.abs(dip.end - b!.music_dips![n].end) < 0.002);

/** Turns them on, for the sounds to be put in next, or off, all gone. */
export const switchSounds = (timeline: Timeline, on: boolean): Timeline => (on ? { ...timeline, effect_sounds: timeline.effect_sounds ?? [] } : { ...laid(timeline, []), effect_sounds: null });
/** One effect's sound taken off, or allowed again. */
export function switchSound(timeline: Timeline, id: string, on: boolean): Timeline {
  if (on) return { ...timeline, effect_sounds: (timeline.effect_sounds ?? []).filter((known) => known !== id) };
  return laid(timeline, effectSounds(timeline).filter((sound) => sound.id !== id));
}
