import unittest

import numpy as np

from app.services.project_check import check
from app.services.timeline_schema import Timeline


def title(id, text, start=1, length=4, **more):
    return {'id': id, 'start': start, 'length': length, 'text': text, 'style': 'plain', 'position': 'center',
            'color': '#ffffff', 'size': 48, **more}


def timeline(texts=(), clips=None, captions=None):
    layers = [{'id': 'main', 'kind': 'video', 'items': clips if clips is not None else [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 6}]},
              *[{'id': f'tx{n}', 'kind': 'text', 'items': [text]} for n, text in enumerate(texts)]]
    if captions:
        layers.append({'id': 'cap', 'kind': 'captions', 'items': captions})
    return Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': layers})


def kinds(result):
    return [issue['kind'] for issue in result['issues']]


class ProjectCheck(unittest.TestCase):
    def test_a_tidy_video_has_nothing_to_report(self):
        self.assertEqual(kinds(check(timeline([title('a', 'Hello')]), lambda t: np.zeros((90, 160, 3), np.uint8), lambda m: False)), [])

    def test_a_black_gap_between_clips(self):
        found = check(timeline(clips=[{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2},
                                      {'id': 'b', 'media_id': 1, 'start': 3, 'in': 0, 'out': 2}]))
        self.assertEqual(kinds(found), ['gap'])
        self.assertEqual((found['issues'][0]['start'], found['issues'][0]['end']), (2, 3))

    def test_words_off_the_top_are_found_with_their_side(self):
        found = check(timeline([title('a', 'A long line of words', size=60, transform={'y': .02})]))
        issue = found['issues'][0]
        self.assertEqual((issue['kind'], issue['item_id']), ('off-frame', 'a'))
        self.assertIn('top', issue['message'])

    def test_two_titles_in_one_place_cover_each_other(self):
        found = check(timeline([title('a', 'First words here'), title('b', 'Second words here', start=2)]))
        self.assertEqual(kinds(found), ['covers'])
        self.assertEqual(found['issues'][0]['start'], 2)

    def test_titles_whose_letters_touch_are_found(self):
        stacked = [title('a', 'Upper line', transform={'y': .45}), title('b', 'Lower line', start=1, transform={'y': .55})]
        self.assertEqual(kinds(check(timeline(stacked))), ['covers'])

    def test_titles_apart_or_at_other_times_do_not(self):
        apart = [title('a', 'Top', transform={'y': .25}), title('b', 'Bottom', start=2, transform={'y': .75})]
        later = [title('a', 'First', length=2), title('b', 'Second', start=3, length=2)]
        self.assertEqual(kinds(check(timeline(apart))), [])
        self.assertEqual(kinds(check(timeline(later))), [])

    def test_tiny_words_are_small_for_a_phone(self):
        self.assertEqual(kinds(check(timeline([title('a', 'Tiny', size=8)]))), ['small'])

    def test_white_words_on_a_white_picture_are_hard_to_read(self):
        white = lambda t: np.full((90, 160, 3), 245, np.uint8)
        self.assertEqual(kinds(check(timeline([title('a', 'Hello')]), white)), ['contrast'])
        dark = title('a', 'Hello', color='#1f2937')
        self.assertEqual(kinds(check(timeline([dark]), white)), [])

    def test_a_title_where_the_captions_show(self):
        low = title('a', 'Low title', transform={'y': .92})
        captions = [{'id': 'k', 'start': 1, 'length': 2, 'words': [{'w': 'hello', 's': 0}]}]
        self.assertIn('captions', kinds(check(timeline([low], captions=captions))))

    def test_a_long_still_with_nothing_over_it(self):
        photo = [{'id': 'p', 'media_id': 2, 'start': 0, 'in': 0, 'out': 20}]
        found = check(timeline([title('a', 'Hello', start=12, length=3)], clips=photo), is_still=lambda m: m == 2)
        self.assertEqual(kinds(found), ['still'])
        self.assertEqual((found['issues'][0]['start'], found['issues'][0]['end']), (0, 12))


if __name__ == '__main__':
    unittest.main()
