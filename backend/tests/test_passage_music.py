import unittest

from app.services.passage_music import PassageRequest, propose
from app.services.timeline_service import sound_steps


class PassageMusic(unittest.TestCase):
    def setUp(self):
        self.request = PassageRequest.model_validate({
            'start': 4, 'end': 5, 'sound_ids': ['score'],
            'timeline': {'layers': [{'kind': 'audio', 'id': 'music', 'items': [{
                'id': 'score', 'media_id': 1, 'start': 3, 'in': 10, 'out': 18,
                'speed': 2, 'music_dips': [{'start': 11, 'end': 12}],
            }]}]},
        })

    def test_review_is_read_only_and_trim_speed_and_union_are_preserved(self):
        original = self.request.model_dump()
        result = propose(self.request)
        self.assertEqual(result['dips']['score'], [{'start': 11, 'end': 14}])
        self.assertEqual(self.request.model_dump(), original)
        original['timeline']['layers'][0]['items'][0]['music_dips'] = result['dips']['score']
        applied = PassageRequest.model_validate(original, by_name=True)
        with self.assertRaisesRegex(ValueError, 'already lowered'):
            propose(applied)
        steps = sound_steps(applied.timeline.layers[0].items[0])
        self.assertIn("volume='1-0.5*clip(min((t-1.000000)/0.08,(4.000000-t)/0.08),0,1)':eval=frame", steps)

    def test_the_dip_eases_in_and_out_without_a_step(self):
        import subprocess, tempfile
        from pathlib import Path
        from app.services.timeline_schema import Sound
        sound = Sound.model_validate({'id': 's', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2, 'music_dips': [{'start': .5, 'end': 1.5}]})
        steps = sound_steps(sound)
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'tone.raw'
            subprocess.run(['/opt/homebrew/bin/ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=2',
                            '-af', ','.join(steps), '-f', 'f32le', '-ac', '1', str(out)], check=True)
            import array
            samples = array.array('f', out.read_bytes())
        full = max(abs(x) for x in samples[4800:19200])  # The sine source's own level (1/8).
        level = lambda a, b: max(abs(x) for x in samples[int(a * 48000):int(b * 48000)]) / full
        self.assertAlmostEqual(level(.1, .4), 1.0, delta=.02)
        self.assertAlmostEqual(level(.7, 1.3), .5, delta=.02)
        self.assertAlmostEqual(level(1.7, 1.95), 1.0, delta=.02)
        # Never a jump: from one 10 ms window to the next the peak moves by far less than the whole dip.
        peaks = [level(n / 100, (n + 1) / 100) for n in range(40, 170)]
        self.assertLess(max(abs(a - b) for a, b in zip(peaks, peaks[1:])), .2)

    def test_locked_music_is_unavailable(self):
        self.request.timeline.layers[0].locked = True
        with self.assertRaisesRegex(ValueError, 'unlocked'):
            propose(self.request)
