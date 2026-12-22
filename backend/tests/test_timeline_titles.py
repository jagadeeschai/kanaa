"""Titles and captions in real exports."""
import math
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from pydantic import ValidationError

from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline, Transform, value_at
from app.services.timeline_service import render_text_image
from tests.timeline_cases import Clips


class MovingTitles(Clips):
    def test_title_follows_its_own_keyframes(self):
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIIIIIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                 'transform': {'keyframes': {'x': [{'t': 0, 'v': 0.25}, {'t': 2, 'v': 0.75}]}}}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [title]}]}
        path = self.render(data, 'title.mp4')
        centres = []
        for number in (3, 30, 57):
            frame = self.frame(path, number, (640, 360)).astype(int)
            columns = np.nonzero(frame[:, :, 0].max(axis=0) > 200)[0]
            centres.append((columns.min() + columns.max()) / 2 / 640)
        for got, want in zip(centres, (0.25 + 0.5 * 3 / 60, 0.5, 0.25 + 0.5 * 57 / 60)):
            self.assertAlmostEqual(got, want, delta=0.03)

    def test_karaoke_words_light_up_in_turn_in_the_export(self):
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        # White words on the left, sung at 0.5 s and 1.2 s; the highlight is pure blue.
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIIII IIIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                 'karaoke': {'color': '#0000ff', 'words': [0.5, 1.2]}}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [title]}]}
        path = self.render(data, 'karaoke.mp4')

        def blue_share(number):
            frame = self.frame(path, number, (640, 360)).astype(int)
            lit = (frame[:, :, 2] > 150) & (frame[:, :, 0] < 120)
            columns = np.nonzero(lit.any(axis=0))[0]
            return 0 if not len(columns) else columns.max() / 640
        before, first, both = blue_share(6), blue_share(27), blue_share(50)
        self.assertEqual(before, 0, 'nothing lit before the first word')
        self.assertTrue(0.35 < first < 0.55, f'only the first word lit: {first}')
        self.assertGreater(both, 0.55, 'then both')

    def test_karaoke_words_light_on_the_same_frame_as_the_preview(self):
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        # The preview lights a word once the title's own time reaches it: at 30 fps, frame 9 of the title for 0.3 s.
        words = [0.3, 1.2, 2.1, 3.0]
        title = {'id': 't', 'start': 1.0, 'length': 3.5, 'text': 'III III III III', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                 'karaoke': {'color': '#0000ff', 'words': words}}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 5}]}, {'id': 'words', 'kind': 'text', 'items': [title]}]}
        path = self.render(data, 'karaoke-frames.mp4')

        def blue_edge(number):
            frame = self.frame(path, number, (640, 360)).astype(int)
            columns = np.nonzero(((frame[:, :, 2] > 150) & (frame[:, :, 0] < 120)).any(axis=0))[0]
            return 0 if not len(columns) else int(columns.max())
        for word, at in enumerate(words):
            lit = 30 + math.ceil(at * 30 - 1e-9)
            before, after = blue_edge(lit - 1), blue_edge(lit)
            self.assertGreater(after, before + 20, f'word {word + 1} lights on frame {lit}, not later ({before} -> {after})')

    def test_karaoke_also_lights_words_on_solid_3d_letters(self):
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIIII IIIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                 'depth': {'amount': 0.3}, 'karaoke': {'color': '#0000ff', 'words': [0.5, 1.2]}}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [title]}]}
        path = self.render(data, 'karaoke3d.mp4')
        lit = lambda n: int(((self.frame(path, n, (640, 360))[:, :, 2] > 150) & (self.frame(path, n, (640, 360))[:, :, 0] < 120)).sum())
        self.assertLess(lit(6), 30)
        self.assertGreater(lit(50), lit(27))
        self.assertGreater(lit(27), 30)

    def test_a_look_late_in_a_long_video_matches_and_skips_what_came_before(self):
        import time
        from app.services import render_window
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        clips = [{'id': f'c{n}', 'media_id': 50, 'start': n * 6, 'in': 0, 'out': 6, 'transform': {'keyframes': {'scale': [{'t': 0, 'v': 1}, {'t': 6, 'v': 1.2}]}}} for n in range(20)]
        words = [{'id': f't{n}', 'start': n * 6 + 1, 'length': 4, 'text': 'IIIII IIIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                  'karaoke': {'color': '#0000ff', 'words': [0.5, 2.0]}} for n in range(20)]
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': clips}, {'id': 'words', 'kind': 'text', 'items': words}]}
        timeline = Timeline.model_validate(data)
        cut, moved = render_window.cut(timeline, 110.5, 112)
        self.assertEqual(moved, 110.5)
        self.assertEqual(len(cut.layers[0].items), 1, 'only the clip on screen')
        first = cut.layers[1].items[0]
        self.assertEqual((first.start, first.length), (0, 2.5), 'the title already showing, from where it was')
        self.assertEqual(first.karaoke.words, [0, 0.5], 'its first word already lit, the second still to come')
        self.assertAlmostEqual(cut.layers[0].items[0].model_dump(by_alias=True)['in'], 2.5, places=3, msg='the clip carries on from 2.5 s in')
        began = time.monotonic()
        path = self.render(data, 'late.mp4', window=(110.5, 112))
        quick = time.monotonic() - began
        self.assertLess(quick, 20)
        frame = self.frame(path, 20, (640, 360))
        lit = (frame[:, :, 2] > 150) & (frame[:, :, 0] < 120)
        self.assertGreater(int(lit.sum()), 30, 'the karaoke word is lit in the look')

    def test_a_title_with_hundreds_of_position_keys_exports(self):
        # A followed or kept-clear title carries a key every frame or so; ffmpeg once refused the overlay's x/y expression.
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        times = [round(index * 2 / 499, 4) for index in range(500)]
        keys = {'x': [{'t': t, 'v': round(0.5 + 0.2 * math.sin(math.pi * t), 5)} for t in times],
                'y': [{'t': t, 'v': round(0.5 + 0.15 * math.cos(math.pi * t), 5)} for t in times]}
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIII', 'style': 'shadow', 'position': 'center', 'size': 40, 'color': '#ffffff', 'transform': {'keyframes': keys}}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [title]}]}
        path = self.render(data, 'many-keys.mp4')
        self.assertEqual(self.frame_count(path), 60)
        transform = Transform.model_validate(title['transform'])
        for number in (5, 20, 35, 50):
            frame = self.frame(path, number, (640, 360))
            lit = frame[:, :, 0] > 200
            columns, rows = np.nonzero(lit.any(axis=0))[0], np.nonzero(lit.any(axis=1))[0]
            self.assertAlmostEqual((columns.min() + columns.max()) / 2 / 640, value_at(transform, 'x', number / 30), delta=0.02)
            self.assertAlmostEqual((rows.min() + rows.max()) / 2 / 360, value_at(transform, 'y', number / 30), delta=0.03)

    def test_old_titles_without_a_transform_still_load(self):
        Timeline.model_validate({'layers': [{'id': 'w', 'kind': 'text', 'items': [{'id': 't', 'start': 0, 'length': 1, 'text': 'Hi'}]}]})

    def title_frame(self, name, frame=30, **title):
        image = self.root / 'grey.png'
        Image.new('RGB', (640, 360), (40, 40, 40)).save(image)
        self.facts[50] = MediaFacts(path=image, media_type='image', width=640, height=360)
        text = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIIIIIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff', **title}
        data = {'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 50, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [text]}]}
        # How the title is drawn is the reference (ffmpeg) path's job; the GPU engine's match is tested in test_gpu_render.
        with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            return self.frame(self.render(data, name), frame, (640, 360)).astype(int)

    def test_picture_animations_draw_what_they_say(self):
        enter = lambda preset: {'enter': {'preset': preset, 'duration': 1}}
        lit = lambda frame: frame.min(axis=2) > 200  # White letters on the grey picture.
        rest = lit(self.title_frame('rest.mp4', 45, text='IIIIIIII'))
        columns, rows = np.nonzero(rest.any(axis=0))[0], np.nonzero(rest.any(axis=1))[0]
        left, right, top, bottom = columns.min(), columns.max(), rows.min(), rows.max()
        with self.subTest('reveal: the words wipe in from the left'):
            half = lit(self.title_frame('reveal.mp4', 9, **enter('reveal')))  # e = 0.66: about two thirds shown.
            shown = np.nonzero(half.any(axis=0))[0]
            self.assertLess(abs(shown.min() - left), 3)
            self.assertLess(shown.max(), left + 0.75 * (right - left))
            self.assertGreater(shown.max(), left + 0.5 * (right - left))
        with self.subTest('soft edge: the edge fades over a wide band'):
            frame = self.title_frame('soft.mp4', 15, **enter('soft-edge'))
            letters = frame[(top + bottom) // 2, left:right + 1, 0]
            self.assertGreater(((letters > 70) & (letters < 190)).sum(), 6, 'partly shown letters along the soft edge')
        with self.subTest('line: a line is drawn before the words rise from it'):
            early = lit(self.title_frame('line-early.mp4', 9, **enter('line')))
            band = np.nonzero(early.any(axis=1))[0]
            self.assertTrue(band.size, 'the line shows')
            self.assertGreater(band.min(), bottom - 0.2 * (bottom - top), 'only the line, at the bottom of the words')
            settled = lit(self.title_frame('line-rest.mp4', 45, **enter('line')))
            across = lambda picture: max(picture[row, left:right + 1].mean() for row in range(bottom - 8, min(359, bottom + 30)))
            self.assertGreater(across(settled), 0.95, 'a line right across, under the words')
            self.assertLess(across(rest), 0.9, 'the plain title has gaps between its letters')
        with self.subTest('chromatic: red and blue copies either side'):
            frame = self.title_frame('chromatic.mp4', 6, **enter('chromatic'))
            red = (frame[..., 0] > 150) & (frame[..., 1] < 110) & (frame[..., 2] < 110)
            blue = (frame[..., 2] > 150) & (frame[..., 0] < 110) & (frame[..., 1] < 110)
            self.assertGreater(red.sum(), 30); self.assertGreater(blue.sum(), 30)
            self.assertLess(np.nonzero(red.any(axis=0))[0].mean(), np.nonzero(blue.any(axis=0))[0].mean(), 'red to the left of blue')
        with self.subTest('prism: rainbow copies'):
            frame = self.title_frame('prism.mp4', 12, **enter('prism'))  # Fully seen, copies still apart.
            yellow = (frame[..., 0] > 150) & (frame[..., 1] > 130) & (frame[..., 2] < 110)
            cyan = (frame[..., 2] > 150) & (frame[..., 1] > 130) & (frame[..., 0] < 110)
            self.assertGreater(yellow.sum(), 20); self.assertGreater(cyan.sum(), 20)
        with self.subTest('echo: fading copies below the words'):
            frame = self.title_frame('echo.mp4', 9, **enter('echo'))
            plain = self.title_frame('echo-plain.mp4', 45)
            below = lambda picture: picture[bottom + 1:, left:right + 1].sum()
            self.assertGreater(below(frame), below(plain) * 1.02, 'more light below the words than the plain title has')
        with self.subTest('every picture animation settles to the plain title'):
            plain = self.title_frame('rest-again.mp4', 45).astype(int)
            for preset in ('reveal', 'soft-edge', 'chromatic', 'prism', 'echo'):
                settled = self.title_frame(f'{preset}-settled.mp4', 45, **enter(preset)).astype(int)
                self.assertLess(np.abs(settled - plain).mean(), 1.0, preset)

    def test_a_title_leaning_back_narrows_towards_its_top_in_perspective(self):
        flat = self.title_frame('flat-title.mp4')
        leaning = self.title_frame('leaning-title.mp4', transform={'tilt_x': 60})

        def width_of(frame, row):
            lit = np.nonzero(frame[row, :, 0] > 200)[0]
            return lit.max() - lit.min() if lit.size else 0
        rows = np.nonzero((leaning[:, :, 0] > 200).any(axis=1))[0]
        self.assertTrue(rows.size, 'the leaning title is drawn')
        top, bottom = rows.min() + 2, rows.max() - 2
        self.assertLess(width_of(leaning, top), width_of(leaning, bottom) * 0.98, 'further away at the top, so narrower')
        self.assertLess(rows.max() - rows.min(), np.ptp(np.nonzero((flat[:, :, 0] > 200).any(axis=1))[0]), 'leaning back makes it shorter')
        self.assertLess(np.abs(width_of(flat, 180) - width_of(self.title_frame('flat-again.mp4'), 180)), 2)

    def test_a_title_locked_to_the_scene_moves_with_the_camera(self):
        rng = np.random.default_rng(3)
        world = np.kron(rng.integers(0, 200, (45, 110, 3)), np.ones((20, 20, 1))).astype(np.uint8)
        world = (world // 2 + (rng.random(world.shape) * 60).astype(np.uint8)).astype(np.uint8)
        frames = self.root / 'pan'
        frames.mkdir()
        for n in range(60):
            Image.fromarray(world[100:460, 100 + n * 4:740 + n * 4]).save(frames / f'{n:03d}.png')  # The camera pans right, 4 px a frame.
        clip = self.root / 'pan.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '30', '-i', str(frames / '%03d.png'), '-pix_fmt', 'yuv420p', '-crf', '12', str(clip)], check=True)
        self.facts[60] = MediaFacts(path=clip, media_type='video', width=640, height=360, duration=2.0, fps=30)
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'IIII', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff'}
        made = lambda name, **extra: self.render({'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 60, 'start': 0, 'in': 0, 'out': 2}]}, {'id': 'words', 'kind': 'text', 'items': [{**title, **extra}]}]}, name)

        def centre(path, number):
            frame = self.frame(path, number, (640, 360)).astype(int)
            lit = np.nonzero(((frame > 245).all(axis=2)).any(axis=0))[0]
            return (lit.min() + lit.max()) / 2
        pinned, flat = made('pinned.mp4', pin={'clip_id': 'a', 'at': 0.5}), made('unpinned.mp4')
        self.assertAlmostEqual(centre(flat, 45) - centre(flat, 15), 0, delta=1.5)
        self.assertAlmostEqual(centre(pinned, 45) - centre(pinned, 15), -120, delta=4, msg='30 frames of a 4 px pan move it 120 px left, with the scene')

    def test_depth_shows_the_sides_in_their_colour_behind_the_letters(self):
        plain = self.title_frame('no-depth.mp4', transform={'tilt_x': 35})
        deep = self.title_frame('depth.mp4', transform={'tilt_x': 35}, depth={'amount': 1, 'color': '#ff0000', 'light': 1})
        reddish = lambda frame: ((frame[:, :, 0] > 90) & (frame[:, :, 1] < 70)).sum()
        self.assertEqual(reddish(plain), 0)
        self.assertGreater(reddish(deep), 200, 'the extruded sides show in red')

    def test_cinema_presets_rise_and_push_through_settle_where_they_should(self):
        # Push-through ends upright; rise-behind settles back onto a floor plane, tilted 68 degrees (as animation.ts).
        for preset, rest in (('rise-behind', {'transform': {'tilt_x': 68}}), ('push-through', {})):
            early = self.title_frame(f'{preset}-early.mp4', 4, enter={'preset': preset, 'duration': 1})
            rested = self.title_frame(f'{preset}-rest.mp4', 45, enter={'preset': preset, 'duration': 1})
            still = self.title_frame(f'{preset}-still.mp4', 45, **rest)
            self.assertLess(np.abs(rested - still).mean(), 1.5, f'{preset} ends exactly as the still title in its resting pose')
            self.assertGreater(np.abs(early - still).mean(), 1, f'{preset} starts elsewhere')


class Captions(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def stack(self, highlight='#ffd400', words=None):
        grey = self.root / 'grey-captions.png'
        Image.new('RGB', (640, 360), (60, 60, 60)).save(grey)
        self.facts[90] = MediaFacts(path=grey, media_type='image', width=640, height=360)
        caption = {'id': 'c1', 'start': 0.5, 'length': 1.5, 'words': words or [{'w': 'ONE', 's': 0}, {'w': 'TWO', 's': 0.5}, {'w': 'THREE', 's': 1.0}]}
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 90, 'start': 0, 'in': 0, 'out': 2.5}]},
                                                  {'id': 'subs', 'kind': 'captions', 'highlight': highlight, 'size': 60, 'items': [caption]}]}

    def yellow(self, frame):
        """Pixels of the highlight colour: bright red and green, little blue."""
        return int(((frame[:, :, 0] > 200) & (frame[:, :, 1] > 170) & (frame[:, :, 2] < 90)).sum())

    def white(self, frame):
        return int(((frame[:, :, 0] > 220) & (frame[:, :, 1] > 220) & (frame[:, :, 2] > 220)).sum())

    def test_the_spoken_word_lights_up_and_moves_along(self):
        path = self.render(self.stack(), 'captions.mp4')
        before, first, second, after = (self.frame(path, number, (640, 360)) for number in (5, 20, 35, 70))
        self.assertEqual(self.white(before) + self.yellow(before), 0)
        self.assertGreater(self.yellow(first), 50)
        self.assertGreater(self.white(first), 50)
        self.assertGreater(self.yellow(second), 50)
        # A different word is lit: the yellow moves to the right of where it was.
        columns = lambda frame: np.nonzero(((frame[:, :, 0] > 200) & (frame[:, :, 1] > 170) & (frame[:, :, 2] < 90)).any(axis=0))[0].mean()
        self.assertGreater(columns(second), columns(first))
        self.assertEqual(self.white(after) + self.yellow(after), 0)

    def test_without_highlight_every_word_is_plain(self):
        frame = self.frame(self.render(self.stack(highlight=None), 'plain.mp4'), 35, (640, 360))
        self.assertEqual(self.yellow(frame), 0)
        self.assertGreater(self.white(frame), 100)

    def test_words_must_stay_inside_their_caption(self):
        with self.assertRaises(ValidationError):
            Timeline.model_validate(self.stack(words=[{'w': 'late', 's': 2}]))


class BehindShape(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def test_the_title_hides_behind_the_drawn_part_only(self):
        scene = self.root / 'hills.png'
        Image.new('RGB', (640, 360), (40, 90, 50)).save(scene)
        self.facts[97] = MediaFacts(path=scene, media_type='image', width=640, height=360)
        title = {'id': 't', 'start': 0, 'length': 1, 'text': 'MOUNTAINS', 'style': 'shadow', 'position': 'center', 'size': 90, 'color': '#ffffff'}
        front = {'id': 'f', 'media_id': 97, 'start': 0, 'in': 0, 'out': 1, 'muted': True, 'shape_mask': {'points': [[0, 0], [0.5, 0], [0.5, 1], [0, 1]], 'feather': 0}}
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 97, 'start': 0, 'in': 0, 'out': 1}]},
                                                  {'id': 'words', 'kind': 'text', 'items': [title]}, {'id': 'front', 'kind': 'video', 'items': [front]}]}
        frame = self.frame(self.render(data, 'behind.mp4'), 10, (640, 360))
        white = (frame > 200).all(axis=2)
        self.assertEqual(int(white[:, :310].sum()), 0, 'hidden on the left, behind the drawn part')
        self.assertGreater(int(white[:, 330:].sum()), 200, 'seen on the right')
        for got, want in zip(frame[180, 100], (40, 90, 50)):
            self.assertAlmostEqual(int(got), want, delta=8)

    def test_a_shape_must_stay_on_the_frame(self):
        with self.assertRaises(ValidationError):
            Timeline.model_validate({'layers': [{'id': 'v', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'out': 1, 'shape_mask': {'points': [[0, 0], [3, 0], [0, 1]]}}]}]})


class TitleTemplates(unittest.TestCase):
    def draw(self, **look):
        from app.services.timeline_schema import Format, Text
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'title.png'
            render_text_image(Text(id='t', start=0, length=1, **look), Format(width=640, height=360, fps=30), target)
            return np.array(Image.open(target).convert('RGBA'))

    def rows(self, picture):
        lit = np.nonzero(picture[:, :, 3].max(axis=1) > 128)[0]
        return lit.min(), lit.max()

    def test_a_plain_title_draws_exactly_as_before(self):
        from app.services.timeline_schema import Text
        self.assertFalse(Text(id='t', start=0, length=1, text='Hi', subtitle_spacing=4).designed)
        plain = self.draw(text='Hello', style='band', position='bottom', size=44)
        again = self.draw(text='Hello', style='band', position='bottom', size=44, subtitle_spacing=4)
        self.assertTrue((plain == again).all())

    def test_a_subtitle_adds_a_smaller_second_line_in_its_own_colour(self):
        alone = self.draw(text='TITLE', style='outline', position='center', size=60, align='left')
        both = self.draw(text='TITLE', subtitle='small line', subtitle_color='#ff0000', style='outline', position='center', size=60, align='left')
        self.assertGreater(self.rows(both)[1] - self.rows(both)[0], (self.rows(alone)[1] - self.rows(alone)[0]) * 1.4)
        red = (both[:, :, 0] > 200) & (both[:, :, 1] < 60) & (both[:, :, 3] > 200)
        self.assertGreater(int(red.sum()), 50)
        self.assertLess(np.nonzero(red.any(axis=1))[0].min(), self.rows(both)[1] + 1)

    def test_alignment_moves_the_block(self):
        columns = lambda picture: np.nonzero(picture[:, :, 3].max(axis=0) > 128)[0]
        left, right = self.draw(text='EDGE', align='left', style='shadow'), self.draw(text='EDGE', align='right', style='shadow')
        self.assertLess(columns(left).max(), 320)
        self.assertGreater(columns(right).min(), 320)

    def test_fonts_change_their_own_script_only(self):
        plain = self.draw(text='Dream கனவு', subtitle='கனவு', style='shadow')
        english = self.draw(text='Dream கனவு', subtitle='கனவு', style='shadow', font='Georgia')
        tamil = self.draw(text='Dream கனவு', subtitle='கனவு', style='shadow', tamil_font='Arima')
        self.assertFalse((plain == english).all(), 'an English font changes the English line')
        self.assertFalse((plain == tamil).all(), 'a Tamil font changes the Tamil line')
        tamil_only = self.draw(text='கனவு வணக்கம்', style='shadow', align='left')
        self.assertTrue((tamil_only == self.draw(text='கனவு வணக்கம்', style='shadow', align='left', font='Georgia')).all(), 'Tamil text ignores the English font')

    def test_font_names_cannot_carry_formatting(self):
        from app.services.timeline_schema import Text
        with self.assertRaises(ValidationError):
            Text(id='t', start=0, length=1, text='x', font='Futura}{\\fs300')

    def test_every_bundled_tamil_font_is_found(self):
        bundled = self.draw(text='கனவு', style='shadow', tamil_font='Noto Sans Tamil')
        for family in ('Arima', 'Kavivanar', 'Baloo Thambi 2', 'Catamaran', 'Pavanam', 'Hind Madurai'):
            with self.subTest(family=family):
                self.assertFalse((self.draw(text='கனவு', style='shadow', tamil_font=family) == bundled).all())

    def test_typed_text_cannot_become_formatting(self):
        picture = self.draw(text='{\\fs200}A', subtitle='{\\c&H0000FF&}b', style='shadow')
        self.assertLess(self.rows(picture)[1] - self.rows(picture)[0], 200)


class CaptionPlaces(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def test_one_caption_can_move_to_the_top_and_the_preview_image_agrees(self):
        captions = [{'id': 'low', 'start': 0, 'length': 1, 'words': [{'w': 'HELLO', 's': 0}]},
                    {'id': 'high', 'start': 1, 'length': 1, 'words': [{'w': 'HELLO', 's': 0}], 'position': 'top'}]
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 6, 'start': 0, 'in': 0, 'out': 2}]},
                                                   {'id': 'subs', 'kind': 'captions', 'size': 60, 'highlight': None, 'items': captions}]}
        target = self.render(data, 'caption-places.mp4')

        def white_rows(picture):
            rows = np.where((picture.min(axis=2) > 225).sum(axis=1) > 3)[0]
            self.assertTrue(len(rows), 'the caption is drawn')
            return rows.mean() / picture.shape[0]
        self.assertGreater(white_rows(self.frame(target, 15, (640, 360))), 0.6, 'the layer puts captions at the bottom')
        self.assertLess(white_rows(self.frame(target, 45, (640, 360))), 0.4, 'this caption moved to the top')
        with self.assertRaises(ValidationError):
            Timeline.model_validate({**data, 'layers': [data['layers'][0], {**data['layers'][1], 'items': [{**captions[1], 'position': 'left'}]}]})


if __name__ == '__main__':
    unittest.main()
