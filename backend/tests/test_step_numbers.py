"""A step written with its own number shows that number in the badge, never a bullet and then a number."""
import unittest

from app.services.step_graphics import own_number


class OwnNumbers(unittest.TestCase):
    def test_a_leading_number_moves_into_the_badge(self):
        self.assertEqual(own_number('7 Dynamic tables: joins'), ('7', 'Dynamic tables: joins'))
        self.assertEqual(own_number('3. Fail-safe: 7 days'), ('3', 'Fail-safe: 7 days'))
        self.assertEqual(own_number('12) Tri-Secret'), ('12', 'Tri-Secret'))

    def test_words_that_start_with_a_figure_are_left_alone(self):
        for text in ('1-day Time Travel', '64KB pages', 'Only NOT NULL'):
            self.assertEqual(own_number(text), (None, text))


if __name__ == '__main__':
    unittest.main()
