"""A tall version of a wide lyric video: the same video, upright, with its people, words and changes."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.timeline_schema import Timeline
from kanaa_mcp import tall_version as tall

WIDE = {'width': 1920, 'height': 1080, 'fps': 30}
SIZES = {1: (1536, 1024), 2: (1920, 1080), 3: (400, 400), 4: (1920, 1080), 5: (1280, 720), 6: (1920, 1080), 7: (720, 1280), 8: (1536, 1024), 9: (1920, 1080)}


def drawn(line, fmt):
    """Stands in for libass: letters a fixed share of their size wide, their rows round the middle of the frame."""
    rows = line['text'].split('\n')
    wide, high = max(map(len, rows)) * line['size'] * 0.0009, len(rows) * line['size'] * 0.0016 * (fmt['width'] / fmt['height']) / (16 / 9)
    return 0.5 - wide / 2, 0.5 - high / 2, 0.5 + wide / 2, 0.5 + high / 2


def clip(id_, media, start=0.0, length=10.0, **more):
    move = {'x': 0.5, 'y': 0.5, 'scale': 1.0, **more.pop('move', {})}
    return {'id': id_, 'media_id': media, 'start': start, 'in': 0, 'out': length, 'transform': move, **more}


def title(id_, text, start=2.0, length=4.0, size=40, **more):
    return {'id': id_, 'text': text, 'start': start, 'length': length, 'size': size, 'transform': {'x': 0.5, 'y': 0.5, 'scale': 1.0, **more.pop('move', {})}, **more}


def film(main=None, words=None, *layers):
    return {'version': 2, 'format': dict(WIDE), 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': main or [clip('lyric-scene-1', 1)]}, *layers,
                                                          {'id': 'lyric-titles', 'kind': 'text', 'items': words or [title('lyric-line-1', 'one two three', move={'y': 0.8})]}]}


def on_layers(*items):
    """Each on a layer of its own, as the editor lays titles that show together."""
    return [{'id': f'words-{n}', 'kind': 'text', 'items': [item]} for n, item in enumerate(items)]


def people(*boxes, faces=(), size=(1536, 1024)):
    return lambda media, at: {'people': [list(box) for box in boxes], 'face_boxes': [list(box) for box in faces], 'width': size[0], 'height': size[1]}


def turn(timeline, seen=people(), **more):
    made, done = tall.turn(timeline, size_of=SIZES.get, people_in=seen, measure=drawn, **more)
    Timeline.model_validate(made)
    return made, done


def by_id(timeline, id_):
    return next(item for layer in timeline['layers'] for item in layer['items'] if item['id'] == id_)


def picture_on(item, size, fmt):
    """The edges of a clip's picture on the frame at its start."""
    share = [part * item['transform']['scale'] for part in tall.shares(size, fmt)]
    return item['transform']['x'] - share[0] / 2, item['transform']['y'] - share[1] / 2, item['transform']['x'] + share[0] / 2, item['transform']['y'] + share[1] / 2


def words_on(item, fmt, at=None):
    (x, y), (wide, high) = tall.middle_of(item, fmt, drawn)
    return x - wide / 2, y - high / 2, x + wide / 2, y + high / 2


class Pictures(unittest.TestCase):
    def test_the_wide_video_is_not_touched_and_the_tall_one_is_as_long_with_the_same_words(self):
        wide = film([clip('lyric-scene-1', 1), clip('lyric-scene-2', 2, 10)], [title('lyric-line-1', 'one two three', color='#ffcc00'), title('lyric-line-2', 'four…', 7)])
        before = copy.deepcopy(wide)
        made, done = turn(wide)
        self.assertEqual(wide, before)
        self.assertEqual((made['format']['width'], made['format']['height'], made['format']['fps']), (1080, 1920, 30))
        self.assertEqual([(item['id'], item['start'], item['out']) for item in made['layers'][0]['items']], [('lyric-scene-1', 0, 10), ('lyric-scene-2', 10, 10)])
        line = by_id(made, 'lyric-line-1')
        self.assertEqual((line['text'].split(), line['color'], line['start'], line['length']), (['one', 'two', 'three'], '#ffcc00', 2, 4))
        self.assertGreater(line['size'], 40)
        self.assertEqual(by_id(made, 'lyric-line-2')['text'], 'four...', 'the lyric font draws … as one dot')
        self.assertEqual((done['shots'], done['lines']), (2, 2))

    def test_every_picture_fills_the_frame_and_slides_to_the_people_on_it(self):
        made, done = turn(film(), people((0.75, 0.2, 0.95, 1.0)))
        left, top, right, bottom = picture_on(by_id(made, 'lyric-scene-1'), SIZES[1], made['format'])
        self.assertTrue(left <= 0.001 and top <= 0.001 and right >= 0.999 and bottom >= 0.999)
        self.assertGreaterEqual(left + 0.75 * (right - left), -0.01)
        self.assertLessEqual(left + 0.95 * (right - left), 1.01)
        self.assertEqual(done['framed'], 1)

    def test_a_zoom_is_as_strong_as_it_was(self):
        zoom = {'scale': [{'t': 0, 'v': 1.2, 'ease': 'linear'}, {'t': 10, 'v': 1.44, 'ease': 'linear'}]}
        keys = by_id(turn(film([clip('lyric-scene-1', 1, move={'scale': 1.2, 'keyframes': zoom})]))[0], 'lyric-scene-1')['transform']['keyframes']['scale']
        self.assertAlmostEqual(keys[1]['v'] / keys[0]['v'], 1.2, places=3)

    def test_an_older_living_picture_is_made_again_and_one_that_stays_rough_gets_a_plain_zoom(self):
        link = {'original_media_id': 1, 'move': 'orbit-left'}
        wide = film([clip('lyric-scene-1', 2, living=link), clip('lyric-scene-2', 4, 10, living={**link, 'original_media_id': 8})], None,
                    {'id': 'front', 'kind': 'video', 'items': [clip('front-1', 2, cutout='remove'), clip('front-2', 4, 10, cutout='remove')]})
        made, done = turn(wide, remake=lambda item: (6, True) if item['media_id'] == 2 else (8, False))
        self.assertEqual((done['remade'], done['plain']), (1, 1))
        self.assertEqual([by_id(made, name)['media_id'] for name in ('lyric-scene-1', 'front-1', 'lyric-scene-2', 'front-2')], [6, 6, 8, 8])
        plain = by_id(made, 'lyric-scene-2')
        self.assertIsNone(plain.get('living'))
        first, last = plain['transform']['keyframes']['scale']
        self.assertAlmostEqual(last['v'] / first['v'], tall.ZOOM, places=3)
        self.assertEqual(by_id(made, 'front-2')['transform'], plain['transform'])


    def test_a_flight_into_the_next_picture_is_made_again_for_how_both_now_lie(self):
        shot = {'move': 'push-in', 'strength': 1, 'dust': 0, 'mist': 0}
        fly = {'next': {'original_media_id': 8, **shot}, 'length': 11.2, 'at': 10, 'begin': 0, 'lasts': 2, 'place': [1, 0, 0], 'view': [0, 0, 1, 1]}
        wide = film([clip('lyric-scene-1', 2, living={'original_media_id': 1, **shot, 'fly': fly}), clip('lyric-scene-2', 4, 10, living={'original_media_id': 8, **shot})], None,
                    {'id': 'front', 'kind': 'video', 'items': [clip('front-1', 2, cutout='remove')]})
        asked = []
        made, _ = turn(wide, refly=lambda item: asked.append(item['living']['fly']) or 6)
        self.assertEqual([by_id(made, name)['media_id'] for name in ('lyric-scene-1', 'front-1', 'lyric-scene-2')], [6, 6, 4])
        view = asked[0]['view']
        self.assertLess(view[2] - view[0], 0.5, 'a tall frame shows a slice of the picture')
        self.assertEqual((view[1], view[3]), (0, 1))
        self.assertEqual(turn(wide)[0]['layers'][0]['items'][0]['living']['fly']['view'], [0, 0, 1, 1], 'what could not be made again stays')


class Over(unittest.TestCase):
    def test_a_copy_and_a_light_made_for_the_picture_stay_exactly_on_it(self):
        move = {'x': 0.47, 'y': 0.48, 'scale': 1.3}
        wide = film([clip('lyric-scene-1', 1, move=move)], None, {'id': 'front', 'kind': 'video', 'items': [clip('ground', 1, move=move)]},
                    {'id': 'lights', 'kind': 'video', 'blend': 'screen', 'items': [clip('moon', 8, move=move)]})
        made, _ = turn(wide, people((0.7, 0.2, 0.9, 1.0)), drawn=lambda media, still: (0.4, 0.4, 0.6, 0.6))
        for name in ('ground', 'moon'):
            self.assertEqual(by_id(made, name)['transform'], by_id(made, 'lyric-scene-1')['transform'], name)

    def test_words_drawn_as_a_picture_keep_every_letter(self):
        box = (0.13, 0.41, 0.87, 0.53)
        wide = film(None, None, {'id': 'end', 'kind': 'video', 'blend': 'screen', 'items': [clip('words', 9)]})
        item = by_id(turn(wide, drawn=lambda media, film: None if film else box)[0], 'words')
        left, _, right, _ = picture_on(item, SIZES[9], {'width': 1080, 'height': 1920})
        self.assertGreaterEqual(left + box[0] * (right - left), 0.02)
        self.assertLessEqual(left + box[2] * (right - left), 0.98)
        self.assertGreater((box[2] - box[0]) * (right - left), 0.85, 'as large as fits')

    def test_a_logo_keeps_its_size_and_its_corner(self):
        wide = film(None, None, {'id': 'brand', 'kind': 'video', 'items': [clip('brand-logo', 3, move={'x': 0.93, 'y': 0.9, 'scale': 0.12})]})
        made, _ = turn(wide)
        left, top, right, bottom = picture_on(by_id(made, 'brand-logo'), SIZES[3], made['format'])
        self.assertAlmostEqual((right - left) * 1080, 0.12 * 1080, delta=2)
        self.assertTrue(0.7 < left and right <= 1.0 and top > 0.8 and bottom <= 1.0)

    def test_lights_are_made_tall_and_pale_discs_never_cover_a_face(self):
        wide = film(None, None, {'id': 'lyric-light', 'kind': 'video', 'blend': 'screen', 'items': [clip('dust', 5, 0, 5), clip('discs', 2, 5, 5)]})
        effect = lambda media: {5: ('sparkles', 7), 2: ('bokeh', 7)}.get(media)
        made, done = turn(wide, people((0.3, 0.1, 0.6, 1.0), faces=[(0.4, 0.15, 0.5, 0.3)]), effect=effect)
        self.assertEqual(done['lights_out'], 1)
        self.assertEqual([item['id'] for layer in made['layers'] if layer['id'] == 'lyric-light' for item in layer['items']], ['dust'])
        self.assertEqual((by_id(made, 'dust')['media_id'], by_id(made, 'dust')['transform']['scale']), (7, 1))
        self.assertEqual(turn(wide, people(), effect=effect)[1]['lights_out'], 0)

    def test_a_blur_box_stays_on_the_same_spot_of_the_picture(self):
        wide = film([clip('lyric-scene-1', 2)], None, {'id': 'hide', 'kind': 'blur', 'items': [{'id': 'face', 'start': 1, 'length': 3, 'width': 0.1, 'height': 0.2, 'transform': {'x': 0.6, 'y': 0.4, 'scale': 1}}]})
        made, _ = turn(wide)
        box, under = by_id(made, 'face'), picture_on(by_id(made, 'lyric-scene-1'), SIZES[2], made['format'])
        self.assertAlmostEqual((box['transform']['x'] - under[0]) / (under[2] - under[0]), 0.6, places=2)
        self.assertAlmostEqual((box['transform']['y'] - under[1]) / (under[3] - under[1]), 0.4, places=2)
        self.assertAlmostEqual(box['width'] / (under[2] - under[0]), 0.1, places=2)


class Words(unittest.TestCase):
    def test_lyrics_go_clear_of_faces_wherever_a_hand_had_put_them(self):
        # Moved by hand in the editor: the place it rests at is its last key, not x and y.
        keys = {'x': [{'t': 0, 'v': 0.5, 'ease': 'linear'}, {'t': 0.5, 'v': 0.2, 'ease': 'linear'}], 'y': [{'t': 0, 'v': 0.5, 'ease': 'linear'}, {'t': 0.5, 'v': 0.3, 'ease': 'linear'}]}
        made, _ = turn(film(None, [title('lyric-line-1', 'one two three four', move={'x': 0.8, 'y': 0.8, 'keyframes': keys})]), people((0.4, 0.1, 0.6, 1.0), faces=[(0.42, 0.2, 0.58, 0.45)]))
        line, frame = by_id(made, 'lyric-line-1'), made['format']
        left, top, right, bottom = words_on(line, frame)
        self.assertTrue(left > 0.02 and right < 0.98 and top >= 0.08 and bottom <= 0.82, (left, top, right, bottom))
        under = picture_on(by_id(made, 'lyric-scene-1'), SIZES[1], frame)
        face = [under[n % 2] + part * (under[n % 2 + 2] - under[n % 2]) for n, part in enumerate((0.42, 0.2, 0.58, 0.45))]
        self.assertFalse(left < face[2] and right > face[0] and top < face[3] and bottom > face[1], 'over the face')
        self.assertEqual(line['transform']['keyframes']['x'][0]['v'], 0.5, 'it still glides in from where it did')

    def test_titles_on_screen_together_grow_and_never_touch(self):
        rows = [title(f'mine-{n}', 'a name here', move={'y': 0.3 + 0.13 * n}) for n in range(4)]
        made, _ = turn(film(None, [title('lyric-line-1', 'one', 8, 1)], *on_layers(*rows)))
        boxes = [words_on(by_id(made, f'mine-{n}'), made['format']) for n in range(4)]
        for one, two in zip(boxes, boxes[1:]):
            self.assertLess(one[3], two[1])
        self.assertTrue(all(box[0] >= 0 and box[2] <= 1 for box in boxes))

    def test_a_running_line_stays_on_its_row_under_the_lyrics(self):
        keys = {'x': [{'t': 0, 'v': 1.25, 'ease': 'linear'}, {'t': 9, 'v': -0.25, 'ease': 'linear'}]}
        made, _ = turn(film(None, [title('lyric-line-1', 'one')], *on_layers(title('credit-ticker-1', 'a long line of names', 0, 9, 20, move={'y': 0.94, 'keyframes': keys}))))
        ticker = by_id(made, 'credit-ticker-1')
        self.assertEqual((ticker['size'], ticker['text'], ticker['transform']['y']), (20, 'a long line of names', 0.87))
        self.assertEqual([key['v'] for key in ticker['transform']['keyframes']['x']], [1.25, -0.25])

    def test_words_hidden_behind_people_come_in_front_and_those_that_can_be_read_stay(self):
        front, crowd = {'id': 'front', 'kind': 'video', 'items': [clip('front-1', 1, 0, 7, cutout='remove')]}, people((0.02, 0.05, 0.98, 1.0), faces=[(0.4, 0.05, 0.6, 0.2)])

        def order(words, others, seen):
            """The words of each layer, from the back; the person is '|'."""
            wide = film(None, words, *others)
            wide['layers'].append(copy.deepcopy(front))
            made, _ = turn(wide, seen)
            return [(layer['id'], '|' if layer['id'] == 'front' else ' '.join(item['id'] for item in layer['items'])) for layer in made['layers'][1:]]
        block, late = title('names', '\n'.join(['a name of somebody'] * 7), size=50), title('lyric-line-1', 'one', 8, 1.5)
        self.assertEqual(order([late], on_layers(block), crowd), [('lyric-titles', 'lyric-line-1'), ('front', '|'), ('words-0-clear', 'names')])
        self.assertEqual(order([late], on_layers(title('names', 'a name')), people((0.4, 0.5, 0.6, 1.0))), [('words-0', 'names'), ('lyric-titles', 'lyric-line-1'), ('front', '|')])
        # A lyric goes to the second lyric layer.
        self.assertEqual(order([title('lyric-line-1', 'one')], [], crowd), [('front', '|'), ('lyrics-answer', 'lyric-line-1')])

    def test_a_title_that_kept_clear_goes_back_to_where_a_hand_put_it(self):
        kept = {'x': 0.5, 'y': 0.5, 'gap': 'close'}
        item = {'transform': {'x': 0.9, 'y': 0.2, 'scale': 1, 'keyframes': {'x': [{'t': 0, 'v': 0.9}]}}, 'keep_clear': kept}
        self.assertFalse(tall.settle(item))
        self.assertEqual((item['transform']['x'], item['transform']['y'], item['transform']['keyframes'].get('x'), item.get('keep_clear')), (0.5, 0.5, None, None))


class Cards(unittest.TestCase):
    def test_a_signature_card_is_laid_out_tall_wherever_it_was_put(self):
        words = [title('lyric-line-1', 'one', 8), title('song', 'the name\nby somebody', 1, 4, move={'x': 0.67})]
        made, done = turn(film([clip('pasted', 6, 0, 6), clip('lyric-scene-1', 1, 6)], words), card=lambda media: media == 6)
        self.assertEqual(done['kept_whole'], 0)
        portrait, paper = by_id(made, 'pasted-portrait'), by_id(made, 'pasted')
        left, top, right, bottom = picture_on(paper, SIZES[6], made['format'])
        self.assertTrue(left <= 0 and top <= 0 and right >= 1 and bottom >= 1, 'the paper fills the frame')
        left, top, right, bottom = picture_on(portrait, SIZES[6], made['format'])
        self.assertAlmostEqual(left + tall.PORTRAIT[0] * (right - left), 0.5, places=2)
        self.assertGreater(words_on(by_id(made, 'song'), made['format'])[1], tall.PORTRAIT_ENDS)

    def test_an_intro_is_made_tall_or_kept_whole_with_soft_edges(self):
        wide = film([clip('brand-intro', 9, 0, 5), clip('lyric-scene-1', 1, 5)])
        self.assertEqual(by_id(turn(wide, intro=lambda item: 7)[0], 'brand-intro')['media_id'], 7)
        made, done = turn(wide, drawn=lambda media, film: (0.3, 0.2, 0.7, 0.8) if film else None)
        intro = by_id(made, 'brand-intro')
        self.assertEqual((intro['media_id'], done['kept_whole']), (9, 1))
        self.assertAlmostEqual(intro['transform']['scale'] * 0.4, tall.LETTERING, places=2)
        self.assertGreater(intro['shape_mask']['feather'], 0)


class Refused(unittest.TestCase):
    def test_what_cannot_be_turned_says_why(self):
        self.assertIsNone(tall.why_not(film()))
        self.assertIn('not wide', tall.why_not({**film(), 'format': {'width': 1080, 'height': 1920, 'fps': 30}}))
        plain = film(None, [title('mine', 'Hello')]); plain['layers'][-1]['id'] = 'titles'
        self.assertIn('lyric video', tall.why_not(plain))

    def test_a_second_tall_version_has_its_own_name(self):
        self.assertEqual(tall.tall_name('Song', set()), 'Song – Tall')
        self.assertEqual(tall.tall_name('Song', {'Song – Tall'}), 'Song – Tall 2')


class Drawn(unittest.TestCase):
    def test_the_part_with_letters_is_found_from_the_picture_itself(self):
        import cv2
        import numpy as np
        picture = np.zeros((100, 200, 4), np.uint8); picture[40:50, 20:180] = 255
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'words.png'
            cv2.imwrite(str(path), picture)
            self.assertEqual(tall.drawn_part(path, False), (0.1, 0.4, 0.9, 0.5))
            cv2.imwrite(str(path), picture[..., :3])
            self.assertIsNone(tall.drawn_part(path, False), 'an ordinary picture fills the frame')


class Route(unittest.TestCase):
    """The button's own request: a job that makes a new project and only reads this one."""
    def setUp(self):
        from app.api import tall_routes
        self.routes = tall_routes

    def ask(self, recipe, body=None, create=None, stopped=False):
        from types import SimpleNamespace
        jobs, notes = [], []
        with patch.object(self.routes, 'project_for', return_value={'id': 5, 'name': 'Song', 'recipe': json.dumps(recipe)}), \
             patch.object(self.routes, 'enqueue_render', side_effect=lambda kind, label, run, total: (jobs.append((kind, label, run)), 'job-1')[1]), \
             patch('app.services.release_service.remember'), \
             patch.object(self.routes, 'update_job', side_effect=lambda job, **what: notes.append(what)), \
             patch.object(self.routes.tall_version, 'create', side_effect=create or (lambda api, project, timeline, say: (say('Placing the words', 78), {'project_id': 9, 'name': 'Song – Tall', 'width': timeline['format']['width']})[1])):
            answer = self.routes.make_tall_version(5, SimpleNamespace(base_url='http://test/'), body)
            return answer, jobs, notes, jobs[0][2](threading.Event().is_set if not stopped else (lambda: True))

    def test_it_makes_a_new_project_in_a_lane_that_may_wait_for_other_work(self):
        from app.services.render_queue_service import lane_of
        answer, jobs, notes, result = self.ask(film())
        self.assertEqual((answer, jobs[0][:2]), ({'job_id': 'job-1'}, ('tall_version', 'Tall version: Song')))
        self.assertEqual((result['project_id'], result['progress'], notes), (9, 100, [{'phase': 'Placing the words', 'progress': 78}]))
        self.assertEqual(lane_of('tall_version'), 'build')

    def test_a_memory_gallery_is_hung_again_for_the_tall_frame(self):
        link, asked = {'photos': [3, 1, 2], 'words': 'நாம்', 'style': 'moon'}, []

        class Kanaa:
            fails = False

            def get(self, path):
                return {'id': 9, 'duration': 18.6, 'width': 1920, 'height': 1080, 'absolute_path': '/m/gallery-1.mp4', 'media_type': 'video'}

            def post(self, path, body):
                asked.append((path, body))
                if self.fails:
                    raise RuntimeError('No.')
                return {'job_id': 'j'}

            def wait(self, job, timeout=0):
                return {'result': {'media_id': 77}}

        wide = film(main=[clip('a', 9, 0, 18.6, gallery=link)])
        upright = {**copy.deepcopy(wide), 'format': {'width': 1080, 'height': 1920, 'fps': 30}}
        upright['layers'][0]['items'][0]['transform']['scale'] = 3.2
        for fails, media, scale in ((False, 77, 1), (True, 9, 3.2)):
            Kanaa.fails = fails
            with patch.object(tall, 'turn', return_value=(copy.deepcopy(upright), {})), self.assertLogs('kanaa_mcp.tall_version') if fails else patch.object(tall, 'WIDTH', tall.WIDTH):
                made, _ = tall.make(Kanaa(), wide)
            own = made['layers'][0]['items'][0]
            self.assertEqual((own['media_id'], own['transform']['scale'], own['gallery']), (media, scale, link))
        self.assertEqual(asked[0], ('/memory-gallery', {**link, 'format': upright['format'], 'seconds': 18.6}))

    def test_a_stopped_one_makes_nothing_more_and_a_tall_video_is_refused(self):
        from fastapi import HTTPException
        from app.services.job_service import JobCancelled
        with self.assertRaises(JobCancelled):
            self.ask(film(), stopped=True)
        with self.assertRaises(HTTPException) as refused:
            self.ask({**film(), 'format': {'width': 1080, 'height': 1920, 'fps': 30}})
        self.assertIn('not wide', refused.exception.detail)

    def test_the_list_of_projects_says_which_can_be_turned(self):
        from app.api.routes import can_be_tall
        wide = json.dumps(film())
        self.assertTrue(can_be_tall(wide))
        self.assertFalse(can_be_tall(wide.replace('"width": 1920, "height": 1080', '"width": 1080, "height": 1920')))
        self.assertFalse(can_be_tall(wide.replace('lyric-line', 'title').replace('lyric-titles', 'titles')))
        self.assertFalse(can_be_tall(None))


if __name__ == '__main__':
    unittest.main()
