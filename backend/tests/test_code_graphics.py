"""Code on screen: lines typed in step by step with syntax colours; the same states in the preview and the exports."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from pydantic import ValidationError

from app.services import code_graphics as cg
from app.services import explainer_graphics as eg
from app.services.timeline_schema import Text

SAMPLE = {'id': 'c', 'start': 0, 'length': 8, 'text': 'Code', 'color': '#ffffff',
          'graphic': {'kind': 'code', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .78, 'height': .6, 'code_language': 'sql',
                      'code_title': 'worksheet.sql', 'code_lines': ['-- Make a failover group', 'CREATE FAILOVER GROUP sales_fg', '  OBJECT_TYPES = DATABASES',
                                                                     '  ALLOWED_DATABASES = sales_db', '  ALLOWED_ACCOUNTS = myorg.dr_account;'],
                      'code_steps': [1, 5], 'step_times': [0, 2]}}


def item(**graphic):
    data = json.loads(json.dumps(SAMPLE))
    data['graphic'].update(graphic)
    return Text.model_validate(data)


class Code(unittest.TestCase):
    def test_steps_must_grow(self):
        with self.assertRaises(ValidationError):
            item(code_steps=[3, 2])
        with self.assertRaises(ValidationError):
            item(code_steps=[1, 9])
        self.assertEqual(cg.code_steps(item(code_steps=None).graphic), [1, 2, 3, 4, 5])
        self.assertEqual(cg.code_steps(item(code_steps=None, code_lines=[f'line {n}' for n in range(11)]).graphic), [1, 3, 4, 6, 7, 8, 10, 11])

    def test_typing_then_resting(self):
        code = item()
        self.assertEqual(eg.state_count(code, 30), 24)
        self.assertEqual(eg.state_at(code, 0.0, 30), 0)
        self.assertEqual(eg.state_at(code, 2.45, 30), 12 + 5)   # 0.45 s into the second step's typing.
        self.assertEqual(eg.state_at(code, 6.0, 30), 23)        # Typed.

    def test_long_code_scrolls_to_the_step_being_explained(self):
        lines = [f'line_{n} = {n}' for n in range(12)]
        code = item(code_lines=lines, code_steps=[3, 8, 12], code_rows=6)
        ends = cg.code_steps(code.graphic)
        self.assertEqual([cg.view(code.graphic, ends, s) for s in range(3)], [(6, 0), (6, 2), (6, 6)])
        self.assertEqual(cg.view(item(code_lines=lines, code_steps=[3, 8, 12]).graphic, ends, 2), (12, 0))  # Unset: all of it.
        with self.assertRaises(ValidationError):
            item(code_rows=2)
        from app.services.timeline_schema import Format
        fmt = Format(width=640, height=360, fps=30)
        whole, scrolled = (cg._draw(item(code_lines=lines, code_steps=[3, 8, 12], **extra), fmt, 1.0) for extra in ({}, {'code_rows': 6}))
        # Scrolled, the last step's lines are larger: they reach further across the window.
        width = lambda image: image.getbbox()[2] - image.getbbox()[0]
        self.assertEqual(width(whole), width(scrolled))  # The window itself is the same.
        ink = lambda image: sum(image.crop(image.getbbox()).convert('L').histogram()[151:])
        self.assertGreater(ink(scrolled), ink(whole))
        parts = cg._parts(item(code_lines=lines, code_steps=[3, 8, 12], code_rows=6), fmt, 1.0)
        self.assertFalse(any(key[0] == 'line' and key[1] < 6 for key, *_ in parts))  # Scrolled away, not drawn.

    def test_syntax_colours(self):
        kinds = dict(cg.tokens("SELECT COUNT(*) FROM t WHERE x = 'a' -- note", 'sql'))
        self.assertEqual((kinds['SELECT'], kinds['COUNT'], kinds["'a'"], kinds['-- note']), ('keyword', 'function', 'string', 'comment'))
        self.assertEqual(dict(cg.tokens('def f(): return 3', 'python'))['3'], 'number')

    @unittest.skipUnless(shutil.which('node'), 'node runs the preview code')
    def test_the_preview_shows_the_same_state_at_every_moment(self):
        for code in (item(), item(code_steps=None, step_times=None, code_lines=[f'line {n}' for n in range(11)])):
            times = [k / 10 for k in range(80)]
            expected = [eg.state_at(code, t, 30) for t in times]
            root = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'code.ts'
            script = f"""import {{ codeState, codeStateCount }} from {json.dumps(str(root))};
const item = {code.model_dump_json(by_alias=True)};
console.log(JSON.stringify([codeStateCount(item), {json.dumps(times)}.map((t) => codeState(item, t))]));"""
            done = subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e', script], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-500:])
            count, states = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertEqual((count, states), (eg.state_count(code, 30), expected))


RESULT = dict(step_times=None, focus_dim=.4, focus_release=True,
              code_result={'columns': ['ID', 'ACTION'], 'rows': [['1', 'INSERT'], ['2', 'DELETE']], 'highlight_rows': [1]})


class Result(unittest.TestCase):
    def test_a_result_and_a_release_are_steps_after_the_typing(self):
        code = item(**RESULT)
        self.assertEqual(cg.code_steps(code.graphic), [1, 5, 5, 5])
        self.assertEqual(cg.special_steps(code.graphic), (2, 3))
        with self.assertRaises(ValidationError):  # Every row has a cell per column.
            item(**{**RESULT, 'code_result': {'columns': ['A', 'B'], 'rows': [['1']]}})

    def test_the_table_appears_under_the_code(self):
        from app.services.timeline_schema import Format
        code = item(**RESULT)
        fmt = Format(width=640, height=360, fps=30)
        lower = (150, 250, 490, 280)
        before, after = (cg._draw(code, fmt, p).convert('L').crop(lower) for p in (0.4, 1.0))
        self.assertGreater(max(after.getdata()) - max(before.getdata()), 40)

    @unittest.skipUnless(shutil.which('node'), 'node runs the preview code')
    def test_the_preview_counts_the_same_steps(self):
        code = item(**RESULT)
        times = [k / 10 for k in range(80)]
        root = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'code.ts'
        script = f"""import {{ codeState, codeStateCount }} from {json.dumps(str(root))};
const item = {code.model_dump_json(by_alias=True)};
console.log(JSON.stringify([codeStateCount(item), {json.dumps(times)}.map((t) => codeState(item, t))]));"""
        done = subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e', script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])
        count, states = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((count, states), (eg.state_count(code, 30), [eg.state_at(code, t, 30) for t in times]))
