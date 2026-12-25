import test from 'node:test';
import assert from 'node:assert/strict';
import { soundCues } from '../src/timeline/effect-sounds.ts';
import { NO_LOOKS } from '../src/timeline/living.ts';
import { looksOf, originalPart, setLooks } from '../src/timeline/stack.ts';
import { howMuch, isChosen, isPlain, magicLooks, magicOf, magicVideos, noMagic, NO_MAGIC, placeOn, toggled, withDust, withLightRound, withWeather, withWho } from '../src/timeline/video-magic.ts';

const REST = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = { id: 'a', media_id: 4, start: 0, in: 2, out: 12, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, transform: REST, adjust: {} };
const timeline = (...items) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items }] });
const dressed = (magic, more = {}, item = clip) => { const shot = { ...item, ...more }; return setLooks(timeline(shot), shot.id, originalPart(shot), magicLooks(shot, magic), { media: 50, seconds: 10 }); };

test('weather, light and dust are one look: chosen together, remembered, and nothing at all when all are off', () => {
  const magic = withDust(withLightRound(withWeather(NO_MAGIC, 'snow', 'lots'), 'ribbons', 'blue'), 'away', true);
  assert.deepEqual(magic, { weather: 'snow', amount: 1, energy: 'ribbons-blue', to_dust: 'away-gold' });
  const on = dressed(magic).layers[0].items[0];
  assert.deepEqual(magicOf(on), magic);
  assert.deepEqual([on.media_id, on.in, on.out, on.magic.original_media_id, on.magic.original_in], [50, 0, 10, 4, 2]);
  assert.equal(howMuch(magicOf(on)), 'lots');
  const off = withDust(withLightRound(withWeather(magicOf(on), 'none', 'lots'), 'none', 'blue'), 'stay', true);
  assert.ok(isPlain(off));
  assert.deepEqual(magicLooks(on, off), []);
});

test('it is laid in after the lens and before the glow of film, and other looks stay', () => {
  const on = dressed(withWeather(NO_MAGIC, 'rain', 'some'), { lens: { original_media_id: 4, original_in: 2, original_out: 12, preset: 'portrait', strength: 'medium' }, halation: { original_media_id: 4, original_in: 2, original_out: 12, preset: 'classic' } });
  assert.deepEqual(looksOf(on.layers[0].items[0]).map((look) => look.kind), ['lens', 'magic', 'halation']);
  assert.equal(NO_LOOKS.magic, null);  // Another picture in its place does not keep it.
});

test('only filmed videos of a length that can be made are offered', () => {
  const items = [clip, { ...clip, id: 'photo', media_id: 9 }, { ...clip, id: 'long', out: 200 }, { ...clip, id: 'alive', living: { original_media_id: 9 } }, { ...clip, id: 'back', reverse: true }];
  assert.deepEqual(magicVideos(timeline(...items), (id) => id === 4).map((each) => each.id), ['a']);
  assert.match(noMagic(items[2]), /longer than a minute/);
  assert.equal(noMagic(clip), null);
});

test('its effects are heard, dust at the moment they go, and later when slow motion stretches the video', () => {
  const cues = soundCues(dressed({ weather: 'rain', amount: 0.6, energy: 'ribbons-gold', to_dust: 'away' }), () => 10);
  assert.deepEqual(cues.map((cue) => cue.kind).sort(), ['rain', 'ribbons', 'sand']);
  const sand = cues.find((cue) => cue.kind === 'sand');
  assert.ok(Math.abs(sand.start - (10 - 0.9 - 3.8)) < 0.01, String(sand.start));
  const slowed = timeline({ ...dressed({ ...NO_MAGIC, to_dust: 'away' }).layers[0].items[0], out: 20, slowmo: { original_media_id: 4, original_in: 2, original_out: 12, factor: 2 } });
  assert.ok(Math.abs(soundCues(slowed, () => 20).find((cue) => cue.kind === 'sand').start - 2 * (10 - 0.9 - 3.8)) < 0.01);
});

test('it can be for some of the people: kept as a place on each, whatever else is changed, and for everyone again', () => {
  const people = [{ id: 3, at: 4.5, x: 0.2, y: 0.5 }, { id: 1, at: 2.5, x: 0.6, y: 0.4 }], [left, right] = people;
  const one = toggled(null, left, people);
  assert.deepEqual(one, [[4.5, 0.2, 0.5]]);
  assert.ok(isChosen(one, left) && !isChosen(one, right));
  const both = toggled(one, right, people);
  assert.equal(both.length, 2);
  assert.deepEqual(toggled(both, left, people), [placeOn(right)]);
  assert.equal(toggled(one, left, people), null);  // Nobody left: for everyone.
  const magic = withWho(withDust(NO_MAGIC, 'away', false), both), on = dressed(magic).layers[0].items[0];
  assert.deepEqual(magic.who.map(([at]) => at), [2.5, 4.5]);  // Always in one order, so the same choice is the same video.
  assert.deepEqual(magicOf(on), magic);
  assert.deepEqual(withLightRound(magicOf(on), 'energy', 'blue').who, magic.who);
  assert.ok(!('who' in withWho(magicOf(on), null)) && !('who' in magicOf(dressed(NO_MAGIC && { ...NO_MAGIC, weather: 'snow', amount: 0.6 }).layers[0].items[0])));
});
