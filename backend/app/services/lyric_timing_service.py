"""Fix my lyric timing: the voice is taken out of the song, then lyric_timing.py listens for each line in it."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from app.core.config import settings
from app.services.job_service import JobCancelled, stop_process_when
from app.services.lyric_sync_service import _sync_lock

SEPARATING = 45  # The share of the progress bar that taking out the voice has.


def model_here() -> bool:
    return any((settings.model_cache_dir / 'whisper').glob(f'models--*whisper-{settings.lyric_sync_model}/snapshots/*/model.bin'))


def find_lines(song: Path, lines: list[dict[str, Any]], language: str, on_progress: Callable[..., None], should_cancel: Callable[[], bool]) -> dict[str, Any]:
    """lines: text, start and end in the song's seconds, in order. The answer is lyric_timing.listen's, and `voice`:
    whether it listened to the voice alone. The song and its stems are kept, so asking again is quicker."""
    from app.services.stem_service import separate, stems_available
    voice, alone, first = song, stems_available(), 0
    if alone:
        on_progress(phase='Taking the voice out of the song', progress=1)
        stems = separate(song, lambda percent: on_progress(progress=max(1, percent * SEPARATING // 100)), should_cancel)
        voice, first = settings.data_dir / 'video_audio' / stems['vocals'], SEPARATING
    on_progress(phase='Listening for each line', progress=first)
    with _sync_lock, tempfile.TemporaryFile(mode='w+') as errors:
        if should_cancel():
            raise JobCancelled()
        process = subprocess.Popen([sys.executable, '-m', 'app.services.lyric_timing', str(voice.resolve()), settings.lyric_sync_model, str((settings.model_cache_dir / 'whisper').resolve()), language],
                                   cwd=Path(__file__).resolve().parents[2], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True)
        stop_process_when(process, should_cancel)
        result = error = None
        try:
            assert process.stdin and process.stdout
            try:
                process.stdin.write(json.dumps(lines))
                process.stdin.close()
            except BrokenPipeError:
                pass  # It stopped before reading them; what it says below tells why.
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if 'progress' in event:
                    on_progress(progress=min(99, first + event['progress'] * (100 - first) // 100))
                result, error = event.get('result', result), event.get('error', error)
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
        if should_cancel():
            raise JobCancelled()
        if result is None:
            errors.seek(0)
            raise ValueError(error or 'Kanaa could not listen to this song. ' + errors.read()[-300:])
    return {**result, 'voice': alone}
