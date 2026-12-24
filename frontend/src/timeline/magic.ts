/**
 * Movie magic: the movie effects placed through a whole song video in one go. `planMagic` reads the song from the video
 * itself (its lyrics, the lines that come back as the chorus, its scenes) and says what it would add where, so the person
 * can take any of it off first; `prepareMagic` and `landMagic` then turn what is left into videos to make and one change
 * to the timeline. Nothing here moves a picture, a word or the song in time, and what is already there is never replaced.
 */
import { canFlyInto, beforeIt, flownInto, landFlights, planFlights, type FlightJob, type FlightPlan } from './flights.ts';
import type { CreditDetails } from './film-credits.ts';
import { livingChoice, livingSource, NO_LOOKS, type LivingChoice } from './living.ts';
import { clipLength, duration, mainLayer, updateClip, type Clip, type LivingLink, type SourceFacts, type Timeline } from './model.ts';
import { markMine } from './simple-feel.ts';
import { AMOUNTS, asItIs, centred, movingSeconds, resting, setArrival, weatherPictures, type WeatherId } from './simple-pictures.ts';
import { chorusSections, lyricLines } from './song-sections.ts';
import { planSequence, sequenceOf, type SequencePlan, type SequenceStyle } from './title-sequence.ts';

export type MagicLevel = 'gentle' | 'cinematic' | 'big';
export type MagicKind = 'sequence' | 'weather' | 'fly' | 'light' | 'shatter' | 'dust';
/** Why it goes there: a word that is sung, or the part of the song. */
export type MagicWhy = { word: string } | 'opening' | 'chorus' | 'last-chorus' | 'heart' | 'ending';
export type MagicIdea = { id: string; kind: MagicKind; /** The pictures it changes, one scene's shots. */ clips: string[]; picture: number | null; at: number; why: MagicWhy; add: Partial<LivingLink>; sequence?: SequencePlan };
type Facts = (mediaId: number) => SourceFacts | undefined;

type Measure = { weather: number; fly: number; light: number; shatter: boolean; dust: boolean; style: SequenceStyle };
const LEVELS: Record<MagicLevel, Measure> = {
  gentle: { weather: 2, fly: 0, light: 1, shatter: false, dust: false, style: 'moon' },
  cinematic: { weather: 2, fly: 2, light: 2, shatter: false, dust: true, style: 'gold' },
  big: { weather: 3, fly: 3, light: 4, shatter: true, dust: true, style: 'ember' },
};
/** How much suits the feel the video already has. */
export const levelFor = (feel: Timeline['feel']): MagicLevel => (feel === 'calm' ? 'gentle' : feel === 'grand' || feel === 'lively' ? 'big' : 'cinematic');

/** Words that ask for something in the air. Tamil by how a word begins, because its endings change (so no closing dot); English by the whole word. */
const AIR: [WeatherId, string, string][] = [
  ['petals', 'பூவே பூவை பூக்க பூவின் பூவும் பூக்கள பூந்த மலர தாமரை முல்லை மல்லிகை ரோஜா', 'flower petal rose jasmine blossom'],
  ['rain', 'மழை தூறல சாரல', 'rain monsoon'], ['snow', '', 'snow winter'],
  ['leaves', 'இலை தென்றல காற்ற', 'leaves leaf autumn breeze wind'],
  ['mist', 'பனி மேகம மேகங்க மேகமே முகில', 'mist fog cloud dew'],
  ['fireflies', 'மின்மினி நட்சத்திர விண்மீன நிலவ நிலா வெண்ணில இரவ நள்ளிரவ', 'star night moon moonlight firefly fireflies'],
];
const STEMS = AIR.map(([id, tamil, english]): [WeatherId, string[], Set<string>] => [id, tamil.split(' ').filter(Boolean), new Set(english.split(' ').flatMap((word) => [word, `${word}s`]))]);
/** What the words call for, and the word that says so. */
export function airIn(text: string): { id: WeatherId; word: string; hits: number } | null {
  // A rain of flowers is flowers.
  if (/பூ\s*மழை/.test(text)) return { id: 'petals', word: 'பூ மழை', hits: 2 };
  const words = text.toLowerCase().split(/[^\p{L}\p{M}]+/u).filter(Boolean);
  let best: { id: WeatherId; word: string; hits: number } | null = null;
  for (const [id, stems, whole] of STEMS) {
    const said = words.filter((word) => whole.has(word) || stems.some((stem) => word.startsWith(stem)));
    if (said.length > (best?.hits ?? 0)) best = { id, word: said[0], hits: said.length };
  }
  return best;
}

type Scene = { clips: Clip[]; picture: number; start: number; end: number };
function scenesOf(timeline: Timeline): Scene[] {
  const scenes: Scene[] = [];
  for (const clip of mainLayer(timeline).items) {
    const last = scenes[scenes.length - 1], end = clip.start + clipLength(clip);
    if (last && last.picture === livingSource(clip)) { last.clips.push(clip); last.end = end; } else scenes.push({ clips: [clip], picture: livingSource(clip), start: clip.start, end });
  }
  return scenes;
}
const shared = (a: number, b: number, [from, to]: [number, number]) => Math.max(0, Math.min(b, to) - Math.max(a, from));
const DUST_LEAST = 3;  // Seconds a shot needs for its people to blow away unhurried.

/** What it would add, in the order it is seen. `people`: whether a picture has someone in it, large enough to be lit. */
export function planMagic(timeline: Timeline, level: MagicLevel, facts: Facts, people: (picture: number) => boolean, credits: CreditDetails | null): MagicIdea[] {
  const measure = LEVELS[level], isPicture = (id: number) => facts(id)?.media_type === 'image', total = duration(timeline);
  const fit = new Set(weatherPictures(timeline, isPicture).map((clip) => clip.id)), scenes = scenesOf(timeline), lines = lyricLines(timeline);
  const sung = chorusSections(timeline), parts: [number, number][] = sung.length ? sung : total > 20 ? [[total * 0.55, total * 0.75]] : [];
  const ideas: MagicIdea[] = [], taken = new Set<Scene>();
  const why = (at: number): MagicWhy => (!sung.length ? 'heart' : at === parts.length - 1 && at > 0 ? 'last-chorus' : 'chorus');
  const good = (clip: Clip) => fit.has(clip.id);

  if (credits && !sequenceOf(timeline)) {
    const sequence = planSequence(timeline, credits, measure.style);
    if (typeof sequence !== 'string') ideas.push({ id: 'sequence', kind: 'sequence', clips: [], picture: scenes.find((scene) => scene.end > sequence.start + sequence.length)?.picture ?? null, at: sequence.start, why: 'opening', add: {}, sequence });
  }

  // The last scene the words are sung over: the people blow away and the empty scene stays.
  const lastWord = lines.length ? Math.max(...lines.map((line) => line.start + line.length)) : total;
  const closing = [...scenes].reverse().find((scene) => scene.start < lastWord - 1 && scene.clips.some(good)), last = closing?.clips[closing.clips.length - 1];
  const goes = measure.dust && closing && last && good(last) && people(closing.picture) && clipLength(last) >= DUST_LEAST && !last.living?.to_dust && !last.living?.fly;
  if (goes) ideas.push({ id: `dust-${last.id}`, kind: 'dust', clips: [last.id], picture: closing.picture, at: last.start, why: 'ending', add: { to_dust: 'away-gold' } });

  // Light round the people while the chorus is sung: the last one always, then the others from the first.
  const order = parts.map((_, at) => at).sort((a, b) => Number(b === parts.length - 1) - Number(a === parts.length - 1) || a - b);
  const has = (scene: Scene, what: (clip: Clip) => unknown) => scene.clips.some(what), aired = (clip: Clip) => Boolean(clip.living?.weather) || (clip.living?.mist ?? 0) > 0;
  // What is there already counts towards how much there should be, so asking again never piles more on.
  let lit = scenes.filter((scene) => has(scene, (clip) => clip.living?.energy)).length;
  for (const at of order) {
    if (lit >= measure.light) break;
    const scene = scenes.filter((each) => people(each.picture) && !taken.has(each)).map((each) => ({ each, clips: each.clips.filter((clip) => good(clip) && shared(clip.start, clip.start + clipLength(clip), parts[at]) >= Math.min(1.5, clipLength(clip) / 2)) }))
      .filter(({ clips }) => clips.length).sort((a, b) => shared(b.each.start, b.each.end, parts[at]) - shared(a.each.start, a.each.end, parts[at]))[0];
    if (!scene || scene.each.clips.some((clip) => clip.living?.energy)) continue;
    taken.add(scene.each); lit += 1;
    // The last return burns brightest, in a big video.
    const energy = level === 'big' && parts.length > 1 && at === parts.length - 1 ? 'energy-gold' as const : 'ribbons-gold' as const;
    ideas.push({ id: `light-${scene.clips[0].id}`, kind: 'light', clips: scene.clips.map((clip) => clip.id), picture: scene.each.picture, at: scene.clips[0].start, why: why(at), add: { energy } });
  }

  // Into the chorus: glass breaks before the last one in a big video, and the camera flies into the others.
  let flown = mainLayer(timeline).items.filter((clip) => clip.living?.fly).length;
  for (const at of order) {
    const scene = scenes.find((each) => each.start >= parts[at][0] - 3 && each.start <= parts[at][0] + 2), into = scene?.clips[0], before = into && beforeIt(timeline, into.id);
    if (!into || !before || (into.own ?? []).includes('mine:transition_in') || before.living?.fly || into.transition_in?.kind === 'shatter') continue;
    if (measure.shatter && at === parts.length - 1 && good(into) && (good(before))) { ideas.push({ id: `shatter-${into.id}`, kind: 'shatter', clips: [into.id], picture: scene.picture, at: into.start, why: why(at), add: {} }); continue; }
    if (flown >= measure.fly || (goes && before.id === last.id) || !canFlyInto(timeline, [into.id], isPicture).length) continue;
    flown += 1;
    ideas.push({ id: `fly-${into.id}`, kind: 'fly', clips: [into.id], picture: scene.picture, at: into.start, why: why(at), add: {} });
  }

  // In the verses, what the words themselves name; never in two scenes side by side.
  const called = scenes.flatMap((scene, at) => {
    const clips = scene.clips.filter(good), clear = !has(scene, (clip) => aired(clip) || clip.living?.energy) && ![at - 1, at + 1].some((beside) => scenes[beside] && has(scenes[beside], aired));
    const air = clips.length && clear && !taken.has(scene) && scene !== closing ? airIn(lines.filter((line) => shared(line.start, line.start + line.length, [scene.start, scene.end]) >= line.length / 2).map((line) => line.text).join(' ')) : null;
    return air ? [{ scene, clips, at, air }] : [];
  }).sort((a, b) => b.air.hits - a.air.hits || a.at - b.at);
  const placed: typeof called = [];
  for (const each of [...called.filter((one, n) => called.findIndex((other) => other.air.id === one.air.id) === n), ...called]) {  // One of each kind before a second of any.
    if (placed.length >= measure.weather - scenes.filter((scene) => has(scene, aired)).length) break;
    if (!placed.some((other) => Math.abs(other.at - each.at) < 2)) placed.push(each);
  }
  for (const { scene, clips, air } of placed) ideas.push({ id: `weather-${clips[0].id}`, kind: 'weather', clips: clips.map((clip) => clip.id), picture: scene.picture, at: clips[0].start, why: { word: air.word },
    add: air.id === 'mist' ? { mist: AMOUNTS.some } : { weather: air.id, weather_amount: AMOUNTS.some } });
  return ideas.sort((a, b) => a.at - b.at || Number(a.kind === 'light') - Number(b.kind === 'light'));
}

export type MagicWork = { ideas: MagicIdea[]; /** Videos to make, and the pictures as they will be with them. */ plan: FlightPlan; shatter: string[]; sequence: SequencePlan | null };
/** The chosen ideas as videos to make: a picture with several of them is made once. */
export function prepareMagic(timeline: Timeline, ideas: MagicIdea[], facts: Facts): MagicWork {
  const adds = new Map<string, LivingChoice>(), items = mainLayer(timeline).items;
  for (const idea of ideas) if (Object.keys(idea.add).length) for (const id of idea.clips) { const clip = items.find((item) => item.id === id); if (clip) adds.set(id, { ...(adds.get(id) ?? asItIs(clip)), ...idea.add }); }
  let draft = timeline;
  const jobs = new Map<string, FlightJob>();
  for (const [id, choice] of adds) {
    const clip = items.find((item) => item.id === id)!, picture = livingSource(clip), seconds = movingSeconds(clip);
    // Its photo stands in for the video that is not made yet, so its length is what will be asked for.
    const next: Clip = { ...clip, ...NO_LOOKS, ...centred(clipLength(clip), seconds), media_id: picture, ramp: null, reverse: false, transform: resting(clip), living: { original_media_id: picture, ...choice } };
    draft = updateClip(draft, id, next);
    jobs.set(id, { clipId: id, picture, seconds, choice: livingChoice(next), clip: next });
  }
  // Flights already there are drawn for how the next picture is made, so one before a changed picture is made again.
  const wanted = new Map(ideas.filter((idea) => idea.kind === 'fly').map((idea): [string, boolean] => [beforeIt(timeline, idea.clips[0])!.id, true]));
  items.forEach((clip, at) => { if (clip.living?.fly && items[at + 1] && (adds.has(clip.id) || adds.has(items[at + 1].id))) wanted.set(clip.id, true); });
  const flights = planFlights(draft, wanted, facts);
  for (const job of flights.jobs) jobs.set(job.clipId, job);
  return { ideas, plan: { ...flights, jobs: items.flatMap((clip) => jobs.get(clip.id) ?? []) }, shatter: ideas.filter((idea) => idea.kind === 'shatter').map((idea) => idea.clips[0]), sequence: ideas.find((idea) => idea.sequence)?.sequence ?? null };
}

/** What was made, put in as one change; a picture changed meanwhile is left alone. `done`: the ideas now in the video. The title sequence is laid after. */
export function landMagic(timeline: Timeline, asked: Timeline, work: MagicWork, made: Map<string, number>, newId: () => string): { timeline: Timeline; done: string[] } {
  const landed = landFlights(timeline, asked, work.plan, made, newId).timeline, was = new Map(mainLayer(timeline).items.map((clip) => [clip.id, clip]));
  const glass = work.shatter.filter((id) => was.has(id));
  const next = glass.length ? markMine(setArrival(landed, glass, 'glass'), glass, 'mine:transition_in', true) : landed;
  const now = mainLayer(next).items, changed = new Set(now.filter((clip) => was.get(clip.id)?.media_id !== clip.media_id).map((clip) => clip.id));
  const there = ({ kind, clips }: MagicIdea) => (kind === 'sequence' ? false : kind === 'shatter' ? glass.includes(clips[0]) : kind === 'fly' ? flownInto(next, clips[0]) : clips.some((id) => changed.has(id)));
  return { timeline: next, done: work.ideas.filter(there).map((idea) => idea.id) };
}

/** About how long it takes, in minutes, from measurements on this Mac: a new picture is read once, then drawn. */
export function magicTakes({ plan, sequence }: MagicWork): number {
  return Math.max(1, Math.round((new Set(plan.jobs.map((job) => job.picture)).size * 15 + plan.jobs.reduce((sum, job) => sum + job.seconds * (job.choice.fly ? 1.6 : 0.9), 0) + (sequence ? 25 : 0)) / 60));
}
