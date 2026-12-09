"""Maps and the before / after divider on the GPU engine: laid from sprites (sprite_parts), never as whole pictures per
state. A map's land is drawn once per zoom level and enlarged into place ('scaled' clip); the divider's compared clip
is cut on the GPU (split_left), as timeline_service.compare cuts it."""
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services.timeline_schema import Format, Text, Timeline

FMT = Format(width=640, height=360, fps=30)


def blob(cx, cy, r, n, seed):
    rnd = random.Random(seed)
    points = []
    for i in range(n):
        a = 2 * math.pi * i / n
        rr = r * (1 + .25 * math.sin(3 * a + seed) + .1 * rnd.random())
        points.append([cx + rr * math.cos(a), cy + rr * .8 * math.sin(a)])
    return points + [points[0]]


def write_outlines(folder: Path):
    """Made-up countries and states (never Natural Earth's own files), named as the map picks out India and Tamil Nadu."""
    folder.mkdir(parents=True, exist_ok=True)
    feature = lambda name, ring: {'type': 'Feature', 'properties': {'ADMIN': name}, 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}
    countries = [feature('India', blob(80, 22, 12, 300, 1)), feature('Sri Lanka', blob(80.7, 7.8, 1.2, 60, 2)), feature('Pakistan', blob(69, 29, 6, 150, 3)),
                 feature('China', blob(100, 35, 18, 300, 4)), feature('Brazil', blob(-52, -10, 14, 200, 5)), feature('Europe', blob(15, 50, 12, 200, 7))]
    states = [feature('Tamil Nadu', blob(78.5, 11, 2.2, 160, 9)), feature('Kerala', blob(76.3, 10, 1.1, 80, 10))]
    (folder / 'countries.geojson').write_text(json.dumps({'type': 'FeatureCollection', 'features': countries}))
    (folder / 'states.geojson').write_text(json.dumps({'type': 'FeatureCollection', 'features': states}))


def map_item(region='india', style='clean', start=0.0, reveal=True, **changes):
    graphic = {'kind': 'map', 'style': style, 'from': [.5, .5], 'to': [.5, .5], 'width': .8, 'height': .8, 'line_width': .004, 'map_region': region,
               'map_places': [{'name': 'Chennai', 'lon': 80.27, 'lat': 13.08}, {'name': 'Madurai', 'lon': 78.12, 'lat': 9.93}, {'name': 'Coimbatore', 'lon': 76.96, 'lat': 11.0}], **changes}
    data = {'id': f'map-{region}-{style}', 'start': start, 'length': 3, 'text': 'Map', 'style': 'plain', 'position': 'center', 'color': '#ffffff', 'size': 40, 'graphic': graphic}
    if reveal:
        data['enter'] = {'preset': 'reveal', 'duration': 2}
    return Text.model_validate(data)


def over(picture):
    """Premultiplied over mid grey, as a picture is seen."""
    p = np.asarray(picture, float)
    return p[..., :3] * p[..., 3:] / 255 + 128 * (1 - p[..., 3:] / 255)


def psnr(a, b):
    return 10 * np.log10(255 ** 2 / max(((a - b) ** 2).mean(), 1e-10))


def read(path, width, height):
    return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                        capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)


class MapParts(unittest.TestCase):
    def setUp(self):
        from app.core.config import settings
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        patcher = patch.object(settings, 'data_dir', self.root)
        patcher.start(); self.addCleanup(patcher.stop)
        write_outlines(self.root / 'maps')

    def test_the_parts_draw_the_map_as_the_whole_picture_did(self):
        from app.services.chart_graphics import _smooth
        from app.services.map_graphics import _draw_map, crop_box, render_map
        for region in ('india', 'tamil-nadu', 'world'):
            item = map_item(region)
            for progress in (0, .2, .45, .6, 1):
                whole = _smooth(_draw_map, item, FMT, progress)
                old = Image.new('RGBA', whole.size); old.alpha_composite(whole.crop(crop_box(item, FMT)), crop_box(item, FMT)[:2])
                with self.subTest(region=region, progress=progress):
                    # Dots and labels move to whole pixels, and zooming lays a nearby level enlarged a little.
                    self.assertGreater(psnr(over(render_map(item, FMT, progress)), over(old)), 34)

    def test_zooming_draws_each_level_once_and_enlarges_it_into_place(self):
        from app.services.explainer_graphics import sprite_sheet
        item = map_item('tamil-nadu')
        frames = round(item.length * FMT.fps)
        sheet = sprite_sheet(item, FMT, FMT.fps, frames, self.root, 'm')
        scaled = [part for state in sheet['states'] for part in state if len(part) > 5 and part[5] == 4]
        self.assertTrue(scaled)
        self.assertTrue(all(1 <= part[6] < 1.25 for part in scaled))
        # Far fewer sprites than states: the land per level, the route, the dots and the labels.
        self.assertLess(len(sheet['paths']), len(sheet['states']))
        self.assertEqual(sheet['post']['crop'], [64, 36, 577, 325])

    def test_charts_and_count_ups_with_the_reveal_are_laid_from_sprites(self):
        from app.services.gpu_render import _title
        chart = {'kind': 'bar-chart', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .6, 'height': .5, 'line_width': .004,
                 'data': [{'label': 'A', 'value': 3}, {'label': 'B', 'value': 5}]}
        count = {'kind': 'count-up', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .3, 'height': .2, 'line_width': .004, 'count_from': 0, 'count_to': 1200}
        for graphic in (chart, count, map_item().graphic.model_dump(by_alias=True)):
            item = Text.model_validate({'id': graphic['kind'], 'start': 0, 'length': 2, 'text': 'x', 'style': 'plain', 'position': 'center', 'color': '#ffffff',
                                        'size': 40, 'graphic': graphic, 'enter': {'preset': 'reveal', 'duration': 1}})
            planned = _title(item, FMT, self.root, graphic['kind'])
            with self.subTest(kind=graphic['kind']):
                self.assertTrue(planned.get('sprites'))
                self.assertFalse(planned.get('paths'))


def gpu_ready():
    return sys.platform == 'darwin' and shutil.which('swiftc') and shutil.which('ffmpeg')


class OnTheGpu(unittest.TestCase):
    def setUp(self):
        if not gpu_ready():
            raise unittest.SkipTest('Metal requires the Mac')
        from app.core.config import settings
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        patcher = patch.object(settings, 'data_dir', self.root)
        patcher.start(); self.addCleanup(patcher.stop)
        write_outlines(self.root / 'maps')
        width, height = FMT.width, FMT.height
        yy, xx = np.mgrid[:height, :width]
        self.gradient = np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)
        Image.fromarray(self.gradient).save(self.root / 'a.png')
        Image.new('RGB', (width, height), (30, 30, 200)).save(self.root / 'b.png')
        from app.services.media_probe import MediaFacts
        self.facts = {1: MediaFacts(path=self.root / 'a.png', media_type='image', width=width, height=height),
                      2: MediaFacts(path=self.root / 'b.png', media_type='image', width=width, height=height)}

    def gpu(self, timeline, name):
        from app.services import gpu_render
        from app.services.cutout_service import helper
        tool = helper(gpu_render.SOURCE)
        target = self.root / f'{name}.mp4'
        gpu_render.render(timeline, self.facts.__getitem__, target, tool=tool)
        return read(target, FMT.width, FMT.height)

    def test_maps_are_laid_by_the_engine_as_the_export_draws_them(self):
        from app.services import gpu_render
        from app.services.timeline_service import render_timeline
        styles = [('india', 'clean'), ('tamil-nadu', 'documentary'), ('world', 'neon'), ('india', 'chalkboard')]
        items = [map_item(region, style, start=3 * n).model_dump(by_alias=True) for n, (region, style) in enumerate(styles)]
        timeline = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 3 * len(styles)}]},
            {'id': 'maps', 'kind': 'text', 'items': items}]})
        self.assertFalse(gpu_render.unsupported(timeline, self.facts.__getitem__))
        plan = gpu_render.plan(timeline, self.facts.__getitem__, self.root / 'p.mp4', 4_000_000, folder=self.root)
        maps = [item for item in plan['items'] if item.get('sprites')]
        self.assertEqual(len(maps), len(styles))
        self.assertFalse(any(item.get('paths') for item in maps), 'no whole picture per state')
        with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            cpu = self.root / 'cpu.mp4'; render_timeline(timeline, self.facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
        drawn, export = self.gpu(timeline, 'gpu'), read(cpu, FMT.width, FMT.height)
        frames = 3 * FMT.fps
        for number, (region, style) in enumerate(styles):
            shown = range(number * frames + 1, (number + 1) * frames - 1)
            worst = min(psnr(drawn[k], export[k]) for k in shown)
            print(f'{region} {style}: engine vs ffmpeg export {worst:.1f} dB')
            # As the whole pictures did against the export (the board's grain and neon's glow are the engine's own).
            self.assertGreater(worst, 36, (region, style))

    def test_the_compared_clip_is_cut_at_the_divider_on_the_gpu(self):
        from app.services import gpu_render
        from app.services.compare_graphics import render_compare, split_at
        from app.services.explainer_graphics import state_at, state_count
        divider = {'id': 'split', 'start': .5, 'length': 1.5, 'text': 'Before / after', 'style': 'plain', 'position': 'center', 'color': '#ffffff', 'size': 44,
                   'graphic': {'kind': 'compare-divider', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': 1, 'height': 1, 'line_width': .006,
                               'compare_clip': 'after', 'split_from': 1, 'split_to': .5, 'split_delay': .25, 'split_move': .6, 'before_label': 'முன்', 'after_label': 'பின்'}}
        timeline = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'before', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2}]},
            {'id': 'top', 'kind': 'video', 'items': [{'id': 'after', 'media_id': 2, 'start': .5, 'in': 0, 'out': 1.5}]},
            {'id': 'graphics', 'kind': 'text', 'items': [divider]}]})
        self.assertFalse(gpu_render.unsupported(timeline, self.facts.__getitem__))
        drawn = self.gpu(timeline, 'split')
        item = timeline.layers[2].items[0]
        count = state_count(item, FMT.fps)
        worst = 99.0
        for number in range(round(.5 * FMT.fps) + 1, round(2 * FMT.fps) - 1):
            local = number / FMT.fps - .5
            left = math.floor(FMT.width * split_at(item.graphic, local, FMT.fps) + .5)
            expected = self.gradient.astype(float).copy()
            expected[:, left:] = (30, 30, 200)
            picture = np.asarray(render_compare(item, FMT, state_at(item, local, FMT.fps) / (count - 1)), float)
            expected = picture[..., :3] * picture[..., 3:] / 255 + expected * (1 - picture[..., 3:] / 255)
            worst = min(worst, psnr(drawn[number], expected))
        plain = psnr(drawn[3], self.gradient.astype(float))
        print(f'divider and compared clip vs their own pictures: {worst:.1f} dB (a plain frame vs its picture {plain:.1f} dB)')
        # The rest is the encoder's colour at the white line's edge against saturated blue.
        self.assertGreater(worst, 37)


if __name__ == '__main__':
    unittest.main()
