"""Write-on: the title is revealed left to right with a pen edge, same frames in preview, ffmpeg and GPU."""
import unittest

import numpy as np

from app.services.particle_frames import ENTERS, has_particles, moments, particle_frame, write_on_frame


def title(width=200, height=60, ink=255):
    """A simple two-band 'title': ink across the middle rows, clear elsewhere."""
    rgba = np.zeros((height, width, 4), np.uint8)
    rgba[20:40, :, :3] = ink
    rgba[20:40, :, 3] = 255
    return rgba


class WriteOn(unittest.TestCase):
    def test_registered_as_an_enter(self):
        self.assertEqual(ENTERS['write-on'], 3)
        item = type('T', (), {'enter': type('A', (), {'preset': 'write-on', 'duration': .8})(), 'exit': None, 'length': 3.0})()
        self.assertTrue(has_particles(item))
        shown = moments(item, 30, 90)
        self.assertIn(0, shown)
        self.assertEqual(shown[0][0], 3)
        self.assertNotIn(60, shown)  # after the entrance, the title's own picture

    def test_reveal_sweeps_left_to_right(self):
        start = write_on_frame(title(), 0.05)
        half = write_on_frame(title(), 0.5)
        done = write_on_frame(title(), 1.0)
        ink = lambda frame: int((frame[..., 3] > 128).sum())
        self.assertLess(ink(start), ink(half))
        self.assertLess(ink(half), ink(done))
        self.assertEqual(ink(done), int((title()[..., 3] > 128).sum()), 'at rest the whole title shows')
        # At half, the left side is revealed and the right side is not.
        left = int((half[20:40, :60, 3] > 128).sum())
        right = int((half[20:40, 160:, 3] > 128).sum())
        self.assertGreater(left, 0)
        self.assertEqual(right, 0)

    def test_pen_edge_brightens_just_behind_the_front(self):
        half = write_on_frame(title(ink=120), 0.5)
        row = half[30, :, :3].astype(int).sum(axis=1)
        lit = np.nonzero(row > 120 * 3 + 60)[0]  # brighter than the grey ink
        self.assertTrue(len(lit), 'a warm pen edge is drawn')
        self.assertLess(int(lit.mean()), 120, 'the pen edge sits near the middle at half')

    def test_mode_three_dispatches(self):
        a = particle_frame(title(), 0.4, 3)
        b = write_on_frame(title(), 0.4)
        self.assertTrue((a == b).all())


if __name__ == '__main__':
    unittest.main()
