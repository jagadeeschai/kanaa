import assert from 'node:assert/strict';
import test from 'node:test';
import { arrivals, filmedOn, lift, mix, movieTimeline, onFrames, placed, redress, songsFor, titleSizes } from '../src/timeline/movie.ts';

const shot = (n, more = {}) => ({ media_id: n, kind: 'video', start: 0, length: 3, in: 1, out: 4, speed: 1, sound: false, heard: null, loud: -24, scene: n < 4 ? 0 : 1, focus: null, pan: null, light: 120, faces: [], moves: 0.1, ...more });
const planned = (shots, more = {}) => { let at = 0; const set = shots.map((each) => { const start = at; at += each.length; return { ...each, start }; });
  return { seconds: at, asked: at, shots: set, left: [], scenes: 2, people: 0, everyone: true, filmed: null, song: { start: 10, loud: -9, beats: Array.from({ length: 200 }, (_, k) => k / 2), level: Array.from({ length: 200 }, (_, k) => (k / 2 < 20 ? 0.2 : 0.9)) }, ...more }; };
const wide = { width: 1920, height: 1080, fps: 30 }, tall = { width: 1080, height: 1920, fps: 30 };
const source = () => ({ media_id: 1, media_type: 'video', duration: 20, width: 1920, height: 1080 });
const song = { asset_id: 'a'.repeat(32), name: 'Song', seconds: 180 };
const make = (plan, more = {}) => { let id = 0; return movieTimeline(plan, { feel: 'grand', format: wide, title: 'Our day', subtitle: '', song, source, newId: () => `i${id++}`, ...more }); };
const db = (gain) => 20 * Math.log10(gain);

test('a voice stays well above the song while it is heard, and every place is far under it', () => {
  for (const loud of [-9, -24, -34]) for (const music of [-4, -9, -20]) {
    const plan = planned([shot(1, { loud: -8 }), shot(2, { loud, sound: true, heard: 'talk' }), shot(3)], { song: { start: 0, loud: music, beats: [], level: [] } });
    const levels = mix(plan), voice = loud + db(levels.shots[1]), full = music + db(levels.song), dipped = full - levels.dips.duck_depth;
    assert.ok(voice - dipped >= 8.5, `voice ${loud} song ${music}: ${voice - dipped}`);
    assert.ok(voice > levels.dips.duck_threshold, 'the voice makes the song dip');
    for (const n of [0, 2]) assert.ok(plan.shots[n].loud + db(levels.shots[n]) < levels.dips.duck_threshold - 6, 'a place does not');
  }
});

test('without a song every shot is heard, brought to one level', () => {
  const levels = mix(planned([shot(1, { loud: -20 }), shot(2, { loud: -12 })], { song: null }));
  assert.ok(Math.abs((-20 + db(levels.shots[0])) - (-12 + db(levels.shots[1]))) < 0.2);
});

test('cuts are on whole frames and the shots touch', () => {
  const made = onFrames(planned([shot(1, { length: 2.417 }), shot(2, { length: 1.333, speed: 0.5 }), shot(3, { length: 3.021 })]).shots, 30);
  made.forEach((each, n) => {
    assert.ok(Math.abs(each.start * 30 - Math.round(each.start * 30)) < 1e-6);
    if (n) assert.ok(Math.abs(made[n - 1].start + made[n - 1].length - each.start) < 1e-6);
    assert.ok(Math.abs((each.out - each.in) / each.speed - each.length) < 1e-6);
  });
});

test('scenes far enough apart arrive in the feel’s own way, one portal opens at the lift, away from the face', () => {
  const plan = planned(Array.from({ length: 12 }, (_, n) => shot(n + 1, { scene: Math.floor(n / 3), ...(n === 5 ? { focus: { x: 0.8, y: 0.4 }, faces: [1] } : {}) })));
  const kinds = arrivals(plan, 'grand').map((each) => each?.kind ?? null);
  assert.equal(kinds.filter((kind) => kind === 'portal').length, 1);
  assert.equal(arrivals(plan, 'grand')[kinds.indexOf('portal')].direction, 'left');
  assert.equal(arrivals(plan, 'calm').some((each) => each?.kind === 'portal'), false);
  arrivals(plan, 'calm').forEach((each, n) => { if (each) assert.ok(each.duration <= 0.34 * plan.shots[n].length + 1e-3); });
});

test('in a tall frame the picture fills it, and goes along with whoever walks', () => {
  const still = placed(shot(1, { pan: [0.8, 0.8] }), source(), tall), moving = placed(shot(1, { pan: [0.4, 0.6] }), source(), tall);
  assert.ok(still.scale > 3 && !still.keyframes);
  assert.equal(moving.keyframes.x.length, 2);
  assert.ok(moving.keyframes.x[1].v < moving.keyframes.x[0].v, 'the picture slides left as they walk right');
  assert.ok(placed(shot(1, { pan: [0.99, 0.99] }), source(), tall).x > 0.5 - still.scale / 2, 'never past its edge');
});

test('the film: title over the first shot, the song under all of it, a fade at the end', () => {
  const plan = planned([shot(1, { length: 5 }), ...Array.from({ length: 9 }, (_, n) => shot(n + 2))]), film = make(plan);
  assert.deepEqual(film.layers.map((layer) => layer.kind).sort(), ['audio', 'text', 'video']);
  const title = film.layers.find((layer) => layer.kind === 'text').items[0], music = film.layers.find((layer) => layer.kind === 'audio').items[0];
  assert.ok(title.start + title.length <= 5);
  assert.ok(music.duck && Math.abs(music.out - music.in - plan.seconds) < 0.05);
  assert.equal(film.layers[0].items.at(-1).exit.preset, 'fade');
  assert.equal(make(plan, { title: '', song: null }).layers.filter((layer) => layer.kind !== 'video').length, 0);
});

test('another feel changes how it is dressed and none of its times', () => {
  const film = { ...make(planned(Array.from({ length: 12 }, (_, n) => shot(n + 1, { scene: Math.floor(n / 3) })))), feel: 'grand' }, { timeline } = redress(film, 'calm');
  assert.deepEqual(timeline.layers[0].items.map((clip) => [clip.start, clip.in, clip.out]), film.layers[0].items.map((clip) => [clip.start, clip.in, clip.out]));
  assert.equal(timeline.layers[0].items.some((clip) => clip.transition_in?.kind === 'portal'), false);
  assert.equal(timeline.layers[0].items[1].look, 'warm');
});

test('dark shots are lifted a little, light ones left', () => {
  assert.equal(lift(120), 1);
  assert.ok(lift(50) > 1.1 && lift(5) <= 1.4);
});

test('a long title gets smaller letters, and a wide picture smaller ones than a tall', () => {
  assert.ok(titleSizes('நம்ம குடும்பத்தின் இனிய ஊட்டிப் பயணம்', 80, 0.38, tall).size < titleSizes('ஊட்டி', 80, 0.38, tall).size);
  assert.ok(titleSizes('Ooty', 80, 0.38, wide).size < titleSizes('Ooty', 80, 0.38, tall).size);
});

test('songs of the feel’s mood, each once, others on every turn; the date in both languages', () => {
  const tracks = ['calm', 'happy', 'happy', 'happy', 'happy', 'happy'].map((mood, n) => ({ id: `${n}`, name: n === 2 ? 'song 1' : `song ${n}`, seconds: 120, mood }));
  const first = songsFor(tracks, 'lively', 60), next = songsFor(tracks, 'lively', 60, 1);
  assert.deepEqual(first.map((each) => each.id), ['1', '3', '4']);
  assert.notDeepEqual(first, next);
  assert.equal(filmedOn(Date.UTC(2026, 7, 15, 6) / 1000, 'en'), '15 August 2026');
  assert.equal(filmedOn(null, 'en'), '');
});
