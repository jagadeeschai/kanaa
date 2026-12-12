import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from app.services import diagram_graphics, explainer_graphics, gpu_render
from app.services.timeline_schema import Timeline


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('ffmpeg'), 'Requires the Mac GPU renderer and FFmpeg')
class SceneFrames(unittest.TestCase):
    def test_cued_frames_match_shared_reference(self):
        items = []
        for index, style in enumerate(('warm-paper', 'whiteboard', 'dark-band')):
            nodes = [{'id': name, 'label': name, 'x': x, 'y': .5, 'w': .25, 'h': .2}
                     for name, x in [('Input', .25), ('Token', .75)]]
            graphic = {'kind': 'diagram', 'style': style, 'from': [.5, .5], 'to': [.5, .5],
                       'width': 1, 'height': 1, 'diagram_nodes': nodes, 'step_times': [0, .5]}
            if index == 0:
                graphic['spread_step'] = 1
            elif index == 1:
                graphic['diagram_edges'] = [{'source': 'Input', 'target': 'Token', 'step': 1}]
            else:
                for node in nodes:
                    node['step'] = 1
            items.append({'id': style, 'start': index, 'length': 1, 'text': 'Tiles', 'graphic': graphic,
                          'scene_anchor': {'clip_id': 'speech', 'from': 0, 'cue': .5, 'to': 1}})
        timeline = Timeline.model_validate({'format': {'width': 480, 'height': 270, 'fps': 24},
                                            'layers': [{'kind': 'text', 'id': 'scene', 'items': items}]})
        self.assertEqual(gpu_render.unsupported(timeline, lambda _: None), [])
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / 'scene.mp4'
            gpu_render.render(timeline, lambda _: None, video)
            pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(video), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
            frames = np.frombuffer(pixels, np.uint8).reshape(-1, 270, 480, 3)
            for index, item in enumerate(timeline.layers[0].items):
                for frame in (10, 16, 22):
                    with self.subTest(style=item.graphic.style, frame=frame):
                        path = Path(folder) / 'reference.png'
                        state = diagram_graphics.state_at(item, frame / 24)
                        explainer_graphics.render(item, timeline.format, path, state / (len(diagram_graphics.states(item)) - 1))
                        with Image.open(path) as image:
                            ref = Image.new('RGB', image.size)
                            ref.paste(image, mask=image.getchannel('A'))
                        diff = np.abs(np.asarray(ref).astype(float) - frames[index * 24 + frame])
                        self.assertLess(diff.mean(), 8)
