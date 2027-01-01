import assert from 'node:assert/strict';
import test from 'node:test';
import { actOf, beatsInto, hearing, offBeat, onBeat, withAct, withHolds } from '../src/timeline/acting.ts';
import { livingChoice, LIVING_START } from '../src/timeline/living.ts';
import { actChoice, hasAir } from '../src/timeline/simple-pictures.ts';
import { sameFlight } from '../src/timeline/flights.ts';

const clip = (more = {}) => ({ id: 'a', media_id: 7, start: 10, in: 0, out: 4, speed: 1, transform: { x: 0.5, y: 0.5, scale: 1 }, ...more });
const film = (item, sounds = []) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', main: true, name: 'Main', items: [item] }, { id: 'song', kind: 'audio', name: 'Song', items: sounds }] });
const beats = [9, 9.5, 10, 10.5, 11, 13.9, 14.3, 15];

test('choosing how they move, and taking it away again', () => {
  const moving = withAct(LIVING_START, 'beat');
  assert.deepEqual(moving.act, { style: 'beat', amount: 1, beats: [], holds: [], light: false });
  assert.equal(actOf(moving), 'beat');
  assert.equal(actOf(LIVING_START), 'none');
  assert.deepEqual(withAct(moving, 'none'), LIVING_START);
  const lit = withAct(withHolds(moving, [[0.4, 0.5]]), 'beat', { light: true });
  assert.equal(withHolds(lit, []).act.light, false, 'nothing held, nothing to strike with');
});
test('the beats are told in seconds of the made video', () => {
  assert.deepEqual(beatsInto(beats, 10, 0, 1, 4), [0, 0.5, 1, 3.9]);
  const choice = withAct(LIVING_START, 'beat');
  assert.deepEqual(onBeat(choice, film(clip()), 'a', 4, beats).act.beats, [0, 0.5, 1, 3.9]);
  // Made 0.6 s longer at each end: the clip shows its middle.
  assert.deepEqual(onBeat(choice, film(clip()), 'a', 5.2, beats, true).act.beats, [0.1, 0.6, 1.1, 1.6, 4.5, 4.9]);
  assert.deepEqual(onBeat(withAct(LIVING_START, 'gentle'), film(clip()), 'a', 4, beats).act.beats, []);
  assert.deepEqual(onBeat(withAct(LIVING_START, 'eyes'), film(clip()), 'a', 4, beats).act.beats, [], 'eyes hear no beat');
});
test('the song is asked, and without one they keep their own time', async () => {
  const song = { id: 's', asset_id: 'song', start: 8, in: 0, out: 60, speed: 1 }, choice = withAct(LIVING_START, 'pull');
  assert.deepEqual((await hearing(choice, film(clip(), [song]), 'a', 4, false, async () => ({ beats: [1, 2, 3, 5.5, 7] }))).act.beats, [0, 1, 3.5]);
  assert.deepEqual((await hearing(choice, film(clip()), 'a', 4, false, async () => { throw new Error('not asked'); })).act.beats, []);
  assert.deepEqual((await hearing(choice, film(clip(), [song]), 'a', 4, false, async () => { throw new Error('gone'); })).act.beats, []);
});
test('a clip that moved is off the beat', () => {
  const made = clip({ living: { original_media_id: 3, ...onBeat(withAct(LIVING_START, 'beat'), film(clip()), 'a', 4, beats) } });
  assert.equal(offBeat(made, beats), false);
  assert.equal(offBeat({ ...made, start: 10.2 }, beats), true);
  assert.equal(offBeat({ ...made, in: 0.5, start: 10.5 }, beats), false, 'cut shorter at its start, it still fits');
  assert.equal(offBeat(made, []), false);
});
test('it stays with the picture through every other choice', () => {
  const act = withAct(LIVING_START, 'beat').act, living = { original_media_id: 3, move: 'still', strength: 1, dust: 0, mist: 0, act };
  assert.deepEqual(livingChoice(clip({ living })).act, act);
  assert.equal(hasAir(clip({ living })), true);
  assert.notEqual(actChoice(livingChoice(clip({ living }))), null);
  assert.equal(actChoice(withAct(livingChoice(clip({ living })), 'none')), null, 'nothing moves in it: the plain photo does');
});
test('a flight into a picture is made again when its people move differently', () => {
  const next = { original_media_id: 3, move: 'still', strength: 1, dust: 0, mist: 0 }, flight = (more) => ({ next: { ...next, ...more }, length: 4, at: 4, begin: 0, lasts: 2, speed: 1, place: [1, 0, 0], view: [0, 0, 1, 1] });
  assert.equal(sameFlight(flight(), flight({ act: null })), true);
  assert.equal(sameFlight(flight(), flight({ act: withAct(next, 'beat').act })), false);
});
