import test from 'node:test';
import assert from 'node:assert/strict';
import { soundCues } from '../src/timeline/effect-sounds.ts';
import { NO_LOOKS } from '../src/timeline/living.ts';
import { looksOf, originalPart, setLooks } from '../src/timeline/stack.ts';
import { asPlaced, beside, comesOutIn, forSomebody, goingOf, howMuch, isChosen, isPlain, magicLooks, magicOf, magicVideos, noMagic, NO_MAGIC, otherPlace, placeOn, ringed, staleRing, standsFor, stopAt, stopTimes, toggled, withFreeze, withGoing, withLightRound, withWeather, withWho } from '../src/timeline/video-magic.ts';

const REST = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = { id: 'a', media_id: 4, start: 0, in: 2, out: 12, speed: 1, volume: 1, muted: false, fade_in: 0, fade_out: 0, transform: REST, adjust: {} };
const timeline = (...items) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [{ id: 'main', kind: 'video', magnetic: true, items }] });
const dressed = (magic, more = {}, item = clip) => { const shot = { ...item, ...more }; return setLooks(timeline(shot), shot.id, originalPart(shot), magicLooks(shot, magic), { media: 50, seconds: 10 }); };

test('weather, light and dust are one look: chosen together, remembered, and nothing at all when all are off', () => {
  const magic = withGoing(withLightRound(withWeather(NO_MAGIC, 'snow', 'lots'), 'ribbons', 'blue'), 'away', 'gold');
  assert.deepEqual(magic, { weather: 'snow', amount: 1, energy: 'ribbons-blue', to_dust: 'away-gold' });
  const on = dressed(magic).layers[0].items[0];
  assert.deepEqual(magicOf(on), magic);
  assert.deepEqual([on.media_id, on.in, on.out, on.magic.original_media_id, on.magic.original_in], [50, 0, 10, 4, 2]);
  assert.equal(howMuch(magicOf(on)), 'lots');
  const off = withGoing(withLightRound(withWeather(magicOf(on), 'none', 'lots'), 'none', 'blue'), 'stay', 'gold');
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
  const magic = withWho(withGoing(NO_MAGIC, 'away', 'dust'), both), on = dressed(magic).layers[0].items[0];
  assert.deepEqual(magic.who.map(([at]) => at), [2.5, 4.5]);  // Always in one order, so the same choice is the same video.
  assert.deepEqual(magicOf(on), magic);
  assert.deepEqual(withLightRound(magicOf(on), 'energy', 'blue').who, magic.who);
  assert.ok(!('who' in withWho(magicOf(on), null)) && !('who' in magicOf(dressed(NO_MAGIC && { ...NO_MAGIC, weather: 'snow', amount: 0.6 }).layers[0].items[0])));
});

const mall = { ...clip, id: 'mall', in: 2, out: 8 }, hill = { ...clip, id: 'hill', media_id: 5, start: 6, in: 1, out: 7 };
const made = (magic, seconds = 6) => ({ media: 50, seconds });

test('dust, gold dust or a ring: chosen apart from whether they go or come', () => {
  assert.equal(withGoing(NO_MAGIC, 'away', 'dust').to_dust, 'away');
  assert.equal(withGoing(NO_MAGIC, 'form', 'gold').to_dust, 'form-gold');
  assert.equal(withGoing(NO_MAGIC, 'form', 'ring').to_dust, 'form-ring');
  assert.equal(withGoing(NO_MAGIC, 'stay', 'ring').to_dust, 'none');
  assert.deepEqual(goingOf({ to_dust: 'away-ring' }), { people: 'away', how: 'ring' });
  assert.deepEqual([goingOf(NO_MAGIC).people, goingOf({ to_dust: 'form' }).how], ['stay', 'dust']);
});

test('the ring shows where the next scene begins, or where the one before ended, however those are dressed', () => {
  const line = timeline(mall, hill);
  assert.deepEqual(otherPlace(line, mall, true), [5, 1]);
  assert.deepEqual(otherPlace(line, hill, false), [4, 7.85]);
  assert.equal(otherPlace(line, hill, true), null);  // Nothing after it: only light.
  // The next one is a made copy, slowed to half: it is still the place it was filmed in.
  const slow = { ...hill, media_id: 60, in: 2, out: 12, slowmo: { original_media_id: 5, original_in: 1, original_out: 7, factor: 2 } };
  assert.deepEqual(otherPlace(timeline(mall, slow), mall, true), [5, 2]);
  assert.deepEqual(otherPlace(timeline(mall, { ...hill, living: { original_media_id: 9 } }), mall, true), [9, 0]);
  assert.equal(otherPlace(timeline(mall, { ...hill, gallery: {} }), mall, true), null);
  assert.equal(beside(timeline(mall, { ...hill, start: 9 }), mall, true), null);  // A gap between them.
});

test('what the ring shows is kept with the look, and a scene moved beside it makes it old, a little trimming does not', () => {
  const ring = withWho(withGoing(NO_MAGIC, 'away', 'ring'), [[3, 0.4, 0.5]]), line = timeline(mall, hill), wish = asPlaced(line, mall, ring);
  assert.deepEqual(wish, { weather: 'none', amount: 0.6, energy: 'none', to_dust: 'away-ring', who: [[3, 0.4, 0.5]], place: [5, 1] });
  assert.deepEqual(ringed(line, mall, [{ kind: 'magic', ...ring }]), [{ kind: 'magic', ...wish }]);
  const after = setLooks(line, 'mall', originalPart(mall), magicLooks(mall, wish), made(wish)), [there, next] = after.layers[0].items;
  assert.deepEqual(JSON.stringify(magicOf(there)), JSON.stringify(wish));  // In the same order, so it is not made again.
  assert.equal(staleRing(after, there), false);
  assert.equal(staleRing(timeline(there, { ...next, in: 1.6 }), there), false);
  assert.equal(staleRing(timeline(there, { ...next, in: 4 }), there), true);
  assert.equal(staleRing(timeline(there), there), true);
  assert.ok(!('place' in withGoing(magicOf(there), 'away', 'dust')));
  assert.ok(!('place' in asPlaced(line, mall, { ...wish, to_dust: 'away' })));
});

test('they can come out in the next filmed video, not in a photo or one too short for a ring', () => {
  const filmed = (id) => id !== 9;
  assert.equal(comesOutIn(timeline(mall, hill), mall, filmed)?.id, 'hill');
  assert.equal(comesOutIn(timeline(mall, { ...hill, media_id: 9 }), mall, filmed), null);
  assert.equal(comesOutIn(timeline(mall, { ...hill, out: 2.2 }), mall, filmed), null);
  assert.equal(comesOutIn(timeline(mall), mall, filmed), null);
});

test('a teleport is heard as the ring passes over them, going or coming', () => {
  const going = soundCues(dressed({ ...NO_MAGIC, to_dust: 'away-ring' }), () => 10), coming = soundCues(dressed({ ...NO_MAGIC, to_dust: 'form-ring' }), () => 10);
  assert.deepEqual([going.map((cue) => cue.kind), coming.map((cue) => cue.kind)], [['teleport'], ['teleport']]);
  assert.ok(Math.abs(going[0].start + going[0].lands - (10 - 0.35 - 2.7 * 0.41)) < 0.02, JSON.stringify(going[0]));
  assert.ok(Math.abs(coming[0].start + coming[0].lands - (0.35 + 2.7 * 0.59)) < 0.02, JSON.stringify(coming[0]));
});

test('time stands still round somebody: from the moment under the line, and never while they vanish', () => {
  const at = stopAt(mall, mall.start + 1), still = withFreeze(withGoing(NO_MAGIC, 'away', 'ring'), at, 'moment');
  assert.deepEqual(still, { weather: 'none', amount: 0.6, energy: 'none', to_dust: 'none', freeze: [mall.in + 1, 1.5] });
  assert.ok(!isPlain(still) && forSomebody(still));
  assert.ok(!('freeze' in withGoing(still, 'away', 'dust')));
  assert.deepEqual(withGoing(still, 'stay', 'dust'), still);
  assert.equal(standsFor(withFreeze(still, at, 'end')), 'end');
  assert.ok(isPlain(withFreeze(still, at, null)));
  const after = setLooks(timeline(mall), 'mall', originalPart(mall), magicLooks(mall, asPlaced(timeline(mall), mall, still)), { media: 50, seconds: mall.out - mall.in }).layers[0].items[0];
  assert.equal(JSON.stringify(magicOf(after)), JSON.stringify(asPlaced(timeline(mall), mall, still)));  // In the same order, so it is not made again.
  assert.equal(stopAt(after, after.start + 1), at);  // The made video begins at nothing; the moment is still the source's.
  assert.equal(stopAt({ ...clip, speed: 2 }, 1.5), 5);
  assert.equal(stopAt(clip, 9.9), 11);  // Not in the last second, where it could not stand.
  assert.equal(stopAt(clip, 40), 5);  // The line is elsewhere: about a third in.
});

test('time stops and runs again when time_stop.py says, or stands to the end', () => {
  const near = (found, wish) => Object.keys(wish).forEach((key) => assert.ok(wish[key] === null ? found[key] === null : Math.abs(found[key] - wish[key]) < 1e-6, `${key} ${found[key]}`));
  near(stopTimes(2, 1.5, 10), { from: 1.65, stands: 2.35, runs: 3.85 });
  near(stopTimes(0, 1.5, 10), { from: 0, stands: 0, runs: 1.5 });
  near(stopTimes(2, 20, 10), { from: 1.65, stands: 2.35, runs: null });
  near(stopTimes(9.8, 1.5, 10), { from: 8.65, stands: 9.35, runs: null });
});

test('time is heard stopping and running again, and the rain that hangs in the air is not', () => {
  const magic = { weather: 'rain', amount: 0.6, energy: 'none', to_dust: 'none', freeze: [5, 3] };  // 3 s into the part.
  const cues = soundCues(dressed(magic), () => 10), of = (kind) => cues.filter((cue) => cue.kind === kind);
  assert.deepEqual(cues.map((cue) => cue.kind), ['rain', 'halt', 'resume', 'rain']);
  const [halt] = of('halt'), [resume] = of('resume'), [before, after] = of('rain');
  assert.ok(halt.start + halt.lands > 3 && halt.start + halt.lands < 3.35, JSON.stringify(halt));
  assert.ok(Math.abs(resume.start + resume.lands - 6.35) < 0.02, JSON.stringify(resume));
  assert.ok(Math.abs(before.start + before.length - 3.35) < 0.02 && Math.abs(after.start - 6.35) < 0.02 && Math.abs(after.start + after.length - 10) < 0.02);
  assert.equal(new Set(cues.map((cue) => cue.id)).size, 4);
  const stays = soundCues(dressed({ ...magic, freeze: [5, 20] }), () => 10);
  assert.deepEqual(stays.map((cue) => cue.kind), ['rain', 'halt']);
  const slow = { ...clip, slowmo: { original_media_id: 4, original_in: 2, original_out: 12, factor: 2 } }, slowed = setLooks(timeline(slow), 'a', originalPart(slow), magicLooks(slow, { ...magic, weather: 'none' }), { media: 50, seconds: 20 });
  assert.ok(Math.abs(soundCues(slowed, () => 20).find((cue) => cue.kind === 'resume').start + 0.5 - 12.7) < 0.02);
});
