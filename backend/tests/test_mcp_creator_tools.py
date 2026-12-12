import asyncio
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from tests.test_mcp import FakeApi, TIMELINE


class CreatorApi(FakeApi):
    """Plus a transcript for clip c0 (a 6 s trim of walk.mp4 placed at 0) and a check result."""
    def get(self, path):
        if path.startswith('/photos/1/words'):
            if 'language=auto' not in path:
                return {'words': None}
            return {'words': [{'w': 'Hello,', 's': 1.0, 'e': 1.4}, {'w': 'big', 's': 1.5, 'e': 1.8}, {'w': 'World!', 's': 1.9, 'e': 2.3},
                              {'w': 'later', 's': 7.0, 'e': 7.4}]}
        if path == '/projects/1/check':
            return {'issues': [{'kind': 'gap', 'start': 6, 'end': 7}], 'counts': {'gap': 1}}
        return super().get(path)


class CreatorTools(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.patch = patch('kanaa_mcp.server.HISTORY', Path(self.folder.name))
        self.patch.start()
        from kanaa_mcp.server import build_server
        self.api = CreatorApi()
        self.api.timeline['layers'].append({'id': 'cap', 'kind': 'captions', 'items': [
            {'id': 'k', 'start': 3, 'length': 2, 'words': [{'w': 'big', 's': 0}, {'w': 'world', 's': 0.5}]}]})
        self.server = build_server(self.api)

    def tearDown(self):
        self.patch.stop()
        self.folder.cleanup()

    def result(self, _tool, **args):
        result = asyncio.run(self.server.call_tool(_tool, args))
        if getattr(result, 'isError', False):
            raise ToolError(result.content[0].text)
        if getattr(result, 'structuredContent', None):
            return result.structuredContent.get('result', result.structuredContent)
        return json.loads(result.content[0].text)

    def test_a_phrase_is_found_in_speech_and_captions_ignoring_case_and_punctuation(self):
        found = self.result('find_words', project_id=1, query='big WORLD')['found']
        self.assertEqual([(f['start'], f['end']) for f in found], [(1.5, 2.3), (3.0, 5.0)])

    def test_words_outside_the_trim_are_left_out_and_a_stretch_can_be_listed(self):
        words = self.result('find_words', project_id=1, start=0, end=2)['words']
        self.assertEqual([w['w'] for w in words], ['Hello,', 'big', 'World!'])
        self.assertNotIn('later', [w['w'] for w in self.result('find_words', project_id=1)['words']])

    def test_a_layer_is_hidden_and_renamed_and_undo_brings_it_back(self):
        layer = self.result('set_layer', project_id=1, layer_id='tx', hidden=True, name='Labels')
        self.assertEqual((layer['hidden'], layer['name']), (True, 'Labels'))
        self.assertTrue(self.api.timeline['layers'][1]['hidden'])
        self.result('set_layer', project_id=1, layer_id='main', locked=True)
        self.assertTrue(self.api.timeline['layers'][0]['locked'])
        self.result('undo', project_id=1)
        self.result('undo', project_id=1)
        self.assertFalse(self.api.timeline['layers'][1].get('hidden', False))
        with self.assertRaises(ToolError):
            self.result('set_layer', project_id=1, layer_id='nope', hidden=True)

    def test_narration_caption_lines_give_each_word_its_place_in_the_line(self):
        self.api.timeline['layers'].append({'id': 'lines', 'kind': 'text', 'name': 'Captions', 'hidden': True, 'items': [
            {'id': 'l1', 'start': 10, 'length': 2, 'text': 'aaaa bbbb', 'style': 'plain', 'position': 'bottom', 'color': '#ffffff', 'size': 40}]})
        found = self.result('find_words', project_id=1, query='bbbb')['found']
        self.assertEqual([(f['start'], f['end']) for f in found], [(11.111, 12.0)])

    def test_the_check_passes_through(self):
        self.assertEqual(self.result('check_project', project_id=1)['counts'], {'gap': 1})


if __name__ == '__main__':
    unittest.main()
