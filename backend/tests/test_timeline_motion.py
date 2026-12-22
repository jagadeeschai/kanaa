"""Entrances, exits, moves and transitions land where the maths says, in real exports."""
import json
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from app.services.animation import LOOKS, look_at
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Transform, value_at
from tests.timeline_cases import Clips, probe_frames


class Animations(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mark = cls.root / 'mark.png'
        picture = Image.new('RGB', (640, 360), (0, 0, 0))
        picture.paste((255, 255, 255), (280, 140, 360, 220))
        picture.save(cls.mark)
        cls.facts[7] = MediaFacts(path=cls.mark, media_type='image', width=640, height=360)

    def timeline(self, **clip):
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 7, 'start': 0, 'in': 0, 'out': 2, **clip}]}]}

    def center(self, frame):
        rows, columns = np.where(frame[:, :, 1] > 40)
        return (columns.mean(), rows.mean(), len(rows))

    def size(self):
        return (640, 360)

    def test_letters_match_the_shared_math(self):
        from app.services.animation import letter_look
        expected = json.loads((Path(__file__).parents[2] / 'timeline/fixtures/animation.expected.json').read_text())
        for preset, rows in expected['letters'].items():
            for row in rows:
                look = letter_look(preset, row['p'], row['index'], row['count'], row['u'])
                for key in ('dx', 'dy', 'scale', 'opacity'):
                    self.assertAlmostEqual(look[key], row[key], places=9)

    def test_presets_match_the_shared_math(self):
        expected = json.loads((Path(__file__).parents[2] / 'timeline/fixtures/animation.expected.json').read_text())
        for preset, rows in expected['presets'].items():
            for row in rows:
                look = look_at(preset, row['p'])
                for key, value in look.items():
                    self.assertAlmostEqual(value, row[key], places=9)

    def test_every_preset_lands_where_the_math_says(self):
        for preset in ('slide-up', 'slide-left', 'zoom', 'pop', 'bounce', 'ground-rise', 'blast', 'magic-form', 'magic-vanish', 'particle-form'):
            with self.subTest(preset=preset):
                target = self.render(self.timeline(enter={'preset': preset, 'duration': 1}), f'{preset}.mp4')
                for frame_number in (12, 21):
                    look = look_at(preset, frame_number / 30)
                    frame = self.frame(target, frame_number, self.size())
                    x, y, _ = self.center(frame)
                    self.assertAlmostEqual(x, 320 * (1 + 2 * look['dx']) - 0.5, delta=3)
                    self.assertAlmostEqual(y, 180 + 360 * look['dy'] - 0.5, delta=3)

    def test_fly_through_and_rapid_zoom_grow_the_picture_as_the_math_says(self):
        """Measured on the rendered frames: the white square's width follows each preset's scale, in and out."""
        for preset in ('fly-through', 'rapid-zoom'):
            for side in ('enter', 'exit'):
                with self.subTest(preset=preset, side=side):
                    target = self.render(self.timeline(**{side: {'preset': preset, 'duration': 1}}), f'{preset}-{side}.mp4')
                    for frame_number in ((12, 24) if side == 'enter' else (36, 45)):
                        p = frame_number / 30 if side == 'enter' else (60 - frame_number) / 30
                        look = look_at(preset, p)
                        frame = self.frame(target, frame_number, self.size())
                        row = frame[180, :, 1] > 100
                        if look['opacity'] < 0.5 or 80 * look['scale'] > 600:
                            continue  # Faded, or wider than the frame: nothing to measure.
                        self.assertAlmostEqual(row.sum(), 80 * look['scale'], delta=8 + 80 * look['scale'] * 0.08)

    def test_zoomed_clip_slides_in_as_a_cropped_frame(self):
        target = self.render(self.timeline(enter={'preset': 'slide-left', 'duration': 1}, transform={'scale': 2}))
        look = look_at('slide-left', 0.3)
        frame = self.frame(target, 9, self.size())
        edge = round(640 * look['dx'])
        # The enlarged white square would reach the left edge if the overflow were kept.
        self.assertEqual(frame[180, max(0, edge - 8), 1], 0)
        self.assertGreater(frame[180, min(639, edge + 320), 1], 200)

    def test_transition_keeps_length_and_cut(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2},
            {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': 'wipe', 'duration': 1}}]}]}
        target = self.render(data)
        self.assertEqual(probe_frames(target), 120)
        middle = self.frame(target, 60, self.size())[180]
        self.assertGreater(middle[120, 0], 200)  # Red on the left.
        self.assertGreater(middle[520, 2], 200)  # Blue on the right.

    def transition_frame(self, transition, number=60):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2},
            {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'duration': 1, **transition}}]}]}
        return self.frame(self.render(data, f"{transition['kind']}-{transition.get('direction')}-{number}.mp4"), number, self.size())

    def test_wipes_and_slides_go_the_chosen_way(self):
        red = lambda pixel: pixel[0] > 200 and pixel[2] < 60
        blue = lambda pixel: pixel[2] > 200 and pixel[0] < 60
        for kind in ('wipe', 'slide'):
            for direction, old_at, new_at in (('right', (180, 520), (180, 120)), ('up', (60, 320), (300, 320)), ('down', (300, 320), (60, 320)), ('left', (180, 120), (180, 520))):
                with self.subTest(kind=kind, direction=direction):
                    frame = self.transition_frame({'kind': kind, 'direction': direction})
                    self.assertTrue(red(frame[old_at]), f'the old clip still at {old_at}')
                    self.assertTrue(blue(frame[new_at]), f'the new clip already at {new_at}')

    def test_circles_open_from_the_middle_and_close_from_the_edges(self):
        opening = self.transition_frame({'kind': 'circle-open'})
        self.assertGreater(opening[180, 320, 2], 200, 'new in the middle')
        self.assertGreater(opening[5, 5, 0], 200, 'old in the corner')
        closing = self.transition_frame({'kind': 'circle-close'})
        self.assertGreater(closing[180, 320, 0], 200, 'old in the middle')
        self.assertGreater(closing[10, 90, 2], 200, 'new near the corner (inside the narrower blue picture)')

    def test_a_cross_blur_blurs_the_mix_most_at_its_middle(self):
        data = lambda kind: {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 7, 'start': 0, 'in': 0, 'out': 2},
            {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': kind, 'duration': 1}}]}]}
        sharpness = lambda frame: np.abs(np.diff(frame[..., 1], axis=1)).max()
        fade, blur = self.render(data('crossfade'), 'fade.mp4'), self.render(data('cross-blur'), 'cross-blur.mp4')
        self.assertLess(sharpness(self.frame(blur, 60, self.size())), sharpness(self.frame(fade, 60, self.size())) * 0.5, "the white square's edge is soft halfway")
        self.assertLess(np.abs(self.frame(blur, 20, self.size()) - self.frame(fade, 20, self.size())).mean(), 1, 'and sharp before the transition')

    def test_moving_transitions_keep_the_length_and_go_from_old_to_new(self):
        red = lambda frame: ((frame[..., 0] > 180) & (frame[..., 2] < 80)).mean()
        blue = lambda frame: ((frame[..., 2] > 180) & (frame[..., 0] < 80)).mean()
        middle = {
            'spin-in': lambda f: blue(f[150:210, 290:350]) > 0.9 and red(f[:20, :20]) > 0.9,  # The new clip small in the middle.
            'spin-out': lambda f: red(f[150:210, 290:350]) > 0.9 and blue(f[:40, 100:140]) > 0.9,
            'doorway': lambda f: red(f[:, :140]) > 0.9 and red(f[:, 500:]) > 0.9 and blue(f[150:210, 290:350]) > 0.9,
            'puzzle-left': lambda f: 0.2 < blue(f) < 0.8 and blue(f[:, 520:]) > blue(f[:, :120]),  # From the right, so more in on the right.
            'puzzle-right': lambda f: 0.2 < blue(f) < 0.8 and blue(f[:, :120]) >= blue(f[:, 520:]),
            'mosaic': lambda f: red(f) > 0.1 and blue(f) > 0.1,
            'ripple': lambda f: 100 < f[180, 320, 0] < 150 and 100 < f[180, 320, 2] < 150,
            'cross-zoom': lambda f: 100 < f[180, 320, 0] < 150 and 100 < f[180, 320, 2] < 150,
            'cube': lambda f: red(f[120:240, 40:280]) > 0.9 and blue(f[120:240, 400:580]) > 0.9,  # Old face left, new right.
            'swap': lambda f: red(f[150:210, 20:120]) > 0.9 and blue(f[150:210, 380:560]) > 0.9,  # Apart, the new in front.
            'page-curl-left': lambda f: f[180, 160].min() > 180 and blue(f[:, 360:580]) > 0.9,  # The flap's paper over the left.
            'page-curl-right': lambda f: f[180, 480].min() > 180 and blue(f[:, 60:280]) > 0.9,
        }
        for kind, check in middle.items():
            with self.subTest(kind=kind):
                data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
                    {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2},
                    {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': kind, 'duration': 1}}]}]}
                target = self.render(data, f'{kind}.mp4')
                self.assertEqual(probe_frames(target), 120)
                self.assertGreater(red(self.frame(target, 44, self.size())), 0.95, 'the old clip before')
                self.assertGreater(blue(self.frame(target, 76, self.size())), 0.7, 'the new clip after (inside its side bars)')
                self.assertTrue(check(self.frame(target, 60, self.size())), 'halfway')

    def test_transition_past_the_start_of_a_source_holds_its_first_frame(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2},
            {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': 'crossfade', 'duration': 2}}]}]}
        self.assertEqual(probe_frames(self.render(data)), 120)

    def test_transition_replaces_the_enter_animation(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2, 'exit': {'preset': 'fade', 'duration': 1}},
            {'id': 'b', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'enter': {'preset': 'fade', 'duration': 1}, 'transition_in': {'kind': 'wipe', 'duration': 0.5}}]}]}
        frame = self.frame(self.render(data), 70, self.size())
        self.assertGreater(frame[180, 320, 2], 200)

    def test_fill_keeps_source_detail(self):
        source = self.root / 'fine.png'
        lines = np.zeros((1440, 2560, 3), dtype=np.uint8)
        lines[:, ::8] = 255
        lines[:, 1::8] = 255
        lines[:, 2::8] = 255
        lines[:, 3::8] = 255
        Image.fromarray(lines).save(source)
        self.facts[8] = MediaFacts(path=source, media_type='image', width=2560, height=1440)
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 8, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': 4}}]}]}
        row = self.frame(self.render(data), 5, self.size())[180, :, 1]
        self.assertGreater(int(row.max()) - int(row.min()), 120)

    def test_rotation_turns_clockwise_about_the_center(self):
        bar = self.root / 'bar.png'
        picture = Image.new('RGB', (640, 360), (0, 0, 0))
        picture.paste((255, 255, 255), (400, 170, 600, 190))  # A bar to the right of center.
        picture.save(bar)
        self.facts[10] = MediaFacts(path=bar, media_type='image', width=640, height=360)
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 10, 'start': 0, 'in': 0, 'out': 1, 'transform': {'rotation': 90, 'scale': 0.5}}]}]}
        x, y, _ = self.center(self.frame(self.render(data), 5, self.size()))
        self.assertAlmostEqual(x, 320, delta=4)
        self.assertGreater(y, 220)  # Clockwise on screen carries right to down.

    def test_rotation_keyframes_follow_the_curve(self):
        bar = self.root / 'dot.png'
        picture = Image.new('RGB', (640, 360), (0, 0, 0))
        picture.paste((255, 255, 255), (470, 165, 500, 195))
        picture.save(bar)
        self.facts[11] = MediaFacts(path=bar, media_type='image', width=640, height=360)
        transform = {'scale': 0.5, 'keyframes': {'rotation': [{'t': 0, 'v': 0, 'ease': 'linear'}, {'t': 2, 'v': 180}]}}
        target = self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 11, 'start': 0, 'in': 0, 'out': 2, 'transform': transform}]}]})
        frame = self.frame(target, 30, self.size())
        x, y, _ = self.center(frame)
        self.assertLess((frame[:, :, 1] > 40).sum(), 300)  # One dot, with no trail of old angles.
        radius = (485 - 320) * 0.5
        self.assertAlmostEqual(x, 320 + radius * np.cos(np.radians(90)), delta=4)
        self.assertAlmostEqual(y, 180 + radius, delta=4)

    def test_opacity_keyframes_are_eased_exactly(self):
        white = self.root / 'white.png'
        Image.new('RGB', (640, 360), (255, 255, 255)).save(white)
        self.facts[12] = MediaFacts(path=white, media_type='image', width=640, height=360)
        transform = {'keyframes': {'opacity': [{'t': 0, 'v': 0, 'ease': 'easeOut'}, {'t': 2, 'v': 1}]}}
        target = self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 12, 'start': 0, 'in': 0, 'out': 2, 'transform': transform}]}]})
        parsed = Transform.model_validate(transform)
        for number in (6, 15, 30, 45):
            self.assertAlmostEqual(int(self.frame(target, number, self.size())[180, 320, 1]), 255 * value_at(parsed, 'opacity', number / 30), delta=6)

    def test_transparent_logo_stays_transparent_over_video(self):
        logo = self.root / 'logo.png'
        picture = Image.new('RGBA', (200, 200), (0, 0, 0, 0))
        picture.paste((0, 255, 0, 255), (50, 50, 150, 150))
        picture.save(logo)
        self.facts[13] = MediaFacts(path=logo, media_type='image', width=200, height=200)
        target = self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1}]},
                                                                {'id': 'over', 'kind': 'video', 'items': [{'id': 'l', 'media_id': 13, 'start': 0, 'in': 0, 'out': 1, 'muted': True}]}]})
        frame = self.frame(target, 10, self.size())
        self.assertGreater(frame[180, 320, 1], 200)  # The logo.
        self.assertGreater(frame[180, 200, 0], 200)  # Red video through its clear corner area.
        self.assertGreater(frame[20, 320, 0], 200)

    def test_phone_photo_exports_upright(self):
        path = self.root / 'phone.jpg'
        picture = Image.new('RGB', (400, 240), (0, 0, 0))
        picture.paste((255, 255, 255), (0, 0, 100, 240))  # Stored sideways: the left is the top once turned.
        exif = Image.Exif()
        exif[0x0112] = 6
        picture.save(path, exif=exif, quality=95)
        self.facts[14] = MediaFacts(path=path, media_type='image', width=240, height=400)
        data = {'format': {'width': 240, 'height': 400, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 14, 'start': 0, 'in': 0, 'out': 0.5}]}]}
        frame = self.frame(self.render(data), 3, (240, 400))
        self.assertGreater(frame[40, 120, 1], 200)  # White across the top, once turned.
        self.assertLess(frame[350, 120, 1], 60)

    def test_each_clip_keeps_its_own_opacity(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'a', 'media_id': 6, 'start': 0, 'in': 0, 'out': 1, 'transform': {'opacity': 0.5}},
            {'id': 'b', 'media_id': 6, 'start': 1, 'in': 0, 'out': 1}]}]}
        target = self.render(data)
        self.assertLess(self.frame(target, 15, self.size())[180, 320, 0], 160)
        self.assertGreater(self.frame(target, 45, self.size())[180, 320, 0], 230)

    def test_looks_use_the_preview_math(self):
        gray = self.root / 'gray.png'
        Image.new('RGB', (240, 240), (200, 100, 50)).save(gray)
        self.facts[9] = MediaFacts(path=gray, media_type='image', width=240, height=240)
        for look, (red, green, blue, contrast, saturation) in LOOKS.items():
            with self.subTest(look=look):
                value = np.array([200 * red, 100 * green, 50 * blue]) / 255
                value = np.clip((np.clip(value, 0, 1) - 0.5) * contrast + 0.5, 0, 1)
                luma = value @ np.array([0.2126, 0.7152, 0.0722])
                wanted = np.clip(luma + (value - luma) * saturation, 0, 1) * 255
                data = {'format': {'width': 240, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 9, 'start': 0, 'in': 0, 'out': 0.3, 'look': look}]}]}
                measured = self.frame(self.render(data, f'{look}.mp4'), 3, (240, 240))[120, 120]
                for got, want in zip(measured, wanted):
                    self.assertAlmostEqual(int(got), float(want), delta=5)

    def text_timeline(self, **animation):
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 3, 'start': 0, 'in': 0, 'out': 2, 'muted': True}]},
                                                  {'id': 'words', 'kind': 'text', 'items': [{'id': 't', 'start': 0.5, 'length': 1.5, 'text': 'தமிழ் வாழ்க கண்டேன்', 'style': 'outline', 'position': 'center', 'size': 40, **animation}]}]}

    def test_tamil_keeps_its_shape_through_animation(self):
        still = self.render(self.text_timeline(), 'still.mp4')
        moving = self.render(self.text_timeline(enter={'preset': 'slide-left', 'duration': 1}), 'moving.mp4')
        rest = self.frame(still, 40, self.size())
        shifted = self.frame(moving, 30, self.size())
        offset = round(640 * look_at('slide-left', 0.5)['dx'])
        white = lambda frame: (frame.min(axis=2) > 200).astype(int)
        # The same letters, moved: the shaped text can't have changed.
        self.assertLess(np.abs(white(rest)[:, 200:440 - offset] - white(shifted)[:, 200 + offset:440]).mean(), 0.02)
        self.assertGreater(white(rest).sum(), 300)

    def test_text_is_absent_before_its_start(self):
        target = self.render(self.text_timeline())
        self.assertEqual((self.frame(target, 10, self.size()).min(axis=2) > 200).sum(), 0)


if __name__ == '__main__':
    unittest.main()
