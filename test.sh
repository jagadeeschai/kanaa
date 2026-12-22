#!/bin/sh
# Runs every Motion test, or with --changed (or test file names) the backend tests a change touches. Tests use temporary data, never backend/.data.
set -e
cd "$(dirname "$0")"
# Each test file in its own process, as many at once as there are cores (KANAA_TEST_JOBS=1 for one at a time).
backend/.venv/bin/python tools/test_parallel.py "$@"
(cd frontend && npm test --silent && npm run test:ui --silent && npx tsc --noEmit)
