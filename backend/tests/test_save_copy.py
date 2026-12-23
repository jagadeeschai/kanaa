"""A finished video saved to Downloads: under its own name, never over another file, and only from the Mac itself."""
import os
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import save_copy_service
from app.services.media_service import index_media
from app.services.timeline_schema import Timeline
from pydantic import ValidationError
from tests import test_shelf


class SaveCopy(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.folder = Path(self.box.name) / 'Downloads'
        self.source = Path(self.box.name) / 'abc.mp4'
        self.source.write_bytes(b'video' * 100)

    def test_the_same_name_twice_keeps_both(self):
        first = save_copy_service.save_copy(self.source, 'வா வா.mp4', self.folder)
        first.write_bytes(b'mine')
        second = save_copy_service.save_copy(self.source, 'வா வா.mp4', self.folder)
        self.assertEqual([first.name, second.name], ['வா வா.mp4', 'வா வா 2.mp4'])
        self.assertEqual(first.read_bytes(), b'mine')
        self.assertEqual(second.read_bytes(), self.source.read_bytes())
        self.assertEqual(len(list(self.folder.iterdir())), 2)  # No part file left.

    def test_a_name_cannot_leave_the_folder(self):
        saved = save_copy_service.save_copy(self.source, '../../a/b.mp4', self.folder)
        self.assertEqual(saved.parent, self.folder)
        self.assertEqual(save_copy_service.free_name(self.folder, '...').name, 'Video.mp4')

    def test_a_copy_that_fails_leaves_nothing(self):
        with patch.object(save_copy_service, 'duplicate', side_effect=OSError('gone')), self.assertRaises(OSError):
            save_copy_service.save_copy(self.source, 'a.mp4', self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_copy_to_send_has_its_own_name_and_old_ones_go(self):
        with patch.object(save_copy_service.tempfile, 'gettempdir', return_value=self.box.name):
            first = save_copy_service.copy_to_send(self.source, 7, '../வா வா.mp4')
            second = save_copy_service.copy_to_send(self.source, 7, 'வா வா.mp4')
            self.assertEqual(second.name, 'வா வா.mp4')
            self.assertNotEqual(first.parent, second.parent)
            self.assertEqual(first.parent.parent, Path(self.box.name) / 'kanaa-send')
            second.write_bytes(b'changed')
            self.assertEqual(self.source.read_bytes(), b'video' * 100)  # The original is never touched.
            old = time.time() - save_copy_service.KEEP_SENT - 60
            os.utime(first.parent, (old, old))
            save_copy_service.copy_to_send(self.source, 8, 'b.mp4')
            self.assertFalse(first.exists())
            self.assertTrue(second.exists())

    def test_whatsapp_refusing_is_said(self):
        with patch.object(save_copy_service.subprocess, 'run') as run:
            run.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, 'Show the file'):
                save_copy_service.open_in_whatsapp(self.source)
            run.return_value.returncode = 0
            save_copy_service.open_in_whatsapp(self.source)
            self.assertEqual(run.call_args.args[0], ['open', '-b', 'net.whatsapp.WhatsApp', str(self.source)])


class SaveCopyApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_shelf.ShelfTests.setUpClass.__func__(cls)
        cls.client = TestClient(app, client=('127.0.0.1', 5000))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.fixture.cleanup()

    def test_saved_shown_and_marked_as_taken(self):
        target = settings.data_dir / 'media' / f'{uuid.uuid4().hex}.mp4'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.video.read_bytes())
        media = index_media(target, 'Our day.mp4', exported=True)
        shown = []
        with tempfile.TemporaryDirectory() as home, patch.object(save_copy_service.Path, 'home', return_value=Path(home)), patch.object(save_copy_service, 'show', shown.append):
            response = self.client.post(f"/api/photos/{media['id']}/save-copy")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {'name': 'Our day.mp4'})
            self.assertEqual(shown, [Path(home) / 'Downloads' / 'Our day.mp4'])
            self.assertTrue(shown[0].is_file())
        taken = self.client.get('/api/exports?state=downloaded').json()
        self.assertIn(media['id'], [row['id'] for row in taken['photos']])

    def test_sending_opens_a_copy_and_never_the_original(self):
        target = settings.data_dir / 'media' / f'{uuid.uuid4().hex}.mp4'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.video.read_bytes())
        media = index_media(target, 'Send me.mp4', exported=True)
        opened = []
        with tempfile.TemporaryDirectory() as box, patch.object(save_copy_service.tempfile, 'gettempdir', return_value=box), patch.object(save_copy_service, 'open_in_whatsapp', opened.append):
            path = Path(self.client.post(f"/api/photos/{media['id']}/send-copy").json()['path'])
            self.assertEqual((path.name, path.read_bytes()), ('Send me.mp4', target.read_bytes()))
            self.assertEqual(self.client.post(f"/api/photos/{media['id']}/whatsapp").json(), {'opened': True})
            self.assertEqual(opened[0].name, 'Send me.mp4')
            self.assertNotEqual(opened[0], target)
        # Opening an app is not proof that anything was sent, so the video is not marked as taken.
        self.assertIn(media['id'], [row['id'] for row in self.client.get('/api/exports?state=ready').json()['photos']])

    def test_another_device_cannot_send_from_the_mac(self):
        gate = 'app.services.phone_service.'  # A phone that is signed in, so it gets as far as these routes.
        with patch(gate + 'is_local', return_value=False), patch(gate + 'enabled', return_value=True), patch(gate + 'signed_in', return_value=True), patch.object(save_copy_service, 'open_in_whatsapp') as opened:
            for way in ('send-copy', 'whatsapp', 'save-copy'):
                self.assertEqual(self.client.post(f'/api/photos/1/{way}').status_code, 403)
            self.assertEqual(self.client.get('/api/send-ways').json(), {'whatsapp': False})
            opened.assert_not_called()


class FeelField(unittest.TestCase):
    def test_a_timeline_remembers_its_feel(self):
        base = {'version': 2, 'format': {'width': 1920, 'height': 1080, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': []}]}
        self.assertEqual(Timeline.model_validate({**base, 'feel': 'calm'}).feel, 'calm')
        self.assertIsNone(Timeline.model_validate(base).feel)
        with self.assertRaises(ValidationError):
            Timeline.model_validate({**base, 'feel': 'angry'})


if __name__ == '__main__':
    unittest.main()
