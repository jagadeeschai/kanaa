"""set_camera and set_layer_depth: one-click moves and depths that pass Kanaa's timeline rules."""
import unittest

from mcp.server.mcpserver.exceptions import ToolError

from app.services.timeline_schema import Timeline
from kanaa_mcp import camera_tools
from tests.test_mcp_voice import Server


class CameraTools(unittest.TestCase):
    def setUp(self):
        self.timeline = Timeline.model_validate({'format': {'width': 1920, 'height': 1080, 'fps': 30}, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 8}, {'id': 'b', 'media_id': 1, 'start': 8, 'in': 0, 'out': 12}]},
            {'id': 'words', 'kind': 'text', 'items': []}, {'id': 'music', 'kind': 'audio', 'items': []}]}).model_dump(mode='json', by_alias=True)
        server = Server()
        camera_tools.register(server, None, lambda _: self.timeline, self.keep, None)
        self.tools = server.tools

    def keep(self, project_id, before, after, what):
        Timeline.model_validate(after)
        self.timeline = after

    def test_a_drift_turns_at_the_cut(self):
        made = self.tools['set_camera'](1, 'drift', depth_blur=0.5)['camera']
        self.assertEqual([k['t'] for k in made['keyframes']['x']], [0, 8, 20])
        self.assertEqual(self.timeline['camera']['depth_blur'], 0.5)

    def test_custom_and_off(self):
        self.tools['set_camera'](1, 'custom', keyframes={'zoom': [{'t': 0, 'v': 1}, {'t': 5, 'v': 1.3, 'ease': 'easeInOut'}]})
        self.assertEqual(self.timeline['camera']['move'], 'custom')
        self.tools['set_camera'](1, 'off')
        self.assertIsNone(self.timeline['camera'])
        with self.assertRaises(ToolError):
            self.tools['set_camera'](1, 'spin')

    def test_depths(self):
        self.timeline['layers'][0]['id'] = 'track-1'
        self.tools['set_layer_depth'](1, 'main', 'back')  # The main track by its alias.
        self.tools['set_layer_depth'](1, 'words', 0.6)
        self.assertEqual([l.get('depth') for l in self.timeline['layers'][:2]], [2.0, 0.6])
        with self.assertRaises(ToolError):
            self.tools['set_layer_depth'](1, 'music', 'far')

    def test_light_explainer(self):
        self.timeline['layers'][1]['items'] = [{'id': 'g', 'start': 1, 'length': 6, 'text': 'Steps', 'graphic': {'kind': 'step-list', 'from': [.5, .5], 'to': [.5, .5], 'steps': ['A', 'B']}}]
        made = self.tools['light_explainer'](1)
        self.assertEqual(made['backlights'], 1)
        self.assertEqual(self.tools['light_explainer'](1, off=True)['backlights'], 0)

    def test_reveal_sounds(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        self.timeline['layers'][1]['items'] = [{'id': 'g', 'start': 1, 'length': 6, 'text': 'Steps', 'graphic': {'kind': 'step-list', 'from': [.5, .5], 'to': [.5, .5], 'steps': ['A', 'B'], 'step_times': [0, 2]}}]
        with tempfile.TemporaryDirectory() as folder, patch('app.services.sound_effect_service.settings') as settings:
            settings.data_dir = Path(folder)
            self.assertEqual(self.tools['reveal_sounds'](1)['pops'], 2)
            self.assertEqual(self.tools['reveal_sounds'](1, off=True)['pops'], 0)


if __name__ == '__main__':
    unittest.main()
