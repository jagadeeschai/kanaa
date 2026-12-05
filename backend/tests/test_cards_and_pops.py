"""Floating cards (card_graphics.py), the tech icons, Inter for graphics text, and reveal sounds (reveal_sounds.py)."""
import json
import shutil
import unittest

import numpy as np
from PIL import Image, ImageDraw

from app.services.timeline_schema import Format, Text, Timeline
from tests.diagram_sample import SAMPLE
from tests.test_sequence_graphics import compare_gpu, step_item


def diagram(style='cards', **graphic):
    data = json.loads(json.dumps(SAMPLE))
    data['graphic'].update(style=style, **graphic)
    return Text.model_validate(data)


def diagram_item():
    item = diagram()
    item.graphic.diagram_nodes[0].icon = 'database'
    return item


class Cards(unittest.TestCase):
    def test_no_panel_behind_the_cards(self):
        from app.services.diagram_graphics import render_diagram
        fmt = Format(width=640, height=360, fps=24)
        for style, panel in (('documentary', True), ('cards', False)):
            item = diagram(style)
            pixels = np.asarray(render_diagram(item, fmt, 1.0))
            graphic = item.graphic
            # A point inside the graphic's area but between boxes: covered by the panel only in the panel styles.
            x = round((graphic.to[0] - graphic.width * .48) * 640); y = round((graphic.to[1] + graphic.height * .48) * 360)
            self.assertEqual(pixels[y, x, 3] > 200, panel, style)

    def test_each_box_takes_its_own_colour(self):
        from app.services.card_graphics import PALETTE, rgb
        from app.services.diagram_graphics import render_diagram
        pixels = np.asarray(render_diagram(diagram(), Format(width=960, height=540, fps=24), 1.0))[:, :, :3].reshape(-1, 3).astype(int)
        for colour in PALETTE[:2]:
            near = np.abs(pixels - np.array(rgb(colour))).sum(axis=1) < 30
            self.assertGreater(near.sum(), 50, colour)

    def test_an_icon_draws_in_the_box(self):
        from app.services.diagram_graphics import render_diagram
        fmt = Format(width=960, height=540, fps=24)
        plain = np.asarray(render_diagram(diagram(), fmt, 1.0)).astype(int)
        drawn = np.asarray(render_diagram(diagram_item(), fmt, 1.0)).astype(int)
        self.assertGreater(np.abs(drawn - plain).sum(), 1000)

    def test_steps_as_cards(self):
        from app.services.step_graphics import render_steps
        item = step_item(); item.graphic.style = 'cards'
        pixels = np.asarray(render_steps(item, Format(width=640, height=360, fps=24), 1.0))
        self.assertGreater((pixels[:, :, 3] > 200).sum(), 640 * 360 * .2, 'the cards are solid enough to read on any picture')

    def test_every_tech_icon_draws_inside_its_square(self):
        from app.services.icon_graphics import TECH, draw_icon
        seen = set()
        for kind in TECH:
            image = Image.new('RGBA', (120, 120)); draw_icon(ImageDraw.Draw(image), kind, 10, 10, 100, (255, 255, 255, 255))
            ys, xs = np.nonzero(np.asarray(image)[:, :, 3])
            self.assertGreater(len(xs), 100, kind)
            self.assertTrue(4 <= xs.min() and xs.max() <= 116 and 4 <= ys.min() and ys.max() <= 116, kind)
            seen.add(np.asarray(image).tobytes())
        self.assertEqual(len(seen), len(TECH), 'every icon is different')

    def test_graphics_text_is_inter(self):
        from app.services.chart_graphics import _font
        self.assertEqual(_font('Business Critical', 30).getname()[0], 'Inter')
        self.assertEqual(_font('Business Critical', 30, 'regular').getname(), ('Inter', 'Regular'))
        self.assertNotEqual(_font('தமிழ்', 30).getname()[0], 'Inter', 'Tamil keeps a Tamil font')

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg required')
    def test_gpu_export_matches_ffmpeg(self):
        for make in (diagram_item, step_item):
            with self.subTest(kind=make.__name__):
                worst, average = compare_gpu(make, 'cards')
                print(make.__name__, 'cards GPU vs ffmpeg dB:', round(worst, 2), round(average, 2))
                self.assertGreaterEqual(worst, 30)
                self.assertGreater(average, 35)


def timeline(whoosh=False):
    item = step_item().model_dump(by_alias=True)
    item.update(start=2.0, length=6.0)
    item['graphic']['step_times'] = [0, 1.5, 3]
    data = {'format': {'width': 640, 'height': 360, 'fps': 24}, 'layers': [{'id': 'graphics', 'kind': 'text', 'items': [item]}]}
    if whoosh:
        data['documentary_sound'] = {'enabled': True, 'asset_id': 'a' * 32, 'duration': .9, 'peak': .5}
    return data


class RevealSounds(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest.mock import patch
        self.folder = tempfile.TemporaryDirectory()
        self.patch = patch('app.services.sound_effect_service.settings')
        settings = self.patch.start(); from pathlib import Path; settings.data_dir = Path(self.folder.name)

    def tearDown(self):
        self.patch.stop(); self.folder.cleanup()

    def test_a_pop_at_each_step(self):
        from app.services.reveal_sounds import PREFIX, place
        after = place(timeline())
        Timeline.model_validate(after)
        pops = [clip for layer in after['layers'] if layer['id'].startswith(PREFIX) for clip in layer['items']]
        self.assertEqual([clip['start'] for clip in pops], [2.0, 3.5, 5.0])
        self.assertTrue(all(clip['volume'] < .3 for clip in pops))

    def test_the_whoosh_marks_the_first_step(self):
        from app.services.reveal_sounds import times
        self.assertEqual(times(timeline(whoosh=True)), [3.5, 5.0])

    def test_again_replaces_and_off_removes(self):
        from app.services.reveal_sounds import PREFIX, place
        twice = place(place(timeline()))
        self.assertEqual(sum(len(layer['items']) for layer in twice['layers'] if layer['id'].startswith(PREFIX)), 3)
        self.assertFalse(any(layer['id'].startswith(PREFIX) for layer in place(twice, off=True)['layers']))

    def test_the_pop_is_short_and_soft_at_the_start(self):
        from app.services.sound_effect_service import RATE, make_pop
        pop = make_pop()
        self.assertLess(len(pop) / RATE, .25)
        self.assertLess(abs(pop[0]), .01, 'no click')
        self.assertLessEqual(np.abs(pop).max(), .71)


if __name__ == '__main__':
    unittest.main()
