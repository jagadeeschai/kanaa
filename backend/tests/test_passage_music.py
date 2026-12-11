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
        self.assertIn("volume='if(gte(t,1.000000000)*lt(t,4.000000000),0.5,1)':eval=frame", steps)

    def test_locked_music_is_unavailable(self):
        self.request.timeline.layers[0].locked = True
        with self.assertRaisesRegex(ValueError, 'unlocked'):
            propose(self.request)
