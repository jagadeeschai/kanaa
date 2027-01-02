import assert from 'node:assert/strict';
import test from 'node:test';
import { MOST_TAPS, newPart, otherPictures, readyParts, recolour, tappedOn, toRemake } from '../src/timeline/clothes.ts';

const clip = (id, media_id, start, more = {}) => ({ id, media_id, start, in: 0.6, out: 5.6, speed: 1, transform: { x: 0.4, y: 0.6, scale: 1.3, rotation: 0, opacity: 1 }, ...more });
const link = (original_media_id, more = {}) => ({ original_media_id, move: 'push-in', strength: 1, dust: 0, mist: 0, ...more });
const fly = { next: link(2), length: 6.2, at: 5.6, begin: 0.6, lasts: 2, speed: 1, place: [1, 0, 0], view: [0, 0, 1, 1] };
// A flies into B; B is shown twice and has its person cut out in front of the words; C is a still photo; D is a film.
const video = { version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [clip('a', 101, 0, { living: link(1, { fly }) }), clip('b', 102, 5, { living: link(2, { weather: 'rain', weather_amount: 0.4 }) }), clip('c', 3, 10), clip('d', 50, 15), clip('b2', 102, 20, { living: link(2, { weather: 'rain', weather_amount: 0.4 }) })] },
  { id: 'front', kind: 'video', items: [clip('cover', 102, 5, { cutout: 'remove', living: link(2, { weather: 'rain', weather_amount: 0.4 }) })] },
  { id: 'words', kind: 'text', items: [{ id: 'w', start: 1, end: 3 }] }] };
const facts = (id) => ({ media_id: id, media_type: id >= 50 ? 'video' : 'image', duration: id > 100 ? 6.2 : null });
const isPicture = (id) => id < 50;

test('the other photos are offered once each, and which come later is known', () => {
  const b = video.layers[0].items[1];
  assert.deepEqual(otherPictures(video, b, isPicture).map(({ id, after }) => [id, after]), [[1, false], [3, true]]);
});

test('each living picture is made again once, exactly as it was, and so is the flight into it', () => {
  const jobs = toRemake(video, new Map([[2, 20]]), facts);
  assert.deepEqual(jobs.map((job) => [job.video, job.picture, job.seconds]), [[101, 1, 6.2], [102, 20, 6.2]]);
  assert.equal(jobs[0].choice.fly.next.original_media_id, 20);
  assert.equal(jobs[0].choice.fly.at, fly.at);
  assert.equal(jobs[1].choice.weather, 'rain');
  assert.deepEqual(toRemake(video, new Map([[3, 30]]), facts), []);
});

test('only the pictures change: not a place, a time or a word', () => {
  const { timeline, changed } = recolour(video, new Map([[2, 20], [3, 30]]), new Map([[101, 201], [102, 202]]));
  const [main, front, words] = timeline.layers;
  assert.equal(changed, 5);
  assert.deepEqual(main.items.map((item) => item.media_id), [201, 202, 30, 50, 202]);
  assert.equal(main.items[1].living.original_media_id, 20);
  assert.equal(main.items[0].living.original_media_id, 1);
  assert.equal(front.items[0].media_id, 202);
  assert.equal(words, video.layers[2]);
  main.items.forEach((item, at) => { const was = video.layers[0].items[at]; assert.deepEqual([item.start, item.in, item.out, item.transform], [was.start, was.in, was.out, was.transform]); });
});

test('a living picture that could not be made again stays as it was', () => {
  const { timeline, changed } = recolour(video, new Map([[2, 20], [3, 30]]), new Map());
  assert.equal(changed, 1);
  assert.equal(timeline.layers[0].items[1], video.layers[0].items[1]);
  assert.equal(recolour(video, new Map([[9, 90]]), new Map()).timeline, video);
});

test('a tap adds a place, a tap on a place takes it away, and a part needs one that belongs to it', () => {
  let part = tappedOn(newPart(), 0.5, 0.5, true);
  assert.deepEqual(part.taps, [{ x: 0.5, y: 0.5, keep: true }]);
  assert.equal(tappedOn(part, 0.51, 0.5, true).taps.length, 0);
  assert.deepEqual(readyParts([newPart(), tappedOn(newPart(), 0.1, 0.1, false), part]), [part]);
  for (let n = 0; n < 20; n += 1) part = tappedOn(part, n / 20, 0.1, true);
  assert.equal(part.taps.length, MOST_TAPS);
});
