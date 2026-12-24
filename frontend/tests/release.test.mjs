import assert from 'node:assert/strict';
import test from 'node:test';
import { postSummary, postWords, shortStretches, songName } from '../src/timeline/release.ts';

const line = (id, start, text, more = {}) => ({ id: `lyric-line-${id}`, start, length: 4, text, ...more });
const film = (lines, extra = [], seconds = 200) => ({ format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items: [{ id: 'lyric-scene-1', media_id: 1, start: 0, in: 0, out: seconds, speed: 1 }] },
  { id: 'lyric-titles', kind: 'text', items: lines }, { id: 'credits-opening', kind: 'text', items: extra }] });
const verse = (from, count, name) => Array.from({ length: count }, (_, n) => line(`${name}${n}`, from + n * 5, `${name} வரி ${n}`));
const chorus = (from, name) => [line(`${name}a`, from, 'வா வா'), line(`${name}b`, from + 5, 'வெண்ணிலவே'), line(`${name}c`, from + 10, 'வா')];
const song = () => film([line('first', 2, 'வா வா'), ...verse(20, 6, 'p'), ...chorus(60, 'x'), ...verse(90, 6, 'q'), ...chorus(130, 'y')], [{ id: 'credit-open-1', layout: 'film', start: 0, length: 5, text: 'கற்கண்டு\n\nLYRICS\nபாரதிதாசன்' }]);

test('three Shorts: the chorus first, none overlapping, each ending after a whole line', () => {
  const made = shortStretches(song());
  assert.equal(made.length, 3);
  assert.deepEqual(made.map((each) => each.chorus), [true, false, false]);
  assert.equal(made[0].range[0], 59.5, 'the longest chorus, not the one line sung over the opening');
  const inOrder = made.map((each) => each.range).sort((a, b) => a[0] - b[0]);
  for (const [n, [start, end]] of inOrder.entries()) {
    assert.ok(end - start >= 14.9 && end - start <= 60);
    if (n) assert.ok(start >= inOrder[n - 1][1]);
    assert.ok(!song().layers[1].items.some((item) => item.start < end && item.start + item.length > end), 'no line is cut');
  }
});

test('a short song gives fewer, and a video without lyrics none', () => {
  assert.equal(shortStretches(film(verse(2, 4, 'p'), [], 24)).length, 1);
  assert.equal(shortStretches(film([])).length, 0);
});

test('the song is called what its credits say, else the project’s name', () => {
  assert.equal(songName('x', song()), 'கற்கண்டு');
  assert.equal(songName('வா வா – 3D lyric video', film([])), 'வா வா');
});

test('words in both languages, each line once, and captions for lyrics that do not light up', () => {
  const words = postWords('வா வா', film([line(1, 2, 'வா  வா\nநிலவே', { subtitle: 'Come, moon' }), line(2, 8, 'வா வா நிலவே...'), line(3, 14, 'இரவே')]));
  assert.equal(words.ta.description.split('\n\n')[1], 'வா வா நிலவே\nஇரவே');
  assert.ok(words.en.title.endsWith('Tamil Lyric Video') && words.en.description.includes('Come, moon'));
  assert.equal(words.ta.hashtags[0], '#வாவா');
  assert.equal(words.captions[0].language, 'ta');
  assert.equal(postWords('Song', film([line(1, 2, 'Hello')])).en.title, 'Song | Lyric Video');
});

test('credits said at both ends are written once', () => {
  const block = 'கற்கண்டு\n\nLYRICS\nபாரதிதாசன்\n\nMUSIC\nSuno';
  const said = [{ id: 'signature-song', layout: 'credits', start: 0, length: 5, text: block }, { id: 'credit-song-end', layout: 'credits', start: 100, length: 5, text: `${block}\n\n℗ 2026` }];
  assert.equal(postWords('கற்கண்டு', film([], said)).credits, `${block}\n\n℗ 2026`);
});

test('the AI is given names and lyrics only', () => {
  assert.deepEqual(Object.keys(postSummary('வா', song())).sort(), ['captions', 'format', 'music', 'titles']);
});
