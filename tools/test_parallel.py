"""Runs the backend test files side by side, one process per file, as many at once as the Mac has cores.

./test.sh calls this. The same tests run as with `unittest discover`; only the order and the number at a time differ.
Each file's time is kept in backend/.test-times.json (not in git) so the slowest start first next time, which keeps
every core busy to the end. KANAA_TEST_JOBS sets how many run at once (1 runs them one after another).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / 'backend'
TIMES = BACKEND / '.test-times.json'


def run(name: str) -> tuple[str, int, float, str]:
    # discover, as the one-process run did, so tests/ is on the path for files that import each other.
    started = time.monotonic()
    done = subprocess.run([str(BACKEND / '.venv/bin/python'), '-m', 'unittest', 'discover', '-s', 'tests', '-p', f'{name}.py'], cwd=BACKEND,
                          env={**os.environ, 'KANAA_AGENT_STUDIO': '0', 'PYTHONPATH': '.'},
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return name, done.returncode, time.monotonic() - started, done.stdout


def main() -> int:
    names = sorted(path.stem for path in (BACKEND / 'tests').glob('test_*.py'))
    try:
        known = json.loads(TIMES.read_text())
    except (OSError, ValueError):
        known = {}
    names.sort(key=lambda name: -known.get(name, 60))  # Unknown files are guessed at a minute.
    jobs = max(1, int(os.environ.get('KANAA_TEST_JOBS') or os.cpu_count() or 4))
    started = time.monotonic()
    total = skipped = 0
    failed: list[tuple[str, str]] = []
    with ThreadPoolExecutor(jobs) as pool:
        for future in as_completed([pool.submit(run, name) for name in names]):
            name, code, seconds, output = future.result()
            known[name] = round(seconds, 1)
            ran = re.search(r'^Ran (\d+) tests?', output, re.M)
            total += int(ran.group(1)) if ran else 0
            skip = re.search(r'skipped=(\d+)', output)
            skipped += int(skip.group(1)) if skip else 0
            if code:
                failed.append((name, output))
                print(f'FAIL {name} ({seconds:.0f} s)', flush=True)
    TIMES.write_text(json.dumps(known, indent=1, sort_keys=True))
    for name, output in failed:
        print(f'\n===== {name} =====\n{output}')
    print(f'\nRan {total} tests in {len(names)} files in {time.monotonic() - started:.0f} s, {jobs} at a time')
    if failed:
        print(f'FAILED ({len(failed)} files: {", ".join(name for name, _ in failed)})')
        return 1
    print(f'OK (skipped={skipped})' if skipped else 'OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
