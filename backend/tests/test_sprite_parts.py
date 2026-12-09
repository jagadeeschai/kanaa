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
COUNT = {'id': 'n', 'start': 0, 'length': 3, 'text': 'n', 'color': '#7cc8f0', 'enter': {'preset': 'reveal', 'duration': 1.5},
         'graphic': {'kind': 'count-up', 'style': 'dark-band', 'from': [.5, .5], 'to': [.5, .4], 'width': .3, 'height': .2,
                     'count_from': 0, 'count_to': 1250000, 'prefix': '₹', 'suffix': '+', 'label': 'credits saved', 'indian_grouping': True}}
CHAPTER = {'id': 'h', 'start': 0, 'length': 3, 'text': 'The blocks', 'color': '#7cc8f0', 'enter': {'preset': 'reveal', 'duration': .8},
           'graphic': {'kind': 'chapter-card', 'style': 'dark-band', 'card_mode': 'full', 'from': [.5, .5], 'to': [.5, .5], 'width': .5, 'height': .3}}


def text(data, **graphic):
    data = json.loads(json.dumps(data))
    data['graphic'].update(graphic)
    return Text.model_validate(data)


def lay(sheet, state) -> Image.Image:
    """laidSprites on the CPU: each sprite at its origin plus offset, cut at its clip, faded by its strength."""
    from app.services.sprite_parts import _clipped
    canvas = Image.new('RGBA', (FMT.width, FMT.height))
    for n, strength, dx, dy, clip, *cut in sheet['states'][state]:
        sprite = Image.open(sheet['paths'][int(n)]).convert('RGBA')
        x, y = sheet['origins'][int(n)][0] + dx, sheet['origins'][int(n)][1] + dy
        layer = Image.new('RGBA', canvas.size)
        layer.alpha_composite(sprite, (round(x), round(y)))
        if clip >= 0:
            layer = layer.crop((0, 0, max(0, round(clip + dx)), FMT.height)).crop((0, 0, FMT.width, FMT.height))
        if cut:  # As spriteCut: the clip moved with the sprite.
            mode, a, b, c, d = cut
            layer = _clipped(layer, ('rect', a + dx, b + dy, c + dx, d + dy) if mode == 1 else ('soft', a + dx + .25, b) if mode == 2 else ('sweep', a + dx, b + dy, c, d))
        layer.putalpha(layer.getchannel('A').point(lambda v: round(v * strength)))
        canvas.alpha_composite(layer)
    post = sheet['post'] or {}
    if post.get('shadow'):
        canvas = shadowed(canvas, FMT)
    if post.get('board'):
        if post.get('chalk'):
            grain = np.asarray(Image.open(post['chalk']), np.float32)[..., None] / 255
            canvas = Image.fromarray((premultiplied(canvas) * grain).round().astype(np.uint8), 'RGBa').convert('RGBA')
        board = Image.open(post['board']).convert('RGBA')
        board.alpha_composite(canvas)
        canvas = board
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

    def test_count_up_from_letters(self):
        # The number is laid letter by letter, each letter drawn once; within half a pixel of the whole number drawn.
        def old(item, progress):
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'n.png'
                eg.render(item, FMT, target, progress)
                return Image.open(target).copy()
        for style in ('dark-band', 'clean'):
            self.check(text(COUNT, style=style), eg.sprite_sheet, old, lambda count: sorted({0, 4, count // 2, count - 1}))
        with tempfile.TemporaryDirectory() as folder:
            sheet = eg.sprite_sheet(text(COUNT, style='clean'), FMT, FMT.fps, 90, folder, 'n')
            self.assertLess(len(sheet['paths']), 20)  # Ten digits, the comma, ₹, + and the label, not a picture per state.


def lower_third(style='dark-band'):
    return Text.model_validate({'id': 'l', 'start': 0, 'length': 3, 'text': 'கனா Kanaa', 'color': '#ffffff', 'size': 44,
                                'enter': {'preset': 'reveal', 'duration': 1}, 'exit': {'preset': 'reveal', 'duration': .4},
                                'graphic': {'kind': 'lower-third', 'style': style, 'from': [.07, .78], 'to': [.07, .78], 'width': .42, 'height': .14,
                                            'role': 'இயக்குநர் · Director'}})


def board_steps(style='chalkboard'):
    from test_board_graphics import steps
    data = steps(style).model_dump(by_alias=True)
    data['graphic']['step_times'] = [0, .5, 1.0]
    return Text.model_validate(data)


def board_diagram(style='chalkboard'):
    from test_diagram_graphics import RICH, sample
    data = sample(**RICH).model_dump(by_alias=True)
    data['enter'] = None
    data['graphic'].update(style=style, step_times=[0, .3, .6, .9, 1.1, 1.3])
    return Text.model_validate(data)


def charts():
    from test_chart_graphics import bar_item, line_item, pie_item
    from app.services import chart_graphics as charts
    return [(bar_item(), charts._draw_bar), (bar_item('vertical'), charts._draw_bar), (line_item(), charts._draw_line), (pie_item(), charts._draw_pie)]


class BoardsChartsAndLowerThirds(unittest.TestCase):
    """Boards, charts, timeline bars and lower thirds from parts: the same as the whole pictures they were drawn as, and
    their sheets laid as the engine lays them (clips, the chalk's grain, the board) the same as the CPU picture."""
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(Path(__file__).parent))

    def test_charts_and_timeline_bars_match_their_whole_drawings(self):
        from app.services import chart_graphics as cgr, timeline_graphics as tg
        from test_sequence_graphics import timeline_item
        for style in ('documentary', 'clean'):
            for item, old in charts():
                item = text(item.model_dump(by_alias=True), style=style)
                render = {'bar-chart': cgr.render_bar_chart, 'line-chart': cgr.render_line_chart, 'pie-chart': cgr.render_pie_chart}[item.graphic.kind]
                count = eg.state_count(item, FMT.fps)
                for state in sorted({0, count // 5, count // 2, count - 1}):
                    want, got = premultiplied(_smooth(old, item, FMT, state / (count - 1))), premultiplied(render(item, FMT, state / (count - 1)))
                    self.assertLess(np.abs(want - got).mean(), .5, f'{item.graphic.kind} {style} state {state}')
            item = text(timeline_item().model_dump(by_alias=True), style=style)
            times = tg.timeline_states(item, FMT.fps)
            for state in (0, 5, len(times) // 2, len(times) - 1):
                want = premultiplied(_smooth(tg._draw_timeline, item, FMT, times[state]))
                got = premultiplied(tg.render_timeline_bar(item, FMT, state / (len(times) - 1)))
                self.assertLess(np.abs(want - got).mean(), .5, f'timeline {style} state {state}')

    def test_boards_match_their_whole_drawings(self):
        # Step lists written on and diagrams drawn by hand, the pen moved along, against the per-state drawing they replace.
        from app.services import board_graphics as bg, diagram_graphics as dg
        for style in ('chalkboard', 'whiteboard'):
            for item, old in ((board_steps(style), lambda item, fmt, p: sg._draw_steps(item, fmt, sg.step_states(item, fmt.fps)[min(len(sg.step_states(item, fmt.fps)) - 1, round(p * (len(sg.step_states(item, fmt.fps)) - 1)))])),
                              (board_diagram(style), dg._draw)):
                count = eg.state_count(item, FMT.fps)
                for state in range(0, count, max(1, count // 9)):
                    with bg.drawing_on_board(style):
                        want = premultiplied(_smooth(old, item, FMT, state / (count - 1)))
                    got = premultiplied(sg.render_steps(item, FMT, state / (count - 1)) if item.graphic.kind == 'step-list' else dg.render_diagram(item, FMT, state / (count - 1)))
                    self.assertLess(np.abs(want - got).mean(), .5, f'{item.graphic.kind} {style} state {state}')

    def test_sheets_laid_as_the_engine_lays_them(self):
        def old(item, progress):
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / 'g.png'
                eg.render(item, FMT, target, progress)
                return Image.open(target).copy()
        everything = lambda count: sorted({0, 2, count // 4, count // 2, count * 3 // 4, count - 1})
        for item in [board_steps(), board_steps('whiteboard'), board_diagram(), text(CODE, style='chalkboard'), text(COUNT, style='whiteboard'),
                     text(CHAPTER, style='chalkboard'), lower_third(), lower_third('documentary')] + [chart for chart, _ in charts()]:
            self.check(item, eg.sprite_sheet, old, everything, limit=1.5)

    def check(self, item, sprite_sheet, old, states, limit):
        SpriteParts.check(self, item, sprite_sheet, old, states, limit)

    def test_a_board_is_laid_once_not_per_state(self):
        with tempfile.TemporaryDirectory() as folder:
            item = board_steps()
            sheet = eg.sprite_sheet(item, FMT, FMT.fps, round(item.length * FMT.fps), folder, 's')
            self.assertTrue(Path(sheet['post']['board']).exists() and Path(sheet['post']['chalk']).exists())
            self.assertGreater(len(set(sheet['shown'])), 20)
            self.assertLess(len(sheet['paths']), 8)  # Three steps, the lit one, the pen: not a picture per state.

    def test_these_graphics_are_laid_from_sprites(self):
        for item in [board_steps(), board_diagram(), lower_third(), text(CHAPTER, style='whiteboard')] + [chart for chart, _ in charts()]:
            self.assertTrue(eg.on_sprites(item), item.graphic.kind)


class SpritesOnTheGpu(unittest.TestCase):
    """The engine's sprites against the ffmpeg export of the same CPU pictures (Mac only)."""
    def test_backlight_softened_on_the_gpu(self):
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from test_sequence_graphics import compare_gpu
        for size in (.4, 1.0):  # A full-frame light is softened out past the frame's edges as Pillow does.
            light = lambda size=size: text({'id': 'b', 'start': 0, 'length': 1.5, 'text': 'b', 'color': '#5aa0e6', 'enter': {'preset': 'fade', 'duration': .3},
                                            'graphic': {'kind': 'backlight', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': size, 'height': size, 'dim': .45}})
            self.assertGreater(compare_gpu(light, 'clean', 480, 270)[0], 42)

    def test_count_up_on_the_gpu(self):
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from test_sequence_graphics import compare_gpu
        self.assertGreater(compare_gpu(lambda: text(COUNT), 'dark-band', 480, 270)[0], 36)


    def test_boards_charts_and_lower_thirds_on_the_gpu(self):
        # Worst frame's PSNR against the ffmpeg export of the CPU pictures. Hard chalk-frame and ink edges on a
        # board lose most to the two encoders' chroma; diagrams elsewhere measure 32-35 dB the same way.
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from test_sequence_graphics import compare_gpu
        light = lambda: text({'id': 'b', 'start': 0, 'length': 1.5, 'text': 'b', 'color': '#5aa0e6', 'enter': {'preset': 'reveal', 'duration': 1},
                              'graphic': {'kind': 'backlight', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .5, 'height': .5, 'dim': .45}})
        for make, style, least in ((board_steps, 'chalkboard', 33.5), (board_steps, 'whiteboard', 33), (board_diagram, 'chalkboard', 29),
                                   (lambda: text(CODE), 'chalkboard', 31.5), (lambda: text(COUNT), 'whiteboard', 39), (lambda: text(CHAPTER), 'chalkboard', 31.5),
                                   (light, 'neon', 43), (light, 'chalkboard', 36.5), (lower_third, 'dark-band', 36), (lower_third, 'documentary', 35)):
            self.assertGreater(compare_gpu(make, style, 480, 270)[0], least, f'{make().graphic.kind} {style}')


if __name__ == '__main__':
    unittest.main()
