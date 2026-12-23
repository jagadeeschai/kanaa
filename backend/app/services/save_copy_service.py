"""A finished video saved to this Mac's Downloads folder under its own name, and shown there in Finder.

The file inside Kanaa has an id for a name and must never be changed, so what the person gets is always a copy."""
from __future__ import annotations

import re
import shutil
import subprocess
import uuid
from pathlib import Path


def free_name(folder: Path, filename: str) -> Path:
    """`filename` in `folder`, or with a number after it when that is taken: nothing is ever overwritten."""
    name = re.sub(r'[/:\x00-\x1f]', '-', filename).strip(' .') or 'Video.mp4'
    path = Path(name)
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
        shutil.copyfile(source, part)
        if part.stat().st_size != size:
            raise ValueError('The copy did not finish. Please try again.')
        target = free_name(folder, filename)
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def show(path: Path) -> None:
    subprocess.run(['open', '-R', str(path)], check=False, timeout=10, capture_output=True)
