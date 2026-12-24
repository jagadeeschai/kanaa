import test from 'node:test';
import assert from 'node:assert/strict';
import { afterLook, fillScenes, picturesWanted, readSongLyrics, scenesToPlan, songTitle, styleWords, toMake, trust } from '../src/timeline/song-video.ts';

const scenes = [0, 20, 40, 60].map((start) => ({ start, lines: ['x'], visual: `at ${start}` }));

test('lyrics with times keep them, plain ones are only lines', () => {
  const timed = readSongLyrics('[ar: K]\n[00:05.00]வா வா\n[00:09.00]வெண்ணிலவே', 60);
  assert.deepEqual(timed.cues.map(({ text, start }) => [text, start]), [['வா வா', 5], ['வெண்ணிலவே', 9]]);
  assert.deepEqual(timed.lines, []);
  assert.deepEqual(readSongLyrics('[Chorus]\nவா வா\n\nவெண்ணிலவே', 60), { cues: [], lines: ['வா வா', 'வெண்ணிலவே'] });
});

test('the song is named after its file', () => {
  assert.equal(songTitle('கற்கண்டு by kavintamiloriginals (1).mp3'), 'கற்கண்டு');
  assert.equal(songTitle('03 - Vaa_Vaa Nilave.m4a'), 'Vaa Vaa Nilave');
  assert.equal(songTitle('வா வா வெண்ணிலவே.wav'), 'வா வா வெண்ணிலவே');
});

test('a song wants a picture about every half minute, three to eight', () => {
  assert.deepEqual([30, 160, 240, 600].map((seconds) => picturesWanted(seconds, 40)), [3, 6, 8, 8]);
  assert.equal(picturesWanted(240, 2), 2);
  assert.equal(scenesToPlan(8, 3, 40), 8);
  assert.equal(scenesToPlan(8, 14, 40), 14);
  assert.equal(scenesToPlan(8, 14, 10), 10);
});

test('own photos fill the scenes in order, and the rest is shown again or left to be made', () => {
  assert.deepEqual(fillScenes(scenes, [7, 8, 9], 'again').map((scene) => scene.media_id), [7, 8, 9, 7]);
  const drawn = fillScenes(scenes, [7], 'ai', { 0: 50, 2: 52 });
  assert.deepEqual(drawn.map((scene) => [scene.media_id, scene.drawn]), [[7, false], [null, false], [52, true], [null, false]]);
  assert.equal(toMake(drawn), 2);
  assert.equal(toMake(fillScenes(scenes, [], 'ai')), 4);
});

test('it says how far the listening can be trusted', () => {
  const heard = (unsure) => ({ cues: Array(10).fill({}), unsure });
  assert.deepEqual([0, 3, 7].map((unsure) => trust(heard(unsure))), ['good', 'check', 'poor']);
});

test('after looking, own photos stand in and only the ones turned down are left to be made', () => {
  const drawn = fillScenes(scenes, [], 'ai', { 0: 50, 1: 51, 2: 52, 3: 53 });
  const looked = afterLook(drawn, { 2: 7 }, { 1: 'a boat', 3: '  ' });
  assert.deepEqual(looked.map(({ media_id, drawn: made, visual }) => [media_id, made, visual]), [[50, true, 'at 0'], [null, false, 'a boat'], [7, false, 'at 40'], [null, false, 'at 60']]);
  assert.equal(toMake(looked), 2);
});

test('a style is said in a few plain words', () => {
  const style = { mood: 'calm', words: { letters: { style: 'band' }, enter: [null], glide: null, karaoke: null }, pictures: { living: null, painted: false, adjust: null }, lights: null, whole: {} };
  assert.deepEqual(styleWords(style), ['Words on a band']);
  assert.deepEqual(styleWords({ ...style, words: { letters: {}, enter: ['a', 'b', 'c'].map((preset) => ({ preset })), glide: {}, karaoke: {} }, pictures: { living: {}, painted: true, adjust: {} }, lights: {} }), ['Words light up as sung', 'Words come in many ways', 'Moving camera', 'Film colours']);
});
