import assert from 'node:assert/strict';
import { test } from 'node:test';
import { effectSounds, orderKey, ordersFor, setEffectVolume, soundCues, switchSound, switchSounds, withEffectSounds } from '../src/timeline/effect-sounds.ts';
import { beatSound } from '../src/timeline/beats.ts';
import { updateSound } from '../src/timeline/model.ts';
import { songOf } from '../src/timeline/simple-song.ts';
import { stripSounds } from '../src/timeline/story-strip.ts';

const still = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = (id, start, length, of, living = {}, more = {}) => ({ id, media_id: 50 + of, start, in: 0.6, out: length + 0.6, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: still, living: { original_media_id: of, move: 'push-in', strength: 0.8, dust: 0, mist: 0, ...living }, ...more });
const words = (id, start, length, more = {}) => ({ id, start, length, text: 'வா வா', ...more });
const video = (items, lyrics = [], titles = [], more = {}) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items },
  { id: 'lyric-titles', kind: 'text', items: lyrics }, { id: 'names', kind: 'text', items: titles }, { id: 'song', kind: 'audio', items: [{ id: 's', asset_id: 'a'.repeat(32), name: 'Song', start: 0, in: 0, out: 30, speed: 1, volume: 1 }] }], ...more });
const length = () => 9.2;
const make = (cues) => new Map(cues.map((cue, n) => [orderKey(cue), { asset_id: String(n).padStart(32, '0'), duration: cue.seconds + (cue.length === null ? 1 : 0) }]));
const sounded = (timeline) => { const on = switchSounds(timeline, true), cues = soundCues(on, length); return withEffectSounds(on, cues, make(cues)); };
const near = (a, b, by = 0.02) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`);
const cue = (timeline, kind) => soundCues(timeline, length).find((one) => one.kind === kind);

test('each effect has its sound, landing when it lands', () => {
  const glass = cue(video([clip('a', 0, 8, 1), clip('b', 8, 8, 2, {}, { transition_in: { kind: 'shatter', duration: 1.4 } })]), 'glass');
  near(glass.start + glass.lands, 8 - 0.7 + 0.28 + 0.05);  // Cracks for a fifth of it, then breaks.
  const portal = cue(video([clip('a', 0, 8, 1), clip('b', 8, 8, 2, {}, { transition_in: { kind: 'portal', duration: 1.8 } })]), 'portal');
  near(portal.start, 8 - 0.9); near(portal.start + portal.lands, 8 - 0.9 + 0.74 * 1.8);  // From its first spark, through as the camera is.
  const fly = { next: {}, length: 9.2, at: 8.6, begin: 0.6, lasts: 2, speed: 1, place: [1, 0, 0], view: [0, 0, 1, 1] };
  const flight = cue(video([clip('a', 0, 8, 1, { fly }), clip('b', 8, 8, 2)]), 'flight');
  near(flight.start + flight.lands, 7.3);  // Two thirds into the last two seconds.
  const gone = cue(video([clip('a', 0, 8, 1, { to_dust: 'away-gold' })]), 'sand');
  near(gone.start, 9.2 - 0.9 - 3.8 - 0.6);
  near(cue(video([clip('a', 0, 8, 1, { to_dust: 'form' })]), 'sand').start, 0.3);
  const titles = cue({ ...video([clip('a', 0, 8, 1)]), layers: [...video([clip('a', 0, 12, 1)]).layers, { id: 'credits-sequence', kind: 'video', items: [clip('q', 1, 8, 9, {}, { in: 0, out: 8, title_sequence: { title: 'x', roles: [], style: 'gold' } })] }] }, 'titles');
  near(titles.start, 1); near(titles.lands, 5.05);
  assert.deepEqual(soundCues(video([clip('a', 0, 8, 1), clip('b', 8, 8, 2, {}, { transition_in: { kind: 'crossfade', duration: 1 } })]), length), []);
  assert.deepEqual(soundCues(video([clip('a', 0, 8, 1, { weather: 'rain' }, { enabled: false })]), length), [], 'what is switched off is silent');
});

test('shots side by side in the same rain are one rain, and light goes as its people do', () => {
  const rain = { weather: 'rain', weather_amount: 0.6 };
  const cues = soundCues(video([clip('a', 0, 4, 1, rain), clip('b', 4, 4, 1, rain), clip('c', 8, 4, 2), clip('d', 12, 4, 3, rain), clip('e', 16, 4, 3, { weather: 'fireflies' })]), length);
  assert.deepEqual(cues.map((one) => [one.kind, one.start, one.length]), [['rain', 0, 8], ['rain', 12, 4], ['night', 16, 4]]);
  const light = { energy: 'ribbons-gold' }, both = soundCues(video([clip('a', 0, 8, 1, light), clip('b', 8, 8, 2, { ...light, to_dust: 'away' })]), length);
  assert.deepEqual(both.filter((one) => one.kind === 'ribbons').map((one) => one.start), [0, 8]);
  assert.ok(both.filter((one) => one.kind === 'ribbons')[1].length < 7);
});

test('crickets sing from when night has fallen in a picture until morning', () => {
  const day = (value) => ({ day: value });
  const cues = soundCues(video([clip('a', 0, 8, 1, day('to-night')), clip('b', 8, 4, 1, day('night')), clip('c', 12, 8, 1, day('to-day')), clip('d', 20, 4, 2), clip('e', 24, 4, 3, { day: 'night', weather: 'rain' })]), length);
  const [night, ...rest] = cues.filter((one) => one.kind === 'night');
  assert.equal(rest.length, 0, 'three shots, one night, and none where rain is heard');
  assert.ok(night.start > 3 && night.start < 6 && night.start + night.length > 14 && night.start + night.length < 18, JSON.stringify(night));
});

test('titles sound every time, lyrics now and then', () => {
  const light = { enter: { preset: 'light-write', duration: 2 } }, lines = [0, 4, 8, 12, 16].map((at) => words(`l${at}`, at, 3, light));
  const cues = soundCues(video([clip('a', 0, 30, 1)], lines, [words('t1', 1, 4, light), words('t2', 6, 4, { enter: { preset: 'shatter', duration: 1 }, exit: { preset: 'shatter', duration: 1 } })]), length);
  assert.deepEqual(cues.map((one) => one.id), ['fx-shimmer-l0', 'fx-shimmer-t1', 'fx-gather-t2', 'fx-glass-t2', 'fx-shimmer-l12']);
  assert.ok(cues[0].volume < cues[1].volume);
  near(cues[3].start + cues[3].lands, 9.23);
});

test('gold pours, thunder lands with the bolt, and flowers rustle in and out', () => {
  const as = (preset, enter, exit) => ({ enter: { preset, duration: enter }, exit: { preset, duration: exit } });
  const cues = soundCues(video([clip('a', 0, 40, 1)], [], [words('g', 1, 5, as('molten-gold', 2.4, 1)), words('b', 8, 5, as('lightning', 2, 1)), words('f', 20, 5, as('roses', 2.4, 1.2))]), length);
  assert.deepEqual(cues.map((one) => one.id), ['fx-pour-g', 'fx-pour-out-g', 'fx-thunder-b', 'fx-thunder-out-b', 'fx-petals-in-f', 'fx-petals-out-f']);
  near(cues[2].start + cues[2].lands, 8 + 2 * 0.66);  // As title_magic.py strikes.
  near(cues[3].start + cues[3].lands, 12.22);
  near(cues[5].start, 23.8);
  const sung = soundCues(video([clip('a', 0, 40, 1)], [], [words('s', 3, 4, { enter: { preset: 'lightning', duration: 1.6 }, karaoke: { words: [0.5, 1.5], color: '#fff' } })]), length);
  near(sung[0].start + sung[0].lands, 3.5);
});

test('sounds go on their own layers, quieter under the singing, and are never taken for the song', () => {
  const next = sounded(video([clip('a', 0, 30, 1, { weather: 'rain' })], [words('l1', 5, 3), words('l2', 8.5, 2), words('l3', 20, 3)], [words('t', 4, 5, { enter: { preset: 'dust', duration: 2 } })]));
  const layers = next.layers.filter((layer) => layer.id.startsWith('effect-sounds'));
  assert.deepEqual(layers.map((layer) => [layer.id, layer.ripple, layer.items.length]), [['effect-sounds', false, 1], ['effect-sounds-2', false, 1]]);
  const [rain] = effectSounds(next);
  assert.deepEqual(rain.music_dips, [{ start: 5, end: 10.5 }, { start: 20, end: 23 }]);
  assert.ok(rain.duck && rain.fade_in === 1 && rain.fade_out === 1 && rain.out === 30);
  assert.deepEqual([songOf(next).id, beatSound(next).id, stripSounds(next).length], ['s', 's', 1]);
  const bare = { ...next, layers: next.layers.filter((layer) => layer.id !== 'song') };
  assert.deepEqual([songOf(bare), beatSound(bare)], [null, null]);
});

test('they follow their effects, keep how loud they were set, and change nothing when nothing changed', () => {
  const rain = { weather: 'rain' }, before = sounded(video([clip('a', 0, 8, 1), clip('b', 8, 8, 2, rain)]));
  const again = (timeline) => { const cues = soundCues(timeline, length); return withEffectSounds(timeline, cues, make(cues)); };
  assert.equal(again(before), before);
  const id = effectSounds(before)[0].id, quieter = setEffectVolume(updateSound(before, id, { volume: 0.1 }), 0.6);
  const moved = again({ ...quieter, layers: quieter.layers.map((layer) => (layer.id === 'main' ? { ...layer, items: [clip('a', 0, 5, 1), clip('b', 5, 6, 2, rain)] } : layer)) });
  const [sound] = effectSounds(moved);
  assert.deepEqual([sound.start, sound.out, sound.volume, moved.layers.find((layer) => layer.id === 'effect-sounds').volume], [5, 6, 0.1, 0.6]);
  const dry = again({ ...moved, layers: moved.layers.map((layer) => (layer.id === 'main' ? { ...layer, items: [clip('a', 0, 5, 1), clip('b', 5, 6, 2)] } : layer)) });
  assert.deepEqual([dry.effect_sounds, dry.layers.some((layer) => layer.id === 'effect-sounds')], [[], false]);
});

test('one taken off stays off, and all of them can go', () => {
  const again = (timeline) => { const cues = soundCues(timeline, length); return withEffectSounds(timeline, cues, make(cues)); };
  const on = sounded(video([clip('a', 0, 8, 1, { weather: 'rain' }), clip('b', 8, 8, 2, { weather: 'petals' })])), [first, second] = effectSounds(on).map((sound) => sound.id);
  const off = switchSound(on, first, false);
  assert.equal(again(off), off);
  assert.deepEqual([effectSounds(off).map((sound) => sound.id), ordersFor(off, soundCues(off, length)).length], [[second], 1]);
  assert.deepEqual(effectSounds(again(switchSound(off, first, true))).map((sound) => sound.id), [first, second]);
  const silent = switchSounds(on, false);
  assert.deepEqual([silent.effect_sounds, effectSounds(silent), again(silent) === silent], [null, [], true]);
  const failed = switchSounds(video([clip('a', 0, 8, 1, { weather: 'rain' })]), true);
  assert.equal(withEffectSounds(failed, soundCues(failed, length), new Map()), failed, 'one that could not be made is asked for again');
});

test('nothing is heard past the pictures or before the video', () => {
  const next = sounded(video([clip('a', 0, 4, 1)], [], [words('t', 1, 3, { exit: { preset: 'shatter', duration: 1 } })]));
  const [glass] = effectSounds(next);
  assert.ok(glass.start + glass.out - glass.in <= 4.001 && glass.fade_out > 0);
});
