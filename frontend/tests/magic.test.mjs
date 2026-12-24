import assert from 'node:assert/strict';
import { test } from 'node:test';
import { airIn, landMagic, levelFor, magicTakes, planMagic, prepareMagic } from '../src/timeline/magic.ts';
import { flownInto, staleFlights } from '../src/timeline/flights.ts';
import { clipLength } from '../src/timeline/model.ts';

let n = 0;
const newId = () => `new-${n += 1}`;
const still = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const adjust = { rotation: 0, flip_horizontal: false, flip_vertical: false, brightness: 1, contrast: 1, saturation: 1 };
const clip = (id, media_id, start, length, more = {}) => ({ id, media_id, start, in: 0, out: length, speed: 1, volume: 1, muted: true, enabled: true, fade_in: 0, fade_out: 0, transform: still, adjust, ...more });
const living = (id, media_id, start, length, of, more = {}) => clip(id, media_id, start, length, { in: 0.6, out: length + 0.6, living: { original_media_id: of, move: 'push-in', strength: 0.8, dust: 0, mist: 0 }, ...more });
const facts = (id) => (id >= 50 ? { media_id: id, media_type: 'video', duration: 9.2, width: 2560, height: 1440 } : { media_id: id, media_type: 'image', duration: null, width: 1600, height: 900 });
const main = (timeline) => timeline.layers[0].items;
const line = (id, start, text, length = 3) => ({ id, start, length, text, style: 'plain', position: 'center', color: '#fff', size: 40 });
/** Eight pictures of 8 s; sung from 10 s, the chorus at 24 to 32 and again at 48 to 56. Pictures 2 and 5 have nobody in them. */
const LINES = [['v1', 10, 'பூவே உன்னைத் தேடினேன்'], ['v2', 17, 'மழை வருது'], ['c1', 24, 'வா வா கண்ணே'], ['c2', 28, 'என்னோடு வா'], ['v3', 34, 'காற்றே பேசு'], ['v4', 41, 'சொல் ஒன்று'], ['c3', 48, 'வா வா கண்ணே'], ['c4', 52, 'என்னோடு வா'], ['v5', 57, 'போகிறேன்']];
const song = (items = [1, 2, 3, 4, 5, 6, 7, 8].map((of, at) => living(`p${of}`, 50 + of, at * 8, 8, of)), lines = LINES) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items },
  { id: 'lyric-titles', kind: 'text', items: lines.map(([id, start, text]) => line(id, start, text)) }, { id: 'song', kind: 'audio', items: [{ id: 's', media_id: 99, start: 0, in: 0, out: 64, speed: 1 }] }] });
const people = (id) => ![2, 5].includes(id);
const credits = { title: 'கண்ணே', roles: [{ label: 'Lyrics', name: 'Kavin' }], rights: '' };
const said = (ideas) => ideas.map((idea) => `${idea.kind} ${idea.clips.join('+')}`);
const make = (before, ideas, first = 70) => { const work = prepareMagic(before, ideas, facts); return { work, ...landMagic(before, before, work, new Map(work.plan.jobs.map((job, at) => [job.clipId, first + at])), newId) }; };

test('the words name what is in the air, whatever their endings', () => {
  const found = (text) => airIn(text)?.id ?? null;
  assert.deepEqual(['பாதை எங்கும் பூ மழை', 'மழையில் நனைந்தோம்', 'வெண்ணிலவே வா', 'தென்றலே', 'காற்றில் ஆடும்', 'Dancing in the rain', 'Under the stars'].map(found), ['petals', 'rain', 'fireflies', 'leaves', 'leaves', 'rain', 'fireflies']);
  assert.deepEqual(['இல்லை என்று சொல்லாதே', 'Start again', 'My window'].map(found), [null, null, null]);
});

test('a calm song gets a little, a big one gets more, and each thing has its place in the song', () => {
  const gentle = planMagic(song(), 'gentle', facts, people, credits), cinematic = planMagic(song(), 'cinematic', facts, people, credits), big = planMagic(song(), 'big', facts, people, credits);
  assert.deepEqual(said(gentle), ['sequence ', 'weather p2', 'weather p5', 'light p7']);
  assert.deepEqual(said(cinematic), ['sequence ', 'weather p2', 'fly p4', 'light p4', 'weather p5', 'fly p7', 'light p7', 'dust p8']);
  assert.deepEqual(said(big), ['sequence ', 'weather p2', 'fly p4', 'light p4', 'weather p5', 'shatter p7', 'light p7', 'dust p8']);
  assert.deepEqual([gentle.length < cinematic.length, big.find((idea) => idea.id === 'light-p7').add.energy, big.find((idea) => idea.id === 'light-p4').add.energy], [true, 'energy-gold', 'ribbons-gold']);
  assert.deepEqual(cinematic.map((idea) => idea.why), ['opening', { word: 'பூவே' }, 'chorus', 'chorus', { word: 'காற்றே' }, 'last-chorus', 'last-chorus', 'ending']);
  assert.deepEqual([levelFor('calm'), levelFor('lively'), levelFor(null)], ['gentle', 'big', 'cinematic']);
});

test('only a picture with someone in it is lit or blown away, and what is there already is left alone', () => {
  const nobody = planMagic(song(), 'big', facts, () => false, credits);
  assert.deepEqual(nobody.filter((idea) => ['light', 'dust'].includes(idea.kind)), []);
  const lit = song(); main(lit)[6].living.energy = 'energy-blue'; main(lit)[1].living.weather = 'rain'; main(lit)[1].living.weather_amount = 0.6; main(lit)[3].own = ['mine:transition_in'];
  const more = said(planMagic(lit, 'cinematic', facts, people, null));
  assert.ok(!more.includes('light p7') && !more.includes('weather p2') && !more.includes('fly p4') && !more.includes('sequence '), more.join());
  const videos = song([1, 2, 3, 4, 5, 6, 7, 8].map((of, at) => clip(`p${of}`, 50 + of, at * 8, 8)));
  assert.deepEqual(planMagic(videos, 'big', facts, people, null), [], 'ordinary videos are not pictures');
});

test('it is made once for each picture and lands as one change, with nothing moved in time', () => {
  const before = song(), ideas = planMagic(before, 'big', facts, people, credits), { work, timeline, done } = make(before, ideas);
  assert.deepEqual(work.plan.jobs.map((job) => job.clipId), ['p2', 'p3', 'p4', 'p5', 'p7', 'p8']);
  assert.ok(magicTakes(work) >= 2 && work.sequence.title === 'கண்ணே');
  assert.deepEqual(done, ['weather-p2', 'fly-p4', 'light-p4', 'weather-p5', 'shatter-p7', 'light-p7', 'dust-p8'], 'counted as the person ticked them');
  const [, flower, flies, chorus, , glass, last, end] = main(timeline);
  assert.deepEqual([flower.living.weather, flies.living.fly.next.energy, chorus.living.energy, last.living.energy, last.transition_in.kind, end.living.to_dust], ['petals', 'ribbons-gold', 'ribbons-gold', 'energy-gold', 'shatter', 'away-gold']);
  assert.ok(flownInto(timeline, 'p4') && glass.media_id === 56);
  main(before).forEach((was, at) => { const now = main(timeline)[at]; assert.ok(now.start === was.start && Math.abs(clipLength(now) - clipLength(was)) < 0.002); });
  assert.deepEqual(timeline.layers.slice(1), before.layers.slice(1));
  assert.equal(staleFlights(timeline, facts).size, 0, 'the flight is right as it was made');
  assert.deepEqual(said(planMagic(timeline, 'cinematic', facts, people, null)), [], 'asked again, there is nothing more at that strength');
  assert.ok(planMagic(timeline, 'big', facts, people, null).length <= 2);
});

test('what was taken off the list is not made, and a picture changed meanwhile is left as it is', () => {
  const before = song(), ideas = planMagic(before, 'cinematic', facts, people, null).filter((idea) => idea.kind === 'light');
  const work = prepareMagic(before, ideas, facts);
  assert.deepEqual([work.plan.jobs.map((job) => job.clipId), work.sequence, work.shatter], [['p4', 'p7'], null, []]);
  const changed = song(); main(changed)[3].media_id = 91;
  const { timeline, done } = landMagic(changed, before, work, new Map([['p4', 70], ['p7', 71]]), newId);
  assert.deepEqual([done, main(timeline)[3].media_id, main(timeline)[6].media_id], [['light-p7'], 91, 71]);
});

test('plain photos come alive for it, and shots of one scene go together', () => {
  const before = song([clip('a', 1, 0, 8), clip('b', 2, 8, 8), clip('c', 3, 16, 8), clip('d1', 4, 24, 4), clip('d2', 4, 28, 4), clip('e', 5, 32, 16), clip('f', 6, 48, 16)]);
  const ideas = planMagic(before, 'cinematic', facts, people, null), light = ideas.find((idea) => idea.id === 'light-d1');
  assert.deepEqual(light.clips, ['d1', 'd2']);
  const { timeline } = make(before, [light]);
  assert.deepEqual([main(timeline)[3].living.move, main(timeline)[3].living.energy, main(timeline)[4].living.energy, main(timeline)[0].living], ['still', 'ribbons-gold', 'ribbons-gold', undefined]);
});
