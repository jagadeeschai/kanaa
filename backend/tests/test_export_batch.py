"""Exporting several projects: names, copies that are checked, nothing overwritten, stopping, trying again."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.database import get_connection
from app.main import app
from app.services import export_batch_service as batches
from app.services.media_service import index_media
from app.services.render_queue_service import enqueue_render


class Names(unittest.TestCase):
    def test_a_series_gets_a_folder_and_numbers_that_sort(self):
        self.assertEqual(str(batches.file_for('Snowflake Architect: Say It Two Ways — Ep 1: How to answer (v1)')), 'Snowflake Architect - Say It Two Ways/Ep 01 - How to answer.mp4')
        self.assertEqual(str(batches.file_for('Transformer architecture · 3 · Calculate one act of attention')), 'Transformer architecture/03 - Calculate one act of attention.mp4')
        self.assertEqual(str(batches.file_for('Trip: day 1/2')), 'Trip - day 1 -2.mp4')

    def test_names_can_never_leave_the_folder_or_be_too_long(self):
        for name in ('../../etc', '.. — ..', '/', '...'):
            path = batches.file_for(name)
            self.assertFalse(path.is_absolute())
            self.assertNotIn('..', path.parts)
        self.assertLess(len(batches.file_for('கனா ' * 100).name.encode()), 255)


class Batches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        cls.video = Path(cls.fixture.name) / 'made.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=10', '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(cls.video)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name).resolve()
        self.drive = root / 'drive'
        self.drive.mkdir()
        self.exports = 0
        self.hold = False
        self.failing = set()
        self.patches = [patch.object(settings, name, root / value) for name, value in (('data_dir', 'data'), ('thumbnail_dir', 'thumbs'), ('edit_workspace_dir', 'data/exports'))]
        self.patches.append(patch('app.api.timeline_routes.start_export', self.fake_export))
        for item in self.patches:
            item.start()
        self.client = TestClient(app, client=('127.0.0.1', 5000))
        self.client.__enter__()
        settings.edit_workspace_dir.mkdir(parents=True, exist_ok=True)
        source = settings.data_dir / 'media' / 'a.mp4'
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.video, source)
        self.media = index_media(source, 'a.mp4')['id']

    def tearDown(self):
        batches.stop()
        self.finish()
        self.client.__exit__(None, None, None)
        for item in reversed(self.patches):
            item.stop()
        self.temporary.cleanup()

    def fake_export(self, row, timeline, hardware=True):
        """The export queue is real; only the drawing is a copy of a small video."""
        self.exports += 1
        target = settings.edit_workspace_dir / f'{self.exports}.mp4'

        def run(should_cancel):
            while self.hold and not should_cancel():
                time.sleep(0.01)
            if row['name'] in self.failing:
                raise RuntimeError('No picture')
            shutil.copyfile(self.video, target)
            with target.open('ab') as file:
                file.write(row['name'].encode())  # Each project's export is its own.
            return {'progress': 100, 'output_photo_id': index_media(target, f"{row['name']}.mp4", exported=True)['id']}
        return enqueue_render('video_export', f"Export: {row['name']}", run, total=100), None

    def project(self, name, age=3600):
        with get_connection() as conn:
            identifier = conn.execute("INSERT INTO projects(name,kind,media_id,updated_at) VALUES(?,'edit',?,datetime('now',?))", (name, self.media, f'-{age} seconds')).lastrowid
            conn.commit()
        return identifier

    def finish(self):
        for _ in range(1000):
            if not batches.running():
                return batches.latest()
            time.sleep(0.01)
        self.fail('The batch did not finish')

    def run_batch(self, *ids, folder=True, clear=False):
        response = self.client.post('/api/export-batch', json={'project_ids': list(ids), 'folder': str(self.drive) if folder else None, 'clear_local': clear})
        self.assertEqual(response.status_code, 200, response.text)
        return self.finish()

    def local(self):
        return sorted(path.name for path in settings.edit_workspace_dir.glob('*.mp4'))

    def test_exports_copies_checks_and_clears(self):
        one, two = self.project('Series — Ep 1: First'), self.project('Series — Ep 2: Second')
        batch = self.run_batch(one, two, clear=True)
        self.assertEqual([item['status'] for item in batch['items']], ['done', 'done'])
        for name, title in (('Ep 01 - First', 'Series — Ep 1: First'), ('Ep 02 - Second', 'Series — Ep 2: Second')):
            self.assertEqual((self.drive / 'Series' / f'{name}.mp4').read_bytes(), self.video.read_bytes() + title.encode())
        self.assertEqual(self.local(), [])
        self.assertFalse(list(self.drive.rglob('*.part')))

    def test_without_clearing_or_a_folder_the_macs_copy_stays(self):
        self.run_batch(self.project('One'))
        self.assertEqual(self.local(), ['1.mp4'])
        batch = self.run_batch(self.project('Two'), folder=False)
        self.assertEqual(batch['items'][0]['status'], 'done')
        self.assertEqual(self.local(), ['1.mp4', '2.mp4'])

    def test_what_is_saved_is_skipped_and_a_changed_project_is_kept_beside_it(self):
        one = self.project('One')
        self.run_batch(one, clear=True)
        self.assertEqual(self.run_batch(one)['items'][0]['status'], 'skipped')
        self.assertTrue(self.client.get('/api/export-batch/choices', params={'last': True}).json()['projects'][0]['saved'])
        with get_connection() as conn:
            conn.execute("UPDATE projects SET updated_at=datetime('now','-60 seconds') WHERE id=?", (one,)); conn.commit()
        self.run_batch(one)
        self.assertEqual(sorted(path.name for path in self.drive.glob('*.mp4')), ['One 2.mp4', 'One.mp4'])

    def test_a_copy_made_some_other_way_counts_only_when_newer_than_the_project(self):
        old, new = self.project('Old', age=60), self.project('New', age=60)
        for name, age in (('Old', 600), ('New', 0)):
            (self.drive / f'{name}.mp4').write_bytes(b'theirs')
            os.utime(self.drive / f'{name}.mp4', (time.time() - age,) * 2)
        batch = self.run_batch(old, new)
        self.assertEqual([item['status'] for item in batch['items']], ['done', 'skipped'])
        self.assertEqual((self.drive / 'Old.mp4').read_bytes(), b'theirs')

    def test_projects_with_the_same_name_each_get_their_own_export(self):
        batch = self.run_batch(self.project('Same'), self.project('Same'))
        self.assertEqual([item['status'] for item in batch['items']], ['done', 'done'])
        self.assertEqual(self.exports, 2)
        self.assertEqual(len(list(self.drive.glob('*.mp4'))), 2)

    def test_a_copy_that_does_not_match_is_removed_and_the_macs_copy_kept(self):
        with patch.object(batches, '_hash_from_drive', return_value='wrong'):
            batch = self.run_batch(self.project('One'), clear=True)
        self.assertEqual(batch['items'][0]['status'], 'failed')
        self.assertIn('did not match', batch['items'][0]['note'])
        self.assertEqual(list(self.drive.rglob('*')), [])
        self.assertEqual(self.local(), ['1.mp4'])
        # Trying again only copies: the video is already made.
        self.assertEqual(self.client.post(f"/api/export-batch/{batch['id']}/try-again").status_code, 200)
        self.assertEqual(self.finish()['items'][0]['status'], 'done')
        self.assertEqual(self.exports, 1)
        self.assertEqual(self.local(), [])

    def test_one_failing_does_not_stop_the_rest(self):
        self.failing.add('Bad')
        batch = self.run_batch(self.project('Bad'), self.project('Good'))
        self.assertEqual([(item['status'], item['note']) for item in batch['items']], [('failed', 'No picture'), ('done', None)])

    def test_stopping_and_carrying_on(self):
        self.hold = True
        ids = [self.project('One'), self.project('Two')]
        self.client.post('/api/export-batch', json={'project_ids': ids, 'folder': str(self.drive)})
        for _ in range(500):
            if batches.latest()['items'][0]['status'] == 'exporting':
                break
            time.sleep(0.01)
        self.assertEqual(self.client.post('/api/export-batch', json={'project_ids': ids}).status_code, 400)  # One at a time.
        self.client.post('/api/export-batch/stop')
        batch = self.finish()
        self.assertEqual((batch['status'], [item['status'] for item in batch['items']]), ('stopped', ['stopped', 'stopped']))
        self.hold = False
        self.client.post(f"/api/export-batch/{batch['id']}/try-again")
        self.assertEqual([item['status'] for item in self.finish()['items']], ['done', 'done'])

    def test_a_missing_drive_and_kanaas_own_folder_are_refused(self):
        one = self.project('One')
        for folder in (self.drive / 'gone', settings.data_dir, 'relative'):
            self.assertEqual(self.client.post('/api/export-batch', json={'project_ids': [one], 'folder': str(folder)}).status_code, 400)
        self.assertEqual(self.client.post('/api/export-batch', json={'project_ids': [one], 'clear_local': True}).status_code, 400)
        self.assertEqual(self.client.post('/api/export-batch', json={'project_ids': [999]}).status_code, 400)

    def test_an_export_asked_for_before_the_last_change_is_not_used(self):
        one = self.project('One')
        self.run_batch(one, folder=False)
        with get_connection() as conn:
            conn.execute("UPDATE projects SET updated_at=datetime('now','+5 seconds') WHERE id=?", (one,)); conn.commit()
        self.run_batch(one)
        self.assertEqual(self.exports, 2)

    def test_a_restart_leaves_a_record_to_carry_on_from(self):
        batch = self.run_batch(self.project('One'))
        with get_connection() as conn:
            conn.execute("UPDATE export_batch_items SET status='copying'"); conn.execute("UPDATE export_batches SET status='running'"); conn.commit()
        batches.recover_after_restart()
        after = batches.latest()
        self.assertEqual((after['id'], after['status'], after['items'][0]['status']), (batch['id'], 'finished', 'failed'))


if __name__ == '__main__':
    unittest.main()
