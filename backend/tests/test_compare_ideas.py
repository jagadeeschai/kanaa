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


def comparison():
    graphic = {'kind': 'diagram', 'style': 'warm-paper', 'from': [.5, .5], 'to': [.5, .5],
               'width': 1, 'height': 1, 'step_times': [0, .8], 'comparison_labels': {'context': 'savings'},
               'diagram_nodes': [{'id': key, 'label': label, 'x': .5, 'y': y, 'w': .72, 'h': .24}
                                 for key, label, y in [('context', 'river', .3), ('word', 'bank', .69)]],
               'diagram_edges': [{'source': 'context', 'target': 'word'}]}
    item = {'id': 'comparison', 'start': 0, 'length': 2, 'text': 'Context', 'graphic': graphic,
            'scene_anchor': {'clip_id': 'voice', 'from': 0, 'cue': .8, 'to': 2}}
    return Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': 24},
                                    'layers': [{'kind': 'text', 'id': 'scene', 'items': [item]}]})


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('ffmpeg'), 'Requires the Mac GPU renderer and FFmpeg')
class ComparisonFrames(unittest.TestCase):
    def test_only_the_changed_right_box_reveals_at_the_cue(self):
        timeline = comparison()
        item = timeline.layers[0].items[0]
        self.assertEqual(gpu_render.unsupported(timeline, lambda _: None), [])
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / 'test.mp4'
            gpu_render.render(timeline, lambda _: None, video)
            pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(video), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
            frames = np.frombuffer(pixels, np.uint8).reshape(-1, 360, 640, 3)
            reference = []
            for frame in (12, 19, 26, 38):
                state = diagram_graphics.state_at(item, frame / 24)
                path = Path(folder) / 'ref.png'
                explainer_graphics.render(item, timeline.format, path, state / (len(diagram_graphics.states(item)) - 1))
                with Image.open(path) as image:
                    rgb = Image.new('RGB', image.size)
                    rgb.paste(image, mask=image.getchannel('A'))
                    reference.append(np.asarray(rgb).astype(float))
                self.assertLess(np.abs(reference[-1] - frames[frame]).mean(), 8)
            before, last_before, during, after = reference
            np.testing.assert_array_equal(before, last_before)
            for picture in [during, after]:
                np.testing.assert_array_equal(before[:, :320], picture[:, :320])
                np.testing.assert_array_equal(before[200:, 320:], picture[200:, 320:])
            self.assertGreater(np.abs(before[40:180, 350:] - after[40:180, 350:]).mean(), 2)
            # Before the word the changed box waits with a "?", so the two sides already differ.
            self.assertGreater(np.abs(before[40:180, 30:290] - before[40:180, 350:610]).mean(), 1)

    def test_no_canvas_covers_the_picture(self):
        timeline = comparison()
        item = timeline.layers[0].items[0].model_copy(deep=True)
        item.graphic.style = 'cards'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'cards.png'
            explainer_graphics.render(item, timeline.format, path, 0)
            with Image.open(path) as image:
                alpha = np.asarray(image.getchannel('A'))
            self.assertEqual(alpha[:8, :8].max(), 0)  # The corners stay clear: the video or background shows.
            self.assertLess(alpha[340:, :].max(), 8)  # And the strip below the boxes and divider.
