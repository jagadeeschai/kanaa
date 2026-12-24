import test from 'node:test';
import assert from 'node:assert/strict';
import { addPeople, addPoster, creditTimes, filmCredits, peopleShown, placeCredits, readCredits, removeCredits, turnCredits } from '../src/timeline/film-credits.ts';
import { lyricLines } from '../src/timeline/song-sections.ts';

const transform = { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0 };
const clip = (id, start, length, more = {}) => ({ id, media_id: 1, start, in: 0, out: length, speed: 1, volume: 1, transform, ...more });
const line = (n, start, length = 4) => ({ id: `lyric-line-${n}`, start, length, text: 'வா வா', style: 'shadow', position: 'bottom', color: '#ffffff', size: 44 });
const old = (id, start, length, text, subtitle) => ({ id, start, length, text, subtitle, style: 'shadow', position: 'center', color: '#ffffff', size: 20 });
const song = (more = [], format = { width: 1920, height: 1080, fps: 30 }) => ({ version: 2, format, layers: [
  { id: 'main', kind: 'video', items: [clip('brand-intro', 0, 5.5), clip('a', 5.5, 94.5)] },
  { id: 'lyric-titles', kind: 'text', items: [line(1, 16), line(2, 24), line(3, 50), line(4, 70)] }, ...more] });
const details = { title: 'வா வா வெண்ணிலவே', rights: '2026 கவின்தமிழ்', roles: [{ label: 'Lyrics', name: 'பட்டுக்கோட்டை கல்யாணசுந்தரம்', picture: 7 }, { label: 'Music', name: 'Made with Suno' }, { label: 'Produced by', name: 'கவின்தமிழ் Originals' }] };
const pictures = new Map([[7, { media_id: 70, width: 960, height: 960 }]]);
const texts = (timeline) => timeline.layers.filter((layer) => layer.kind === 'text').flatMap((layer) => layer.items);
const byId = (timeline, id) => timeline.layers.flatMap((layer) => layer.items).find((item) => item.id === id);
const finish = (item) => item.start + (item.length ?? item.out - item.in);

test('credits never cover the singing: before it, in its longest break and after it', () => {
  const { opening, corner, ending } = creditTimes(song());
  assert.ok(opening[0] > 5.5 && opening[1] < 16, 'after the brand intro, gone before the first line');
  assert.ok(corner[0] > 28 && corner[1] < 50, 'in the longest break');
  assert.deepEqual([ending[0] >= 74, ending[1]], [true, 100]);
  const busy = song(); busy.layers[1].items = Array.from({ length: 24 }, (_, n) => line(n, 6 + n * 3.9, 3.8));
  assert.deepEqual(creditTimes(busy), { opening: null, corner: null, ending: null });
});

test('the opening waits for a title card already there', () => {
  const card = { id: 'house', kind: 'text', items: [{ ...old('house-title', 6, 5, 'பாடல்'), id: 'house-title' }] };
  assert.ok(creditTimes(song([card])).opening[0] >= 11);
});

test('the whole set replaces the old ticker, cards and portraits, and lets the corner logo down again', () => {
  const logo = clip('brand-logo', 5.5, 60, { transform: { ...transform, y: 0.9, keyframes: { y: [{ t: 0, v: 0.9 }, { t: 5, v: 0.83 }] } } });
  const before = song([{ id: 'brand', kind: 'video', items: [logo] }, { id: 'credits-ticker', kind: 'text', items: [old('credit-ticker-1', 20, 9, 'x')] },
    { id: 'credits-end-1', kind: 'text', items: [old('credit-end-1', 80, 20, 'x', 'இசை · MUSIC')] }]);
  const { timeline } = filmCredits(before, details, { pictures });
  assert.ok(!byId(timeline, 'credit-ticker-1') && !byId(timeline, 'credit-end-1'));
  assert.equal(byId(timeline, 'brand-logo').transform.keyframes.y, undefined);
  assert.equal(texts(timeline).filter((item) => item.id.startsWith('credit-open')).length, 1);
  assert.equal(byId(timeline, 'credit-corner-1').layout, 'corner');
  const names = byId(timeline, 'credit-end-names');
  assert.equal(names.text.split('\n\n').length, 5, 'the title, three credits and the rights, a blank line between');
  assert.equal(byId(timeline, 'credit-end-people-picture-1').media_id, 70);
  assert.ok(finish(byId(timeline, 'credit-end-people-picture-1')) <= names.start, 'the people first, then the names');
  const again = filmCredits(timeline, details, { pictures }).timeline;
  assert.deepEqual(again.layers.map((layer) => [layer.id, layer.items.length]), timeline.layers.map((layer) => [layer.id, layer.items.length]), 'doing it again doubles nothing');
});

test('nothing shown together shares a layer, and the dark lies under the pictures', () => {
  const three = { ...details, roles: details.roles.map((role, n) => ({ ...role, picture: 7 + n })) };
  const all = new Map([7, 8, 9].map((id) => [id, { media_id: id * 10, width: 960, height: 960 }]));
  const timeline = addPeople(filmCredits(song(), three, { pictures: all }).timeline, three, all, [30, 36], 'credit-people-x');
  for (const layer of timeline.layers) for (const [n, item] of layer.items.entries()) for (const other of layer.items.slice(n + 1)) assert.ok(finish(item) <= other.start + 1e-6 || finish(other) <= item.start + 1e-6, `${layer.id}: ${item.id} and ${other.id}`);
  const at = (id) => timeline.layers.findIndex((layer) => layer.id === id);
  assert.ok(at('credits-blur') < at('credits-adjust') && at('credits-adjust') < at('credits-pictures-1') && at('credits-pictures-3') < at('credits-film-1'));
  assert.equal(new Set(texts(timeline).filter((item) => item.id.startsWith('credit-people-x-name')).map((item) => item.size)).size, 1, 'one size for everyone');
});

test('people are left out rather than going over the number of video layers', () => {
  const full = song(Array.from({ length: 7 }, (_, n) => ({ id: `o${n}`, kind: 'video', items: [clip(`o${n}`, 0, 5)] })));
  const { timeline } = filmCredits(full, details, { pictures });
  assert.equal(timeline.layers.filter((layer) => layer.kind === 'video').length, 8);
  assert.ok(byId(timeline, 'credit-end-names'));
});

test('the closing logo’s own layer makes room for a person', () => {
  const people3 = { ...details, roles: details.roles.map((role, n) => ({ ...role, picture: 7 + n })) };
  const all = new Map([7, 8, 9].map((id) => [id, { media_id: id * 10, width: 960, height: 960 }]));
  const full = song([...Array.from({ length: 4 }, (_, n) => ({ id: `o${n}`, kind: 'video', items: [clip(`o${n}`, 0, 5)] })), { id: 'end', kind: 'video', items: [clip('closing-logo', 90, 10)] }]);
  const once = filmCredits(full, people3, { pictures: all }).timeline, twice = filmCredits(once, people3, { pictures: all }).timeline;
  for (const timeline of [once, twice]) {
    assert.equal(peopleShown(timeline, 'credit-end-people'), 3);
    assert.ok(byId(timeline, 'closing-logo') && timeline.layers.filter((layer) => layer.kind === 'video').length <= 8);
  }
});

test('the corner logo is gone when the closing logo comes', () => {
  const branded = song([{ id: 'brand', kind: 'video', items: [clip('brand-logo', 5, 94), clip('closing-logo', 99.1, 0.9)] }]);
  const { timeline } = filmCredits(branded, details, {});
  const corner = byId(timeline, 'brand-logo'), closing = byId(timeline, 'closing-logo');
  assert.ok(corner.start + corner.out - corner.in <= closing.start + 1e-6 && corner.exit);
});

test('a rolling ending goes up at one speed, in pieces no taller than the frame', () => {
  const many = { ...details, roles: Array.from({ length: 14 }, (_, n) => ({ label: 'Singer', name: `Name ${n}` })) };
  const rolls = texts(placeCredits(song(), 'rolling', many)).filter((item) => item.id.startsWith('credit-roll')).sort((a, b) => a.start - b.start);
  assert.ok(rolls.length >= 2);
  const speeds = rolls.map(({ transform: { keyframes: { y } } }) => (y[0].v - y[1].v) / y[1].t);
  for (const speed of speeds) assert.ok(Math.abs(speed - speeds[0]) < 0.002);
  assert.ok(rolls.every((item) => item.transform.keyframes.y[0].v > 1), 'each comes from under the frame');
});

test('a list too long to read standing still rolls by itself', () => {
  const many = { ...details, roles: Array.from({ length: 16 }, (_, n) => ({ label: 'Singer', name: `Name ${n}` })) };
  assert.ok(texts(placeCredits(song(), 'ending', many)).some((item) => item.id.startsWith('credit-roll')));
});

test('the closing logo comes after the names, with the rights line, and goes back when credits go', () => {
  const before = song([{ id: 'brand', kind: 'video', items: [clip('brand-logo', 5.5, 60), clip('closing-logo', 90, 10)] }]);
  const { timeline } = filmCredits(before, details);
  const logo = byId(timeline, 'closing-logo'), names = byId(timeline, 'credit-end-names');
  assert.ok(logo.start >= finish(names) && Math.abs(finish(logo) - 100) < 0.01);
  assert.ok(byId(timeline, 'credit-end-rights').text.startsWith('℗'));
  assert.ok(byId(removeCredits(timeline), 'closing-logo'), 'taking credits away never loses the logo');
  assert.ok(byId(filmCredits(timeline, details).timeline, 'closing-logo'), 'still there after doing it again');
});

test('the opening follows the record label: the song’s name over its makers, on the clear side of the picture', () => {
  const dark = song(); dark.layers[0].items = [clip('brand-intro', 0, 5.5), clip('credit-opening-bg', 5.5, 5), clip('a', 10.5, 89.5)];
  const made = (focus) => byId(filmCredits(dark, details, { focus }).timeline, 'credit-open-1');
  const card = made({ x: 0.4 });
  assert.equal(card.text, 'வா வா வெண்ணிலவே\n\nLyrics\nபட்டுக்கோட்டை கல்யாணசுந்தரம்\n\nMusic\nMade with Suno', 'as many makers as there is time to read');
  assert.ok(card.start >= 5.5 && finish(card) <= 10.5 + 1e-6, 'after the label, gone with its dark picture');
  assert.deepEqual([card.layout, card.color, card.transform.x], ['film', '#e9c87c', 0.745]);
  assert.equal(made({ x: 0.7 }).transform.x, 0.255); assert.equal(made(null).transform.x, 0.5);
  const tall = byId(filmCredits(song([], { width: 1080, height: 1920, fps: 30 }), details, { focus: { x: 0.4 } }).timeline, 'credit-open-1');
  assert.deepEqual([tall.transform.x, tall.transform.y, tall.text.split('\n\n').length], [0.5, 0.7, 4]);
  // On a tall frame: under the person's feet, smaller if it must be, and never as low as an app's own buttons.
  const phone = (focus) => { const film = song([], { width: 1080, height: 1920, fps: 30 }); film.layers[0].items.find((clip) => !clip.id.startsWith('brand-intro')).transform = { x: 0.5, y: 0.5, scale: 2.6 }; return byId(filmCredits(film, details, { focus }).timeline, 'credit-open-1'); };
  const wide = { x: 0.45, width: 1536, height: 1024 }, feet = (y) => 0.5 + (y - 0.5) * (1024 * (1080 / 1536) / 1920) * 2.6;
  const below = phone({ ...wide, people: [[0.4, 0.2, 0.5, 0.6]], face_boxes: [] });
  assert.ok(below.transform.y > 0.7 && below.size < tall.size, 'lower and a little smaller'); assert.ok(below.size >= tall.size * 0.88); assert.equal(below.text.split('\n\n').length, 3, 'two makers clear of them, not three across them');
  assert.ok(feet(0.6) < below.transform.y - 0.05);
  assert.equal(phone({ ...wide, people: [[0.4, 0.2, 0.5, 0.7]], face_boxes: [] }).size, tall.size, 'with hardly any room under them it stays large enough to read');
  const face = phone({ ...wide, people: [[0, 0, 1, 1]], face_boxes: [[0.3, 0.2, 0.7, 0.72]] });
  assert.ok(face.transform.y >= 0.7 && face.size === tall.size, 'a face that fills the frame: full size, as low as it may');
  // A title already there says the name: the makers follow it one at a time.
  const own = [{ id: 'mine', kind: 'text', items: [{ ...old('my-title', 5.6, 2, 'பாடல்') }] }];
  assert.equal(byId(placeCredits(song(own), 'opening', details), 'credit-open-1').text, 'Lyrics\nபட்டுக்கோட்டை கல்யாணசுந்தரம்');
});

test('a name without a role is a name, not the film’s title', () => {
  const timeline = placeCredits(song(), 'opening', { ...details, title: '', roles: [{ label: '', name: 'கவின்' }] });
  assert.equal(byId(timeline, 'credit-open-1').color, '#f5efe6');
});

test('the credits of a wide video turned tall: the same words and times, at a tall film’s size and place', () => {
  const three = { ...details, roles: details.roles.map((role, n) => ({ ...role, picture: 7 + n })) };
  const all = new Map([7, 8, 9].map((id) => [id, { media_id: id * 10, width: 960, height: 960 }]));
  const wide = addPeople(filmCredits(song(), details).timeline, three, all, [30, 36], 'credit-people-x'), from = wide.format, tallFormat = { width: 1080, height: 1920, fps: 30 };
  const opened = byId(wide, 'credit-open-1');
  opened.text = `${opened.text}!`; opened.color = '#ffffff';  // Changed by hand.
  const ends = byId(wide, 'credit-end-names'); ends.size = Math.round(ends.size * 1.3);
  const tall = turnCredits({ ...wide, format: tallFormat }, from, null);
  const again = byId(tall, 'credit-open-1'), template = byId(addPeople(filmCredits(song([], tallFormat), details).timeline, three, all, [30, 36], 'credit-people-x'), 'credit-people-x-picture-2');
  assert.deepEqual([again.text, again.color, again.start, again.length, again.transform.x], [opened.text, '#ffffff', opened.start, opened.length, 0.5]);
  assert.ok(again.size > opened.size && again.transform.y >= 0.6);
  const plain = byId(turnCredits({ ...filmCredits(song(), details).timeline, format: tallFormat }, from, null), 'credit-end-names');
  assert.ok(Math.abs(byId(tall, 'credit-end-names').size / plain.size - 1.3) < 0.05, 'made larger by hand, larger still');
  assert.deepEqual([byId(tall, 'credit-people-x-picture-2').transform.x, byId(tall, 'credit-people-x-picture-2').transform.y], [template.transform.x, template.transform.y]);
  assert.ok(Math.abs(byId(tall, 'credit-people-x-picture-2').transform.scale - template.transform.scale) < 0.002);
  const ys = [1, 2, 3].map((n) => byId(tall, `credit-people-x-name-${n}`).transform.y);
  assert.ok(ys[0] < ys[1] && ys[1] < ys[2]);
  const count = (timeline) => timeline.layers.flatMap((layer) => layer.items).length;
  assert.equal(count(tall), count(wide), 'nothing lost, nothing added');
  const rolling = filmCredits(song(), details, { rolling: true }).timeline, rolled = turnCredits({ ...rolling, format: tallFormat }, from, null);
  const words = (timeline) => timeline.layers.flatMap((layer) => layer.items).filter((item) => item.id.startsWith('credit-roll-')).map((item) => item.text).join('\n\n');
  assert.equal(words(rolled), words(rolling));
});

test('a tall video stacks people and keeps every block inside the frame', () => {
  const three = { ...details, roles: details.roles.map((role, n) => ({ ...role, picture: 7 + n })) };
  const all = new Map([7, 8, 9].map((id) => [id, { media_id: id * 10, width: 960, height: 960 }]));
  const timeline = addPeople(song([], { width: 1080, height: 1920, fps: 30 }), three, all, [30, 36], 'credit-people-x');
  const ys = [1, 2, 3].map((n) => byId(timeline, `credit-people-x-picture-${n}`).transform.y);
  assert.ok(ys[0] < ys[1] && ys[1] < ys[2] && ys[0] > 0.08 && ys[2] < 0.92);
  const poster = addPoster(song(), details, { media_id: 5, width: 1000, height: 3000 }, [30, 36], 'credit-poster-x');
  assert.ok(byId(poster, 'credit-poster-x-picture').transform.scale <= 0.68);
});

test('credits are read back from the new, the old and the signature styles', () => {
  const back = readCredits(filmCredits(song(), details).timeline);
  assert.deepEqual(back.roles.map(({ label, name }) => [label, name]), details.roles.map(({ label, name }) => [label, name]));
  assert.deepEqual([back.title, back.rights], [details.title, '℗ 2026 கவின்தமிழ்']);
  const before = readCredits(song([{ id: 'credits-end-1', kind: 'text', items: [old('credit-end-title', 80, 9, 'பாடல்')] }, { id: 'credits-end-2', kind: 'text', items: [old('credit-end-1', 80, 9, 'Suno', 'இசை · MUSIC')] },
    { id: 'credits-end-3', kind: 'text', items: [old('credit-end-rights', 80, 9, '℗', '2026 X')] }]));
  assert.deepEqual(before, { title: 'பாடல்', roles: [{ label: 'MUSIC', name: 'Suno' }], rights: '℗ 2026 X' });
  assert.equal(readCredits(song()), null);
});

test('credits are not lyrics', () => {
  assert.equal(lyricLines(filmCredits(song(), details).timeline).length, 4);
});
