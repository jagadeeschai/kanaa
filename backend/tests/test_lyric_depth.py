"""Cinematic depth: which lyrics come from behind somebody, where they rest, and that no letter ever ends up hidden."""
import copy
import unittest

import numpy as np

from app.services import lyric_depth
from app.services.timeline_schema import Timeline

FMT = {'width': 1920, 'height': 1080, 'fps': 30}
MAN = (0.05, 0.2, 0.35, 1.0)
WIDE, TALL = 0.4, 0.16  # The letters' box at scale 1, round the frame's middle.


def measure(line, fmt):
    y = {'top': 0.15, 'center': 0.5, 'bottom': 0.85}[line['position']]
    return (0.5 - WIDE / 2, y - TALL / 2, 0.5 + WIDE / 2, y + TALL / 2)


def ink(line, fmt, size):
    found = np.zeros(size[::-1], np.float32)
    box = measure(line, fmt)
    found[int(box[1] * size[1]):int(box[3] * size[1]), int(box[0] * size[0]):int(box[2] * size[0])] = 1
    return found


def cover(box=MAN):
    def at(clip, seconds):
        mask = np.zeros((180, 320), np.float32)
        mask[int(box[1] * 180):int(box[3] * 180), int(box[0] * 320):int(box[2] * 320)] = 1
        return mask
    return at


def seen(*boxes):
    return lambda media, at: {'people': [list(box) for box in boxes], 'face_boxes': [], 'width': 1920, 'height': 1080}


def line(number, start, length=3, **more):
    return {'id': f'l{number}', 'start': start, 'length': length, 'text': 'வா வா', 'size': 44, 'position': 'center', 'transform': {'x': 0.68, 'y': 0.4, 'scale': 1}, **more}


def clip(name, start, length=10, **more):
    return {'id': name, 'media_id': 1, 'start': start, 'in': 0, 'out': length, 'speed': 1, 'transform': {'x': 0.5, 'y': 0.5, 'scale': 1}, **more}


def film(lines, clips=None):
    return {'format': FMT, 'layers': [{'kind': 'video', 'items': clips or [clip('a', 0, 30)]}, {'kind': 'text', 'items': lines}]}


def plan(timeline, people=seen(MAN), covers=None):
    ids = [item['id'] for item in timeline['layers'][-1]['items']]
    return lyric_depth.plan(timeline, ids, people, covers or cover(), ink, measure=measure)


class Ways(unittest.TestCase):
    def test_lines_take_turns_and_the_video_itself_is_not_touched(self):
        timeline = film([line(n, n * 4) for n in range(4)]); before = copy.deepcopy(timeline)
        self.assertEqual([found['way'] for found in plan(timeline)], ['behind', 'front', 'behind', 'front'])
        self.assertEqual(timeline, before)

    def test_without_anybody_every_line_comes_from_the_front(self):
        self.assertEqual({found['way'] for found in plan(film([line(n, n * 4) for n in range(3)]), people=seen())}, {'front'})
        # Seen, but not cut out: there would be nothing in front of the words.
        self.assertEqual(plan(film([line(1, 1)]), covers=lambda clip, at: np.zeros((180, 320), np.float32))[0]['way'], 'front')
        self.assertEqual(plan(film([line(1, 1)]), covers=lambda clip, at: None)[0]['way'], 'front')
        self.assertEqual(plan(film([line(1, 1)]), people=seen((0.1, 0.5, 0.12, 0.58)))[0]['way'], 'front')  # Too small.

    def test_a_line_over_a_change_of_picture_comes_from_the_front(self):
        clips = [clip('a', 0), clip('b', 10)]
        self.assertEqual(plan(film([line(1, 8.5)], clips))[0]['way'], 'front')
        self.assertEqual(plan(film([line(1, 7.4)], clips))[0]['way'], 'behind')  # Out as the picture goes.
        self.assertEqual(plan(film([line(1, 7.4)], clips))[0]['until'], 10)

    def test_a_flight_into_the_next_picture_and_one_still_arriving_have_nobody_in_front(self):
        flown = [clip('a', 0, living={'original_media_id': 2, 'fly': {'media_id': 3}}), clip('b', 10)]
        self.assertEqual(plan(film([line(1, 6)], flown))[0]['way'], 'front')
        self.assertEqual(plan(film([line(1, 5.2)], flown))[0]['way'], 'behind')
        arriving = [clip('a', 0, transition_in={'kind': 'crossfade', 'duration': 1})]
        self.assertEqual(plan(film([line(1, 0.2)], arriving))[0]['way'], 'front')
        found = plan(film([line(1, 0.6)], arriving))[0]  # Nearly here: they fade in with their picture.
        self.assertEqual((found['way'], found['joins']), ('behind', 0.4))
        self.assertIsNone(plan(film([line(1, 1.2)], arriving))[0]['joins'])

    def test_a_blur_layer_under_the_main_track_does_not_matter(self):
        timeline = film([line(1, 1)]); timeline['layers'].insert(0, {'kind': 'blur', 'items': []})
        self.assertEqual(plan(timeline)[0]['way'], 'behind')


class Rest(unittest.TestCase):
    def hidden(self, timeline, found, box=MAN):
        item = {**timeline['layers'][-1]['items'][0], 'position': 'center', 'transform': {'x': found['x'], 'y': found['y']}}
        mask = lyric_depth.on_the_frame(cover(box)(None, 0), clip('a', 0), 0, FMT, lyric_depth.SEEN)
        return lyric_depth.hidden(ink(item, FMT, lyric_depth.SEEN), item, found['x'], found['scale'] * lyric_depth.GROWS, mask)

    def test_its_edge_is_just_tucked_behind_them(self):
        timeline = film([line(1, 1, transform={'x': 0.6, 'y': 0.4, 'scale': 1})])
        found = plan(timeline)[0]
        self.assertLess(found['x'], 0.6)
        self.assertAlmostEqual(found['from_x'], 0.2, places=2)
        self.assertTrue(0 < self.hidden(timeline, found) <= lyric_depth.MOST_HIDDEN + 0.002, self.hidden(timeline, found))

    def test_a_line_written_over_somebody_is_moved_until_it_can_be_read(self):
        timeline = film([line(1, 1, transform={'x': 0.35, 'y': 0.5, 'scale': 1})])
        found = plan(timeline)[0]
        self.assertEqual(found['way'], 'behind')
        self.assertLessEqual(self.hidden(timeline, found), lyric_depth.MOST_HIDDEN + 0.002)

    def test_somebody_who_fills_the_frame_leaves_no_room_behind_them(self):
        all_over = (0.0, 0.0, 1.0, 1.0)
        self.assertEqual(plan(film([line(1, 1)]), people=seen(all_over), covers=cover(all_over))[0]['way'], 'front')

    def test_a_line_at_the_bottom_keeps_its_height_when_it_is_placed_from_the_middle(self):
        found = plan(film([line(1, 1, position='bottom', transform={'x': 0.6, 'y': 0.4, 'scale': 0.5})]), people=seen())[0]
        self.assertAlmostEqual(found['y'], 0.4 + 0.35 * 0.5, places=3)

    def test_the_picture_moved_on_the_frame_moves_the_person_too(self):
        mask = cover()(None, 0)
        moved = lyric_depth.on_the_frame(mask, {'transform': {'x': 0.7, 'y': 0.5, 'scale': 1}}, 0, FMT, lyric_depth.SEEN)
        across = np.nonzero(moved.max(axis=0) > 0.5)[0] / lyric_depth.SEEN[0]
        self.assertAlmostEqual(across.min(), 0.25, places=1)
        self.assertAlmostEqual(across.max(), 0.55, places=1)


class Times(unittest.TestCase):
    def test_a_line_has_arrived_as_its_first_word_is_sung(self):
        self.assertEqual(lyric_depth.arrival(line(1, 0)), lyric_depth.QUICKEST)
        self.assertEqual(lyric_depth.arrival(line(1, 0, karaoke={'words': [0.45, 1]})), 0.5)
        self.assertEqual(lyric_depth.arrival(line(1, 0, karaoke={'words': [2, 3]})), lyric_depth.SLOWEST)
        self.assertEqual(lyric_depth.arrival(line(1, 0, length=0.8)), 0.2)

    def test_what_it_was_before_is_kept_with_the_video(self):
        item = {**line(1, 0), 'color': '#ffffff', 'style': 'plain', 'lyric_depth': {'way': 'behind', 'before': {'transform': {'x': 0.7, 'y': 0.3, 'scale': 1}, 'enter': {'preset': 'fade', 'duration': 0.4}, 'exit': None, 'position': 'bottom', 'own': ['mine:enter']}}}
        kept = Timeline.model_validate({'version': 2, 'format': FMT, 'layers': [{'id': 'm', 'kind': 'video', 'items': []}, {'id': 't', 'kind': 'text', 'items': [item]}]})
        self.assertEqual(kept.model_dump(mode='json', by_alias=True)['layers'][1]['items'][0]['lyric_depth']['before']['own'], ['mine:enter'])


if __name__ == '__main__':
    unittest.main()
