"""What Kanaa keeps on this Mac to work faster, what each part is, and clearing it safely.

Three kinds, by what losing them costs:
- redrawn:  pictures of titles and captions, and previews. Drawn again in moments, so they can always go, and the
            oldest go by themselves once they pass the limit (Kanaa starting, and after exporting several videos).
- unused:   editing copies of clips and songs that are no longer in Kanaa. Nothing can ask for them again.
- prepared: editing copies, cut-outs, depth and steadied clips of media still here. Slow to make again, so they are
            shown and never cleared here (asset_service.prune_cache keeps them under their own limit)."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.db.database import get_connection
from app.services import asset_service
from app.services.asset_service import GIGABYTE, REDRAWN_FOLDERS, SHARED_FOLDERS, cache_root, content_key

LIMITS_GB = (1, 2, 5, 10)
DEFAULT_LIMIT_GB = 2
FRESH_SECONDS = 3600  # Clearing by itself never takes what may still be on screen.
UNUSED_AFTER_SECONDS = 24 * 3600  # A clip being brought in has its copies before its row.
MEDIA_SUFFIXES = {'.mp4', '.mov', '.m4v', '.webm', '.wav', '.flac', '.m4a', '.mp3'}
CLEARABLE = ('redrawn', 'unused')
_keys: dict[tuple[str, int, int], str] = {}
_lock = threading.Lock()


class Busy(Exception):
    """Something is being made now, and may be using these files."""


def _size(folder: Path) -> int:
    total = 0
    for path in folder.rglob('*') if folder.is_dir() else ():
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            continue  # Cleared or replaced while counting.
    return total


def _key(path: Path) -> str | None:
    try:
        stat = path.stat()
        known = (str(path), stat.st_size, stat.st_mtime_ns)
        if known not in _keys:
            _keys[known] = content_key(path)
        return _keys[known]
    except OSError:
        return None


def _clip_folders() -> list[Path]:
    root = cache_root()
    return [folder for folder in root.iterdir() if folder.is_dir() and folder.name not in (*REDRAWN_FOLDERS, *SHARED_FOLDERS)] if root.is_dir() else []


def _sources() -> set[str]:
    """The cache name of everything that can still ask for a prepared copy: each file in Kanaa, and prepared copies
    themselves (a reversed clip can be cut out too)."""
    with get_connection() as conn:
        paths = [Path(row['absolute_path']) for row in conn.execute('SELECT absolute_path FROM photos')]
    for name in ('media', 'video_audio', 'exports', 'effects', 'signatures', 'travel_maps'):
        folder = settings.data_dir / name
        paths += [path for path in folder.rglob('*') if path.is_file()] if folder.is_dir() else []
    for folder in _clip_folders():
        paths += [path for path in folder.iterdir() if path.suffix in MEDIA_SUFFIXES]
    return {key for key in map(_key, set(paths)) if key}


def _split_clips() -> tuple[list[Path], list[Path]]:
    folders, sources, now = _clip_folders(), _sources(), time.time()
    unused = [folder for folder in folders if folder.name not in sources and folder.name not in asset_service._active
              and now - folder.stat().st_mtime > UNUSED_AFTER_SECONDS]
    return unused, [folder for folder in folders if folder not in unused]


def _settings_file() -> Path:
    return settings.data_dir / 'cache-settings.json'


def limit_gb() -> int:
    try:
        value = json.loads(_settings_file().read_text()).get('redrawn_gb')
    except (OSError, ValueError, AttributeError):
        return DEFAULT_LIMIT_GB
    return value if value in LIMITS_GB else DEFAULT_LIMIT_GB


def set_limit(gigabytes: int) -> None:
    if gigabytes not in LIMITS_GB:
        raise ValueError('Choose one of the sizes offered.')
    _settings_file().write_text(json.dumps({'redrawn_gb': gigabytes}))


def status() -> dict[str, Any]:
    root, disk = cache_root(), shutil.disk_usage(settings.data_dir)
    unused, prepared = _split_clips()
    with get_connection() as conn:
        exports = [Path(row['absolute_path']) for row in conn.execute('SELECT absolute_path FROM photos WHERE is_export=1')]
    exports = [path for path in exports if path.is_file()]
    return {
        'free': disk.free, 'total': disk.total, 'limit_gb': limit_gb(), 'limits_gb': list(LIMITS_GB),
        'redrawn': sum(_size(root / name) for name in REDRAWN_FOLDERS),
        'unused': sum(map(_size, unused)), 'unused_count': len(unused),
        'prepared': sum(map(_size, prepared)) + sum(_size(root / name) for name in SHARED_FOLDERS),
        'exports': sum(path.stat().st_size for path in exports), 'exports_count': len(exports),
        'media': _size(settings.data_dir / 'media'), 'sounds': _size(settings.data_dir / 'video_audio'),
    }


def _busy() -> bool:
    with get_connection() as conn:
        return conn.execute("SELECT 1 FROM render_jobs WHERE status IN ('queued','running','cancelling')").fetchone() is not None


def clear(kinds: list[str]) -> int:
    """Clears these kinds now and says how many bytes went. Never while something is being made."""
    if not kinds or any(kind not in CLEARABLE for kind in kinds):
        raise ValueError('Choose what to clear.')
    with _lock:
        if _busy():
            raise Busy('Kanaa is making something now. Clear this when it has finished.')
        folders = [cache_root() / name for name in REDRAWN_FOLDERS] if 'redrawn' in kinds else []
        if 'unused' in kinds:
            folders += _split_clips()[0]
        freed = 0
        for folder in folders:
            before = _size(folder)
            shutil.rmtree(folder, ignore_errors=True)
            freed += before - _size(folder)
        return freed


def trim_redrawn(limit: int | None = None) -> int:
    """Lets the oldest title pictures and previews go until they fit their limit."""
    limit = limit_gb() * GIGABYTE if limit is None else limit
    files = []
    for name in REDRAWN_FOLDERS:
        for path in (cache_root() / name).rglob('*'):
            try:
                if path.is_file():
                    stat = path.stat()
                    files.append((max(stat.st_mtime, stat.st_atime), stat.st_size, path))
            except OSError:
                continue
    total, freed, newest = sum(size for _, size, _ in files), 0, time.time() - FRESH_SECONDS
    for used, size, path in sorted(files, key=lambda file: file[0]):
        if total - freed <= limit or used > newest:
            break
        path.unlink(missing_ok=True)
        freed += size
    return freed
