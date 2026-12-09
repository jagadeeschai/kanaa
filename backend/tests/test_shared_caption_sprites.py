"""Shared captions (layer.shared_images) as sprites: the band and each word in each colour drawn once, laid per
highlight state by the GPU engine (laidSprites) and composed the same way for the preview and the ffmpeg export.
Held against the whole-picture drawing they replace, and on the GPU against that picture path and the ffmpeg export."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import shared_captions
from app.services.timeline_schema import Caption, CaptionLayer, Format, Text, Timeline

FMT = Format(width=640, height=360, fps=24)
LAYERS = [
    {'style': 'band', 'position': 'bottom', 'color': '#ffffff', 'highlight': '#4fc3f7', 'size': 44},
    {'style': 'outline', 'position': 'top', 'color': '#e8eef5', 'highlight': None, 'size': 52},
    {'style': 'shadow', 'position': 'center', 'color': '#ffffff', 'highlight': '#9be37a', 'size': 40},
]
LINES = ['Every warehouse runs on credits', 'தமிழ் வரிகள் இங்கே வருகின்றன', 'Snowpipe ▼ loads files ▲ fast',
         'A much longer caption that will certainly need to wrap onto a second line of words here']


def layer(number, items=()):
    return CaptionLayer.model_validate({'id': f'c{number}', 'kind': 'captions', 'items': list(items), 'shared_images': True, **LAYERS[number]})


def caption(number, text=None, start=0.0):
    words = (text or LINES[number]).split()
    return Caption.model_validate({'id': f'k{number}', 'start': start, 'length': 2.0, 'words': [{'w': w, 's': i * 0.12} for i, w in enumerate(words)]})


def read_rgba(path):
    with Image.open(path) as picture:
        return np.asarray(picture.convert('RGBA')).astype(int)


def whole_picture(item, fmt, target, layer, lit):
    """The drawing the sprites replace: the whole frame drawn at twice the size per state and scaled down."""
    from PIL import ImageDraw
    from app.services.chart_graphics import _font, _smooth, least

    def draw_caption(item, fmt, progress):
        image = Image.new('RGBA', (fmt.width, fmt.height)); draw = ImageDraw.Draw(image)
        size = max(18, least(fmt), round(layer.size * fmt.height / 1080)); font = _font(item.text, size); space = draw.textlength(' ', font=font)
        lines = []; line = []; width = 0
        for index, word in enumerate(item.text.split()):
            length = draw.textlength(word, font=font)
            if line and width + space + length > fmt.width * .86: lines.append((line, width)); line = []; width = 0
            line.append((index, word, length)); width += length + (space if len(line) > 1 else 0)
        if line: lines.append((line, width))
        line_h = round(size * 1.5); height = len(lines) * line_h; anchor = {'top': .13, 'center': .5, 'bottom': .85}[layer.position]
        baseline = draw.textbbox((0, 0), item.text, font=font)[1]
        y = max(8, min(fmt.height - height - 8, round(fmt.height * anchor - height / 2))); pad = max(6, round(size * .3)); widest = max((width for _, width in lines), default=0)
        if layer.style == 'band': draw.rounded_rectangle(((fmt.width - widest) / 2 - pad, y - pad, (fmt.width + widest) / 2 + pad, y + height + pad), radius=pad, fill=(17, 20, 25, 220))
        for words, width in lines:
            x = (fmt.width - width) / 2
            for index, word, length in words:
                colour = layer.highlight if index == lit and layer.highlight else layer.color
                box = draw.textbbox((0, 0), word, font=font)
                draw.text((x - box[0], y - baseline), word, font=font, fill=colour, stroke_width=max(1, round(fmt.height * .001)) if layer.style == 'outline' else 0, stroke_fill='#15181f')
                x += length + space
            y += line_h
        return image
    _smooth(draw_caption, item, fmt, 1).save(target)


class SpritePictures(unittest.TestCase):
    def test_composed_sprites_match_the_whole_picture(self):
        for fmt in (FMT, Format(width=1920, height=1080, fps=30), Format(width=1080, height=1920, fps=30)):
            for number in range(len(LAYERS)):
                for text in LINES:
                    for lit in (None, 1, 3):
                        look, item = layer(number), Text(id='t', start=0, length=2, text=text)
                        with tempfile.TemporaryDirectory() as folder:
                            ours, old = Path(folder) / 'ours.png', Path(folder) / 'old.png'
                            shared_captions.render_image(item, fmt, ours, look, lit)
                            whole_picture(item, fmt, old, look, lit)
                            a, b = (read_rgba(p) for p in (ours, old))
                        self.assertGreater(b[..., 3].max(), 0)
                        difference = np.abs(a - b).max(axis=2)
                        if look.style == 'band':
                            # Words are kept as what lies over the band (Pillow mixes text into a see-through band in
                            # straight colours): rounding leaves 1/255, and a few faint edge pixels up to 3.
                            self.assertLessEqual(difference.max(), 3, (look.style, fmt.width, text, lit))
                            self.assertLessEqual(int((difference > 1).sum()), 8, (look.style, fmt.width, text, lit))
                        else:
                            self.assertEqual(difference.max(), 0, (look.style, fmt.width, text, lit))

    def test_each_word_is_drawn_once_per_colour(self):
        from app.services.gpu_documentary import caption as gpu_caption
        with tempfile.TemporaryDirectory() as folder:
            item, look = caption(0), layer(0)
            plan = gpu_caption(item, look, FMT, Path(folder), 'caption-1-0')
            words = len(LINES[0].split())
            self.assertEqual(plan['path'], ''); self.assertNotIn('paths', plan)
            sheet = plan['sprites']
            self.assertEqual(len(sheet['states']), words)  # A state per highlighted word.
            self.assertEqual(len(sheet['paths']), 1 + 2 * words)  # The band, and each word plain and highlighted.
            for path in sheet['paths'][1:]:
                with Image.open(path) as sprite: self.assertLess(sprite.width, FMT.width)
            # The export's pictures are the same sprites composed, matching the preview's picture of each state.
            pictures = shared_captions.pictures(plan, FMT, Path(folder), 'composed')
            for state, path in enumerate(pictures):
                shared_captions.render_image(Text(id='t', start=0, length=2, text=item.text), FMT, Path(folder) / 'one.png', look, state)
                a, b = (read_rgba(p) for p in (path, Path(folder) / 'one.png'))
                self.assertEqual(np.abs(a - b).max(), 0)


class SharedCaptionsOnTheGpu(unittest.TestCase):
    def test_gpu_lays_the_sprites_as_the_pictures_and_the_export(self):
        if not (sys.platform == 'darwin' and shutil.which('swiftc') and shutil.which('ffmpeg')):
            raise unittest.SkipTest('Metal requires the Mac')
        from app.services import gpu_documentary, gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import caption_states, render_timeline
        width, height = FMT.width, FMT.height
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root); base = root / 'base.png'
            yy, xx = np.mgrid[:height, :width]
            Image.fromarray(np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(base)
            facts = {1: MediaFacts(path=base, media_type='image', width=width, height=height)}
            layers = [layer(n, [caption(n, start=n * 2.0)]).model_dump(by_alias=True) for n in range(len(LAYERS))]
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': 24}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2.0 * len(LAYERS)}]}, *layers]})
            self.assertFalse(gpu_render.unsupported(timeline, facts.__getitem__))
            plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
            self.assertEqual(len([item for item in plan['items'] if item.get('sprites')]), len(LAYERS))
            self.assertFalse([item for item in plan['items'] if item.get('paths')])  # No whole picture per state.
            cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            real = gpu_documentary.caption

            def as_pictures(item, look, fmt, folder, name):
                # The engine given the whole pictures the sprites replace, a picture per state.
                found = {k: v for k, v in real(item, look, fmt, folder, name).items() if k != 'sprites'}
                if item.position: look = look.model_copy(update={'position': item.position})
                text = Text(id=item.id, start=item.start, length=item.length, text=item.text); paths = []
                for number, (_, _, lit) in enumerate(caption_states(item, bool(look.highlight))):
                    target = Path(folder) / f'{name}-whole-{number}.png'; whole_picture(text, fmt, target, look, lit); paths.append(str(target))
                return {**found, 'path': paths[0], 'paths': paths}
            with patch.object(gpu_documentary, 'caption', as_pictures):
                pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return float((10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))).min())
            gpu_frames, picture_frames, cpu_frames = read(gpu), read(pictures), read(cpu)
            against_pictures, against_export = psnr(gpu_frames, picture_frames), psnr(gpu_frames, cpu_frames)
            print(f'shared captions GPU dB: against whole pictures {against_pictures:.1f}, against the ffmpeg export {against_export:.1f}')
            self.assertGreater(against_pictures, 45)
            self.assertGreater(against_export, 35)


if __name__ == '__main__':
    unittest.main()
