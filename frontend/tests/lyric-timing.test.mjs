import assert from 'node:assert/strict';
import test from 'node:test';
import { askFor, moveLines, readTiming } from '../src/timeline/lyric-timing.ts';

const REST = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0, keyframes: {} };
const line = (id, start, length = 4, more = {}) => ({ id, start, length, text: `வரி\n${id}`, style: 'shadow', position: 'bottom', color: '#ffffff', size: 40, ...more });
const film = (lines, extra = [], song = {}) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', magnetic: true, items: [{ id: 's', media_id: 1, start: 0, in: 0, out: 100, speed: 1, transform: REST }] },
  { id: 'lyric-titles', kind: 'text', items: lines }, ...extra,
  { id: 'song', kind: 'audio', items: [{ id: 'a', asset_id: 'f'.repeat(32), name: 'song', start: 10, in: 0, out: 90, speed: 1, volume: 1, ...song }] }] });
const heard = (start, more = {}) => ({ start, end: start + 3, words: [0, 1], clear: 0.9, sure: true, ...more });
const lines = (timeline, layer = 1) => timeline.layers[layer].items.map((item) => [item.id, item.start, item.length]);
const run = (timeline, answers, pick = (each) => each.kind === 'move') => {
  const { findings, followed } = readTiming(askFor(timeline), { lines: answers, shift: 0, voice: true });
  return { findings, followed, ...moveLines(timeline, findings.filter(pick), () => 'new') };
};

test('asks in the song’s own seconds and in the language of the words', () => {
  const asked = askFor(film([line('b', 20), line('a', 12)], [], { in: 5, speed: 2 }));
  assert.deepEqual(asked.lines.map((each) => [each.id, each.start, each.end, each.text]), [['a', 9, 17, 'வரி a'], ['b', 25, 33, 'வரி b']]);
  assert.equal(asked.language, 'ta');
  assert.equal(askFor(film([line('a', 12, 4, { text: 'Come to me' })])).language, 'en');
  assert.equal(askFor(film([line('a', 12, 4, { text: '♪' })])), null);
});

test('says which lines are right, which move, and which need an ear', () => {
  const { findings } = run(film([line('a', 12), line('b', 20), line('c', 30), line('d', 40)]), [heard(2.1), heard(11), heard(22, { sure: false }), heard(30.1, { sure: false })]);
  assert.deepEqual(findings.map((each) => each.kind), ['right', 'move', 'ask', 'leave']);
  assert.deepEqual([findings[1].was, findings[1].at], [20, 21]);
});

test('a song that was not followed suggests nothing', () => {
  const answers = [heard(5), ...Array.from({ length: 3 }, () => heard(9, { sure: false }))];
  const { followed, moved, findings } = run(film([line('a', 12), line('b', 20), line('c', 30), line('d', 40)]), answers);
  assert.deepEqual([followed, moved, findings.every((each) => each.kind === 'leave')], [false, 0, true]);
});

test('a line that lasted until the next one still does, and a separate one keeps its length', () => {
  const timeline = film([line('a', 12, 8), line('b', 20, 4), line('c', 30, 4)]);
  const { timeline: next, moved } = run(timeline, [heard(2), heard(11), heard(19)]);
  assert.equal(moved, 2);
  assert.deepEqual(lines(next), [['a', 12, 9], ['b', 21, 4], ['c', 29, 4]]);
  assert.deepEqual(next.layers.filter((_, n) => n !== 1), timeline.layers.filter((_, n) => n !== 1), 'nothing else is touched');
});

test('lines keep their order, and one moved by hand since is left alone', () => {
  const timeline = film([line('a', 12, 2), line('b', 20, 2), line('c', 30, 2)]);
  const { findings } = run(timeline, [heard(2), heard(1.9), heard(21)]);
  const pushed = moveLines(timeline, findings.map((each) => ({ ...each, kind: 'move' })), () => 'new');
  assert.deepEqual(lines(pushed.timeline).map((each) => each[1]), [12, 20, 31]);
  const since = film([line('a', 12, 2), line('b', 20, 2), line('c', 33, 2)]);
  assert.equal(moveLines(since, findings, () => 'new').timeline.layers[1].items[2].start, 33);
});

test('words light up when they are sung, and the glow stays with the song', () => {
  const karaoke = { color: '#ffd54a', words: [0, 2], glow: true, levels: Array.from({ length: 40 }, (_, n) => (n < 10 ? 0 : 2)) };
  const { timeline } = run(film([line('a', 12, 4, { karaoke }), line('b', 30)]), [heard(3, { words: [0, 1.4] }), heard(20)]);
  const moved = timeline.layers[1].items[0];
  assert.deepEqual([moved.start, moved.karaoke.words, moved.karaoke.levels[0], moved.karaoke.levels.length], [13, [0, 1.4], 2, 30]);
});

test('lines on two layers are followed together', () => {
  const answer = { id: 'lyrics-answer', kind: 'text', items: [line('x', 22, 3)] };
  const { timeline } = run(film([line('a', 12), line('b', 24)], [answer]), [heard(2), heard(13), heard(14)]);
  assert.equal(timeline.layers[2].items[0].start, 23);
});

test('lines taking turns on two layers still never show together, and an answer sung over a line may', () => {
  const second = (items) => [{ id: 'lyrics-answer', kind: 'text', items }];
  const turns = film([line('a', 12, 8), line('c', 28, 4)], second([line('b', 20, 8)]));
  const { timeline } = run(turns, [heard(2.3), heard(9.7), heard(18)]);
  assert.deepEqual([...lines(timeline), ...lines(timeline, 2)], [['a', 12.3, 7.4], ['c', 28, 4], ['b', 19.7, 8.3]]);
  const answered = run(film([line('a', 12, 8)], second([line('b', 16, 6)])), [heard(2.4), heard(6.5)]).timeline;
  assert.deepEqual([...lines(answered), ...lines(answered, 2)], [['a', 12.4, 8], ['b', 16.5, 6]]);
});

test('a line behind a person stays behind them where it lands', () => {
  const person = (start, length) => ({ id: `p${start}`, media_id: 1, start, in: start, out: start + length, speed: 1, transform: REST, cutout: 'remove' });
  const front = [{ id: 'front', kind: 'video', name: 'Person', items: [person(12, 4)] }];
  const { timeline, moved } = run(film([line('a', 12), line('b', 30)], front), [heard(3), heard(20)]);
  assert.equal(moved, 1);
  const cover = timeline.layers.find((layer) => layer.name === 'Person').items;
  assert.equal(Math.min(...cover.map((clip) => clip.start)) <= 13, true);
  assert.equal(Math.max(...cover.map((clip) => clip.start + (clip.out - clip.in) / clip.speed)) >= 17 - 0.05, true);
});
