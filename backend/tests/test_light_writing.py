"""Titles written in light: the pen's path over the letters, when each is written, and the engine against the fallback."""
import base64
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.services import ass_masks, light_writing, title_letters
from app.services.timeline_schema import Format, Text

FMT = Format(width=1280, height=720, fps=30)


def title(text='வெண்ணிலவே', **more) -> Text:
    return Text.model_validate({'id': 't', 'start': 0, 'length': 4, 'text': text, 'size': 44, 'style': 'shadow', 'position': 'center',
                                'enter': {'preset': 'light-write', 'duration': 1.5}, **more})


def lit(strokes: np.ndarray) -> list[np.ndarray]:
    """The strokes of each letter."""
    ends = np.flatnonzero(strokes[:, 7]) + 1
    return np.split(strokes, ends[:-1])


@unittest.skipUnless(ass_masks.available(), 'needs libass')
class ThePath(unittest.TestCase):
    def test_every_letter_is_written_left_to_right_and_its_pen_never_leaves_the_ink(self):
        from app.services.timeline_service import title_masks
        item = title()
        made = light_writing.writing(item, FMT)['enter']
        letters = lit(made['strokes'])
        self.assertEqual(len(letters), 7)  # வெ is two shapes, and ண் with its dot is one: வ, ெ, ண், ணி, ல, வ, ே.
        middles = [letter[:, 0].mean() for letter in letters]
        self.assertEqual(middles, sorted(middles))
        starts = [letter[:, 4].min() for letter in letters]
        self.assertEqual(starts, sorted(starts))
        self.assertAlmostEqual(made['end'], 1.5, places=2)
        ink = light_writing.letters_of(title_masks(item, FMT), (FMT.width, FMT.height))
        x, y = made['strokes'][:, [0, 2]].mean(1).astype(int), made['strokes'][:, [1, 3]].mean(1).astype(int)
        self.assertGreater((ink[y, x] > 100).mean(), .97)
        for letter in letters:  # It begins in the left half of its letter.
            left, right = letter[:, [0, 2]].min(), letter[:, [0, 2]].max()
            self.assertLess(letter[0, 0], (left + right) / 2)

    def test_all_the_ink_is_reached_by_the_end(self):
        from app.services.timeline_service import title_masks
        item = title('பூ மழை\nMoonlight')
        made = light_writing.writing(item, FMT)['enter']
        when, outside = light_writing.arrival(made, (FMT.width, FMT.height))
        ink = light_writing.letters_of(title_masks(item, FMT), (FMT.width, FMT.height)) > 200
        self.assertLessEqual(when[ink].max(), 1.5 + 1e-3)
        self.assertLess(outside[ink].mean(), .1)
        self.assertGreater(np.ptp(when[ink]), 1.2)

    def test_a_sung_line_is_written_word_by_word_as_it_is_sung(self):
        if not shutil.which('ffmpeg'):
            self.skipTest('needs ffmpeg')
        words = [.4, 1.5, 2.6]
        item = title('வா வா வெண்ணிலவே', karaoke={'words': words, 'color': '#f7c95c'})
        made = light_writing.writing(item, FMT)['enter']
        numbers = title_letters.word_numbers(item)
        labels, _ = title_letters.letters_for(item, FMT)
        found = {0: [], 1: [], 2: []}
        for x0, y0, x1, y1, t0, *_ in made['strokes']:
            letter = labels[int((y0 + y1) / 2), int((x0 + x1) / 2)]
            if letter:
                found[numbers[letter - 1]].append(t0)
        for number, at in enumerate(words):
            self.assertAlmostEqual(min(found[number]), at, places=2)
            self.assertLessEqual(max(found[number]), at + light_writing.SUNG_MOST + 1e-3)

    def test_the_same_words_give_the_same_sparks_and_the_page_gets_the_same_numbers(self):
        one, two = (light_writing.writing(title(), FMT)['enter'] for _ in range(2))
        np.testing.assert_array_equal(one['sparks'], two['sparks'])
        sent = light_writing.for_page(title(), FMT)['enter']
        np.testing.assert_array_equal(np.frombuffer(base64.b64decode(sent['strokes']), '<f4').reshape(-1, 8), one['strokes'])

    def test_titles_drawn_another_way_only_fade(self):
        for more in ({'design': 'paper'}, {'knockout': '#101010'}, {'depth': {'amount': .4}}):
            self.assertEqual(light_writing.writing(title(**more), FMT), {}, more)

    def test_it_rests_between_the_writing_and_the_burning_out(self):
        item = title(exit={'preset': 'light-write', 'duration': 1})
        made = light_writing.writing(item, FMT)
        self.assertEqual(light_writing.moment(item, made, .5), ('enter', .5))
        self.assertIsNone(light_writing.moment(item, made, 2.6))
        way, clock = light_writing.moment(item, made, 3.4)
        self.assertEqual(way, 'exit'); self.assertAlmostEqual(clock, .4)
        words = np.zeros((FMT.height, FMT.width, 4), np.uint8); words[200:500, 200:1000] = 255
        gone = light_writing.written(words, made['exit'], 1.0)
        self.assertLess(gone[..., 3].max(), 4)  # Nothing is left as the title ends.
        rest = light_writing.written(words, made['enter'], made['enter']['end'] + made['enter']['after'])
        self.assertLess(np.abs(rest.astype(int) - words).max(), 6)  # And nothing jumps as it comes to rest.


@unittest.skipUnless(ass_masks.available() and shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs the GPU engine')
class TheEngine(unittest.TestCase):
    def test_the_gpu_writes_as_the_fallback_does(self):
        import cv2
        from PIL import Image
        from app.services import gpu_render, particle_frames
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_schema import Timeline
        from app.services.timeline_service import render_text_image
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            tool = helper(gpu_render.SOURCE)
            Image.new('RGB', (1280, 720), (0, 40, 90)).save(folder / 'flat.png')
            facts = lambda _: MediaFacts(path=folder / 'flat.png', media_type='image', width=1280, height=720)
            item = title(length=3, exit={'preset': 'light-write', 'duration': 1})
            work = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
                {'id': 'm', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 3}]},
                {'id': 'w', 'kind': 'text', 'items': [item.model_dump()]}]})
            self.assertEqual(gpu_render.unsupported(work, facts), [])
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=300_000_000, tool=tool)
            render_text_image(item, FMT, folder / 'title.png')
            words = np.asarray(Image.open(folder / 'title.png').convert('RGBA'))
            film = cv2.VideoCapture(str(folder / 'gpu.mp4'))
            drawn = [film.read()[1][..., ::-1].astype(float) for _ in range(90)]
        self.assertTrue(particle_frames.has_particles(item) and not particle_frames.particles(item))
        made = light_writing.writing(item, FMT)
        arrives = {way: light_writing.arrival(table, (1280, 720)) for way, table in made.items()}
        alike = {}
        for k in (12, 24, 36, 50, 66, 78):
            way, clock = light_writing.moment(item, made, k / 30)
            picture = light_writing.written(words, made[way], clock, arrives[way]) / 255
            expected = np.array([0, 40, 90]) * (1 - picture[..., 3:]) + picture[..., :3] * 255 * picture[..., 3:]
            alike[k] = (float(np.corrcoef(expected.sum(2).ravel(), drawn[k].sum(2).ravel())[0, 1]), float(np.abs(expected - drawn[k]).mean()))
        print('\nwritten in light, GPU against the fallback:', {k: (round(a, 3), round(b, 2)) for k, (a, b) in alike.items()})
        for k, (same, apart) in alike.items():
            self.assertGreater(same, .985, f'frame {k}')
            self.assertLess(apart, 2.5, f'frame {k}')


if __name__ == '__main__':
    unittest.main()
