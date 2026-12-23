"""Lyric lines stand clear of people, and are large enough on a tall video."""
import copy
import unittest

from kanaa_mcp import clear_words

WIDE, TALL = {'width': 1920, 'height': 1080, 'fps': 30}, {'width': 1080, 'height': 1920, 'fps': 30}


def drawn(line, fmt):
    """Stands in for libass: letters a fixed share of their size wide, in rows round the lower middle."""
    rows = line['text'].split('\n')
    wide, tall = max(map(len, rows)) * line['size'] * 0.0007, len(rows) * line['size'] * 0.0015
    return (0.5 - wide / 2, 0.8 - tall / 2, 0.5 + wide / 2, 0.8 + tall / 2)


def film(fmt, text='one two three', **move):
    rest = {'x': 0.72, 'y': 0.32, 'scale': 0.68, 'opacity': 1, 'rotation': 0, **move}
    return {'format': fmt, 'layers': [{'kind': 'video', 'items': [{'id': 'brand-intro', 'media_id': 9, 'start': 0, 'in': 0, 'out': 5}, {'id': 'lyric-scene-1', 'media_id': 1, 'start': 5, 'in': 0.6, 'out': 20.6}]},
                                      {'kind': 'text', 'items': [{'id': 'lyric-line-1', 'start': 6, 'length': 4, 'text': text, 'size': 44, 'transform': rest}, {'id': 'mine', 'start': 6, 'length': 4, 'text': 'x', 'size': 44}]}]}


def people(*boxes, faces=()):
    return lambda media, at: {'people': [list(box) for box in boxes], 'face_boxes': [list(box) for box in faces], 'width': 1920, 'height': 1080}


def on(timeline):
    line, fmt = timeline['layers'][1]['items'][0], timeline['format']
    box, move = drawn(line, fmt), line['transform']
    at = [move[name] + ((box[n] + box[n + 2]) / 2 - 0.5) * move['scale'] for n, name in enumerate('xy')]
    half = [(box[2] - box[0]) / 2 * move['scale'], (box[3] - box[1]) / 2 * move['scale']]
    return at[0] - half[0], at[1] - half[1], at[0] + half[0], at[1] + half[1]


class Clear(unittest.TestCase):
    def test_a_line_with_nobody_behind_it_stays_and_one_over_a_person_goes_clear(self):
        timeline = film(WIDE); before = copy.deepcopy(timeline)
        self.assertEqual(clear_words.place(timeline, people((0.0, 0.2, 0.3, 1.0)), measure=drawn), 0)
        self.assertEqual(timeline, before)
        man = (0.6, 0.2, 0.85, 1.0)
        self.assertEqual(clear_words.place(timeline, people(man), measure=drawn), 1)
        words = on(timeline)
        self.assertTrue(words[2] <= man[0] or words[0] >= man[2] or words[3] <= man[1], words)
        self.assertEqual(timeline['layers'][1]['items'][1], before['layers'][1]['items'][1], 'only lyric lines move')

    def test_when_people_fill_the_picture_the_face_stays_uncovered(self):
        face = (0.55, 0.3, 0.9, 0.7)
        timeline = film(WIDE)
        clear_words.place(timeline, people((0, 0, 1, 1), faces=[face]), measure=drawn)
        words = on(timeline)
        self.assertTrue(words[2] <= face[0] or words[1] >= face[3] or words[3] <= face[1], words)

    def test_a_gliding_line_still_starts_where_it_did(self):
        glide = {'x': [{'t': 0, 'v': 0.5}, {'t': 0.5, 'v': 0.72}], 'y': [{'t': 0, 'v': 0.5}, {'t': 0.5, 'v': 0.32}]}
        timeline = film(WIDE, keyframes=glide)
        clear_words.place(timeline, people((0.6, 0.2, 0.85, 1.0)), measure=drawn)
        move = timeline['layers'][1]['items'][0]['transform']
        self.assertEqual((move['keyframes']['x'][0]['v'], move['keyframes']['x'][1]['v']), (0.5, move['x']))
        self.assertNotEqual(move['x'], 0.72)

    def test_no_answer_leaves_the_line_and_a_made_video_falls_back_to_its_photo(self):
        timeline = film(WIDE); before = copy.deepcopy(timeline)
        clear_words.place(timeline, lambda media, at: None, measure=drawn)
        self.assertEqual(timeline, before)
        timeline['layers'][0]['items'][1]['living'] = {'original_media_id': 3}
        found = people((0.6, 0.2, 0.85, 1.0))
        self.assertEqual(clear_words.place(timeline, lambda media, at: found(media, at) if media == 3 else None, measure=drawn), 1)

    def test_people_are_looked_for_where_the_shot_shows_them(self):
        clip = {'transform': {'x': 0.5, 'y': 0.5, 'scale': 1, 'keyframes': {'scale': [{'t': 0, 'v': 1}, {'t': 4, 'v': 3}]}}}
        self.assertEqual([round(v, 3) for v in clear_words.on_frame((0.4, 0.4, 0.6, 0.6), clip, 2, (1920, 1080), WIDE)], [0.3, 0.3, 0.7, 0.7])
        # A wide picture filling a tall frame: its sides are off the frame.
        full = {'transform': {'x': 0.5, 'y': 0.5, 'scale': 256 / 81}}
        self.assertIsNone(clear_words.on_frame((0.0, 0.0, 0.2, 1.0), full, 0, (1920, 1080), TALL))

    def test_lines_of_a_tall_video_are_larger_and_stay_above_the_buttons(self):
        timeline = film(TALL, 'a few words that would be wide on a phone')
        clear_words.place(timeline, people(), measure=drawn)
        line = timeline['layers'][1]['items'][0]
        self.assertGreater(line['size'] * line['transform']['scale'], 44 * 0.68 * 1.5)
        self.assertIn('\n', line['text'])
        self.assertEqual(line['text'].split(), 'a few words that would be wide on a phone'.split())
        words = on(timeline)
        self.assertTrue(words[0] >= 0.04 and words[2] <= 0.96 and words[3] <= 0.8, words)

    def test_the_measure_is_what_is_drawn(self):
        from app.services import ass_masks
        if not ass_masks.available():
            self.skipTest('libass is not here')
        line = {'id': 'lyric-line-1', 'start': 0, 'length': 2, 'text': 'வெண்ணிலவே', 'size': 40, 'position': 'center', 'align': 'center', 'font': 'Arima', 'tamil_font': 'Arima', 'transform': {'x': 0.1}, 'karaoke': None}
        box, larger = clear_words.ink(line, WIDE), clear_words.ink({**line, 'size': 80}, WIDE)
        self.assertAlmostEqual((box[0] + box[2]) / 2, 0.5, delta=0.02)
        self.assertAlmostEqual((larger[2] - larger[0]) / (box[2] - box[0]), 2, delta=0.1)


if __name__ == '__main__':
    unittest.main()
