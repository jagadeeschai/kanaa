"""Kanaa Studio comes and goes with Kanaa: started when it is set up and built, reused when already running, explained
when missing, and only a Studio Kanaa started is stopped with it."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.services import agent_studio


class AgentStudio(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(agent_studio, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        agent_studio._started = None

    def ready(self):
        (self.root / 'backend' / '.venv' / 'bin').mkdir(parents=True)
        (self.root / 'backend' / '.venv' / 'bin' / 'python').write_text('')
        (self.root / 'frontend' / 'dist').mkdir(parents=True)
        (self.root / 'frontend' / 'dist' / 'index.html').write_text('')

    def test_missing_or_unbuilt_is_explained(self):
        with mock.patch.object(agent_studio, '_answers', return_value=False):
            self.assertIn('not set up', agent_studio.status()['reason'])
            (self.root / 'backend' / '.venv' / 'bin').mkdir(parents=True)
            (self.root / 'backend' / '.venv' / 'bin' / 'python').write_text('')
            self.assertIn('not built', agent_studio.status()['reason'])
            with mock.patch.object(agent_studio.subprocess, 'Popen') as popen:
                self.assertFalse(agent_studio.start()['available'])
                popen.assert_not_called()

    def test_a_running_studio_is_used_and_left_alone(self):
        with mock.patch.object(agent_studio, '_answers', return_value=True), mock.patch.object(agent_studio.subprocess, 'Popen') as popen:
            self.assertTrue(agent_studio.start()['running'])
            popen.assert_not_called()
            agent_studio.stop()

    def test_started_with_kanaa_and_stopped_with_it(self):
        self.ready()
        process = mock.Mock()
        process.poll.return_value = None
        with mock.patch.object(agent_studio, '_answers', return_value=False), mock.patch.object(agent_studio.subprocess, 'Popen', return_value=process) as popen, \
                mock.patch.object(agent_studio.settings, 'data_dir', self.root):
            agent_studio.start()
            agent_studio.start()  # Not twice.
            self.assertEqual(popen.call_count, 1)
            command = popen.call_args.args[0]
            self.assertEqual(command[-9:], ['--host', '127.0.0.1', '--port', str(agent_studio.PORT), '--timeout-graceful-shutdown', '3', '--reload', '--reload-dir', 'app'])
            agent_studio.stop()
            process.terminate.assert_called_once()
