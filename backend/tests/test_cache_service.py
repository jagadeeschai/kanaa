"""What may be cleared, what may not, and that title pictures never push out cut-outs."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.config import settings
from app.db.database import get_connection, init_db
from app.services import asset_service, cache_service


class Cache(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.patch = patch.object(settings, 'data_dir', Path(self.temporary.name))
        self.patch.start()
        init_db()

    def tearDown(self):
        self.patch.stop()
        self.temporary.cleanup()

    def write(self, name, size=1000, age=100000):
        path = settings.data_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode().ljust(size, b'.'))
        for item in (path, path.parent):
            os.utime(item, (time.time() - age,) * 2)
        return path

    def clip(self, source, *names):
        key = asset_service.content_key(source)
        return [self.write(f'cache/{key}/{name}') for name in names]

    def test_clearing_takes_what_is_redrawn_and_unused_only(self):
        used, reversed_copy = self.clip(self.write('media/used.mp4'), 'person-mask-4.mp4', 'reversed.mp4')
        of_the_copy, = self.clip(reversed_copy, 'person-mask-4.mp4')
        song, = self.clip(self.write('video_audio/' + 'a' * 32), 'peaks.json')
        gone = self.write('cache/' + 'f' * 32 + '/proxy.mp4')
        arriving = self.write('cache/' + 'e' * 32 + '/proxy.mp4', age=10)
        title, outline = self.write('cache/text/a.png'), self.write('cache/people/x/person-1.png')
        status = cache_service.status()
        self.assertEqual((status['redrawn'], status['unused'], status['unused_count']), (1000, 1000, 1))
        self.assertEqual(cache_service.clear(['redrawn', 'unused']), 2000)
        self.assertEqual([path.exists() for path in (title, gone)], [False, False])
        for path in (used, reversed_copy, of_the_copy, song, arriving, outline):
            self.assertTrue(path.exists(), path)

    def test_nothing_is_cleared_while_kanaa_is_making_something(self):
        title = self.write('cache/text/a.png')
        with get_connection() as conn:
            conn.execute("INSERT INTO render_jobs(id,kind,label,status) VALUES('1','look','x','running')"); conn.commit()
        with self.assertRaises(cache_service.Busy):
            cache_service.clear(['redrawn'])
        self.assertTrue(title.exists())

    def test_prepared_copies_can_not_be_asked_for(self):
        for kinds in (['prepared'], [], ['redrawn', 'media']):
            with self.assertRaises(ValueError):
                cache_service.clear(kinds)

    def test_the_oldest_pictures_go_first_and_fresh_ones_stay(self):
        old, newer = self.write('cache/text/old.png', age=200000), self.write('cache/previews/new.mp4', age=100000)
        fresh = self.write('cache/text/fresh.png', age=5)
        self.assertEqual(cache_service.trim_redrawn(2500), 1000)
        self.assertEqual([path.exists() for path in (old, newer, fresh)], [False, True, True])
        cache_service.trim_redrawn(0)
        self.assertTrue(fresh.exists())

    def test_title_pictures_never_push_out_cut_outs(self):
        mask = self.write('cache/' + 'a' * 32 + '/person-mask-4.mp4', age=300000)
        title, outline = self.write('cache/text/a.png', size=9000), self.write('cache/people/person-1.png')
        asset_service.prune_cache(limit=1500)
        self.assertTrue(mask.exists() and title.exists() and outline.exists())

    def test_the_limit_is_kept(self):
        self.assertEqual(cache_service.limit_gb(), 2)
        cache_service.set_limit(5)
        self.assertEqual(cache_service.limit_gb(), 5)
        with self.assertRaises(ValueError):
            cache_service.set_limit(0)


if __name__ == '__main__':
    unittest.main()
