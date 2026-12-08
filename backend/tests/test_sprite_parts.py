"""Graphics laid from sprites (sprite_parts): the sheet the GPU engine gets, laid as gpu_render.swift lays it
(laidSprites), gives the same picture as the CPU drawing, state by state."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from app.services import code_graphics as cg
from app.services import explainer_graphics as eg
from app.services import step_graphics as sg
from app.services.chart_graphics import _smooth, shadowed
from app.services.timeline_schema import Format, Text

FMT = Format(width=640, height=360, fps=30)

CODE = {'id': 'c', 'start': 0, 'length': 6, 'text': 'Code', 'color': '#ffffff',
        'graphic': {'kind': 'code', 'style': 'cards', 'from': [.5, .5], 'to': [.5, .5], 'width': .78, 'height': .7, 'code_language': 'sql',
                    'code_title': 'worksheet.sql', 'code_lines': ['-- Make a group', 'CREATE FAILOVER GROUP fg', '  OBJECT_TYPES = DATABASES'],
                    'code_steps': [1, 3], 'step_times': [0, 2], 'focus_dim': .4}}
STEPS = {'id': 's', 'start': 0, 'length': 4, 'text': 'Steps', 'color': '#ffffff',
         'graphic': {'kind': 'step-list', 'style': 'cards', 'from': [.5, .5], 'to': [.5, .5], 'width': .7, 'height': .6,
                     'steps': ['Clarify the ask', 'Assess what is there', '3 Recommend a design'], 'step_times': [0, 1, 2], 'highlight_current': True}}
CHAPTER = {'id': 'h', 'start': 0, 'length': 3, 'text': 'The blocks', 'color': '#7cc8f0', 'enter': {'preset': 'reveal', 'duration': .8},
           'graphic': {'kind': 'chapter-card', 'style': 'dark-band', 'card_mode': 'full', 'from': [.5, .5], 'to': [.5, .5], 'width': .5, 'height': .3}}


def text(data, **graphic):
    data = json.loads(json.dumps(data))
    data['graphic'].update(graphic)
    return Text.model_validate(data)


def lay(sheet, state) -> Image.Image:
    """laidSprites on the CPU: each sprite at its origin plus offset, cut at its clip, faded by its strength."""
    canvas = Image.new('RGBA', (FMT.width, FMT.height))
    for n, strength, dx, dy, clip in sheet['states'][state]:
        sprite = Image.open(sheet['paths'][int(n)]).convert('RGBA')
        x, y = sheet['origins'][int(n)][0] + dx, sheet['origins'][int(n)][1] + dy
        layer = Image.new('RGBA', canvas.size)
        layer.alpha_composite(sprite, (round(x), round(y)))
        if clip >= 0:
            layer = layer.crop((0, 0, max(0, round(clip + dx)), FMT.height)).crop((0, 0, FMT.width, FMT.height))
        layer.putalpha(layer.getchannel('A').point(lambda v: round(v * strength)))
        canvas.alpha_composite(layer)
    if sheet['post'] and sheet['post'].get('shadow'):
        canvas = shadowed(canvas, FMT)
    return canvas


def premultiplied(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert('RGBA').convert('RGBa')).astype(float)


class SpriteParts(unittest.TestCase):
    def check(self, item, sprite_sheet, old, states, limit=1.0):
        item = eg._clocked(item)
        count = eg.state_count(item, FMT.fps)
        frames = round(item.length * FMT.fps)
        with tempfile.TemporaryDirectory() as folder:
            sheet = sprite_sheet(item, FMT, FMT.fps, frames, folder, 'g')
            shown = sorted({eg.state_at(item, n / FMT.fps, FMT.fps) for n in range(frames)})
            for state in states(count):
                if state not in shown:
                    continue
                want = premultiplied(old(item, state / max(1, count - 1)))
                got = premultiplied(lay(sheet, shown.index(state)))
                self.assertLess(np.abs(want - got).mean(), limit, f'{item.graphic.kind} state {state}')

    def test_code_window_typed_line_by_line(self):
        for style in ('cards', 'clean'):
            self.check(text(CODE, style=style), cg.sprite_sheet, lambda i, p: _smooth(cg._draw, i, FMT, p),
                       lambda count: sorted({0, 3, 7, count // 2, count // 2 + 4, count - 1}))

    def test_step_list_slides_in(self):
        self.check(text(STEPS), sg.sprite_sheet, lambda i, p: sg.render_steps(i, FMT, p),
                   lambda count: sorted({0, 2, 5, count // 2, count - 1}))

    def test_chapter_card_draws_its_line_out(self):
        def old(item, progress):
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'c.png'
                eg.render(item, FMT, target, progress)
                return Image.open(target).copy()
        self.check(text(CHAPTER), eg.sprite_sheet, old, lambda count: sorted({0, count // 4, count // 2, count - 1}))


if __name__ == '__main__':
    unittest.main()
