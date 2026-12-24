import test from 'node:test';
import assert from 'node:assert/strict';
import { allPictures, isLyricsFile, leftToMake, matchWords, ownStyle, songBody, space, turnedDown, wordsOf } from '../src/timeline/several-songs.ts';

const song = (file, more = {}) => ({ key: file, file, name: file, asset: 'a', seconds: 110, words: '', own: '', credits: {}, photos: [], ...more });
const timed = '[00:05.00]வா வா\n[00:20.00]நிலவே வா';

test('lyric files find the songs of their names, whatever their endings', () => {
  const songs = [song('01 - நிலா வா.mp3'), song('Mazhai_varum.wav'), song('Kadal.mp3')];
  const { words, left } = matchWords(songs, [{ file: 'நிலா வா.lrc', text: '1' }, { file: 'mazhai varum lyrics.txt', text: '2' }, { file: 'other.lrc', text: '3' }]);
  assert.deepEqual(words, { '01 - நிலா வா.mp3': '1', 'Mazhai_varum.wav': '2', 'Kadal.mp3': '3' });  // The last one left goes to the last song without words.
  assert.deepEqual(left, []);
});

test('a file that could be of two songs, or of none, is given back', () => {
  const songs = [song('Nila one.mp3'), song('Nila two.mp3')];
  assert.deepEqual(matchWords(songs, [{ file: 'Nila.lrc', text: 'x' }]), { words: {}, left: ['Nila.lrc'] });
  assert.deepEqual(matchWords([song('a.mp3', { words: 'here' })], [{ file: 'b.lrc', text: 'x' }]), { words: {}, left: ['b.lrc'] });
  assert.ok(isLyricsFile('x.LRC') && !isLyricsFile('x.mp3'));
});

test('words are counted, with times or without', () => {
  assert.deepEqual(wordsOf(song('a', { words: timed })), { lines: 2, timed: true });
  assert.deepEqual(wordsOf(song('a', { words: 'one\n\ntwo\nthree' })), { lines: 3, timed: false });
  assert.equal(wordsOf(song('a', { words: '  ' })), null);
});

test('pictures are counted over all the songs, as each one alone would count them', () => {
  const lines = Array.from({ length: 30 }, (_, n) => `line ${n}`).join('\n');
  assert.equal(allPictures([song('a', { words: lines }), song('b', { words: lines, seconds: 300 }), song('c', { words: 'one\ntwo' })]), 4 + 8 + 2);
});

test('a song has the style they share, or its own', () => {
  const shared = { feel: 'calm', like: { style_id: 's' } };
  assert.deepEqual(ownStyle('', shared), shared);
  assert.deepEqual(ownStyle('energetic', shared), { feel: 'energetic', like: null });
  assert.deepEqual([ownStyle('style:x1', shared).like, ownStyle('video:257', shared).like], [{ style_id: 'x1' }, { project_id: 257 }]);
  const body = songBody(song('a', { words: timed, credits: { singers: ' ', music: 'Raja' }, name: ' நிலா ' }), shared);
  assert.deepEqual([body.name, body.credits, body.cues.length, body.lines, body.like], ['நிலா', { music: 'Raja' }, 2, [], { style_id: 's' }]);
});

test('space is what the videos take beside what the Mac keeps free', () => {
  const room = { free: 20e9, spare: 5e9, a_second: 7.5e6 };
  assert.deepEqual(space([{ seconds: 240 }, { seconds: 240 }], room), { needs: 4, free: 20, fits: true });
  assert.equal(space([{ seconds: 2001 }], room).fits, false);
});

test('only what was turned down or is missing is made', () => {
  assert.equal(turnedDown({ a: { swapped: { 0: 5 }, again: { 1: 'x', 2: 'y' } }, b: { swapped: {}, again: { 0: '' } } }), 3);
  assert.equal(leftToMake({ songs: [{ state: 'failed', missing: 2 }, { state: 'stopped', missing: 4 }, { state: 'ready', missing: 0 }, { state: 'done', missing: 0 }] }), 6);
});
