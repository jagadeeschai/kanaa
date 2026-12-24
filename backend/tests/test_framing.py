"""A tall video shows the people of a wide picture, not its middle."""
import copy
import time
import unittest

from kanaa_mcp import framing

TALL = {'width': 1080, 'height': 1920, 'fps': 30}
FILL = (1920 / 1024) / (1080 / 1536)  # A 3:2 picture enlarged to a tall frame's height.
WINDOW = 1080 / 1920 / 1.5


def film(*clips, fmt=TALL):
    return {'format': fmt, 'layers': [{'items': [{'id': name, 'media_id': 1, 'start': 0, 'in': 0, 'out': 5, 'transform': {'x': 0.5, 'y': 0.5, 'scale': zoom * FILL, 'opacity': 1, 'rotation': 0, **more}} for name, zoom, more in clips]}]}


def shown(clip, zoom=1.0):
    """The part of the picture on the frame, left to right."""
    across = 1 / WINDOW * zoom
    middle = 0.5 - (clip['transform']['x'] - 0.5) / across
    return middle - 0.5 / across, middle + 0.5 / across


def run(timeline, people, faces=()):
    return framing.frame_people(timeline, {1: (1536, 1024)}, lambda media, at: {'people': [list(p) for p in people], 'face_boxes': [list(f) for f in faces]})


class Framing(unittest.TestCase):
    def test_a_person_at_the_side_comes_into_the_frame_with_the_view_ahead_of_them(self):
        timeline = film(('a', 1, {}))
        self.assertEqual(run(timeline, [(0.2, 0.2, 0.4, 1)]), 1)
        left, right = shown(timeline['layers'][0]['items'][0])
        self.assertTrue(left < 0.2 and right > 0.4)
        self.assertGreater(right - 0.4, 0.2 - left, 'no farther than it must go: the space stays on their right')

    def test_a_picture_at_its_edge_never_shows_its_side(self):
        timeline = film(('a', 1, {}))
        run(timeline, [(0.0, 0.2, 0.1, 1)])
        self.assertGreaterEqual(shown(timeline['layers'][0]['items'][0])[0], 0)

    def test_people_too_far_apart_take_turns_and_two_near_ones_share(self):
        timeline = film(*((f'lyric-scene-1{more}', 1, {}) for more in ('', '-2', '-3')))
        man, woman = (0.23, 0.2, 0.43, 1), (0.71, 0.2, 0.82, 0.6)
        run(timeline, [man, woman])
        first, _, second = (shown(clip) for clip in timeline['layers'][0]['items'])
        self.assertTrue(first[0] <= man[0] and first[1] >= man[2] and second[0] <= woman[0] and second[1] >= woman[2])
        timeline = film(('a', 1, {}))
        run(timeline, [(0.28, 0.2, 0.54, 1), (0.5, 0.2, 0.68, 1)], [(0.39, 0.2, 0.44, 0.3), (0.53, 0.2, 0.58, 0.3)])
        left, right = shown(timeline['layers'][0]['items'][0])
        self.assertTrue(left < 0.39 and right > 0.58, 'both faces')

    def test_a_close_shot_is_of_a_face_and_a_pan_keeps_its_travel(self):
        pan = {'x': 0.3, 'keyframes': {'x': [{'t': 0, 'v': 0.28}, {'t': 5, 'v': 0.32}]}}
        timeline = film(('a', 1.8, pan))
        run(timeline, [(0.5, 0.1, 0.8, 1)], [(0.7, 0.2, 0.74, 0.3)])
        clip = timeline['layers'][0]['items'][0]
        left, right = shown(clip, 1.8)
        self.assertTrue(left < 0.69 and right > 0.75, (left, right))
        keys = clip['transform']['keyframes']['x']
        self.assertAlmostEqual(keys[1]['v'] - keys[0]['v'], 0.04, places=3)

    def test_a_living_shot_is_framed_through_its_whole_length(self):
        timeline = film(('a', 1, {}))
        timeline['layers'][0]['items'][0]['living'] = {'original_media_id': 7}
        man, woman = [0.2, 0.2, 0.32, 1], [0.6, 0.2, 0.7, 1]

        def people_in(media, at):
            if media == 7:
                return {'people': [man, woman], 'face_boxes': []}
            if at > 4:
                return {'people': [woman], 'face_boxes': []}  # The man is missed here: the shot must not go to her.
            return {'people': [[man[0] - 0.02 * at, 0.2, man[2] - 0.02 * at, 1], woman], 'face_boxes': []}  # The camera carries him to the left.
        framing.frame_people(timeline, {1: (1536, 1024)}, people_in)
        left, right = shown(timeline['layers'][0]['items'][0])
        self.assertTrue(left < 0.15 and right > 0.32, (left, right))

    def test_a_wide_video_and_a_picture_with_nobody_stay_as_they_are(self):
        for fmt, people in (({'width': 1920, 'height': 1080, 'fps': 30}, [(0.0, 0.2, 0.2, 1)]), (TALL, [])):
            timeline = film(('a', 1, {}), fmt=fmt)
            if fmt is not TALL:
                timeline['layers'][0]['items'][0]['transform']['scale'] = 1.19
            before = copy.deepcopy(timeline)
            self.assertEqual(run(timeline, people), 0)
            self.assertEqual(timeline, before)


class Looking(unittest.TestCase):
    def test_each_moment_is_asked_once_and_counted_and_stopping_leaves_the_rest(self):
        asked, heard = [], []
        answers = framing.look_all({(1, 0.0), (1, 2.5), (2, 0.0)}, lambda media, at: asked.append((media, at)) or {'at': at}, lambda number, total: heard.append((number, total)))
        self.assertEqual((sorted(asked), heard), ([(1, 0.0), (1, 2.5), (2, 0.0)], [(1, 3), (2, 3), (3, 3)]))
        self.assertEqual(answers[1, 2.5], {'at': 2.5})
        asked.clear()

        def stop(number, total):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            framing.look_all({(n, 0.0) for n in range(200)}, lambda media, at: time.sleep(0.005) or asked.append(media), stop)
        self.assertLess(len(asked), 30)


if __name__ == '__main__':
    unittest.main()
