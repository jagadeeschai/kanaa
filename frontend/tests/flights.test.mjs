import assert from 'node:assert/strict';
import { test } from 'node:test';
import { canFlyInto, flownInto, landFlights, pairFrom, planFlights, staleFlights } from '../src/timeline/flights.ts';
import { setArrival, setStay, startMoving } from '../src/timeline/simple-pictures.ts';
import { applyFeel, markMine } from '../src/timeline/simple-feel.ts';
import { updateClip, clipLength } from '../src/timeline/model.ts';
import { startHistory, timelineReducer, commit } from '../src/timeline/history.ts';

let n = 0;
const newId = () => `new-${n += 1}`;
const still = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const adjust = { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 };
const clip = (id, media_id, start, length, more = {}) => ({ id, media_id, start, in: 0, out: length, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: still, adjust, ...more });
const living = (id, media_id, start, length, of, more = {}) => clip(id, media_id, start, length, { in: 0.6, out: length + 0.6, living: { original_media_id: of, move: 'push-in', strength: 0.8, dust: 0, mist: 0 }, ...more });
const film = (main, more = []) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items: main }, ...more] });
const facts = (id) => (id >= 50 ? { media_id: id, media_type: 'video', duration: 7.2, width: 2560, height: 1440 } : { media_id: id, media_type: 'image', duration: null, width: 1600, height: 900 });
const main = (timeline) => timeline.layers[0].items;
const isPicture = (id) => id < 50;
const three = () => film([living('a', 51, 0, 6, 1), living('b', 52, 6, 6, 2, { transition_in: { kind: 'dip', duration: 1 } }), living('c', 53, 12, 6, 3)]);
const fly = (timeline, ids, first = 60) => {
  const plan = planFlights(timeline, new Map(ids.map((id) => [id, true])), facts);
  return { plan, ...landFlights(timeline, timeline, plan, new Map(plan.jobs.map((job, at) => [job.clipId, first + at])), newId) };
};

test('one picture flies into the next: only its own video changes, and nothing moves', () => {
  const before = three(), { plan, timeline, done } = fly(before, ['a']);
  assert.deepEqual([plan.jobs.length, plan.jobs[0].clipId, plan.jobs[0].seconds, plan.into, done], [1, 'a', 7.2, ['b'], ['b']]);
  const flight = main(timeline)[0].living.fly;
  assert.deepEqual([flight.at, flight.begin, flight.lasts, flight.length, flight.place, flight.next.original_media_id], [6.6, 0.6, 2, 7.2, [1, 0, 0], 2]);
  assert.ok(flight.view[0] === 0 && flight.view[3] === 1 && !('fly' in flight.next));
  assert.deepEqual(main(timeline).map((item) => [item.id, item.media_id, item.start, clipLength(item), item.transition_in ?? null]), [['a', 60, 0, 6, null], ['b', 52, 6, 6, null], ['c', 53, 12, 6, null]]);
  assert.ok(flownInto(timeline, 'b') && !flownInto(timeline, 'c'));
  assert.equal(staleFlights(timeline, facts).size, 0);
});

test('plain photos come to life for it, each made once, and a chain of them agrees', () => {
  const before = film([clip('a', 1, 0, 6), clip('b', 2, 6, 6), clip('c', 3, 12, 6)]), { plan, timeline, done } = fly(before, ['a', 'b']);
  assert.deepEqual(plan.jobs.map((job) => [job.clipId, Boolean(job.choice.fly), job.choice.move]), [['a', true, 'still'], ['b', true, 'still'], ['c', false, 'still']]);
  assert.deepEqual(done.sort(), ['b', 'c']);
  assert.equal(staleFlights(timeline, facts).size, 0);
  assert.deepEqual(main(timeline).map((item) => clipLength(item)), [6, 6, 6]);
});

test('when one of them could not be made, nothing flies into it and the rest still do', () => {
  const before = film([clip('a', 1, 0, 6), clip('b', 2, 6, 6), clip('c', 3, 12, 6)]), plan = planFlights(before, new Map([['a', true], ['b', true]]), facts);
  const { timeline, done } = landFlights(before, before, plan, new Map([['a', 60], ['b', 61]]), newId);
  assert.deepEqual(done, []);
  assert.deepEqual(main(timeline).map((item) => item.media_id), [1, 2, 3]);
  const partly = landFlights(before, before, plan, new Map([['b', 61], ['c', 62]]), newId);
  assert.deepEqual([partly.done, main(partly.timeline).map((item) => item.media_id)], [['c'], [1, 61, 62]]);
});

test('what is no picture, or the same picture again, is not flown into', () => {
  const before = film([living('a', 51, 0, 6, 1), living('a2', 54, 6, 6, 1), clip('film', 55, 12, 6), living('b', 52, 18, 6, 2), clip('cut', 3, 24, 6, { cutout: 'remove' }), clip('c', 4, 31, 6)]);
  assert.deepEqual(canFlyInto(before, ['a', 'a2', 'film', 'b', 'cut', 'c'], isPicture), []);
  assert.equal(pairFrom(three(), 'c', isPicture), null);
  assert.equal(planFlights(before, new Map([['a', true]]), facts).skipped, 1);
});

test('a flight is made again when the next picture changes, and goes when there is nothing to fly into', () => {
  const { timeline } = fly(three(), ['a']);
  const stale = (next) => Object.fromEntries(staleFlights(next, facts));
  assert.deepEqual(stale(updateClip(timeline, 'b', { living: { ...main(timeline)[1].living, move: 'rise' } })), { a: true });
  assert.deepEqual(stale(updateClip(timeline, 'b', { transform: { ...still, scale: 1.3 } })), { a: true });
  assert.deepEqual(stale(updateClip(timeline, 'b', { living: null, media_id: 2, in: 0, out: 6 })), { a: true }, 'a still photo is brought to life for it');
  assert.deepEqual(stale(updateClip(timeline, 'b', { living: null, media_id: 58 })), { a: false }, 'a video');
  assert.deepEqual(stale(setArrival(timeline, ['b'], 'glass')), { a: false }, 'another way in was chosen');
  assert.deepEqual(stale(setStay(timeline, 'a', 5, facts, newId)), { a: true });
  assert.deepEqual(stale(film([main(timeline)[0]])), { a: false });
  assert.deepEqual(stale(updateClip(timeline, 'a', { out: 3 })), {}, 'cut before the flight begins: it never shows');
  assert.deepEqual(stale(updateClip(timeline, 'c', { look: 'warm' })), {});
});

test('it can be taken away again, and another move or weather keeps it', () => {
  const { timeline } = fly(three(), ['a']), plan = planFlights(timeline, new Map([['a', false]]), facts);
  assert.deepEqual([plan.jobs.length, plan.jobs[0].choice.fly], [1, undefined]);
  const landed = landFlights(timeline, timeline, plan, new Map([['a', 70]]), newId);
  assert.ok(!flownInto(landed.timeline, 'b') && main(landed.timeline)[0].media_id === 70);
  const { original_media_id: _, ...choice } = main(timeline)[0].living;
  assert.ok(flownInto(startMoving(timeline, 'a', 1, { id: 71, seconds: 7.2 }, { ...choice, move: 'rise' }, newId), 'b'));
});

test('a picture changed while it was being made is left alone', () => {
  const before = three(), plan = planFlights(before, new Map([['a', true]]), facts), now = updateClip(before, 'a', { media_id: 57 });
  const landed = landFlights(now, before, plan, new Map([['a', 60]]), newId);
  assert.deepEqual([landed.done, landed.timeline === now], [[], true]);
});

test('people cut out to stand before the words follow, and the feel of the video leaves a flight alone', () => {
  const front = { id: 'person', kind: 'video', items: [{ ...living('a', 51, 1, 3, 1), id: 'p', in: 1.6, out: 4.6, cutout: 'remove', cutout_pick: null }] };
  const { timeline } = fly({ ...three(), layers: [...three().layers, front] }, ['a']);
  assert.equal(timeline.layers[1].items[0].media_id, 60);
  assert.equal(main(applyFeel(markMine(timeline, ['b'], 'mine:transition_in', false), 'romantic').timeline)[1].transition_in ?? null, null);
});

test('what Kanaa puts right by itself is part of the last change', () => {
  let state = commit(startHistory({ id: 1 }), { id: 2 });
  state = timelineReducer(state, { type: 'amend', timeline: { id: 3 } });
  assert.deepEqual([state.present.id, state.past.length], [3, 1]);
  assert.equal(timelineReducer(state, { type: 'undo' }).present.id, 1);
});
