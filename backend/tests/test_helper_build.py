"""The Swift helpers are built once per folder, and a test run can share one folder between all its processes."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import cutout_service as cutout

# Builds with a stand-in that takes a moment and notes each time it ran.
CHILD = '''
import sys, time
from pathlib import Path
from app.services import cutout_service as cutout
def build(source, target):
    with open(sys.argv[1], 'a') as log: log.write('built\\n')
    time.sleep(0.5)
    target.write_text('tool')
cutout._compile = build
assert cutout.helper().read_text() == 'tool'
'''


class HelperBuild(unittest.TestCase):
    def test_processes_sharing_a_folder_build_it_once(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'log'
            env = {**os.environ, 'KANAA_HELPERS_DIR': str(Path(folder) / 'tools'), 'PYTHONPATH': str(Path(cutout.__file__).resolve().parents[2])}
            running = [subprocess.Popen([sys.executable, '-c', CHILD, str(log)], env=env) for _ in range(4)]
            self.assertEqual([each.wait(60) for each in running], [0, 0, 0, 0])
            self.assertEqual(log.read_text().split(), ['built'])

    def test_kanaa_itself_keeps_its_helpers_in_its_own_data(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ), patch.object(cutout.settings, 'data_dir', Path(folder)), \
                patch.object(cutout, '_compile', side_effect=lambda source, target: (target.parent.mkdir(), target.write_text('tool'))) as build:
            os.environ.pop('KANAA_HELPERS_DIR', None)
            self.assertEqual(cutout.helper(), cutout.helper())
            self.assertEqual((build.call_count, [path.name for path in Path(folder).glob('bin/*.lock')]), (1, []))


if __name__ == '__main__':
    unittest.main()
