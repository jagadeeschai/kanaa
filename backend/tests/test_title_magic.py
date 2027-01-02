"""Titles made of liquid gold, lightning and flowers: what is planned, when each letter is made, and what the engine draws."""
import base64
import shutil
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import cv2
import numpy as np

from app.services import ass_masks, title_letters, title_magic
from app.services.timeline_schema import Format, Text, Timeline

FMT = Format(width=1280, height=720, fps=30)
STARTS = {'molten-gold': (title_magic.STREAM, 5), 'lightning': (title_magic.BOLT, 5), 'marigold': (title_magic.FLOWER, 4), 'roses': (title_magic.FLOWER, 4), 'jasmine': (title_magic.FLOWER, 4), 'paint': (title_magic.STROKE, 4), 'ink': (title_magic.PETAL, 4), 'wood': (title_magic.PIGMENT, 4)}


def title(kind='molten-gold', text='வெண்ணிலவே', seconds=2.2, **more) -> Text:
    return Text.model_validate({'id': 't', 'start': 0, 'length': 4, 'text': text, 'size': 60, 'style': 'shadow', 'position': 'center',
                                'enter': {'preset': kind, 'duration': seconds}, **more})


def of(table: dict, kind: int) -> np.ndarray:
    return table['bits'][table['bits'][:, 8] == kind]


def ink_of(item) -> np.ndarray:
    from app.services.light_writing import letters_of
    from app.services.timeline_service import title_masks
    return letters_of(title_masks(item, FMT), (FMT.width, FMT.height)) > 150


def reached(table: dict, ink: np.ndarray) -> np.ndarray:
    """When each inked point is reached, from the field as the shader reads it."""
    import cv2
    left, top, width, height = (int(n) for n in table['set'][12:16])
    when = cv2.resize(table['field'][..., 3], (width, height), interpolation=cv2.INTER_LINEAR)
    return when[ink[top:top + height, left:left + width]]


@unittest.skipUnless(ass_masks.available(), 'needs libass')
class ThePlan(unittest.TestCase):
    def test_every_kind_makes_all_its_letters_in_its_time(self):
        for kind, (sort, _) in STARTS.items():
            with self.subTest(kind):
                item = title(kind)
                table = title_magic.writing(item, FMT)['enter']
                self.assertTrue(np.isfinite(table['bits']).all() and np.isfinite(table['field']).all())
                self.assertGreater(len(of(table, sort)), -1 if kind == 'ink' else 0 if kind in ('paint', 'wood') else 5)
                when = reached(table, ink_of(item))
                self.assertLess(np.quantile(when, .99), 2.2 * 1.05)
                self.assertGreater(np.ptp(when), .3)
                self.assertEqual(len(table['set']), 20)

    def test_lightning_turns_to_the_titles_own_colour(self):
        self.assertEqual(title_magic.kind_of('lightning'), 1)
        self.assertEqual(title_magic.kind_of('lightning', '#fff7e8'), 1, 'a pale title keeps the blue')
        self.assertEqual(title_magic.kind_of('roses', '#ff2d1f'), 3)
        self.assertAlmostEqual(title_magic.kind_of('lightning', '#ff0000'), 1.01)
        for colour in ('#ff2d1f', '#22cc55', '#ff00aa'):
            self.assertTrue(1.005 < title_magic.kind_of('lightning', colour) < 1.5)
        self.assertAlmostEqual(title_magic.writing(title('lightning', color='#ff0000'), FMT)['enter']['set'][8], 1.01)

    def test_gold_fills_each_letter_from_the_bottom(self):
        table = title_magic.writing(title(text='வா'), FMT)['enter']
        when, inside = table['field'][..., 3], table['field'][..., 0] > 0
        rows = [when[y][inside[y]].min() for y in range(len(when)) if inside[y].any()]
        self.assertGreater(rows[0], rows[-1] + .3)  # The top is reached well after the foot.
        for x, _, top, foot, falls, lands, ends, wide, *_ in of(table, title_magic.STREAM):
            self.assertLess(falls, lands); self.assertLess(lands, ends); self.assertLess(top, foot); self.assertGreater(wide, 0)

    def test_lightning_never_flashes_more_than_three_times_a_second_and_lights_whole_letters(self):
        for seconds in (1.0, 1.6, 2.6):
            item = title('lightning', 'THUNDER ROAD', seconds)
            table = title_magic.writing(item, FMT)['enter']
            strikes = np.unique(of(table, title_magic.BOLT)[:, 5])
            self.assertLessEqual(len(strikes), 3)
            self.assertTrue(((strikes[1:] - strikes[:-1]) > .2 * seconds).all())
        when, ink = table['field'][..., 3], (table['field'][..., 0] > 1.5).astype(np.uint8)
        import cv2
        many, letters = cv2.connectedComponents(ink)
        first, last = strikes[0], strikes[-1]
        for n in range(1, many):  # Struck by a lesser bolt or left for the great one: never half of each.
            own = when[letters == n]
            if len(own) > 30:
                self.assertTrue((own < strikes[1]).mean() in (0, 1) and (own < last).mean() in (0, 1), n)

    def test_flowers_lie_on_the_letters_and_cover_them(self):
        import cv2
        for kind in title_magic.FLOWERS:
            with self.subTest(kind):
                item = title(kind)
                table, ink = title_magic.writing(item, FMT)['enter'], ink_of(item)
                flowers = of(table, title_magic.FLOWER)
                covered = np.zeros(ink.shape, np.uint8)
                for x, y, size, *_ in flowers:
                    cv2.circle(covered, (round(float(x)), round(float(y))), max(1, round(float(size))), 1, -1)
                self.assertGreater(covered[ink].mean(), .93)
                near = cv2.distanceTransform((~ink).astype(np.uint8), cv2.DIST_L2, 5)
                at = near[flowers[:, 1].astype(int).clip(0, 719), flowers[:, 0].astype(int).clip(0, 1279)]
                self.assertLess(np.quantile(at, .95), 4)
                self.assertLessEqual(flowers[:, 4].max(), 2.2 + .01)  # The last has landed when the entrance ends.

    def test_a_sung_line_is_made_word_by_word_as_it_is_sung(self):
        words = [.4, 1.5, 2.6]
        for kind, (sort, column) in STARTS.items():
            with self.subTest(kind):
                item = title(kind, 'வா வா வெண்ணிலவே', karaoke={'words': words, 'color': '#f7c95c'})
                table = title_magic.writing(item, FMT)['enter']
                numbers, (labels, _) = title_letters.word_numbers(item), title_letters.letters_for(item, FMT)
                left, top, width, height = (int(n) for n in table['set'][12:16])
                import cv2
                when = cv2.resize(table['field'][..., 3], (width, height))
                marks = labels[top:top + height, left:left + width]
                for number, at in enumerate(words):
                    own = np.isin(marks, [k + 1 for k, word in enumerate(numbers) if word == number])
                    self.assertGreater(np.quantile(when[own], .05), at - .1)
                    late = title_magic.SHADOW_LATE if kind == 'ink' else 0  # A letter's shadow may wait a little; the letter itself may not.
                    self.assertLess(np.quantile(when[own], .95), at + title_magic.SUNG_MOST + .1 + late)
                    self.assertLess(np.quantile(when[own & (ink_of(item)[top:top + height, left:left + width] > 0)], .95), at + title_magic.SUNG_MOST + .1)

    def test_the_brush_takes_each_sung_word_from_left_to_right_in_the_titles_own_paint(self):
        item = title('paint', 'வா வா வெண்ணிலவே', karaoke={'words': [.4, 1.5, 2.6], 'color': '#ffffff'}, band_color='#0f9a9a', size=36)
        table = title_magic.writing(item, FMT)['enter']
        strokes = of(table, title_magic.STROKE)
        np.testing.assert_allclose(strokes[:, 4], [.4, 1.5, 2.6], atol=1e-4)
        self.assertTrue((strokes[:, 2] > strokes[:, 0]).all() and (np.diff(strokes[:, 0]) > 0).all())
        np.testing.assert_allclose(table['set'][16:19], [15 / 255, 154 / 255, 154 / 255], atol=1e-6)
        self.assertEqual(len(of(title_magic.writing(title('paint', 'வா வா\nவெண்ணிலவே'), FMT)['enter'], title_magic.STROKE)), 2)  # One for each line.
        left, top, width, height = (int(n) for n in table['set'][12:16])
        for x0, y0, x1, y1, _, _, half, *_ in strokes:  # The picture has room for the whole stroke.
            self.assertTrue(left <= x0 and x1 <= left + width and top <= min(y0, y1) - half and max(y0, y1) + half <= top + height)

    def test_a_pen_follows_the_strokes_and_the_line_leaves_from_its_first_letter_to_its_last(self):
        item = title('ink', 'வா வா வெண்ணிலவே', karaoke={'words': [.4, 1.2, 1.9], 'color': '#ffffff'}, band_color='#0f9a9a', size=36, exit={'preset': 'ink', 'duration': 1.2})
        made = title_magic.writing(item, FMT)
        came, went = made['enter'], made['exit']
        np.testing.assert_allclose(came['set'][16:19], [15 / 255, 154 / 255, 154 / 255], atol=1e-6)
        inside = came['field'][..., 0] > 0
        across = np.broadcast_to(np.arange(inside.shape[1]), inside.shape)
        self.assertGreater(np.corrcoef(across[inside], came['field'][..., 3][inside])[0, 1], .8)
        leaves, written = went['field'][..., 3], went['field'][..., 1]
        self.assertGreater(np.corrcoef(across[inside], leaves[inside])[0, 1], .9)
        self.assertLessEqual(leaves.max(), 1.2 * .58 + .01)
        np.testing.assert_allclose(written[inside], came['field'][..., 3][inside] - 2.8, atol=.05)  # On the exit's own clock.
        # The shadow round the letters comes up softly: no edge where one stroke's surroundings meet the next one's.
        ink = ink_of(item).astype(np.uint8) * 255
        with patch.object(title_magic, '_soft_round', lambda when, *_: when):
            hard = title_magic._written(ink, 60, 2.2, {})
        soft = title_magic._soft_round(hard, ink, 60)
        near = cv2.distanceTransform((ink <= 100).astype(np.uint8), cv2.DIST_L2, 5)
        ring = (near > 5) & (near < 14)
        jump = lambda when: np.abs(np.diff(when, axis=1))[ring[:, 1:]].max()
        self.assertLess(jump(soft), .35 * jump(hard))
        self.assertTrue((soft[ring] > hard[ring] - .05).all(), 'and never before its own stroke')
        np.testing.assert_array_equal(soft[near == 0], hard[near == 0])
        two = title_magic.writing(title('ink', 'வா வா\nவெண்ணிலவே', karaoke={'words': [.2, .6, 2.4], 'color': '#ffffff'}, size=36, exit={'preset': 'ink', 'duration': 2.5}), FMT)['exit']
        leaves, written, rows = two['field'][..., 3], two['field'][..., 1], len(two['field'])
        letters, upper = two['field'][..., 0] > 0, np.arange(rows)[:, None] < rows / 2
        self.assertLess(np.quantile(leaves[letters & upper], .5), np.quantile(leaves[letters & ~upper], .1))  # The upper row goes first,
        self.assertTrue((leaves[letters] > written[letters] + .2).all(), 'and nothing goes before it is written')
        petals = of(went, title_magic.PETAL)
        self.assertGreater(len(petals), 5)
        self.assertLessEqual((petals[:, 4] + petals[:, 5]).max(), 1.21)  # None is cut off in the air when the title ends.

    def test_a_wooden_board_stands_behind_each_line_and_each_word_takes_the_next_colour(self):
        item = title('wood', 'வா வா\nவெண்ணிலவே', karaoke={'words': [.4, 1.5, 2.6], 'color': '#ffffff'}, word_colors=['#ff0000', '#00ff00'], size=36, exit={'preset': 'wood', 'duration': .3})
        made = title_magic.writing(item, FMT)
        table = made['enter']
        self.assertEqual(len(of(table, title_magic.BOARD)), 2)
        paint = of(table, title_magic.PIGMENT)
        np.testing.assert_allclose(paint[:, 4], [.4, 1.5, 2.6], atol=1e-4)
        np.testing.assert_allclose(paint[:, [6, 7, 9]], [[1, 0, 0], [0, 1, 0], [1, 0, 0]], atol=1e-6)
        np.testing.assert_allclose(of(made['exit'], title_magic.PIGMENT)[:, [6, 7, 9]], paint[:, [6, 7, 9]])  # It leaves in the colours it was painted.
        left, top, width, height = (int(n) for n in table['set'][12:16])
        for x0, y0, x1, y1 in of(table, title_magic.BOARD)[:, :4]:
            self.assertTrue(left <= x0 < x1 <= left + width and top <= y0 < y1 <= top + height)

    def test_a_look_at_a_moment_long_after_it_was_painted_still_shows_the_paint(self):
        from app.services import render_window
        item = title('paint', length=8).model_dump(by_alias=True)
        work = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
            {'id': 'm', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 8}]}, {'id': 'w', 'kind': 'text', 'items': [item]}]})
        cut, _ = render_window.cut(work, 6, 6.5)
        kept = [item for layer in cut.layers if layer.kind == 'text' for item in layer.items]
        self.assertEqual([item.enter.preset for item in kept], ['paint'])

    def test_an_exit_ends_with_nothing_and_its_clock_starts_with_it(self):
        for kind in STARTS:
            item = title(kind, exit={'preset': kind, 'duration': 1.2})
            made = title_magic.writing(item, FMT)
            self.assertEqual(title_magic.moment(item, made, 2.5), ('enter', 2.5))  # It stays made of it until it goes.
            way, clock = title_magic.moment(item, made, 3.4)
            self.assertEqual(way, 'exit'); self.assertAlmostEqual(clock, .6)
            self.assertLess(np.quantile(reached(made['exit'], ink_of(item)), .99), 1.21)
            if kind in title_magic.FLOWERS:  # The very flowers that came are those that go.
                came, went = (of(made[way], title_magic.FLOWER)[:, [0, 1, 2, 3, 6]] for way in ('enter', 'exit'))
                np.testing.assert_array_equal(came, went)
        only = title('fade', exit={'preset': 'roses', 'duration': 1.2})
        made = title_magic.writing(only, FMT)
        self.assertEqual(list(made), ['exit'])
        self.assertIsNone(title_magic.moment(only, made, 1.0))

    def test_the_same_words_give_the_same_plan_and_the_page_gets_the_same_numbers(self):
        for kind in STARTS:
            one, two = (title_magic.writing(title(kind), FMT)['enter'] for _ in range(2))
            np.testing.assert_array_equal(one['bits'], two['bits'])
            sent = title_magic.for_page(title(kind), FMT)['enter']
            np.testing.assert_array_equal(np.frombuffer(base64.b64decode(sent['bits']), '<f4').reshape(-1, title_magic.ROW), one['bits'])
            self.assertEqual(len(base64.b64decode(sent['field'])), sent['size'][0] * sent['size'][1] * 8)

    def test_titles_drawn_another_way_and_empty_ones_only_appear(self):
        for more in ({'design': 'paper'}, {'knockout': '#101010'}, {'depth': {'amount': .4}}, {'text': ' '}):
            self.assertEqual(title_magic.writing(title(**more), FMT), {}, more)

    def test_the_page_can_ask_for_it(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        sent = client.post('/api/text-magic', json={'text': title('jasmine').model_dump(), 'format': FMT.model_dump()})
        self.assertEqual((sent.status_code, set(sent.json()), set(sent.json()['enter'])), (200, {'enter'}, {'bits', 'field', 'size', 'set'}))
        self.assertEqual(client.post('/api/text-magic', json={'text': {}}).status_code, 400)


@unittest.skipUnless(ass_masks.available() and shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs the GPU engine')
class TheEngine(unittest.TestCase):
    def test_each_kind_is_drawn_and_gone_by_the_end(self):
        """The shared shader compiles for the engine, colours the words as it should, and leaves nothing behind."""
        import cv2
        from PIL import Image
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        kinds, words = list(STARTS), []
        for n, kind in enumerate(kinds):
            words.append(title(kind, exit={'preset': kind, 'duration': 1}, length=3.5, color='#22b3b0' if kind == 'wood' else '#ffffff').model_dump() | {'id': f't{n}', 'start': 4 * n + .25})
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            Image.new('RGB', (1280, 720), (30, 44, 60)).save(folder / 'flat.png')
            facts = lambda _: MediaFacts(path=folder / 'flat.png', media_type='image', width=1280, height=720)
            work = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
                {'id': 'm', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 4 * len(kinds)}]},
                {'id': 'w', 'kind': 'text', 'items': words}]})
            self.assertEqual(gpu_render.unsupported(work, facts), [])
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=40_000_000, tool=helper(gpu_render.SOURCE))
            film = cv2.VideoCapture(str(folder / 'gpu.mp4'))
            wanted, frames, k = {4 * n + at for n in range(len(kinds)) for at in (0.1, 2.7, 3.9)}, {}, 0
            while (read := film.read())[0]:
                if round(k / 30, 3) in {round(t, 3) for t in wanted}:
                    frames[round(k / 30, 1)] = read[1][..., ::-1].astype(float)
                k += 1
        ink = ink_of(title())
        colours = {}
        for n, kind in enumerate(kinds):
            before, made, after = (frames[round(4 * n + at, 1)] for at in (.1, 2.7, 3.9))
            self.assertLess(np.abs(after - before).max(), 12, f'{kind} leaves something behind')
            colours[kind] = made[ink].mean(axis=0)
            self.assertGreater(np.abs(made - before)[ink].mean(), 40, kind)
        print('\nmean colour of the letters:', {kind: colour.round().tolist() for kind, colour in colours.items()})
        red, green, blue = colours['molten-gold']
        self.assertTrue(red > green > blue + 40)
        red, green, blue = colours['lightning']
        self.assertTrue(blue >= red > 170)
        red, green, blue = colours['marigold']
        self.assertTrue(red > green > blue + 60)
        red, green, blue = colours['roses']
        self.assertTrue(red > green + 60)
        self.assertLess(np.ptp(colours['jasmine']), 40)
        red, green, blue = colours['wood']
        self.assertTrue(green > red + 40 and blue > red + 40, 'filled with their own paint')
        self.assertGreater(colours['ink'].min(), 170, 'the ink has dried to white')
        self.assertGreater(colours['paint'].min(), 200, 'the letters stay white on their paint')

    def test_the_lightnings_flash_shows_no_box_round_a_title_out_of_the_middle(self):
        import cv2
        from PIL import Image
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            Image.new('RGB', (1280, 720), (12, 14, 18)).save(folder / 'flat.png')
            facts = lambda _: MediaFacts(path=folder / 'flat.png', media_type='image', width=1280, height=720)
            words = title('lightning', length=3).model_dump() | {'id': 't', 'start': .2}
            words['transform'] = {'x': .8, 'y': .3, 'scale': .6}
            work = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
                {'id': 'm', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2.4}]}, {'id': 'w', 'kind': 'text', 'items': [words]}]})
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=40_000_000, tool=helper(gpu_render.SOURCE))
            film, steps, lit = cv2.VideoCapture(str(folder / 'gpu.mp4')), [], 0
            while (read := film.read())[0]:
                frame = read[1].astype(float)  # The title's own frame begins at x 640 and ends at y 432.
                steps.append(max(frame[60:420, 646:654].mean() - frame[60:420, 626:634].mean(), frame[418:426, 700:1270].mean() - frame[438:446, 700:1270].mean()))
                lit = max(lit, frame[300:360, 900:1100].mean())
        self.assertGreater(lit, 20, 'the air is lit')
        self.assertLess(max(steps), 2, 'no edge')


if __name__ == '__main__':
    unittest.main()
