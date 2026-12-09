"""Strokes and icons as shapes (stroke_graphics): no picture per state, the CPU picture from the same layers the GPU
engine draws, and the engine against the ffmpeg export of those pictures (Mac only)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.services import explainer_graphics as eg
from app.services import stroke_graphics as sg
from app.services.timeline_schema import Format, Text

FMT = Format(width=480, height=270, fps=24)
OUTLINE = [[.5, .3], [.7, .35], [.65, .6], [.45, .55]]


def text(kind, style='clean', **graphic):
    return Text.model_validate({'id': 'a', 'start': 0, 'length': 2, 'text': 'Look here', 'color': '#ffcc00', 'enter': {'preset': 'reveal', 'duration': 1},
                                'graphic': {'kind': kind, 'style': style, 'from': [.2, .7], 'to': [.6, .4], 'width': .3, 'height': .25, **graphic}})


def every():
    return [text('arrow-straight'), text('arrow-curved', 'hand-drawn'), text('circle', 'neon'), text('circle', 'hand-drawn'), text('box', 'documentary'),
            text('callout', 'documentary'), text('spotlight', 'neon'), text('outline', shape=OUTLINE), text('icon', 'dark-band', icon='gear', icon_badge=True),
            text('icon', icon='heart')]


class Strokes(unittest.TestCase):
    def test_every_stroke_and_icon_is_drawn_as_shapes(self):
        for item in every():
            self.assertTrue(sg.handles(item), item.graphic.kind)
        self.assertFalse(sg.handles(text('backlight')))

    def test_written_on_grows_and_ends_whole(self):
        for item in every():
            inked = [np.count_nonzero(np.asarray(sg.picture(item, FMT, p))[..., 0] > 200) for p in (.2, .6, 1)]  # The yellow ink.
            self.assertLess(inked[0], inked[1], item.graphic.kind)
            self.assertLessEqual(inked[1], inked[2] * 1.02, item.graphic.kind)

    def test_render_draws_the_same_picture(self):
        with tempfile.TemporaryDirectory() as folder:
            item = text('arrow-curved')
            eg.render(item, FMT, Path(folder) / 'a.png', .5)
            from PIL import Image
            self.assertTrue(np.array_equal(np.asarray(Image.open(Path(folder) / 'a.png')), np.asarray(sg.picture(item, FMT, .5))))

    def test_plan_has_no_picture_per_state(self):
        with tempfile.TemporaryDirectory() as folder:
            for item in every():
                found, shown = sg.plan(item, FMT, FMT.fps, 48, folder, item.graphic.kind)
                self.assertEqual(len(shown), 48)
                self.assertGreater(len(found['states']), 10)
                json.dumps(found)
            # Nothing is drawn as a picture: a callout's words are libass's masks, laid by the engine as a title's.
            self.assertTrue(all(p.name.startswith('callout-words-') for p in Path(folder).iterdir()))

    def test_callout_words_are_libass_masks(self):
        for words in ('Look here', 'இங்கே பாருங்கள்'):
            item = text('callout').model_copy(update={'text': words})
            with tempfile.TemporaryDirectory() as folder:
                found, _ = sg.plan(item, FMT, FMT.fps, 48, folder, 'callout')
                self.assertNotIn('label', found)
                self.assertGreater(len(found['words']['masks']), 0)
                self.assertEqual(found['words']['colours'][0], [255, 255, 255, 255])
            # The words sit inside their backing, at its padding.
            box, padding, _, placed = sg._label(item, FMT, (round(.6 * FMT.width), round(.4 * FMT.height)))
            composed = np.asarray(sg._words_picture(placed, FMT))[..., 3]
            rows, cols = np.nonzero(composed)
            self.assertEqual((cols.min(), rows.min()), (box[0] + padding, box[1] + padding))
            self.assertEqual((cols.max() + 1, rows.max() + 1), (box[2] - padding, box[3] - padding))

    def test_still_strokes_are_one_state(self):
        item = text('box').model_copy(update={'enter': None})
        with tempfile.TemporaryDirectory() as folder:
            found, shown = sg.plan(item, FMT, FMT.fps, 48, folder, 'box')
        self.assertEqual(len(found['states']), 1)
        self.assertEqual(set(shown), {0})


class StrokesOnTheGpu(unittest.TestCase):
    def test_strokes_and_icons_on_the_gpu(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from test_sequence_graphics import compare_gpu
        # Worst frame's PSNR against the ffmpeg export of the CPU pictures. The light is in the same place (luma
        # measures 46-52 dB); what is lost is the two encoders' chroma on thin saturated lines.
        cases = [(lambda: text('arrow-straight'), 'clean', 35), (lambda: text('arrow-curved'), 'hand-drawn', 35), (lambda: text('circle'), 'neon', 37),
                 (lambda: text('box'), 'documentary', 32), (lambda: text('callout'), 'documentary', 34), (lambda: text('callout').model_copy(update={'text': 'இங்கே பாருங்கள்'}), 'clean', 35), (lambda: text('spotlight'), 'neon', 36.5),
                 (lambda: text('outline', shape=OUTLINE), 'clean', 38), (lambda: text('icon', icon='gear', icon_badge=True), 'dark-band', 36.5),
                 (lambda: text('icon', icon='heart'), 'clean', 39), (lambda: text('arrow-straight'), 'chalkboard', 35.5)]
        for make, style, least in cases:
            self.assertGreater(compare_gpu(make, style, 480, 270)[0], least, f'{make().graphic.kind} {style}')


if __name__ == '__main__':
    unittest.main()
