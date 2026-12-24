"""GPU render engine: lyric particles, 3D titles, captions, diagrams, code and chalkboards, against the ffmpeg export."""
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
import unittest
from unittest import mock

from app.services import gpu_render

from test_gpu_render import FPS, Rendered, timeline, titles  # noqa: F401

class LyricParticles(Rendered):
    """Particle-form, magic and write-on lyric entrances and exits drawn by the engine's own shaders (no per-frame
    pictures from NumPy), against the ffmpeg export, which draws them with particle_frames."""

    def test_particle_entrances_and_exits_match_ffmpeg(self):
        from app.services.timeline_schema import Animation
        work = timeline(25)
        moves = [('particle-form', 'magic-vanish'), ('magic-form', 'particle-form'), ('write-on', 'magic-vanish'), ('write-on', None)]
        self.assertEqual(len(work.layers[3].items), 4)
        for item, (enter, exit) in zip(work.layers[3].items, moves):
            item.enter = Animation(preset=enter, duration=.8)
            item.exit = Animation(preset=exit, duration=.6) if exit else None
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        with tempfile.TemporaryDirectory() as folder:
            made = gpu_render.plan(work, self.facts.__getitem__, Path(folder) / 'x.mp4', 8_000_000, folder=Path(folder))
            self.assertFalse(list(Path(folder).glob('*particle*')))  # Nothing drawn on the CPU.
            self.assertTrue(any(item.get('particles') for item in made['items']))
        values, *_ = self.compare(work, 'particles')
        print(f'\nparticle lyrics PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        # Mid-flight the GPU's sin() hash (as the preview's WebGL one) sends some cells from other places than NumPy's
        # float hash; the same effect, scattered differently. At rest both are the same picture.
        self.assertGreater(min(values), 18)
        self.assertGreater(sorted(values)[len(values) // 2], 35)


    def test_dust_has_the_same_grains_as_the_fallback(self):
        alike = self.against_the_fallback('dust')
        self.assertGreater(alike[33], .995)
        self.assertGreater(min(alike.values()), .8)  # Rounding sends a few grains another way; scattered differently it is near 0.

    def test_shatter_has_the_same_shards_as_the_fallback(self):
        alike = self.against_the_fallback('shatter')
        self.assertGreater(alike[33], .995)
        self.assertGreater(min(alike.values()), .9)

    def against_the_fallback(self, preset):
        """How alike (correlation) the engine's frames and the fallback's are as a line comes and goes with this preset."""
        # Against the fallback's own picture, not its export: an encoder smears grains this fine and hides the drawing.
        import cv2
        import numpy as np
        from PIL import Image
        from app.services import particle_frames
        from app.services.media_probe import MediaFacts
        from app.services.timeline_schema import Timeline
        from app.services.timeline_service import render_text_image
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            Image.new('RGB', (1280, 720), (0, 60, 120)).save(folder / 'flat.png')
            facts = lambda _: MediaFacts(path=folder / 'flat.png', media_type='image', width=1280, height=720)
            work = Timeline.model_validate({'format': {'width': 1280, 'height': 720, 'fps': 30}, 'layers': [
                {'id': 'm', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2.2}]},
                {'id': 'w', 'kind': 'text', 'items': [{'id': 't', 'start': 0, 'length': 2.2, 'text': 'கற்கண்டு போல பாடல்', 'size': 48, 'style': 'shadow',
                                                       'enter': {'preset': preset, 'duration': 1}, 'exit': {'preset': preset, 'duration': 1}}]}]})
            self.assertEqual(gpu_render.unsupported(work, facts), [])
            gpu_render.plan(work, facts, folder / 'x.mp4', 8_000_000, folder=folder)
            self.assertFalse(list(folder.glob('*particle*')))
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=300_000_000, tool=self.tool)
            title = work.layers[1].items[0]
            render_text_image(title, work.format, folder / 'title.png')
            words = np.asarray(Image.open(folder / 'title.png').convert('RGBA'))
            film = cv2.VideoCapture(str(folder / 'gpu.mp4'))
            drawn = [film.read()[1][..., ::-1] for _ in range(66)]
        shown = particle_frames.moments(title, 30, 66)
        luma = np.array([.2126, .7152, .0722])
        alike = {}
        for k in (12, 18, 24, 33, 45, 54):
            mode, progress = shown.get(k, (0, 1.0))
            made = particle_frames.particle_frame(words, progress, mode, title.position) / 255
            expected = np.array([0, 60, 120]) * (1 - made[..., 3:]) + made[..., :3] * 255 * made[..., 3:]
            alike[k] = float(np.corrcoef((expected @ luma).ravel(), (drawn[k] @ luma).ravel())[0, 1])
        print(f'\n{preset}, GPU against the fallback:', {k: round(value, 3) for k, value in alike.items()})
        return alike

    def test_letters_forming_never_smear_across_the_frame(self):
        # Seen in a lyric video: blocks and streaks to the frame's edge just before the words settled. The match above
        # allows for cells scattered differently, so it let them through.
        import numpy as np
        from app.services.timeline_schema import Timeline
        work = Timeline.model_validate({'format': {'width': 1920, 'height': 1080, 'fps': 30}, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': []},
            {'id': 'words', 'kind': 'text', 'items': [{'id': 'line', 'start': 0, 'length': 2, 'text': 'அமுதான நிலகண்டு\nகருமேகம் புகுந்தால்', 'style': 'shadow', 'size': 44, 'color': '#fff7e8', 'font': 'Arima', 'tamil_font': 'Arima',
                                                       'enter': {'preset': 'particle-form', 'duration': 1}, 'transform': {'x': .6, 'y': .4, 'scale': .68, 'opacity': 1, 'rotation': 0}}]}]})
        out = self.root / 'forming.mp4'
        gpu_render.render(work, self.facts.__getitem__, out, tool=self.tool)
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(out), '-vf', 'scale=480:270', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, 270, 480).astype(int)
        rest = frames[45]
        rows, columns = np.where(rest > 60)
        away = np.ones_like(rest, bool)
        away[max(0, rows.min() - 14):rows.max() + 14, max(0, columns.min() - 22):columns.max() + 22] = False
        for k in range(18, 30):  # Nearly home: every cell is within a few hundredths of the frame of its place.
            self.assertLess(frames[k][away].max(), 40, f'frame {k} draws away from the words')
            self.assertLess(frames[k].mean(), rest.mean() * 1.5, f'frame {k} is far brighter than the words')

    def test_3d_titles_match_ffmpeg(self):
        from app.services.timeline_schema import Animation, TitleDepth as Depth
        from app.services import gpu_title, title3d
        work = timeline(25)
        items = work.layers[3].items
        items[0].enter = Animation(preset='rise-behind', duration=1.2)
        items[1].enter = Animation(preset='push-through', duration=1.0)
        items[2].depth = Depth(amount=.5)
        items[3].transform.tilt_x = 20
        items[3].glint = True
        for item in items[:4]:
            self.assertTrue(title3d.is_3d(item) and gpu_title.supported(item))
        with tempfile.TemporaryDirectory() as folder:
            made = gpu_render.plan(work, self.facts.__getitem__, Path(folder) / 'x.mp4', 8_000_000, folder=Path(folder))
            self.assertFalse(list(Path(folder).glob('*-frame*')))  # No title3d_render pictures.
        values, *_ = self.compare(work, 'titles3d')
        print(f'\n3D titles PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 33)
        self.assertGreater(min(values), 25)


    def test_caption_layers_match_ffmpeg(self):
        """A captions layer (libass, karaoke highlight, one caption moved to the top) on the GPU as the export draws it."""
        from app.services.timeline_schema import CaptionLayer
        work = timeline(12)
        words = lambda text: [{'s': i * .6, 'w': w} for i, w in enumerate(text.split())]
        layer = CaptionLayer.model_validate({'id': 'cap', 'kind': 'captions', 'style': 'band', 'items': [
            {'id': 'c1', 'start': 1, 'length': 4, 'words': words('வணக்கம் தமிழ் உலகம் இன்று')},
            {'id': 'c2', 'start': 6, 'length': 4, 'position': 'top', 'words': words('Rise with the morning light')}]})
        work.layers.append(layer)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'captions')
        print(f'\ncaptions PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_diagram_matches_ffmpeg(self):
        """A diagram (boxes, arrows drawing on, data flowing) on the GPU as the export draws it."""
        import json
        from app.services.timeline_schema import Text
        from tests.diagram_sample import SAMPLE
        work = timeline(12)
        diagram = json.loads(json.dumps(SAMPLE))
        diagram.update(start=1, length=10)
        work.layers[3].items = [Text.model_validate(diagram)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'diagram')
        print(f'\ndiagram PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_code_matches_ffmpeg(self, name='code', **graphic):
        """Code typed in with syntax colours, on the GPU as the export draws it."""
        import json
        from app.services.timeline_schema import Text
        from tests.test_code_graphics import SAMPLE
        work = timeline(12)
        code = json.loads(json.dumps(SAMPLE))
        code.update(start=1, length=9)
        code['graphic'].update(graphic)
        work.layers[3].items = [Text.model_validate(code)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, name)
        print(f'\n{name} PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_scrolled_code_matches_ffmpeg(self):
        """Longer code than the window shows: drawn larger, scrolled to the step being explained, the same on the GPU."""
        self.test_code_matches_ffmpeg('code-scrolled', code_rows=3)

    def test_chalkboard_matches_ffmpeg(self):
        """A step list written on a chalkboard and a diagram drawn on one, on the GPU as the export draws them."""
        import json
        from app.services.timeline_schema import Text
        from tests.diagram_sample import SAMPLE
        from tests.test_board_graphics import STEPS
        work = timeline(14)
        board_steps = json.loads(json.dumps(STEPS)); board_steps.update(start=0.5, length=6)
        board_diagram = json.loads(json.dumps(SAMPLE)); board_diagram.update(start=7, length=6.5); board_diagram['graphic']['style'] = 'chalkboard'
        work.layers[3].items = [Text.model_validate(board_steps), Text.model_validate(board_diagram)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'board')
        print(f'\nchalkboard PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 33)
        self.assertGreater(min(values), 26)


if __name__ == '__main__':
    unittest.main()
