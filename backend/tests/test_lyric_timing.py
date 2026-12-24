"""Finding when lyrics are sung: where a line starts, lyrics that are all out together, which answers to trust, and the job."""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import lyric_timing as timing, lyric_timing_service as service

ASSET = 'a' * 32


def voice(seconds, spans):
    """A voice that sounds during spans, over a faint hiss."""
    noise = np.random.default_rng(1).normal(0, 1, int(seconds * timing.RATE)).astype(np.float32)
    loud = np.full(len(noise), 0.0005, np.float32)
    for a, b in spans:
        loud[int(a * timing.RATE):int(b * timing.RATE)] = 0.2
    return noise * loud


class FakeListener:
    """Knows where every line is, and hears its two words evenly over it."""
    def __init__(self, truth, wander=None):
        self.truth, self.wander, self.calls = truth, wander or {}, 0

    def words(self, text):
        return [[int(text), 0], [int(text), 1]]

    def first_letter(self, tokens):
        return 1

    def find(self, samples, start, end, lines):
        self.calls += 1
        found = []
        for line in lines:
            n = line[0][0]
            a, b = self.truth[n]
            a += self.wander.get(n, 0) * self.calls
            found.append((np.linspace(a, b, 5), 0.9))
        return found


class Listening(unittest.TestCase):
    truth = [(4.0 + 7 * n + (n % 3), 7.0 + 7 * n + (n % 3)) for n in range(8)]

    def lines(self, by=0.0):
        return [{'text': str(n), 'start': a + by, 'end': b + by} for n, (a, b) in enumerate(self.truth)]

    def test_lines_are_found_where_the_voice_begins(self):
        for by in (0, 0.6, 5, -6):
            found = timing.listen(FakeListener(self.truth), voice(64, self.truth), self.lines(by))
            self.assertLess(max(abs(line['start'] - a) for line, (a, _) in zip(found['lines'], self.truth)), 0.06, by)
            self.assertTrue(all(line['sure'] for line in found['lines']), by)
            self.assertAlmostEqual(found['shift'], -by if abs(by) > 1 else found['shift'], delta=0.5)
            self.assertEqual(len(found['lines'][0]['words']), 2)

    def test_a_line_heard_in_different_places_is_not_trusted(self):
        found = timing.listen(FakeListener(self.truth, {3: 0.35}), voice(64, self.truth), self.lines())
        self.assertFalse(found['lines'][3]['sure'])
        self.assertTrue(found['lines'][0]['sure'])

    def test_a_note_held_before_the_line_does_not_start_it(self):
        sound = voice(20, [(2, 6), (9, 12)])
        level = timing.loudness(sound)
        # The first sound seems to begin in the note before, three seconds early.
        self.assertAlmostEqual(timing.settle(np.array([5.8, 9.2, 9.6, 10.0]), 1, timing.singing(level), level), 9, delta=0.06)
        self.assertAlmostEqual(timing.settle(np.array([5.8, 5.9, 9.2, 10.0]), 1, timing.singing(level), level), 9, delta=0.06)

    def test_far_doubtful_and_backward_lines_are_left_to_the_person(self):
        def one(start, clear=0.9):
            return {'start': start, 'end': start + 1, 'words': [0], 'clear': clear}
        now = [{'start': start} for start in (1, 5, 9, 12)]
        found = [[one(1.1), one(8), one(9.8, 0.2), one(12.2)]] * 3
        self.assertEqual([line['sure'] for line in timing.together(found, now)], [True, False, False, True])
        self.assertEqual([line['sure'] for line in timing.together([[one(5.4), one(5.3)]] * 3, [{'start': 5}, {'start': 5.2}])], [True, False])


class Asking(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.song = Path(folder.name) / 'song.wav'
        self.song.write_bytes(b'song')
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        found = patch('app.api.lyric_timing_routes.resolve_audio_asset', return_value=self.song)
        found.start()
        self.addCleanup(found.stop)

    def test_the_job_gives_the_lines_back(self):
        lines = [{'text': 'வா வா', 'start': -1, 'end': 2}, {'text': 'நிலவே', 'start': 3, 'end': 5}]
        with patch.object(service, 'find_lines', return_value={'lines': [], 'shift': 0, 'voice': True}) as find:
            job = self.client.post('/api/lyric-timing', json={'asset_id': ASSET, 'lines': lines}).json()['job_id']
            for _ in range(100):
                state = self.client.get(f'/api/jobs/{job}/status').json()
                if state['status'] in ('done', 'failed'):
                    break
                time.sleep(0.05)
        self.assertEqual((state['status'], state['timing']['voice']), ('done', True))
        self.assertEqual((find.call_args.args[0], find.call_args.args[1], find.call_args.args[2]), (self.song, lines, 'ta'))

    def test_lines_must_be_in_order_with_words_and_length(self):
        for lines in ([], [{'text': ' ', 'start': 0, 'end': 1}], [{'text': 'a', 'start': 2, 'end': 1}], [{'text': 'a', 'start': 2, 'end': 3}, {'text': 'b', 'start': 1, 'end': 2}]):
            self.assertIn(self.client.post('/api/lyric-timing', json={'asset_id': ASSET, 'lines': lines}).status_code, (400, 422), lines)
        self.assertIn('voice', self.client.get('/api/lyric-timing').json())

    def test_the_worker_tells_its_progress_answer_and_failure(self):
        real, seen = subprocess.Popen, []

        def worker(code):
            return lambda args, **options: real([sys.executable, '-c', code], **{**options, 'cwd': None})
        ask = lambda: service.find_lines(self.song, [{'text': 'a', 'start': 0, 'end': 1}], 'ta', lambda **values: seen.append(values), lambda: False)  # noqa: E731
        with patch('app.services.stem_service.stems_available', return_value=False):
            with patch.object(service.subprocess, 'Popen', worker('import sys,json; n=len(json.load(sys.stdin)); print("noise"); print(json.dumps({"progress": 50})); print(json.dumps({"result": {"lines": [n], "shift": 0}}))')):
                self.assertEqual(ask(), {'lines': [1], 'shift': 0, 'voice': False})
            self.assertIn({'progress': 50}, seen)
            with patch.object(service.subprocess, 'Popen', worker('import json; print(json.dumps({"error": "This song could not be read."})); raise SystemExit(1)')):
                with self.assertRaisesRegex(ValueError, 'could not be read'):
                    ask()

    def test_the_voice_is_taken_out_first(self):
        real = subprocess.Popen
        with patch('app.services.stem_service.stems_available', return_value=True), patch('app.services.stem_service.separate', return_value={'vocals': 'v' * 32, 'music': 'm'}), \
                patch.object(service.subprocess, 'Popen', lambda args, **options: real([sys.executable, '-c', 'import json,sys; sys.stdin.read(); print(json.dumps({"result": {"path": sys.argv[1]}}))', args[3]], **options)):
            found = service.find_lines(self.song, [], 'ta', lambda **values: None, lambda: False)
        self.assertEqual((found['path'], found['voice']), (str((settings.data_dir / 'video_audio' / ('v' * 32)).resolve()), True))


if __name__ == '__main__':
    unittest.main()
