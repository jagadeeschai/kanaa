"""Kanaa Studio, the agent app (its own repo, beside this one): started with Kanaa and stopped with it, so the Agent
Studio section in Kanaa's sidebar just works. A Studio already running (from its own start.sh) is used as it is and
left running. Nothing is downloaded or installed here: a Studio that is missing or not built is said plainly."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import httpx

from app.core.config import settings

PORT = int(os.getenv('KANAA_STUDIO_PORT', '8020'))
URL = f'http://127.0.0.1:{PORT}'
ROOT = Path(os.getenv('KANAA_STUDIO_DIR', str(Path(__file__).resolve().parents[3].parent / 'kanaa-studio')))
_started: subprocess.Popen | None = None


def _answers() -> bool:
    try:
        return httpx.get(f'{URL}/api/health', timeout=1.5).status_code == 200
    except httpx.HTTPError:
        return False


def status() -> dict:
    python = ROOT / 'backend' / '.venv' / 'bin' / 'python'
    if _answers():
        return {'available': True, 'running': True, 'url': URL, 'ours': _started is not None and _started.poll() is None}
    if not python.is_file():
        return {'available': False, 'running': False, 'url': URL, 'reason': f'Kanaa Studio is not set up at {ROOT}.'}
    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        return {'available': False, 'running': False, 'url': URL, 'reason': 'Kanaa Studio is not built yet (npm --prefix frontend run build in its folder).'}
    return {'available': True, 'running': False, 'url': URL}


def start(wait: float = 0) -> dict:
    """Start the Studio unless it is running already; with `wait`, up to that many seconds for it to answer."""
    global _started
    found = status()
    if found['running'] or not found['available']:
        return found
    if _started is None or _started.poll() is not None:
        log = (settings.data_dir / 'agent-studio.log').open('ab')
        _started = subprocess.Popen([str(ROOT / 'backend' / '.venv' / 'bin' / 'python'), '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(PORT), '--timeout-graceful-shutdown', '3',
                                     '--reload', '--reload-dir', 'app'],  # Studio updates apply without reopening Kanaa.
                                    cwd=ROOT / 'backend', stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and not _answers():
        time.sleep(.3)
    return status()


def stop() -> None:
    """Stop the Studio if Kanaa started it (one started by hand stays)."""
    global _started
    if _started is not None and _started.poll() is None:
        _started.terminate()
        try:
            _started.wait(5)
        except subprocess.TimeoutExpired:
            _started.kill()
    _started = None
