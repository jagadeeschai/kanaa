"""Official cloud icons for diagrams: named from the vendors' pack layouts, searched, drawn once, and a line icon
in their place when a pack is not on this Mac."""
import json
import platform
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pydantic import ValidationError

from app.core.config import settings
from app.services import cloud_icon_service as icons
from app.services import diagram_graphics as dg
from app.services.timeline_schema import Format, Text
from tests.diagram_sample import SAMPLE

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#ed7100"/></svg>'
LAYOUT = ['aws/Architecture-Service-Icons_07312026/Arch_Compute/64/Arch_AWS-Lambda_64.svg',
          'aws/Architecture-Service-Icons_07312026/Arch_Storage/64/Arch_Amazon-Simple-Storage-Service_64.svg',
          'aws/Architecture-Group-Icons_07312026/Region_32.svg',
          'aws/Architecture-Group-Icons_07312026/AWS-Cloud-logo_32_Dark.svg',
          'aws/Resource-Icons_07312026/Res_Compute/Res_AWS-Lambda_Lambda-Function_48.svg',
          'azure/Azure_Public_Service_Icons/Icons/ai + machine learning/03438-icon-service-Azure-OpenAI.svg',
          'gcp/Unique Icons/BigQuery/SVG/BigQuery-512-color.svg',
          'gcp/Category Icons/AI _ Machine Learning/SVG/AI-ML-512-color.svg',
          'gcp/legacy/pubsub/pubsub.svg']


class CloudIcons(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        for name in LAYOUT:
            path = self.folder / 'icons' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(SVG)
        self.patch = mock.patch.object(settings, 'data_dir', self.folder)
        self.patch.start()
        icons._cached.cache_clear()
        icons._picture.cache_clear()

    def tearDown(self):
        self.patch.stop()
        icons._cached.cache_clear()
        icons._picture.cache_clear()
        shutil.rmtree(self.folder)

    def test_ids_come_from_the_pack_layouts(self):
        names = icons.catalogue()
        for key in ('aws:lambda', 'aws:simple-storage-service', 'aws:group-region', 'aws:group-cloud-logo-dark', 'aws:res-lambda-lambda-function',
                    'azure:openai', 'azure:azure-openai', 'gcp:bigquery', 'gcp:category-ai-machine-learning', 'gcp:pubsub'):
            self.assertIn(key, names)
        self.assertEqual(icons.installed(), {'aws': 7, 'gcp': 3, 'azure': 2})
        self.assertEqual(icons.name_of('aws:s3'), 'Amazon Simple Storage Service')

    def test_search_puts_the_service_first_and_lists_each_icon_once(self):
        self.assertEqual([hit['id'] for hit in icons.find('lambda')], ['aws:lambda', 'aws:res-lambda-lambda-function'])
        self.assertEqual(icons.find('s3')[0]['id'], 'aws:simple-storage-service')
        self.assertEqual([hit['id'] for hit in icons.find('openai')], ['azure:openai'])
        self.assertEqual(icons.find('bigquery', vendor='aws'), [])

    def test_a_box_without_the_pack_falls_back_to_its_line_icon(self):
        fmt = Format(width=640, height=360, fps=30)
        def box(**node):
            data = json.loads(json.dumps(SAMPLE))
            data['graphic'].update(diagram_nodes=[{'id': 'a', 'label': 'Function', 'x': .5, 'y': .5, 'w': .4, 'h': .4, 'shape': 'tile', **node}],
                                   diagram_edges=[], step_times=None)
            return dg._draw(Text.model_validate(data), fmt, 1.0)
        with mock.patch.object(icons, 'picture', return_value=None):
            self.assertEqual(box(icon='function', logo='aws:lambda').tobytes(), box(icon='function').tobytes())
        with self.assertRaises(ValidationError):
            box(logo='oracle:db')

    @unittest.skipUnless(platform.system() == 'Darwin' and shutil.which('swiftc'), 'AppKit draws the SVGs on a Mac')
    def test_an_icon_is_drawn_once_in_its_own_colours(self):
        picture = icons.picture('aws:lambda', 48)
        self.assertEqual(picture.size, (48, 48))
        self.assertEqual(picture.getpixel((24, 24))[:3], (237, 113, 0))
        self.assertTrue((self.folder / 'icons' / '_png' / f'aws-lambda-{icons.DRAWN}.png').is_file())
        self.assertIsNone(icons.picture('aws:not-here', 48))

    @unittest.skipUnless(platform.system() == 'Darwin' and shutil.which('swiftc'), 'AppKit draws the SVGs on a Mac')
    def test_a_box_shows_the_logo(self):
        data = json.loads(json.dumps(SAMPLE))
        data['graphic'].update(diagram_nodes=[{'id': 'a', 'label': 'Lambda', 'logo': 'aws:lambda', 'x': .5, 'y': .5, 'w': .4, 'h': .5, 'shape': 'tile'}],
                               diagram_edges=[], step_times=None)
        image = dg._draw(Text.model_validate(data), Format(width=640, height=360, fps=30), 1.0).convert('RGB')
        orange = sum(1 for r, g, b in image.getdata() if r > 200 and 90 < g < 135 and b < 30)
        self.assertGreater(orange, 500)
