/**
 * Clips to movie: the film Kanaa planned from a day's clips (backend app/services/movie_plan.py) as a timeline. The plan
 * says which moment plays when; how it looks and joins is decided here, by the film's feel. Everything is an ordinary
 * clip, title and song, so all of it can be changed afterwards.
 */
import type { LookName, Transition } from './animation.ts';
import { applyMove, focusOnScreen, type MovePreset } from './presets.ts';
import { DEFAULT_ADJUST, emptyTimeline, fillScale, fittedSize, type Clip, type Finish, type Format, type Sound, type SourceFacts, type Movie, type TextItem, type Timeline } from './model.ts';
import type { MusicMood } from './themes.ts';
import { FEELS, isMine, markMine, type FeelId } from './simple-feel.ts';

export type MovieShot = { media_id: number; kind: 'video' | 'image'; start: number; length: number; in: number; out: number; speed: number; /** Its own sound is worth hearing. */ sound: boolean; heard: 'glad' | 'talk' | null; /** Its louder moments, in dB below full. */ loud: number;
  scene: number; focus: { x: number; y: number } | null; /** In a frame narrower than the picture: where its middle stands at the start and at the end. */ pan?: [number, number] | null; /** How light it is, 0 to 255. */ light: number; faces: number[]; moves: number };
export type LeftOut = { media_id: number; why: 'dark' | 'shaky' | 'short' | 'same' | 'room' | 'asked' | 'unread'; says: string };
export type MoviePlan = { seconds: number; asked: number; shots: MovieShot[]; left: LeftOut[]; scenes: number; people: number; everyone: boolean; song: { start: number; /** The part played, in dB below full. */ loud: number; beats: number[]; level: number[] } | null; /** When the first was filmed, seconds since 1970. */ filmed: number | null };
export type MovieSong = { asset_id: string; name: string; seconds: number };

type Dress = { look: LookName; /** Between two shots of one scene. */ inside: Transition | null; /** Where one clip follows itself, so it does not seem to jump. */ again: Transition; finish: Finish | null; big: boolean; title: Pick<TextItem, 'font' | 'tamil_font' | 'color' | 'size' | 'style' | 'enter' | 'exit' | 'subtitle_color' | 'subtitle_spacing' | 'spacing'>; photos: MovePreset[]; moods: MusicMood[]; needs: number };
const fade = (duration: number) => ({ preset: 'fade' as const, duration });
const finish = (grade: number, glow: number, vignette: number, grain: number): Finish => ({ letterbox: false, grade, glow, vignette, grain });
/** How each feel looks. How its scenes join is simple-feel.ts's, so the Feel panel shows it as chosen. */
export const DRESS: Record<FeelId, Dress> = {
  calm: { look: 'warm', inside: { kind: 'crossfade', duration: 0.8 }, again: { kind: 'crossfade', duration: 0.8 }, finish: finish(0, 0.15, 0.25, 0), big: false, photos: ['push-in', 'pull-out'], moods: ['calm', 'romantic', 'inspiring'], needs: 1,
    title: { font: 'Didot', tamil_font: 'Arima', color: '#ffffff', size: 76, style: 'shadow', enter: fade(1.2), exit: fade(0.8), subtitle_color: '#efe3cc', subtitle_spacing: 6, spacing: 2 } },
  romantic: { look: 'warm', inside: { kind: 'crossfade', duration: 0.6 }, again: { kind: 'crossfade', duration: 0.7 }, finish: finish(0, 0.35, 0.3, 0), big: false, photos: ['push-in', 'pull-out'], moods: ['romantic', 'calm', 'inspiring'], needs: 2.2,
    title: { font: 'Snell Roundhand', tamil_font: 'Kavivanar', color: '#ffe9bd', size: 88, style: 'shadow', enter: { preset: 'light-write', duration: 2.2 }, exit: fade(0.7), subtitle_color: '#f6dfae', subtitle_spacing: 5 } },
  grand: { look: 'none', inside: null, again: { kind: 'crossfade', duration: 0.5 }, finish: finish(0.6, 0.25, 0.35, 0.15), big: true, photos: ['push-in', 'pull-out'], moods: ['cinematic', 'inspiring', 'energetic'], needs: 2.4,
    title: { font: 'Copperplate', tamil_font: 'Baloo Thambi 2', color: '#ffffff', size: 80, style: 'shadow', enter: { preset: 'molten-gold', duration: 2.4 }, exit: fade(0.6), subtitle_color: '#f2d79a', subtitle_spacing: 7 } },
  lively: { look: 'vivid', inside: null, again: { kind: 'crossfade', duration: 0.35 }, finish: null, big: true, photos: ['push-in', 'punch-in'], moods: ['happy', 'energetic', 'inspiring'], needs: 0.6,
    title: { font: 'Futura', tamil_font: 'Baloo Thambi 2', color: '#ffffff', size: 84, style: 'shadow', enter: { preset: 'word-rise', duration: 0.8 }, exit: fade(0.4), subtitle_color: '#ffe066', subtitle_spacing: 4 } },
};
/** Songs for this feel from the person's own music library: long enough, of the right mood, three at a time. */
export function songsFor<T extends { id: string; name: string; seconds: number; mood: string }>(tracks: T[], feel: FeelId, seconds: number, turn = 0, count = 3): T[] {
  const seen = new Set<string>();
  const fits = DRESS[feel].moods.flatMap((mood) => tracks.filter((track) => track.mood === mood && track.seconds >= Math.min(seconds, 60) && track.seconds < 1200)
    .sort((a, b) => Number(a.seconds < seconds) - Number(b.seconds < seconds) || Number(/^track\b/i.test(a.name)) - Number(/^track\b/i.test(b.name)) || a.name.localeCompare(b.name)))
    .filter((track) => { const key = `${track.name}-${Math.round(track.seconds)}`; if (seen.has(key)) return false; seen.add(key); return true; });
  if (fits.length <= count) return fits;
  return Array.from({ length: count }, (_, n) => fits[(turn * count + n) % fits.length]);
}
export const clock = (seconds: number) => `${Math.floor(Math.round(seconds) / 60)}:${String(Math.round(seconds) % 60).padStart(2, '0')}`;
/** The lengths offered, in seconds. */
export const LENGTHS = [30, 60, 120, 180] as const;
const APART = 9;  // Seconds between two scenes that arrive in the feel's own way.
const PORTAL = { kind: 'portal' as const, duration: 1.6 };
const round = (value: number) => Math.round(value * 1000) / 1000;

const DIP = 15, OVER = 9, PLACE = 26;  // In dB: how far the song dips under voices, how far they stay above it then, and how far under the song a place is heard.
const times = (db: number) => 10 ** (db / 20), limited = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));
/** How loud everything plays. Voices come to one level, as far as they can be raised; the song starts from where it stays under
 *  them once it dips; and every other shot is only just heard. The whole film is brought to its proper loudness at the end. */
export function mix(plan: MoviePlan): { shots: number[]; song: number; dips: { duck_threshold: number; duck_depth: number } } {
  const voice = (shot: MovieShot) => limited(times(-15 - shot.loud), 0.3, 2);
  if (!plan.song) return { shots: plan.shots.map((shot) => round(voice(shot))), song: 0, dips: { duck_threshold: -30, duck_depth: DIP } };
  const quietest = Math.min(...plan.shots.filter((shot) => shot.sound).map((shot) => shot.loud + 20 * Math.log10(voice(shot))), -8);
  const music = Math.min(-14, quietest + DIP - OVER), song = limited(times(music - plan.song.loud), 0.05, 1), plays = plan.song.loud + 20 * Math.log10(song);
  return { song: round(song), dips: { duck_threshold: round(limited(quietest - 8, -50, -12)), duck_depth: DIP },
    shots: plan.shots.map((shot) => round(shot.sound ? voice(shot) : limited(times(plays - PLACE - shot.loud), 0, 0.5))) };
}

/** Lifts a shot that came out dark, never all the way: a dim hall stays a dim hall. Gamma works on the middle, so lamps don't burn out. */
export function lift(light: number): number {
  if (light >= 82 || light <= 0) return 1;
  const wanted = Math.min(92, light + 28);
  return round(Math.min(1.4, Math.log(light / 255) / Math.log(wanted / 255)));
}

/** The picture fills the frame, with whoever is in it as near the middle as the picture's edge allows. */
export function placed(shot: MovieShot, source: SourceFacts | undefined, format: Format): Clip['transform'] {
  const rest = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
  if (!source?.width || !source.height) return rest;
  const size = { width: source.width, height: source.height }, scale = fillScale(size, 0, format), fitted = fittedSize(size, 0, format);
  const put = (at: number, shown: number) => Math.min(shown / 2, Math.max(1 - shown / 2, 0.5 - (at - 0.5) * shown));
  const wide = fitted.width * scale / format.width, tall = fitted.height * scale / format.height;
  const [from, to] = (shot.pan ?? [shot.focus?.x ?? 0.5, shot.focus?.x ?? 0.5]).map((at) => round(put(at, Math.max(1, wide))));
  const moves = shot.kind === 'video' && Math.abs(to - from) > 0.01 ? { keyframes: { x: [{ t: 0, v: from, ease: 'easeInOut' as const }, { t: round(shot.length), v: to, ease: 'linear' as const }] } } : {};
  return { ...rest, ...moves, scale: round(scale), x: from, y: round(put(shot.focus ? shot.focus.y + 0.06 : 0.5, Math.max(1, tall))) };
}

/** How each shot arrives. Scenes change as the feel has it; inside a scene the grand and lively cut on the beat; and once, where
 *  the song lifts and the place changes, a portal opens. */
export function arrivals(plan: MoviePlan, feel: FeelId): (Transition | null)[] {
  const dress = DRESS[feel], scene = FEELS.find((each) => each.id === feel)!.scene;
  // No more than a third of a shot is spent arriving, or there is little left of it to see.
  const fits = (transition: Transition | null, n: number, most = 0.34): Transition | null => {
    if (!transition) return null;
    const duration = Math.min(transition.duration, most * Math.min(plan.shots[n - 1].length, plan.shots[n].length));
    return duration < 0.2 ? null : { ...transition, duration: round(duration) };
  };
  let since = 0;  // When a scene last arrived so: many in a row would stop the film again and again.
  const found = plan.shots.map((shot, n): Transition | null => {
    if (!n) return null;
    const before = plan.shots[n - 1];
    if (before.media_id === shot.media_id) return fits(dress.again, n);
    if (before.scene === shot.scene || shot.start - since < APART) return fits(dress.inside, n);
    since = shot.start;
    return fits(scene, n);
  });
  if (!dress.big || plan.seconds < 25) return found;
  // The lift: where the song is much louder than just before.
  const level = (time: number) => { const { beats = [], level: loud = [] } = plan.song ?? {}; const near = loud.filter((_, k) => Math.abs(beats[k] - time) < 2); return near.length ? near.reduce((sum, each) => sum + each, 0) / near.length : 0.5; };
  let best = -1, most = -Infinity;
  plan.shots.forEach((shot, n) => {
    const before = plan.shots[n - 1];
    if (!before || before.scene === shot.scene || before.sound || shot.sound || Math.min(before.length, shot.length) < 1.8) return;
    const share = shot.start / plan.seconds;
    if (share < 0.2 || share > 0.8) return;
    const value = level(shot.start + 1.5) - level(shot.start - 2.5) - Math.abs(share - 0.5);
    if (value > most) { most = value; best = n; }
  });
  if (best > 0) {
    const from = plan.shots[best - 1];  // The ring opens beside whoever is in the picture before it, not over their face.
    found[best] = fits({ ...PORTAL, ...(from.focus && from.faces.length ? { direction: from.focus.x > 0.5 ? 'left' : 'right' } : {}) } as Transition, best, 0.6);
  }
  return found;
}

export const filmedOn = (filmed: number | null, language: string): string => (filmed === null ? '' : new Intl.DateTimeFormat(language === 'ta' ? 'ta-IN' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric' }).format(new Date(filmed * 1000)));

const latin = 0.58, tamil = 0.74, mark = 0.3;  // How wide a letter is, in its own size, about.
/** The title on one line where it can be: most of a tall picture's width, less of a wide one, where big letters would fill its height. */
export function titleSizes(title: string, size: number, under: number, format: Format): { size: number; subtitle_size: number } {
  const across = [...title].reduce((sum, letter) => sum + (/\p{M}/u.test(letter) ? mark : /[\u0b80-\u0bff]/.test(letter) ? tamil : letter === ' ' ? mark : latin), 0);
  const shape = format.width / format.height, wide = Math.min(1, Math.max(0, (shape - 0.5625) / 1.2));  // 0 upright, 1 at 16:9.
  const most = size * (1 - 0.36 * wide), room = 720 * (0.86 - 0.24 * wide);  // Sizes are those of a picture 720 wide.
  const one = room / Math.max(1, across);  // A long title takes two lines rather than small letters.
  const fits = Math.max(22, Math.round(one >= 30 ? Math.min(most, one) : Math.min(most * 0.75, one * 1.8)));
  return { size: fits, subtitle_size: Math.max(15, Math.min(34, Math.round(fits * under))) };
}

const same = (a: Transition | null | undefined, b: Transition | null | undefined) => (a?.kind ?? null) === (b?.kind ?? null);
/** Another feel for a film already made, its shots and times left as they are: how scenes and shots join, the colours, the
 *  finish and how the title comes. What the person set on one shot stays. (Every shot is another clip here, so what a lyric
 *  video does, a big arrival at every new picture, would stop the film at each cut.) */
export function redress(timeline: Timeline, feel: FeelId): { timeline: Timeline; kept: number } {
  const had = timeline.feel ?? feel, was = DRESS[had], now = DRESS[feel], sceneOf = (id: FeelId) => FEELS.find((each) => each.id === id)!.scene;
  const main = timeline.layers[0], kept: string[] = [];
  if (main.kind !== 'video') return { timeline, kept: 0 };
  const items = main.items.map((clip, n): Clip => {
    const before = main.items[n - 1], next = clip.look === was.look ? { ...clip, look: now.look } : clip;
    if (!before) return next;
    const own = isMine(clip, 'mine:transition_in'), again = before.media_id === clip.media_id;
    const scene = same(clip.transition_in, sceneOf(had)) && !again, portal = clip.transition_in?.kind === 'portal';
    if (own || !(scene || portal || again || same(clip.transition_in, was.inside))) { kept.push(clip.id); return next; }
    if (portal && now.big) return next;
    const wanted = again ? now.again : scene || portal ? sceneOf(feel) : now.inside, duration = wanted && Math.min(wanted.duration, 0.34 * Math.min(clipSeconds(before), clipSeconds(clip)));
    return { ...next, transition_in: wanted && duration! >= 0.2 ? { ...wanted, duration: round(duration!) } : null };
  });
  const layers = timeline.layers.map((layer): Timeline['layers'][number] => (layer === main ? { ...main, items } : layer.kind === 'text' && layer.id === 'movie-title'
    ? { ...layer, items: layer.items.map((text) => (isMine(text, 'mine:enter') ? text : { ...text, enter: now.title.enter && { ...now.title.enter, duration: Math.min(now.title.enter.duration, text.length * 0.6) }, exit: now.title.exit })) } : layer));
  const finished = JSON.stringify(timeline.finish ?? null) === JSON.stringify(was.finish) ? { ...timeline, finish: now.finish } : timeline;
  return { timeline: markMine({ ...finished, layers, feel }, kept, 'mine:transition_in', true), kept: kept.length };
}
const clipSeconds = (clip: Clip) => (clip.out - clip.in) / clip.speed;

/** Every cut on a whole frame, each shot ending exactly where the next begins. */
export function onFrames(shots: MovieShot[], fps: number): MovieShot[] {
  const frame = (time: number) => Math.round(time * fps) / fps, exact = (value: number) => Math.round(value * 1e9) / 1e9;
  return shots.map((shot) => {
    const start = frame(shot.start), length = Math.max(1 / fps, frame(shot.start + shot.length) - start);
    return { ...shot, start: exact(start), length: exact(length), out: exact(shot.in + length * shot.speed) };
  });
}

/** The whole film. Without a song the shots keep their own sound. */
export function movieTimeline(plan: MoviePlan, wanted: { feel: FeelId; format: Format; title: string; subtitle: string; song: MovieSong | null; movie?: Movie; source: (mediaId: number) => SourceFacts | undefined; newId: () => string }): Timeline {
  const { feel, format, song, newId } = wanted, dress = DRESS[feel], shots = onFrames(plan.shots, format.fps), comes = arrivals({ ...plan, shots }, feel), levels = mix(song ? { ...plan, shots } : { ...plan, shots, song: null }), last = shots.length - 1;
  let photo = 0;
  const items = shots.map((shot, n): Clip => {
    const source = wanted.source(shot.media_id), still = shot.kind === 'image', volume = levels.shots[n];
    const clip: Clip = { id: newId(), media_id: shot.media_id, start: shot.start, in: shot.in, out: shot.out, speed: shot.speed, volume, muted: !shot.sound && shot.speed !== 1, enabled: true, fade_in: shot.sound ? 0.15 : 0, fade_out: shot.sound ? 0.25 : 0,
      transform: placed(shot, source, format), adjust: { ...DEFAULT_ADJUST, gamma: lift(shot.light) }, frame_locked: true, look: dress.look, transition_in: comes[n], ...(n === last ? { exit: { preset: 'fade', duration: 1.2 }, fade_out: 1 } : {}) };
    if (still && source?.width && source.height) {
      const aim = shot.focus ? focusOnScreen(clip.transform, shot.focus, { width: source.width, height: source.height }, 0, format) : null;
      clip.transform = applyMove(clip.transform, dress.photos[photo++ % dress.photos.length], 0, shot.length, aim);
    }
    return clip;
  });
  const timeline = emptyTimeline(format), layers: Timeline['layers'] = [{ ...timeline.layers[0], items } as Timeline['layers'][number]];
  const title = wanted.title.trim(), first = shots[0];
  if (title && first) {
    const start = 0.4, length = round(Math.max(dress.needs + 1.2, Math.min(first.length - start - 0.2, dress.needs + 2.8)));
    layers.push({ id: 'movie-title', kind: 'text', name: 'Title', items: [{ id: newId(), start, length, text: title, ...(wanted.subtitle.trim() ? { subtitle: wanted.subtitle.trim() } : {}), position: 'center', ...dress.title, ...titleSizes(title, dress.title.size, dress.title.font === 'Snell Roundhand' ? 0.5 : 0.38, format) }] });
  }
  if (song && plan.song) {
    const out = Math.min(song.seconds, plan.song.start + plan.seconds), length = out - plan.song.start;
    const sound: Sound = { id: newId(), asset_id: song.asset_id, start: 0, in: plan.song.start, out: round(out), speed: 1, volume: levels.song, muted: false, fade_in: plan.song.start > 0.5 ? 0.4 : 0, fade_out: Math.min(2.5, length / 4),
      // Quieter while somebody laughs or speaks.
      duck: true, duck_preset: 'medium', ...levels.dips, name: song.name.slice(0, 120), source_length: song.seconds };
    layers.push({ id: 'music', kind: 'audio', name: 'Music', items: [sound] });
  }
  return { ...timeline, layers, feel, ...(wanted.movie ? { movie: wanted.movie } : {}), normalize_audio: true, ...(dress.finish ? { finish: dress.finish } : {}), effect_sounds: [] };
}
