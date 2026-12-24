"""A release pack: the pieces, what happens when one fails or it is stopped, its thumbnails and its words."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.services import release_service as release
from app.services.job_service import JobCancelled
from app.services.timeline_schema import Format, Timeline
from tests.test_tall_version import clip, drawn, film

ALL = set(release.PIECES)
FACE = {'people': [[0.1, 0.2, 0.4, 1.0]], 'face_boxes': [[0.2, 0.25, 0.3, 0.4]], 'width': 1536, 'height': 1024}


class Making(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.video = self.root / 'made.mp4'
        self.video.write_bytes(b'video')
        self.media = {'id': 9, 'absolute_path': str(self.video)}
        self.stop = False
        self.exports, self.landed, self.posts = [], [], []
        for name, value in {'finished_export': lambda project, recipe: self.exports.append(project) or self.media, 'draw_thumbnail': lambda timeline, target, cancel: target.write_bytes(b'jpg'),
                            'best_pictures': lambda timeline, people: [(1, FACE), (2, FACE)], 'thumbnail': lambda *a: {}, 'remembered': lambda *a: None, 'remember': lambda *a: None}.items():
            each = patch.object(release, name, value)
            each.start()
            self.addCleanup(each.stop)
        marked = patch.object(release.shelf_service, 'mark_downloaded')
        marked.start()
        self.addCleanup(marked.stop)

    def make(self, pieces=ALL, tall=None, shorts=((5, 25), (40, 60)), summary=None):
        test = self

        class Api:
            def post(self, path, body=None):
                test.posts.append(path)
                if path == '/ai/describe':
                    if summary == 'broken':
                        raise ValueError('Kanaa said: No model')
                    return {'title': f"AI {body['language']}", 'description': 'd', 'hashtags': ['#a']}
                return {'job_id': 'j'}

            def get(self, path):
                return {'recipe': film()} if path.startswith('/projects') else {'status': 'done', 'output_photo_id': 9}

        with patch('kanaa_mcp.tall_version.create', tall or (lambda *a: {'project_id': 7})), patch.object(release, 'get_connection') as connection:
            connection.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = self.media
            return release.make(Api(), 3, film(), title='கற்கண்டு', pieces=set(pieces), shorts=list(shorts), summary=summary, root=self.root / 'Downloads',
                                plain={'ta': {'title': 'த', 'description': 'வ', 'hashtags': ['#க']}, 'en': None, 'credits': 'By me', 'captions': [{'language': 'ta', 'srt': '1'}]},
                                say=lambda *a: None, should_cancel=lambda: self.stop, landed=lambda folder, files: self.landed.append(files))

    def test_every_piece_is_in_one_folder_and_the_tall_version_is_made_once(self):
        calls = []
        made = self.make(tall=lambda *a: calls.append(1) or {'project_id': 7})
        self.assertEqual(len(calls), 1)
        self.assertEqual(sorted(made['files']), sorted(path.name for path in Path(made['folder']).iterdir()))
        self.assertEqual(made['files'], ['Thumbnail 1.jpg', 'Thumbnail 2.jpg', 'Post words.txt', 'Captions - Tamil.srt', 'கற்கண்டு - Wide.mp4', 'கற்கண்டு - Tall.mp4', 'கற்கண்டு - Short 1.mp4', 'கற்கண்டு - Short 2.mp4'])
        self.assertEqual((made['problems'], made['tall_project_id'], self.exports), ([], 7, [3, 7]))
        self.assertEqual(self.landed[-1], made['files'])
        self.assertEqual(self.posts, ['/projects/7/export-short'] * 2, 'Shorts are cut from the tall version')

    def test_a_second_pack_never_writes_over_the_first(self):
        first, second = self.make({'words'}), self.make({'words'})
        self.assertNotEqual(first['folder'], second['folder'])

    def test_one_piece_failing_leaves_the_others(self):
        def broken(*_):
            raise ValueError('No room')
        made = self.make(tall=broken)
        self.assertEqual([(each['piece'], each['why']) for each in made['problems']], [('tall', 'No room'), ('shorts', 'No room')])
        self.assertIn('கற்கண்டு - Wide.mp4', made['files'])

    def test_nothing_made_says_why_and_leaves_no_folder(self):
        def broken(*_):
            raise ValueError('No room')
        with self.assertRaisesRegex(ValueError, 'No room'):
            self.make({'tall'}, tall=broken)
        self.assertEqual(list((self.root / 'Downloads').iterdir()), [])

    def test_stopping_keeps_what_is_finished(self):
        def stopped(*_):
            raise JobCancelled()
        with self.assertRaises(JobCancelled):
            self.make(tall=stopped)
        self.assertIn('Post words.txt', self.landed[-1])
        self.stop = True
        with self.assertRaises(JobCancelled):
            self.make({'words'}, tall=stopped)
        self.assertEqual(len(list((self.root / 'Downloads').iterdir())), 1, 'an empty folder is not left behind')

    def test_the_ai_writes_only_when_asked_and_the_project_answers_when_it_cannot(self):
        words = lambda made: (Path(made['folder']) / 'Post words.txt').read_text(encoding='utf-8')
        self.assertIn('\nத\n', words(self.make({'words'})))
        self.assertNotIn('/ai/describe', self.posts)
        both = words(self.make({'words'}, summary={'music': 'x'}))
        self.assertTrue('AI ta' in both and 'AI en' in both and 'By me' in both)
        made = self.make({'words'}, summary='broken')
        self.assertEqual(made['problems'], [{'piece': 'ai', 'why': 'No model'}])
        self.assertIn('\nத\n', words(made))


class Remembering(unittest.TestCase):
    def test_only_the_same_video_and_a_tall_one_still_there(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(release, '_links', lambda: Path(folder) / 'links.json'), patch.object(release, 'get_connection') as connection:
            row = connection.return_value.__enter__.return_value.execute.return_value.fetchone
            row.return_value = {'id': 7}
            source = release.digest(film())
            self.assertIsNone(release.remembered(3, source))
            release.remember(3, source, 7)
            self.assertEqual(release.remembered(3, source), 7)
            self.assertIsNone(release.remembered(3, release.digest(film([clip('other', 2)]))))
            row.return_value = None
            self.assertIsNone(release.remembered(3, source))


class Thumbnails(unittest.TestCase):
    def test_each_scene_once_in_its_sharpest_picture_and_faces_first(self):
        rng = np.random.default_rng(1)
        one, two = rng.normal(size=(18, 32)), rng.normal(size=(18, 32))
        looks = {1: (one, 5.0), 2: (one, 50.0), 3: (two, 9.0), 4: None}
        nobody = {'people': [], 'face_boxes': [], 'width': 1536, 'height': 1024}
        main = [clip(f'lyric-scene-{n}', n, start=n * 10) for n in (4, 1, 2, 3, 1)] + [clip('brand-intro', 5)]
        found = release.best_pictures(film(main), lambda photo, at: nobody if photo == 4 else FACE, look=looks.get)
        self.assertEqual([photo for photo, _ in found], [2, 3, 4])

    def test_the_name_is_large_on_the_picture_and_off_the_face(self):
        for name in ('கற்கண்டு', 'வா வா வெண்ணிலவே', 'A very long name of a song that goes on'):
            made = release.thumbnail(1, FACE, name, '#ffd76a', measure=drawn)
            Timeline.model_validate(made)
            line = made['layers'][1]['items'][0]
            box, move = drawn({**line}, made['format']), line['transform']
            wide, high = (box[2] - box[0]) * move['scale'], (box[3] - box[1]) * move['scale']
            self.assertTrue(wide > 0.4 or high > 0.4, name)
            left, top, right, bottom = move['x'] - wide / 2, move['y'] - high / 2, move['x'] + wide / 2, move['y'] + high / 2
            self.assertTrue(min(left, top) > 0 and max(right, bottom) < 1, name)
            self.assertFalse(left < 0.3 and right > 0.2 and top < 0.3, name)


class Shorts(unittest.TestCase):
    def test_a_tall_video_keeps_its_framing(self):
        from app.services.shorts import make_short
        from app.services.media_probe import MediaFacts
        tall = film([clip('lyric-scene-1', 1, length=30, move={'x': 0.71, 'scale': 2.4})])
        tall['format'] = Format(width=1080, height=1920, fps=30).model_dump()
        made = make_short(Timeline.model_validate(tall), 5, 25, lambda media: MediaFacts(path=Path('a.jpg'), media_type='photo', width=1536, height=1024, duration=None), lambda *a: (0.1, 0.5))
        move = made.layers[0].items[0].transform
        self.assertEqual((move.x, move.scale), (0.71, 2.4))


if __name__ == '__main__':
    unittest.main()
