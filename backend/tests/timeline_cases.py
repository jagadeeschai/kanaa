"""What the timeline tests share: small made clips, and ways to measure an export. Holds no tests itself."""
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.core.config import settings
from app.services import instance_service, reverse_service, stabilise_service
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline
from app.services.video_service import _run_ffprobe


def _put(path, code):
    """Written whole, then moved into place: the test files run side by side and share these."""
    part = path.with_name(f'{path.name}.{os.getpid()}')
    part.write_text(code)
    part.replace(path)


FFMPEG = shutil.which('ffmpeg')
# Stands in for the Vision helper: the 'person' is a circle in the middle of every frame.
FAKE_FINDER_CODE = '''
import sys
width, height = int(sys.argv[1]), int(sys.argv[2])
rows = [bytes(255 if (x - width / 2) ** 2 + (y - height / 2) ** 2 < (height / 3) ** 2 else 0 for x in range(width)) for y in range(height)]
mask = b''.join(rows)
while len(sys.stdin.buffer.read(width * height * 3)) == width * height * 3:
    sys.stdout.buffer.write(mask)
'''
FAKE_FINDER_FILE = Path(tempfile.gettempdir()) / 'kanaa-fake-person-finder.py'
_put(FAKE_FINDER_FILE, FAKE_FINDER_CODE)
FAKE_FINDER = [sys.executable, str(FAKE_FINDER_FILE)]
# Stands in for the Vision instance helper: two circles, left and right, sent in a different order each frame, as Vision does.
FAKE_INSTANCES_CODE = '''
import sys
width, height = int(sys.argv[1]), int(sys.argv[2])
def circle(cx):
    return b''.join(bytes(255 if (x - cx) ** 2 + (y - height / 2) ** 2 < (height / 5) ** 2 else 0 for x in range(width)) for y in range(height))
left, right = circle(width / 4), circle(width * 3 / 4)
frame = 0
while len(sys.stdin.buffer.read(width * height * 3)) == width * height * 3:
    sys.stdout.buffer.write(bytes([2]) + (left + right if frame % 2 else right + left))
    frame += 1
'''
FAKE_INSTANCES_FILE = Path(tempfile.gettempdir()) / 'kanaa-fake-instance-finder.py'
_put(FAKE_INSTANCES_FILE, FAKE_INSTANCES_CODE)
FAKE_INSTANCES = [sys.executable, str(FAKE_INSTANCES_FILE)]


def run(*args):
    subprocess.run([FFMPEG, '-v', 'error', '-y', *args], check=True, capture_output=True, timeout=60)


def make_clip(path, color, size, fps, tone=None, seconds=2.2, extra=()):
    args = ['-f', 'lavfi', '-i', f'color=c={color}:s={size}:r={fps}:d={seconds}']
    if tone:
        args += ['-f', 'lavfi', '-i', f'sine=frequency={tone}:sample_rate=48000', '-shortest', '-c:a', 'aac']
    run(*args, '-t', str(seconds), '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', *extra, str(path))


class Clips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        root = cls.root = Path(cls.fixture.name)
        make_clip(root / 'red.mp4', 'red', '640x360', 30, 300)
        make_clip(root / 'plain_green.mp4', 'green', '480x270', 24, 600)
        run('-display_rotation', '90', '-i', str(root / 'plain_green.mp4'), '-c', 'copy', str(root / 'green.mp4'))
        make_clip(root / 'blue.mp4', 'blue', '320x240', 25)
        make_clip(root / 'source_yellow.mp4', 'yellow', '640x360', 30, 900)
        run('-i', str(root / 'source_yellow.mp4'), '-vf', "select='not(mod(n,3))+lt(n,3)'", '-fps_mode', 'vfr', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'copy', str(root / 'yellow.mp4'))
        run('-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=30:d=2.2', '-c:v', 'libx265', '-x265-params', 'log-level=error', '-pix_fmt', 'yuv420p10le',
            '-color_primaries', 'bt2020', '-color_trc', 'arib-std-b67', '-colorspace', 'bt2020nc', '-tag:v', 'hvc1', str(root / 'hdr.mp4'))
        cls.facts = {index: probe_video(root / f'{name}.mp4') for index, name in enumerate(('red', 'green', 'blue', 'yellow', 'hdr'), start=1)}
        image = root / 'still.png'
        Image.new('RGB', (400, 400), (255, 0, 255)).save(image)
        cls.facts[6] = MediaFacts(path=image, media_type='image', width=400, height=400)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.out = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def render(self, data, name='out.mp4', **options):
        timeline = Timeline.model_validate(data)
        target = self.out / name
        render_timeline(timeline, self.facts.__getitem__, lambda asset: self.root / asset, target, lambda _: None, **options)
        return target

    def frame(self, path, number, size=(1280, 720)):
        w, h = size
        data = subprocess.run([FFMPEG, '-v', 'error', '-i', str(path), '-vf', f'select=eq(n\\,{number}),scale=in_color_matrix=bt709:in_range=tv', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                              capture_output=True, check=True, timeout=60)
        return np.frombuffer(data.stdout, dtype=np.uint8).reshape(h, w, 3).astype(int)

    def tone(self, path, start, seconds):
        """Main pitch and loudness of a slice. Decodes everything, so the slice is sample exact."""
        data = subprocess.run([FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True, timeout=30)
        samples = np.frombuffer(data.stdout, dtype=np.float32)[round(start * 16000):round((start + seconds) * 16000)]
        return (0, 0.0) if not len(samples) else (float(np.argmax(np.abs(np.fft.rfft(samples * np.hanning(len(samples))))) * 16000 / len(samples)), float(np.sqrt((samples ** 2).mean())))

    @staticmethod
    def video(path):
        return next(stream for stream in _run_ffprobe(path)['streams'] if stream['codec_type'] == 'video')

    @staticmethod
    def frame_count(path):
        return int(subprocess.run([shutil.which('ffprobe'), '-v', 'error', '-count_frames', '-select_streams', 'v', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', str(path)], capture_output=True, text=True).stdout.strip().split(',')[0])


def has_stream(path, kind):
    return kind in subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True).stdout


def probe_frames(path):
    return int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-count_frames', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', str(path)], capture_output=True, text=True, check=True).stdout.strip().rstrip(','))


def _expression_to_python(expression):
    """Rewrites the if(a,b,c) form so the real ffmpeg expression can be evaluated here."""
    while 'if(' in expression:
        start = expression.rindex('if(')
        depth, parts, cursor = 0, [], start + 3
        for index in range(start + 3, len(expression)):
            char = expression[index]
            if char == '(':
                depth += 1
            elif char == ')':
                if depth == 0:
                    parts.append(expression[cursor:index])
                    expression = f'(({parts[1]}) if ({parts[0]}) else ({parts[2]}))'.join((expression[:start], expression[index + 1:]))
                    break
                depth -= 1
            elif char == ',' and depth == 0:
                parts.append(expression[cursor:index])
                cursor = index + 1
    return expression


class RampClips(Clips):
    """A clip that gets brighter every frame, with a tone, so a frame's brightness says which moment it came from."""
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ramp = cls.root / 'ramp.mp4'
        run('-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=30:d=4', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=4',
            '-vf', "geq=lum='min(235,16+N*2)':cb=128:cr=128", '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(ramp))
        cls.facts[60] = probe_video(ramp)

    def setUp(self):
        super().setUp()
        self.data = patch.object(settings, 'data_dir', self.out / 'data')
        self.data.start()

    def tearDown(self):
        self.data.stop()
        super().tearDown()

    def level(self, path, number, size=(640, 360)):
        return self.frame(path, number, size)[size[1] // 2, size[0] // 2, 0]

    def source_frame(self, path, number):
        """Which source frame an exported frame shows, from its brightness."""
        if not hasattr(self, 'levels'):
            raw = subprocess.run([FFMPEG, '-v', 'error', '-i', str(self.facts[60].path), '-vf', 'scale=in_color_matrix=bt709:in_range=tv', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
            self.levels = np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3)[:, 90, 160, 0].astype(int)
        return int(np.argmin(np.abs(self.levels - self.level(path, number))))

    def stack(self, *clips):
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': f'c{number}', 'media_id': 60, **clip} for number, clip in enumerate(clips)]}]}

    def prepared(self, media_id, steady, backwards, portrait=False):
        facts = self.facts[media_id]
        if steady:
            facts = stabilise_service.ensure_stable(facts)
        if backwards:
            facts = reverse_service.ensure_reversed(facts)
        if portrait:
            choice, amount, pulled = portrait if isinstance(portrait, tuple) else (None, 'medium', None)
            pick = instance_service.from_choice(choice)
            pull = instance_service.from_pull(pulled, pick.kind if pick else 'people')
            finder = FAKE_FINDER if instance_service.is_everyone(pick) and (pull is None or instance_service.is_everyone(pull.to)) else FAKE_INSTANCES
            instance_service.prepare_portrait(facts, pick, amount, lambda _: None, lambda: False, finder=finder, pull=pull)
            facts = probe_video(instance_service.portrait_paths(facts.path, pick, amount, pull)[0])
        return facts
