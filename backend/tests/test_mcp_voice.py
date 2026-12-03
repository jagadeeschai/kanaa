"""add_voice: a voice-over file laid on the Voice sound layer, passing Kanaa's timeline rules, a second on the same layer."""
import tempfile
import unittest
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError

from app.services.timeline_schema import Timeline
from kanaa_mcp import voice_tools


class Server:
    def __init__(self):
        self.tools = {}

    def tool(self, annotations=None):
        def keep(function):
            self.tools[function.__name__] = function
            return function
        return keep


class Api:
    def upload(self, route, file):
        assert route == '/video-audio'
        return {'asset_id': 'b' * 32, 'duration': 4.25}


class AddVoice(unittest.TestCase):
    def setUp(self):
        self.timeline = Timeline.model_validate({'format': {'width': 1920, 'height': 1080, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': []}]}).model_dump(mode='json', by_alias=True)
        self.saved = []
        server = Server()
        voice_tools.register(server, Api(), lambda _: self.timeline, self.keep, None)
        self.add = server.tools['add_voice']
        self.file = Path(tempfile.mkdtemp()) / 'line.wav'
        self.file.write_bytes(b'RIFF')

    def keep(self, project_id, before, after, what):
        Timeline.model_validate(after)  # Kanaa's own rules.
        self.saved.append(what)
        self.timeline = after

    def test_two_lines_on_one_voice_layer(self):
        first = self.add(1, str(self.file), start=0.5, name='Intro')
        second = self.add(1, str(self.file), start=5)
        self.assertEqual(first['length'], 4.25)
        voices = [l for l in self.timeline['layers'] if l['kind'] == 'audio' and l['name'] == 'Voice']
        self.assertEqual(len(voices), 1)
        self.assertEqual([i['start'] for i in voices[0]['items']], [0.5, 5])
        self.assertEqual(len(self.saved), 2)

    def test_bad_input(self):
        with self.assertRaises(ToolError):
            self.add(1, '/no/such.wav')
        with self.assertRaises(ToolError):
            self.add(1, str(self.file), volume=3)


class Loudness(AddVoice):
    def test_exports_level_to_youtube_loudness(self):
        server = Server()
        voice_tools.register(server, Api(), lambda _: self.timeline, self.keep, None)
        self.assertEqual(server.tools['set_loudness'](1), {'normalize_audio': True})
        self.assertIs(self.timeline['normalize_audio'], True)
        server.tools['set_loudness'](1, normalize=False)
        self.assertIs(self.timeline['normalize_audio'], False)
