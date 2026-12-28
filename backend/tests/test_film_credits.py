"""Film credits: evenly set letters, portraits made on the GPU, and the MCP side putting them in a video."""
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from app.services import portrait_service, timeline_service
from app.services.timeline_schema import Format, Text

WIDE = Format(width=1280, height=720, fps=30)
BLOCK = 'வா வா வெண்ணிலவே\n\nLyrics\nபட்டுக்கோட்டை\n\nMusic\nMade with Suno\nகவின்\n\n℗ 2026 Kavin'


def title(**more) -> Text:
    return Text(**{'id': 'c', 'start': 0, 'length': 5, 'text': BLOCK, 'layout': 'film', 'size': 42, 'style': 'plain', 'position': 'center', 'color': '#e9c87c', 'subtitle_color': '#f5efe6',
                   'font': 'Pavanam', 'tamil_font': 'Arima', **more})


class Letters(unittest.TestCase):
    def test_each_line_knows_its_part(self):
        parts = [part for part, _ in timeline_service.film_parts(BLOCK, 'film') if part not in ('gap', 'air')]
        self.assertEqual(parts, ['title', 'label', 'name', 'label', 'name', 'name', 'small'])
        self.assertEqual([part for part, _ in timeline_service.film_parts('Lyrics\nகவின்', 'film') if part != 'air'], ['label', 'name'], 'a credit alone has no film title')
        self.assertEqual([part for part, _ in timeline_service.film_parts('Song\nகவின்\nSuno', 'corner') if part != 'air'], ['title', 'name', 'name'])

    def written(self, **more) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'c.ass'
            timeline_service.write_title(path, title(**more), WIDE)
            return path.read_text(encoding='utf-8')

    def test_names_share_one_family_and_english_stands_as_tall_as_tamil(self):
        words = self.written()
        self.assertIn('LYRICS'[:-1], words)
        runs = re.findall(r'\\fnPavanam\\fs([\d.]+)', words)
        self.assertEqual(words.count(r'\fnArima'), 1, 'only the film’s name has another face')
        tamil, latin = float(re.search(r'\\fnPavanam\\fs([\d.]+)[^}]*}பட்டுக்கோட்டை', words)[1]), float(re.search(r'\\fnPavanam\\fs([\d.]+)[^}]*}Made with Suno', words)[1])
        self.assertAlmostEqual(latin / tamil, 1.519 * timeline_service.FILM_LATIN / 1.24, places=3)
        self.assertGreater(len(runs), 5)

    def test_a_label_in_two_languages_has_the_same_room_on_both_sides_of_its_bar(self):
        def gaps(words: str, **more) -> tuple[int, int]:
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'c.png'
                timeline_service.render_text_image(title(**{'text': words, 'size': 80, **more}), WIDE, target)
                alpha = np.asarray(Image.open(target).convert('RGBA'))[..., 3]
            rows = np.nonzero(alpha.max(axis=1) > 60)[0]
            split = np.nonzero(np.diff(rows) > 6)[0]
            line = alpha[rows[0]:(rows[split[0]] if len(split) else rows[-1]) + 1]
            inked = np.nonzero(line.max(axis=0) > 20)[0]
            runs = [run for run in np.split(inked, np.nonzero(np.diff(inked) > 1)[0] + 1)]
            bar = next(n for n, run in enumerate(runs) if len(run) <= 6 and line[:, run].max() < 190)  # The only faint one.
            return int(runs[bar][0] - runs[bar - 1][-1]), int(runs[bar + 1][0] - runs[bar][-1])

        for words in ('இசை | Music\nகவின்', 'பாடல்|Lyrics\nகவின்', 'தயாரிப்பு    | Production\nகவின்'):
            left, right = gaps(words)
            self.assertLessEqual(abs(left - right), 3, words)
            self.assertGreater(left, 8, words)
        left, right = gaps('வழங்கும் | PRESENTS', size=40, spacing=4, tamil_font='Pavanam')
        self.assertLessEqual(abs(left - right), 4, 'a line of its own too')

    def test_the_corner_block_stands_beside_a_bar_as_tall_as_itself(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'c.png'
            timeline_service.render_text_image(title(text='வா வா வெண்ணிலவே\nகவின்\nMade with Suno', layout='corner', align='left', position='bottom', size=30), WIDE, target)
            alpha = np.asarray(Image.open(target).convert('RGBA'))[..., 3]
        columns = np.nonzero(alpha.max(axis=0) > 60)[0]
        bar = np.nonzero(alpha[:, columns[0] + 1] > 60)[0]
        letters = np.nonzero(alpha[:, columns[0] + 12:].max(axis=1) > 60)[0]
        self.assertLessEqual(bar[0], letters[0] + 2)
        self.assertGreaterEqual(bar[-1], letters[-1] - 2)
        self.assertLess(bar[-1] - bar[0], 1.35 * (letters[-1] - letters[0]), 'no longer than the words')


class Portraits(unittest.TestCase):
    def test_the_circle_holds_the_largest_face_and_stays_on_the_photo(self):
        x, y, w, h = portrait_service.part([[0.1, 0.1, 0.02, 0.04], [0.8, 0.3, 0.1, 0.2]], 1600, 900)
        self.assertAlmostEqual(w * 1600, h * 900, places=3)
        self.assertLessEqual(x + w, 1.0001)
        self.assertTrue(x < 0.8 and x + w > 0.9)
        self.assertEqual(portrait_service.part([], 600, 1200)[2], 1.0, 'a tall photo without a face uses its whole width')

    @unittest.skipUnless(shutil.which('swiftc'), 'the GPU portrait needs Apple’s tools')
    def test_photo_and_drawing_are_round_and_made_once(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(portrait_service.settings, 'data_dir', Path(folder)), patch('app.services.lamp_glow_service.faces_in', return_value=[[0.4, 0.3, 0.2, 0.3]]):
            photo = Path(folder) / 'photo.png'
            picture = Image.new('RGB', (640, 480), (200, 150, 120))
            ImageDraw.Draw(picture).ellipse((280, 160, 360, 280), fill=(60, 30, 20))
            picture.save(photo)
            made = {style: portrait_service.make(photo, style, 'round') for style in portrait_service.STYLES}
            for path in made.values():
                self.assertTrue(path.name.startswith('portrait-'))
                rgba = np.asarray(Image.open(path).convert('RGBA'), np.int32)
                self.assertEqual(rgba.shape[:2], (960, 960))
                self.assertEqual((rgba[2, 2, 3], rgba[480, 480, 3]), (0, 255))
            drawn = np.asarray(Image.open(made['drawing']).convert('RGB'), np.int32)[200:760, 200:760]
            self.assertLess(np.ptp(drawn, axis=2).max(), 30, 'pencil on paper: no colour of the photo')
            self.assertGreater(np.ptp(drawn[..., 0]), 120, 'and there are dark lines on it')
            before = made['photo'].stat().st_mtime_ns
            self.assertEqual(portrait_service.make(photo, 'photo', 'round').stat().st_mtime_ns, before)
            whole = Image.open(portrait_service.make(photo, 'drawing', 'whole'))
            self.assertEqual((whole.size, whole.convert('RGBA').getpixel((0, 0))[3]), ((640, 480), 255))


class WhereThePersonIs(unittest.TestCase):
    def test_a_lantern_taken_for_somebody_in_a_moving_picture_does_not_count(self):
        from kanaa_mcp.film_credits import opening_focus
        singer, lantern = [0.4165, 0.2701, 0.4988, 0.6373], [0.3461, 0.5469, 0.4049, 0.6936]  # As the finder really gave them.
        frame = {'x': 0.41, 'y': 0.45, 'people': [singer, lantern], 'face_boxes': [[0.37, 0.57, 0.39, 0.6], [0.43, 0.29, 0.45, 0.32]], 'width': 2560, 'height': 1706}
        ask = lambda photo, living=True: opening_focus(Mock(get=lambda path: frame if '/photos/7/' in path else photo),
                                                       {'layers': [{'kind': 'video', 'items': [{'id': 'brand-intro', 'media_id': 1}, {'id': 'a', 'media_id': 7, 'in': 0, **({'living': {'original_media_id': 8}} if living else {})}]}]})
        found = ask({'people': [singer]})
        self.assertEqual((found['people'], found['face_boxes'], round(found['x'], 2)), ([singer], [[0.43, 0.29, 0.45, 0.32]], 0.46))
        self.assertEqual(ask({'people': [singer, lantern]})['people'], [singer, lantern], 'the photo shows them too')
        self.assertEqual(ask({'people': []})['people'], [singer, lantern], 'nothing to compare with')
        self.assertEqual(ask({}, living=False)['people'], [singer, lantern])


@unittest.skipUnless(shutil.which('node'), 'node places the credits')
class InAVideo(unittest.TestCase):
    def test_the_builder_sets_film_credits_with_a_persons_drawing(self):
        from app.services.timeline_schema import Timeline
        from kanaa_mcp.lyric_builder import build_lyric_video
        api = Mock()
        api.get.return_value = {'x': 0.8, 'y': 0.4, 'faces': 1}
        api.post.side_effect = lambda path, body=None, **_: {'id': 77, 'width': 960, 'height': 960} if path.endswith('/portrait') else {'id': 42}
        build_lyric_video(api, Mock(return_value={'width': 640, 'height': 360}), Mock(), Mock(), Mock(), Mock(), Mock(), name='Song', song_asset_id='a' * 32, song_seconds=60,
                          cues=[{'text': 'First', 'start': 14, 'end': 18}, {'text': 'Second', 'start': 30, 'end': 34}], scenes=[{'media_id': 1, 'start': 0}], lyric_motion='plain', lights=False,
                          shots=False, night_sky=False, lamp_glow=False, living=False, song_by='Poet', music='Composer', presented_by='Label', footer='@label · Kanaa',
                          credit_pictures={'song_by': 9}, credit_drawings=True, house_style=True)
        recipe = api.put.call_args.args[1]['recipe']
        Timeline.model_validate(recipe)
        items = {item['id']: item for layer in recipe['layers'] for item in layer['items']}
        self.assertIn(('/photos/9/portrait', {'style': 'drawing', 'frame': 'round'}), [call.args for call in api.post.call_args_list])
        self.assertEqual(items['credit-end-people-picture-1']['media_id'], 77)
        self.assertEqual(items['credit-open-1']['text'], 'Song\n\nLyrics\nPoet\n\nMusic\nComposer\n\nProduced by\nLabel', 'the opening says the song and its makers')
        self.assertEqual(items['credit-open-1']['transform']['x'], 0.255, 'beside the person, who is on the right')
        self.assertFalse([name for name in items if name.startswith('house-')], 'no other title over it')
        self.assertEqual(items['credit-end-names']['text'].split('\n\n')[:2], ['Song', 'Lyrics\nPoet'])
        self.assertIn('@label', items['credit-end-names']['text'])
        self.assertFalse([name for name in items if 'ticker' in name], 'no line running along the bottom')

    def test_a_tamil_song_says_each_role_in_tamil_first(self):
        from kanaa_mcp.lyric_builder import build_lyric_video
        api = Mock()
        api.get.return_value = {'x': 0.8, 'y': 0.4, 'faces': 1}
        api.post.return_value = {'id': 42}
        build_lyric_video(api, Mock(return_value={'width': 640, 'height': 360}), Mock(), Mock(), Mock(), Mock(), Mock(), name='தமிழ்', song_asset_id='a' * 32, song_seconds=60,
                          cues=[{'text': 'தமிழே', 'start': 14, 'end': 18}], scenes=[{'media_id': 1, 'start': 0}], lyric_motion='plain', lights=False,
                          shots=False, night_sky=False, lamp_glow=False, living=False, song_by='கவிஞர்', music='Suno', presented_by='Label', house_style=True)
        items = {item['id']: item for layer in api.put.call_args.args[1]['recipe']['layers'] for item in layer['items']}
        self.assertEqual(items['credit-open-1']['text'], 'தமிழ்\n\nபாடல் | Lyrics\nகவிஞர்\n\nஇசை | Music\nSuno\n\nதயாரிப்பு | Production\nLabel')


if __name__ == '__main__':
    unittest.main()
