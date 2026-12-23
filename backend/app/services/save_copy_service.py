"""A finished video leaving Kanaa: saved to Downloads and shown in Finder, or handed to another app to send.

The file inside Kanaa has an id for a name and must never be changed, so what goes out is always a copy.
On the Mac's own disk that copy shares its space with the original: it is instant and takes almost nothing."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path


WHATSAPP = 'net.whatsapp.WhatsApp'
KEEP_SENT = 24 * 3600  # Seconds a copy handed to another app stays: that app may still be reading it.


def safe_name(filename: str) -> str:
    return re.sub(r'[/:\x00-\x1f]', '-', filename).strip(' .') or 'Video.mp4'


def duplicate(source: Path, target: Path) -> None:
    if sys.platform == 'darwin' and subprocess.run(['/bin/cp', '-c', str(source), str(target)], capture_output=True).returncode == 0:
        return
    shutil.copyfile(source, target)


def free_name(folder: Path, filename: str) -> Path:
    """`filename` in `folder`, or with a number after it when that is taken: nothing is ever overwritten."""
    path = Path(safe_name(filename))
    stem, suffix, number = path.stem[:120], path.suffix, 2
    target = folder / f'{stem}{suffix}'
    while target.exists():
        target = folder / f'{stem} {number}{suffix}'
        number += 1
    return target


def save_copy(source: Path, filename: str, folder: Path | None = None) -> Path:
    folder = folder or Path.home() / 'Downloads'
    folder.mkdir(parents=True, exist_ok=True)
    size = source.stat().st_size
    if shutil.disk_usage(folder).free < size + 200 * 1024 * 1024:
        raise ValueError('There is not enough free space on this Mac to save a copy.')
    # Written beside its place first, so a copy that fails never looks like a finished video.
    part = folder / f'.{uuid.uuid4().hex}.part'
    try:
        duplicate(source, part)
        if part.stat().st_size != size:
            raise ValueError('The copy did not finish. Please try again.')
        target = free_name(folder, filename)
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def show(path: Path) -> None:
    subprocess.run(['open', '-R', str(path)], check=False, timeout=10, capture_output=True)


def copy_to_send(source: Path, media_id: int, filename: str) -> Path:
    """The video under its own name, for another app to read. Nothing goes to Downloads; copies over a day old are cleared."""
    root = Path(tempfile.gettempdir()) / 'kanaa-send'
    root.mkdir(parents=True, exist_ok=True)
    for old in root.iterdir():
        if old.is_dir() and time.time() - old.stat().st_mtime > KEEP_SENT:
            shutil.rmtree(old, ignore_errors=True)
    folder = root / f'{media_id}-{uuid.uuid4().hex[:8]}'
    folder.mkdir()
    try:
        target = free_name(folder, filename)
        duplicate(source, target)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return target


def has_whatsapp() -> bool:
    """WhatsApp's Mac app is not in the share menu, but it opens videos itself."""
    return sys.platform == 'darwin' and any((folder / 'WhatsApp.app').is_dir() for folder in (Path('/Applications'), Path.home() / 'Applications'))


def open_in_whatsapp(video: Path) -> None:
    try:
        opened = subprocess.run(['open', '-b', WHATSAPP, str(video)], capture_output=True, timeout=20).returncode == 0
    except subprocess.TimeoutExpired:
        opened = False
    if not opened:
        raise ValueError('WhatsApp could not open this video. Use Show the file and drag it into the chat.')
