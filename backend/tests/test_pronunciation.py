"""Narration said as an engineer would say it (pronunciation.py), with captions as written."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import narration_service, pronunciation
from app.services.pronunciation import changes, spoken


class Spoken(unittest.TestCase):
    def test_capitalised_words_are_read_as_words(self):
        self.assertEqual(spoken('Grant it on the ACCOUNT, not NULL.', {}), 'Grant it on the account, not null.')
        self.assertEqual(spoken('CREATE SHARES and ALTER them', {}), 'create shares and alter them')
        self.assertEqual(spoken('CREATE OR REPLACE with AI and ML', {}), 'create or replace with AI and ML')

    def test_acronyms_are_left_to_spell_and_terms_said_as_engineers_say_them(self):
        self.assertEqual(spoken('Use MFA and DML in SQL with JSON', {}), 'Use MFA and DML in sequel with jay-son')
        self.assertEqual(spoken('ACCOUNTADMIN grants to SYSADMIN', {}), 'account admin grants to sys admin')
        self.assertEqual(spoken('PATs replace passwords; RBAC decides', {}), 'P A Ts replace passwords; R-back decides')

    def test_names_with_underscores_are_said_in_parts(self):
        self.assertEqual(spoken('Set MAX_DATA_EXTENSION_TIME_IN_DAYS and query ACCOUNT_USAGE or INFO_SCHEMA.', {}),
                         'Set max data extension time in days and query account usage or info schema.')

    def test_ordinary_words_and_numbers_stay(self):
        self.assertEqual(spoken('Snowflake keeps 90 days of Time Travel on Enterprise.', {}), 'Snowflake keeps 90 days of Time Travel on Enterprise.')

    def test_the_owners_words_win_and_changes_are_listed(self):
        self.assertEqual(spoken('QAS helps scans', {'QAS': 'query acceleration'}), 'query acceleration helps scans')
        self.assertEqual(changes('ACCOUNTADMIN uses SQL', {}), {'ACCOUNTADMIN': 'account admin', 'SQL': 'sequel'})


class Voice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.patch = patch.object(pronunciation.settings, 'data_dir', Path(folder))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_chirp_gets_the_spoken_line(self):
        body, _ = narration_service.payload('The ACCOUNTADMIN role', 'en-IN-Chirp3-HD-Charon', 0)
        self.assertEqual(body, {'text': 'The account admin role'})

    def test_marked_voices_keep_the_written_words_for_captions(self):
        body, words = narration_service.payload('Run SQL now', 'en-IN-Neural2-A', 0)
        self.assertEqual(words, ['Run', 'SQL', 'now'])
        self.assertIn('<sub alias="sequel">SQL</sub>', body['ssml'])

    def test_only_lines_said_differently_are_voiced_again(self):
        plain = narration_service.cache_id('Time Travel keeps data.', 'en-IN-Chirp3-HD-Charon', 1, 0)
        self.assertEqual(plain, narration_service.cache_id('Time Travel keeps data.', 'en-IN-Chirp3-HD-Charon', 1, 0))
        before = narration_service.cache_id('QAS helps.', 'en-IN-Chirp3-HD-Charon', 1, 0)
        pronunciation.set_own('QAS', 'query acceleration')
        self.assertNotEqual(before, narration_service.cache_id('QAS helps.', 'en-IN-Chirp3-HD-Charon', 1, 0))
        self.assertEqual(pronunciation.own(), {'QAS': 'query acceleration'})
        pronunciation.set_own('QAS', None)
        self.assertEqual(before, narration_service.cache_id('QAS helps.', 'en-IN-Chirp3-HD-Charon', 1, 0))


if __name__ == '__main__':
    unittest.main()
