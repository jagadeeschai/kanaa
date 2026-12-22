"""AI models are loaded once, shared, and let go when idle, without ever stopping work under way."""
import gc
import threading
import time
import unittest
import weakref
from pathlib import Path
from unittest.mock import patch

from app.services import model_store as store


class Model:
    pass


class Store(unittest.TestCase):
    def setUp(self):
        self.loads = []
        self.addCleanup(self.clear)
        for change in (patch.object(store, '_load', side_effect=lambda path: self.loads.append(path) or Model()), patch.object(store, 'IDLE_SECONDS', 0.2)):
            change.start()
            self.addCleanup(change.stop)
        self.clear()

    def clear(self):
        with store._lock:
            store._models.clear()
            if store._timer:
                store._timer.cancel()
                store._timer = None

    def wait(self, true, seconds=5):
        end = time.monotonic() + seconds
        while not true() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(true())

    def test_everything_shares_one_copy_even_when_asked_at_once(self):
        found = []
        threads = [threading.Thread(target=lambda: found.append(store.session(Path('a')))) for _ in range(8)]
        [each.start() for each in threads]
        [each.join() for each in threads]
        self.assertEqual((len(self.loads), len(set(map(id, found)))), (1, 1))

    def test_an_idle_model_leaves_memory_and_comes_back_when_needed(self):
        gone = weakref.ref(store.session(Path('a')))
        self.wait(lambda: gc.collect() is not None and gone() is None)
        store.session(Path('a'))
        self.assertEqual(len(self.loads), 2)

    def test_a_model_in_use_is_kept_while_an_idle_one_goes(self):
        store.session(Path('idle'))
        for _ in range(20):
            store.session(Path('busy'))
            time.sleep(0.03)
        self.assertEqual(self.loads, [Path('idle'), Path('busy')])
        self.assertEqual(list(store._models), [Path('busy')])
        self.wait(lambda: not store._models)

    def test_work_under_way_keeps_its_model(self):
        held = store.session(Path('a'))
        self.wait(lambda: not store._models)
        self.assertIsInstance(held, Model)


if __name__ == '__main__':
    unittest.main()
