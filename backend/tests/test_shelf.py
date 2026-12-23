"""The Studio's lists: exports ready or taken, the library's two halves, activity, and which projects were exported."""
import shutil
import sqlite3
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
from app.services import shelf_service
from app.services.media_service import index_media


class ShelfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        cls.video = Path(cls.fixture.name) / 'a.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=10', '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(cls.video)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.patches = [patch.object(settings, name, self.root / value) for name, value in (('data_dir', 'my-data'), ('thumbnail_dir', 'thumbs'), ('edit_workspace_dir', 'my-data/exports'))]
        for item in self.patches:
            item.start()
        self.client = TestClient(app, client=('127.0.0.1', 5000))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for item in reversed(self.patches):
            item.stop()
        self.temporary.cleanup()

    def media(self, name, stored, exported=True, folder=None):
        path = settings.data_dir / ('exports' if exported else 'media') / stored
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.video, path)
        return index_media(path, name, exported=exported, folder=folder)['id']

    def exports(self, state, **more):
        return self.client.get('/api/exports', params={'state': state, **more}).json()

    def names(self, page):
        return [item['filename'] for item in page['photos']]

    def test_a_downloaded_export_changes_lists_and_can_be_put_back(self):
        one = self.media('One.mp4', '1.mp4')
        self.media('Two.mp4', '2.mp4')
        self.assertEqual(self.names(self.exports('ready')), ['Two.mp4', 'One.mp4'])
        self.assertEqual(self.client.get(f'/api/photos/{one}/download').status_code, 200)
        self.assertEqual(self.names(self.exports('ready')), ['Two.mp4'])
        taken = self.exports('downloaded')
        self.assertEqual((self.names(taken), taken['counts']), (['One.mp4'], {'ready': 1, 'downloaded': 1}))
        self.assertTrue(taken['photos'][0]['downloaded_at'] and taken['photos'][0]['on_this_mac'])
        self.client.patch(f'/api/exports/{one}', json={'downloaded': False})
        self.assertEqual(self.exports('ready')['total'], 2)

    def test_an_export_moved_off_this_mac_is_not_ready_and_says_so(self):
        gone = self.media('Gone.mp4', 'g.mp4')
        (settings.data_dir / 'exports' / 'g.mp4').unlink()
        self.assertEqual(self.exports('ready')['total'], 0)
        item = self.exports('downloaded')['photos'][0]
        self.assertEqual((item['on_this_mac'], item['downloaded_at']), (False, None))
        self.assertEqual(self.client.get(f'/api/photos/{gone}/download').status_code, 404)
        self.assertIsNone(self.exports('downloaded')['photos'][0]['downloaded_at'])

    def test_exports_come_a_page_at_a_time_by_series_and_search(self):
        for number in range(1, 6):
            self.media(f'Lessons — Ep {number}: Part.mp4', f'{number}.mp4')
        self.media('பாடல்.mp4', 'song.mp4')
        page = self.exports('ready', limit=2, offset=4)
        self.assertEqual((len(page['photos']), page['total'], page['series']), (2, 6, [{'name': 'Lessons', 'count': 5}]))
        self.assertEqual(self.exports('ready', series='Lessons')['total'], 5)
        self.assertEqual(self.names(self.exports('ready', q='பாடல்')), ['பாடல்.mp4'])

    def test_downloading_ordinary_media_marks_nothing(self):
        mine = self.media('clip.mp4', 'c.mp4', exported=False)
        self.client.get(f'/api/photos/{mine}/download')
        self.assertIsNone(self.client.get(f'/api/photos/{mine}').json()['downloaded_at'])
        self.assertEqual(self.client.patch(f'/api/exports/{mine}', json={'downloaded': True}).status_code, 400)

    def test_the_library_keeps_your_files_apart_from_what_kanaa_made(self):
        self.media('holiday-2.mp4', 'a' * 32 + '.mp4', exported=False, folder='Song')  # A dash in its own name, and in the data folder's, is not Kanaa's.
        self.media('Scene (living picture).mp4', 'living-12ab.mp4', exported=False, folder='Song')
        self.media('AI scene 2 oil.mp4', 'b' * 32 + '.mp4', exported=False)
        ask = lambda **more: self.client.get('/api/photos', params={'collection': 'imports', **more}).json()
        self.assertEqual((self.names(ask(made=False)), ask(made=False)['counts']), (['holiday-2.mp4'], {'yours': 1, 'made': 2}))
        self.assertEqual(self.names(ask(made=True, folder='Song')), ['Scene (living picture).mp4'])
        self.assertEqual((ask()['total'], ask()['counts']), (3, {}))

    def test_activity_lists_finished_work_without_the_editors_previews(self):
        with get_connection() as conn:
            conn.executemany('INSERT INTO render_jobs(id,kind,label,status) VALUES(?,?,?,?)', [('a', 'video_export', 'Export: A', 'done'), ('b', 'look', 'Look: A', 'done'), ('c', 'living', 'Living', 'failed'), ('d', 'living', 'Now', 'running'), ('e', 'living', 'Fine', 'done'), ('f', 'media_prep', 'Preparing', 'done')])
            conn.commit()
        page = self.client.get('/api/activity', params={'limit': 1}).json()
        self.assertEqual((page['total'], [job['job_id'] for job in page['jobs']]), (2, ['c']))

    def test_a_finished_export_is_kept_on_its_project(self):
        media = self.media('clip.mp4', 'c.mp4', exported=False)
        project = self.client.post('/api/projects', json={'name': 'Mine', 'kind': 'edit', 'media_id': media}).json()
        exported = lambda: next(item['exported_at'] for item in self.client.get('/api/projects').json() if item['id'] == project['id'])
        self.assertIsNone(exported())
        job = self.client.post(f"/api/projects/{project['id']}/export", json=self.client.get(f"/api/projects/{project['id']}/timeline").json()).json()['job_id']
        for _ in range(1200):
            state = self.client.get(f'/api/jobs/{job}/status').json()
            if state['done']:
                break
            time.sleep(0.05)
        self.assertIsNone(state['error'])
        self.assertTrue(exported())

    def test_older_projects_are_matched_by_name_unless_two_share_it(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.executescript("""CREATE TABLE photos(id INTEGER, filename TEXT, is_export INTEGER, created_at TEXT); CREATE TABLE projects(id INTEGER, name TEXT);
            INSERT INTO photos VALUES(1,'A.mp4',1,'2026-01-01'),(2,'A.mp4',1,'2026-02-01'),(3,'Twin.mp4',1,'2026-01-01'),(4,'C.mp4',0,'2026-01-01');
            INSERT INTO projects VALUES(1,'A'),(2,'Twin'),(3,'Twin'),(4,'C');""")
        shelf_service.add_columns(conn)
        shelf_service.add_columns(conn)  # Every start runs it.
        self.assertEqual([row['exported_at'] for row in conn.execute('SELECT * FROM projects ORDER BY id')], ['2026-02-01', None, None, None])
        conn.close()


if __name__ == '__main__':
    unittest.main()
