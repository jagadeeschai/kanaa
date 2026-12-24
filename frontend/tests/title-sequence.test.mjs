import test from 'node:test';
import assert from 'node:assert/strict';
import { filmCredits, removeCredits } from '../src/timeline/film-credits.ts';
import { laySequence, planSequence, sequenceOf } from '../src/timeline/title-sequence.ts';

const transform = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = (id, start, length, more = {}) => ({ id, media_id: 1, start, in: 0, out: length, speed: 1, volume: 1, transform, ...more });
const line = (n, start, length = 4) => ({ id: `lyric-line-${n}`, start, length, text: 'வா வா', style: 'shadow', position: 'bottom', color: '#ffffff', size: 44 });
const song = (first = 18, items = [clip('brand-intro', 0, 5.5), clip('a', 5.5, 94.5)]) => ({ version: 2, format: { width: 1920, height: 1080, fps: 30 }, layers: [
  { id: 'main', kind: 'video', items }, { id: 'lyric-titles', kind: 'text', items: [line(1, first), line(2, 40)] }] });
const details = { title: ' வா வா  வெண்ணிலவே ', rights: '', roles: ['Lyrics', 'Music', 'Singers', 'Produced by', ''].map((label, n) => ({ label, name: n === 4 ? '' : `Name ${n}\nOther`, picture: n })) };

test('it starts straight after the record label and is gone before the first words', () => {
  const plan = planSequence(song(), details, 'moon');
  assert.equal(plan.start, 5.5);
  assert.ok(plan.start + plan.length <= 17.6 + 1e-6);
  assert.deepEqual([plan.title, plan.style, plan.roles.length, plan.left], ['வா வா வெண்ணிலவே', 'moon', 4, 0]);
  assert.deepEqual(plan.roles[0], { label: 'Lyrics', name: 'Name 0, Other' });
  assert.ok(Math.abs(plan.length * 30 - Math.round(plan.length * 30)) < 1e-6, 'whole frames');
});
test('a shorter opening has fewer names, and says how many were left; too short has none', () => {
  const plan = planSequence(song(13), details, 'gold');
  assert.deepEqual([plan.roles.length, plan.left], [1, 3]);
  assert.equal(planSequence(song(10), details, 'gold'), 'time');
  assert.equal(planSequence(song(), { ...details, title: ' ' }, 'gold'), 'title');
});
test('it comes out into the first scene when the opening picture was only there for the credits', () => {
  const plan = planSequence(song(20, [clip('brand-intro', 0, 5.5), clip('credit-opening-bg', 5.5, 13), clip('a', 18.5, 80)]), details, 'gold');
  assert.ok(Math.abs(plan.start + plan.length - 18.5) < 0.04);
});
test('it takes the place of the still opening, above every picture, and goes with the other credits', () => {
  const still = filmCredits(song(), details).timeline, plan = planSequence(still, details, 'gold');
  assert.equal(plan.start, 5.5, 'the still opening is not in its way');
  const laid = laySequence(still, plan, 9), ids = laid.layers.map((layer) => layer.id), own = sequenceOf(laid);
  assert.ok(!laid.layers.some((layer) => layer.items.some((item) => item.id === 'credit-open-1')) && laid.layers.some((layer) => layer.items.some((item) => item.id.startsWith('credit-end'))));
  assert.ok(ids.indexOf('credits-sequence') > laid.layers.reduce((last, layer, n) => (layer.kind === 'video' && layer.id !== 'credits-sequence' ? n : last), 0));
  assert.deepEqual([own.media_id, own.start, own.out, own.muted, own.title_sequence.title], [9, 5.5, plan.length, true, 'வா வா வெண்ணிலவே']);
  assert.equal(laySequence(laid, planSequence(laid, details, 'ember'), 10).layers.filter((layer) => layer.id === 'credits-sequence').length, 1, 'made again, there is still one');
  assert.equal(sequenceOf(removeCredits(laid)), undefined);
});
