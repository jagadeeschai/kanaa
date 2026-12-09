"""Letter tricks, picture tricks, fly-reveals and 3D karaoke drawn by the GPU engine itself (drawTitle with
gpu_title.surface), against the engine's old way (title3d_render's CPU frames laid as pictures) and the ffmpeg export."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import ass_masks, gpu_title, title3d
from app.services.timeline_schema import Format, Text, Timeline

FMT = Format(width=640, height=360, fps=24)
LENGTH = 1.5
PRESETS = ['pop-letters', 'gravity', 'split', 'expand', 'word-rise', 'word-pop', 'word-fade', 'reveal', 'soft-edge', 'line',
           'chromatic', 'prism', 'echo', 'blur-sideways', 'fly-reveal', 'fly-through-3d']


def titles() -> list[dict]:
    out = []
    for n, preset in enumerate(PRESETS):
        out.append({'id': preset, 'start': n * LENGTH, 'length': LENGTH, 'text': 'Kanaa கனா' if n % 2 else 'Golden Hour', 'style': 'shadow' if n % 3 else 'outline',
                    'position': 'center', 'size': 64, 'color': '#ffe9a8', 'enter': {'preset': preset, 'duration': 0.8},
                    'exit': {'preset': PRESETS[(n + 5) % len(PRESETS)], 'duration': 0.5} if n % 4 == 1 else None})
    start = len(PRESETS) * LENGTH
    # Depth and a trick together: the sides coloured after the copies; a material face with moving letters.
    out.append({'id': 'deep-chromatic', 'start': start, 'length': LENGTH, 'text': 'DEPTH', 'style': 'plain', 'position': 'center', 'size': 80,
                'color': '#ffffff', 'depth': {'amount': .5}, 'enter': {'preset': 'chromatic', 'duration': 0.8}})
    out.append({'id': 'gold-pop', 'start': start + LENGTH, 'length': LENGTH, 'text': 'GOLD', 'style': 'plain', 'position': 'center', 'size': 90,
                'color': '#ffffff', 'depth': {'amount': .3, 'material': 'gold'}, 'enter': {'preset': 'pop-letters', 'duration': 0.8}})
    out.append({'id': 'karaoke-3d', 'start': start + 2 * LENGTH, 'length': 2.5, 'text': 'நிலவே நீ வா', 'style': 'shadow', 'position': 'center', 'size': 64,
                'color': '#ffffff', 'depth': {'amount': .4}, 'transform': {'tilt_x': 12},
                'karaoke': {'color': '#7cc8f0', 'words': [0.2, 1, 1.8]}, 'enter': {'preset': 'word-rise', 'duration': 1.2}})
    return out


def spans() -> list[tuple[str, int, int]]:
    return [(item['id'], round(item['start'] * FMT.fps), round((item['start'] + item['length']) * FMT.fps)) for item in titles()]


def work() -> tuple[Timeline, dict, Path]:
    from app.services.media_probe import MediaFacts
    return Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
        {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': max(e for _, _, e in spans()) / FMT.fps}]},
        {'id': 'titles', 'kind': 'text', 'items': titles()}]}), MediaFacts


def base_picture(root: Path) -> Path:
    width, height = FMT.width, FMT.height
    yy, xx = np.mgrid[:height, :width]
    path = root / 'base.png'
    Image.fromarray(np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(path)
    return path


def read(path: Path) -> np.ndarray:
    return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                        capture_output=True, check=True).stdout, np.uint8).reshape(-1, FMT.height, FMT.width, 3).astype(float)


def psnr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
    return 10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))


def old_frames(item, fmt, folder, name, frames, pin_at=None):
    """The engine's old way, kept here to compare against: title3d_render's CPU frames, laid already in place."""
    from app.services.timeline_service import karaoke_states, render_text_image
    from app.services.title3d_render import render_title_sequence
    image = folder / f'{name}.png'
    render_text_image(item, fmt, image)
    states = None
    if item.karaoke and item.karaoke.words and not item.design:
        states = []
        for number, (start, end, lit) in enumerate(karaoke_states(item)):
            picture = image if lit is None else folder / f'{name}-lit{number}.png'
            if lit is not None:
                render_text_image(item, fmt, picture, lit=lit)
            states.append((start, end, picture))
    paths, shown = render_title_sequence(item, image, (fmt.width, fmt.height), fmt.fps, frames, folder, f'{name}-frame', states=states, pin_at=pin_at)
    return {'kind': 'image', 'path': paths[0], 'paths': paths, 'shown': shown, 'start': round(item.start * fmt.fps), 'frames': frames, 'source_in': 0, 'speed': 1,
            'x': [0.5] * frames, 'y': [0.5] * frames, 'scale': [1.0] * frames, 'opacity': [1.0] * frames}


class Supported(unittest.TestCase):
    def test_every_title_trick_is_drawn_by_the_engine(self):
        for item in titles():
            text = Text.model_validate(item)
            self.assertTrue(title3d.is_3d(text), item['id'])
            self.assertTrue(gpu_title.supported(text), item['id'])

    def test_surface_samples_letters_tricks_and_fly(self):
        with tempfile.TemporaryDirectory() as folder:
            pop = Text.model_validate(titles()[0])
            plan = gpu_title.surface(pop, (.3, .4, .7, .6), FMT, 30, None, Path(folder), 'pop')
            if plan['labels']:
                self.assertTrue(Path(plan['labels']).is_file())
                self.assertEqual(len(plan['boxes']), len(plan['states'][0]['letters']))
                self.assertNotIn('letters', plan['states'][-1])  # At rest after the entrance.
            line = Text.model_validate(titles()[PRESETS.index('line')])
            self.assertEqual(gpu_title.surface(line, (.3, .4, .7, .6), FMT, 30, None, Path(folder), 'line')['states'][2]['trick'][5] >= 0, True)
            fly = Text.model_validate(titles()[PRESETS.index('fly-reveal')])
            states = gpu_title.surface(fly, (.3, .4, .7, .6), FMT, 30, None, Path(folder), 'fly')['states']
            self.assertIn('fly', states[0])
            self.assertNotIn('fly', states[-1])


class OnTheGpu(unittest.TestCase):
    def test_tricks_match_the_old_frames_and_the_export(self):
        if not (sys.platform == 'darwin' and shutil.which('swiftc') and ass_masks.available()):
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import render_timeline
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root)
            facts = {1: MediaFacts(path=base_picture(root), media_type='image', width=FMT.width, height=FMT.height)}
            timeline, _ = work()
            self.assertEqual(gpu_render.unsupported(timeline, facts.__getitem__), [])
            plan_folder = root / 'plan'; plan_folder.mkdir()
            made = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=plan_folder)
            self.assertFalse(list(plan_folder.glob('*-frame-*')))  # No title3d_render pictures.
            surfaces = [item for item in made['items'] if item.get('title_surface')]
            self.assertEqual(len(surfaces), len(titles()))
            self.assertTrue(all(item.get('ass') or item.get('ass_states') for item in surfaces))  # libass's masks, laid on the GPU.
            cpu = root / 'cpu.mp4'
            render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            with patch('app.services.gpu_render._surface_title', old_frames):
                old = root / 'old.mp4'; gpu_render.render(timeline, facts.__getitem__, old, tool=tool)
            new, before, export = read(gpu), read(old), read(cpu)
            self.assertEqual(len(new), len(export))
            to_old, to_export, old_export = psnr(new, before), psnr(new, export), psnr(before, export)
            print('\npreset          new/old mean (min)   new/ffmpeg mean (min)   old/ffmpeg mean (min)')
            worst = []
            for name, a, b in spans():
                b = min(b, len(new))
                print(f'{name:16s} {to_old[a:b].mean():6.1f} ({to_old[a:b].min():5.1f})      {to_export[a:b].mean():6.1f} ({to_export[a:b].min():5.1f})'
                      f'        {old_export[a:b].mean():6.1f} ({old_export[a:b].min():5.1f})')
                worst.append((name, to_export[a:b].mean(), old_export[a:b].mean()))
                self.assertGreater(to_old[a:b].mean(), 48, name)  # The same frames as title3d_render drew, but for sampling.
            print(f'overall          {to_old.mean():6.1f}               {to_export.mean():6.1f}                {old_export.mean():6.1f}')
            self.assertGreater(to_export.mean(), 35)
            for name, ours, theirs in worst:
                self.assertGreater(ours, min(38, theirs - 1), name)


class PlanTime(unittest.TestCase):
    def test_plan_is_quicker_than_drawing_frames(self):
        """A 1080p title with a letter trick: the plan step with the engine drawing it, against the old CPU frames."""
        if not ass_masks.available():
            raise unittest.SkipTest('libass is needed')
        from app.services import gpu_render
        fmt = Format(width=1920, height=1080, fps=30)
        item = Text.model_validate({'id': 'p', 'start': 0, 'length': 3, 'text': 'Golden Hour கனா', 'style': 'shadow', 'position': 'center', 'size': 72,
                                    'color': '#ffffff', 'depth': {'amount': .3}, 'enter': {'preset': 'pop-letters', 'duration': 1.2},
                                    'exit': {'preset': 'chromatic', 'duration': .6}})
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            began = time.perf_counter(); gpu_render._title(item, fmt, folder, 'new'); new = time.perf_counter() - began
            with patch('app.services.gpu_render._surface_title', old_frames):
                began = time.perf_counter(); gpu_render._title(item, fmt, folder, 'old'); old = time.perf_counter() - began
        print(f'\n1080p letter-trick title plan: GPU surface {new:.2f} s, old CPU frames {old:.2f} s')
        self.assertLess(new, old)


if __name__ == '__main__':
    unittest.main()
