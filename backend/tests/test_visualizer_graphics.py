"""The music visualizer graphic: baked loudness in, per-frame bars out, same states in preview and export."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app.services import explainer_graphics
from app.services.timeline_schema import Format, Text
from app.services.visualizer_graphics import MAX_STATES, level_at, render_visualizer, visualizer_states, visualizer_times

FMT = Format(width=640, height=360, fps=30)


def item(length=4.0, values=None, mode='bars'):
    values = values if values is not None else [i / 59 for i in range(60)]
    return Text(id='viz', start=0, length=length, text='Music visualizer', style='plain', position='center', color='#ffffff', size=44,
                transform={'x': .5, 'y': .5, 'scale': 1, 'opacity': 1},
                graphic={'kind': 'visualizer', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .6, 'height': .4,
                         'line_width': .006, 'values': values, 'viz_bars': 24, 'viz_mode': mode})


class States(unittest.TestCase):
    def test_states_run_across_the_whole_length_at_15_per_second(self):
        self.assertEqual(visualizer_states(item(4.0), 30), 60)
        self.assertEqual(visualizer_states(item(60.0), 30), MAX_STATES)
        self.assertEqual(visualizer_states(item(0.05), 30), 2)
        times = visualizer_times(item(4.0), 30)
        self.assertEqual(len(times), 60)
        self.assertAlmostEqual(times[0], 0)
        self.assertAlmostEqual(times[-1], 4.0)

    def test_state_at_maps_time_linearly(self):
        graphic = item(4.0)
        self.assertEqual(explainer_graphics.state_at(graphic, 0, 30), 0)
        self.assertEqual(explainer_graphics.state_at(graphic, 2.0, 30), 29)  # 59 intervals over 4 s
        self.assertEqual(explainer_graphics.state_at(graphic, 99, 30), 59)
        self.assertEqual(explainer_graphics.state_count(graphic, 30), 60)


class Levels(unittest.TestCase):
    def test_level_at_interpolates_and_clamps(self):
        values = [0.0, 1.0]
        self.assertAlmostEqual(level_at(values, 0), 0.2, places=5)   # smoothed 20% towards the clamped neighbour
        self.assertAlmostEqual(level_at(values, 1), 0.8, places=5)
        self.assertEqual(level_at([], .5), 0.0)
        self.assertEqual(level_at([0.5], .5), 0.5)


class Drawing(unittest.TestCase):
    def test_frames_differ_over_time_and_stay_inside_the_box(self):
        graphic = item(4.0)
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / 'a.png'
            last = Path(folder) / 'b.png'
            explainer_graphics.render(graphic, FMT, first, 0.0)
            explainer_graphics.render(graphic, FMT, last, 1.0)
            a = Image.open(first).convert('RGBA')
            b = Image.open(last).convert('RGBA')
            self.assertNotEqual(a.tobytes(), b.tobytes())
            self.assertTrue(a.getbbox(), 'something is drawn')
            box = a.getbbox()
            self.assertGreaterEqual(box[0], 0)
            self.assertLessEqual(box[2], FMT.width)

    def test_all_modes_draw(self):
        for mode in ('bars', 'mirror', 'wave'):
            image = render_visualizer(item(2.0, mode=mode), FMT, 0.5)
            self.assertTrue(image.getbbox(), mode)

    def test_silence_draws_nothing_loud_but_something(self):
        image = render_visualizer(item(2.0, values=[0.0] * 30), FMT, 0.5)
        self.assertTrue(image.getbbox())


if __name__ == '__main__':
    unittest.main()
