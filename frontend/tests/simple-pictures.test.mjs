import assert from 'node:assert/strict';
import { test } from 'node:test';
import { arrivalOf, changePicture, lightChoice, dayChoice, moveChoice, moveOf, peopleChoice, setArrival, setColour, setStay, setWeather, startMoving, stayOf, stopMoving, weatherIn, weatherPictures } from '../src/timeline/simple-pictures.ts';
import { lightOf } from '../src/timeline/living.ts';
import { clipLength } from '../src/timeline/model.ts';

let n = 0;
const newId = () => `new-${n += 1}`;
const still = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const adjust = { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 };
const clip = (id, media_id, start, length, more = {}) => ({ id, media_id, start, in: 0, out: length, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: still, adjust, ...more });
const living = (id, media_id, start, length, of) => clip(id, media_id, start, length, { in: 0.6, out: length + 0.6, living: { original_media_id: of, move: 'push-in', strength: 0.8, dust: 0, mist: 0 } });
const song = (main, more = []) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: main }, ...more,
  { id: 'lyric-titles', kind: 'text', items: [{ id: 'l', start: 6, length: 3, text: 'வா', style: 'plain', position: 'center', color: '#fff', size: 40 }] }, { id: 'song', kind: 'audio', items: [{ id: 's', media_id: 99, start: 0, in: 0, out: 30, speed: 1 }] }] });
const facts = (id) => (id >= 50 ? { media_id: id, media_type: 'video', duration: id === 60 ? 40 : 7.2, width: 2560, height: 1440 } : { media_id: id, media_type: 'image', duration: null, width: 1600, height: 900 });
const main = (timeline) => timeline.layers[0].items;
const cover = (id, of, start, length, more = {}) => ({ ...of, id, start, in: of.in + start - of.start, out: of.in + start - of.start + length, cutout: 'remove', cutout_pick: null, ...more });
const people = (timeline) => timeline.layers.find((layer) => layer.id === 'person').items;
const inTime = (before, after) => {
  const end = (timeline) => { const last = main(timeline).at(-1); return last.start + clipLength(last); };
  assert.ok(Math.abs(end(before) - end(after)) < 0.003, 'the length changed');
  main(after).forEach((item, index, items) => { if (index) assert.ok(Math.abs(items[index - 1].start + clipLength(items[index - 1]) - item.start) < 0.003, `a gap before ${item.id}`); });
  assert.deepEqual(after.layers.filter((layer) => ['lyric-titles', 'song'].includes(layer.id)), before.layers.filter((layer) => ['lyric-titles', 'song'].includes(layer.id)));
};

test('another picture takes every shot of the old one, in its time, colour and way in', () => {
  const before = song([clip('a', 1, 0, 5), { ...living('b', 51, 5, 6, 2), look: 'warm', transition_in: { kind: 'dip', duration: 1 } }, living('b2', 52, 11, 6, 2), clip('c', 3, 17, 5)]);
  const { timeline, moves } = changePicture(before, 'b2', { media_id: 9, media_type: 'image', width: 1600, height: 900 }, facts, newId);
  assert.deepEqual(main(timeline).map((item) => [item.id, item.media_id]), [['a', 1], ['b', 9], ['b2', 9], ['c', 3]]);
  assert.deepEqual([main(timeline)[1].look, main(timeline)[1].transition_in.kind], ['warm', 'dip']);
  assert.deepEqual(moves.map((item) => [item.clipId, item.choice.move]), [['b', 'push-in'], ['b2', 'push-in']]);
  inTime(before, timeline);
});

test('a tall picture is shown whole, a wide one fills the frame', () => {
  const before = song([clip('a', 1, 0, 5), clip('b', 2, 5, 5)]);
  const scale = (width, height) => main(changePicture(before, 'b', { media_id: 9, media_type: 'image', width, height }, facts, newId).timeline)[1].transform.scale;
  assert.equal(scale(900, 1600), 1);
  assert.equal(scale(1200, 900), 1.333);
  // What is cut off comes off the foot: the picture's top edge meets the frame's.
  const { transform } = main(changePicture(before, 'b', { media_id: 9, media_type: 'image', width: 1200, height: 900 }, facts, newId).timeline)[1];
  assert.ok(Math.abs(transform.y - transform.scale / 2) < 0.001);
});

test('a video plays through all the shots; one far too short is refused', () => {
  const before = song([living('b', 51, 0, 6, 2), living('b2', 52, 6, 6, 2), clip('c', 3, 12, 5)]);
  const { timeline } = changePicture(before, 'b', { media_id: 60, media_type: 'video', duration: 40, width: 1920, height: 1080 }, facts, newId);
  assert.deepEqual(main(timeline).map((item) => item.media_id), [60, 3]);
  inTime(before, timeline);
  assert.ok(changePicture(before, 'b', { media_id: 61, media_type: 'video', duration: 1 }, facts, newId).problem);
});

test('the person in front of the words is cut out of the new picture, at the same moments', () => {
  const b = living('b', 51, 5, 6, 2);
  const before = song([clip('a', 1, 0, 5), b, clip('c', 3, 11, 5)], [{ id: 'person', kind: 'video', items: [cover('p', b, 6, 3, { depth_gap: 3 })] }]);
  const replaced = changePicture(before, 'b', { media_id: 9, media_type: 'image', width: 1600, height: 900 }, facts, newId).timeline;
  assert.deepEqual(people(replaced).map((item) => [item.id, item.media_id, item.start, clipLength(item), item.cutout, item.depth_gap]), [['p', 9, 6, 3, 'remove', 3]]);
  const moving = startMoving(replaced, 'b', 9, { id: 53, seconds: 7.2 }, { move: 'rise', strength: 0.8, dust: 0, mist: 0 }, newId);
  const [person] = people(moving), under = main(moving)[1];
  assert.equal(person.media_id, 53);
  assert.ok(Math.abs(person.in - (under.in + 1)) < 1e-6, 'the person shows another moment than the picture');
  assert.equal(people(setColour(moving, ['b'], 'cool', newId))[0].look, 'cool');
  assert.equal(people(stopMoving(moving, 'b', newId))[0].media_id, 9);
});

test('a move made for a picture that has since been changed is not used', () => {
  const before = song([clip('a', 1, 0, 5)]);
  assert.equal(startMoving(before, 'a', 2, { id: 53, seconds: 6 }, { move: 'rise', strength: 1, dust: 0, mist: 0 }, newId), before);
});

test('staying longer takes the time from the next picture, and nothing else moves', () => {
  const b = living('b', 51, 5, 6, 2), before = song([clip('a', 1, 0, 5), b, living('c', 52, 11, 6, 3), clip('d', 4, 17, 5)], [{ id: 'person', kind: 'video', items: [cover('p', b, 9, 2)] }]);
  const sources = (id) => ({ ...facts(id), ...(id >= 50 && { duration: 7.2 }) });
  for (const [id, seconds] of [['a', 8], ['a', 2], ['b', 9], ['b', 3.5], ['c', 7.7], ['d', 9], ['d', 1.5]]) {
    const after = setStay(before, id, seconds, sources, newId);
    inTime(before, after);
    assert.ok(Math.abs(clipLength(main(after).find((item) => item.id === id)) - seconds) < 0.02, `${id} ${seconds}`);
    for (const item of main(after)) if (item.media_id >= 50) assert.ok(item.in >= 0 && item.out <= 7.2 + 1e-6, `${item.id} runs past its video`);
  }
  // Past the cut the old person must not stay over the next picture.
  const shorter = setStay(before, 'b', 5, sources, newId);
  assert.deepEqual(people(shorter).map((item) => [item.media_id, Math.round(item.start * 100) / 100]), [[51, 9], [52, 10]]);
});

test('sliding there and back ends where it began', () => {
  const before = song([living('b', 51, 0, 6, 2), living('c', 52, 6, 6, 3)]);
  let now = before;
  for (const seconds of [7, 9.5, 3, 6]) now = setStay(now, 'b', seconds, facts, newId);
  assert.deepEqual(main(now).map((item) => [item.in, item.out, item.speed, item.start]), main(before).map((item) => [item.in, item.out, item.speed, item.start]));
});

test('no slider where nothing beside it can make up the time', () => {
  const before = song([clip('a', 60, 0, 5, { out: 40, speed: 8 }), clip('b', 61, 5, 5, { ramp: [{ t: 0, v: 1 }] })]);
  assert.equal(stayOf(before, 'a', facts), null);
  assert.equal(stayOf(before, 'b', facts), null);
});

test('without a song a picture takes its own time', () => {
  const before = { ...song([clip('a', 1, 0, 5), clip('b', 2, 5, 5)]) }; before.layers = before.layers.slice(0, 1);
  assert.deepEqual(main(setStay(before, 'a', 7, facts, newId)).map((item) => [item.start, clipLength(item)]), [[0, 7], [7, 5]]);
});

test('how it arrives and moves is read back', () => {
  const before = song([clip('a', 1, 0, 5), living('b', 51, 5, 6, 2)]);
  const after = setArrival(before, ['a', 'b'], 'blur');
  assert.deepEqual(main(after).map(arrivalOf), ['straight', 'blur']);
  assert.deepEqual(main(before).map(moveOf), ['still', 'closer']);
});

test('weather keeps the camera as it is, and a still picture stays still', () => {
  const before = song([clip('a', 1, 0, 5), living('b', 51, 5, 6, 2), clip('c', 3, 11, 5, { transform: { ...still, keyframes: { scale: [{ t: 0, v: 1 }, { t: 5, v: 1.2 }] } } })]);
  const { timeline, moves } = setWeather(before, ['a', 'b', 'c'], 'rain', 'some', newId);
  assert.equal(timeline, before);
  assert.deepEqual(moves.map((item) => [item.clipId, item.picture, item.choice.move, item.choice.weather, item.choice.weather_amount]),
    [['a', 1, 'still', 'rain', 0.6], ['b', 2, 'push-in', 'rain', 0.6], ['c', 3, 'push-in', 'rain', 0.6]]);
  const wet = startMoving(before, 'a', 1, { id: 70, seconds: 6.2 }, moves[0].choice, newId), rainy = main(wet)[0];
  assert.deepEqual([weatherIn(rainy), moveOf(rainy), rainy.living.weather], [{ id: 'rain', much: 'some' }, 'still', 'rain']);
  assert.equal(setWeather(wet, ['a'], 'rain', 'some', newId).moves.length, 0, 'it rains there already');
  const dry = setWeather(wet, ['a'], 'none', 'some', newId);
  assert.deepEqual([dry.moves, main(dry.timeline)[0].media_id, main(dry.timeline)[0].living], [[], 1, null]);
  inTime(before, dry.timeline);
});

test('mist is weather too, one kind at a time', () => {
  const before = song([living('b', 51, 0, 6, 2)]);
  const mist = setWeather(before, ['b'], 'mist', 'lots', newId).moves[0].choice;
  assert.deepEqual([mist.mist, mist.weather], [1, undefined]);
  const misty = startMoving(before, 'b', 2, { id: 71, seconds: 7.2 }, mist, newId);
  assert.deepEqual(weatherIn(main(misty)[0]), { id: 'mist', much: 'lots' });
  const petals = setWeather(misty, ['b'], 'petals', 'little', newId).moves[0].choice;
  assert.deepEqual([petals.mist, petals.weather, petals.weather_amount], [0, 'petals', 0.3]);
  assert.deepEqual(weatherPictures(song([clip('v', 60, 0, 5), clip('a', 1, 5, 5), living('b', 51, 10, 6, 2)]), (id) => id < 50).map((item) => item.id), ['a', 'b']);
});

test('people blow away with the weather and the camera left as they were', () => {
  const before = song([clip('a', 1, 0, 5), living('b', 51, 5, 6, 2)]);
  const [plain, moving] = main(before);
  assert.deepEqual([peopleChoice(plain, 'away', true).move, peopleChoice(plain, 'away', true).to_dust], ['still', 'away-gold']);
  assert.equal(peopleChoice(plain, 'stay', false), null);
  const wet = startMoving(before, 'b', 2, { id: 70, seconds: 7.2 }, { ...peopleChoice(moving, 'form', false), weather: 'rain', weather_amount: 0.6 }, newId);
  const clear = setWeather(wet, ['b'], 'none', 'some', newId).moves[0].choice;
  assert.deepEqual([clear.to_dust, clear.weather, clear.move], ['form', undefined, 'push-in']);
  const stay = peopleChoice(main(wet)[1], 'stay', false);
  assert.deepEqual([stay.to_dust, stay.weather], [undefined, 'rain']);
});

test('light round the people is added to whatever is there, and taking it off leaves the rest', () => {
  const before = song([clip('a', 1, 0, 5), living('b', 51, 5, 6, 2)]);
  const [plain, moving] = main(before);
  assert.deepEqual([lightChoice(plain, 'ribbons', 'gold').move, lightChoice(plain, 'ribbons', 'gold').energy], ['still', 'ribbons-gold']);
  assert.equal(lightChoice(plain, 'none', 'gold'), null);
  const lit = startMoving(before, 'b', 2, { id: 70, seconds: 7.2 }, { ...lightChoice(moving, 'energy', 'blue'), to_dust: 'away' }, newId);
  assert.deepEqual(lightOf(main(lit)[1].living), { light: 'energy', hue: 'blue' });
  const off = lightChoice(main(lit)[1], 'none', 'blue');
  assert.deepEqual([off.energy, off.to_dust, off.move], [undefined, 'away', 'push-in']);
  assert.equal(setWeather(lit, ['b'], 'rain', 'some', newId).moves[0].choice.energy, 'energy-blue');
  assert.equal(moveChoice(main(lit)[1], 'lift').energy, 'energy-blue');
});

test('evening falls over a picture with its camera, weather and light as they were', () => {
  const before = song([clip('a', 1, 0, 5), living('b', 51, 5, 6, 2)]), [plain, moving] = main(before);
  assert.deepEqual([dayChoice(plain, 'to-night').move, dayChoice(plain, 'to-night').day], ['still', 'to-night']);
  assert.equal(dayChoice(plain, 'none'), null);
  const dusk = startMoving(before, 'b', 2, { id: 70, seconds: 7.2 }, { ...dayChoice(moving, 'to-night'), energy: 'ribbons-gold' }, newId);
  assert.deepEqual([main(dusk)[1].living.day, moveChoice(main(dusk)[1], 'lift').day, setWeather(dusk, ['b'], 'petals', 'some', newId).moves[0].choice.day], ['to-night', 'to-night', 'to-night']);
  const back = dayChoice(main(dusk)[1], 'none');
  assert.deepEqual([back.day, back.energy, back.move], [undefined, 'ribbons-gold', 'push-in']);
});
