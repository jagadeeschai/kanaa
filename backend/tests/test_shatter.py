"""Shatter (shatter.py): the shards are the whole picture, they lie still until it breaks and are gone at the end, and the
preview's own maths (shatter.ts) gives the same ones."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from app.services import shatter

ROOT = Path(__file__).resolve().parents[2]


class Shards(unittest.TestCase):
    def test_together_they_are_exactly_the_picture(self):
        for made in (shatter.mesh(1920, 1080), shatter.mesh(1080, 1920), shatter.mesh(1280, 720, 'bottom')):
            covered = sum(shatter._area(points) for points in made['shards'])
            self.assertAlmostEqual(covered / (made['width'] * made['height']), 1, places=6)
            self.assertTrue(all(shatter._convex(points) for points in made['shards'] if len(points) < 5))
            self.assertLessEqual(max(map(len, made['shards'])), shatter.CORNERS)

    def test_they_lie_still_until_it_breaks_and_are_gone_at_the_end(self):
        made = shatter.mesh(1920, 1080)
        for q in (0, 0.1, shatter.CRACKS):
            rows = shatter.poses(made, q)
            self.assertEqual(len(rows), len(made['shards']))
            self.assertLess(np.abs(rows[:, 1:10] - np.eye(3).ravel()).max(), 1e-6)
        self.assertEqual(len(shatter.poses(made, 1)), 0)
        # None comes past the camera, where it could not be drawn.
        for q in np.linspace(0, 0.99, 40):
            for row in shatter.poses(made, q):
                points = np.array(made['shards'][int(row[0])])
                self.assertGreater((points @ row[7:9] + row[9]).min(), 0.02)

    def test_at_rest_the_picture_is_untouched(self):
        rng = np.random.default_rng(1)
        words = rng.integers(0, 256, (180, 320, 4), np.uint8)
        self.assertLessEqual(np.abs(shatter.drawn(shatter.mesh(320, 180, 'center'), 0, words).astype(int) - words)[..., 3].max(), 0)

    def test_titles_that_break_alike_share_their_files(self):
        with tempfile.TemporaryDirectory() as folder:
            made = shatter.mesh(1280, 720, 'bottom')
            plans = [shatter.plan(made, [0.0, 0.5, None], Path(folder)) for _ in range(2)]
            self.assertEqual(plans[0], plans[1])
            self.assertEqual(len(list(Path(folder).iterdir())), 2)
            self.assertEqual(plans[0]['frames'][2], [])
            first, count = plans[0]['frames'][1][:2]
            rows = np.fromfile(plans[0]['poses'], '<f4').reshape(-1, 16)[first:first + count]
            np.testing.assert_allclose(rows, shatter.poses(made, 0.5), rtol=1e-5, atol=1e-4)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_preview_has_the_same_shards(self):
        script = f"""import {{ mesh, table, poses, behind, cracked }} from '{(ROOT / 'frontend/src/timeline/shatter.ts').as_uri()}';
const out = [];
for (const [w, h, title] of [[1920, 1080, null], [1080, 1920, null], [1280, 720, 'bottom']]) {{
  const made = mesh(w, h, title);
  out.push({{ table: [...table(made)], moments: [0.1, 0.33, 0.6, 0.9].map((q) => ({{ q, poses: [...poses(made, q)], behind: behind(q), cracked: cracked(made, q) }})) }});
}}
console.log(JSON.stringify(out));"""
        run = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True, cwd=ROOT / 'frontend')
        self.assertEqual(run.returncode, 0, run.stderr)
        for found, size in zip(json.loads(run.stdout), ((1920, 1080, None), (1080, 1920, None), (1280, 720, 'bottom'))):
            made = shatter.mesh(*size)
            np.testing.assert_allclose(np.array(found['table']).reshape(-1, 20), shatter.table(made), atol=1e-2)
            for moment in found['moments']:
                np.testing.assert_allclose(np.array(moment['poses']).reshape(-1, 16), shatter.poses(made, moment['q']), rtol=1e-4, atol=1e-2)
                np.testing.assert_allclose(moment['behind'], shatter.behind(moment['q']))
                self.assertAlmostEqual(moment['cracked'], shatter.cracked(made, moment['q']), places=5)


if __name__ == '__main__':
    unittest.main()
