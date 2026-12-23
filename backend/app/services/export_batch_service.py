"""Export several projects in one go and, if asked, keep them in a folder (usually on an external drive).

Each video in turn: exported in the ordinary export lane, copied into <folder>/<series>/, the copy read back from the
drive and compared with the original, and only then, if asked, the Mac's copy deleted. One copy runs beside the next
export. Nothing on the drive is ever overwritten: a project changed since its last copy gets a new file beside the old.
A batch survives a restart as a record; Try again carries on with whatever did not finish."""
from __future__ import annotations

import fcntl
import hashlib
import logging
import os
import re
import shutil
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException

from app.core.config import settings
from app.db.database import get_connection
from app.services.job_service import get_job
from app.services.render_queue_service import cancel_render

logger = logging.getLogger(__name__)

BLOCK = 8 * 1024 * 1024
SPARE_BYTES = 200 * 1024 * 1024  # Left free on the drive beyond the file itself.
LONGEST_NAME = 200  # Bytes: drives allow 255, and a number or .part may follow.
INTERRUPTED = 'Kanaa was closed before this finished.'
NOT_THERE = 'The folder can’t be reached. Is the drive connected?'
UNFINISHED = ('waiting', 'exporting', 'copying')
_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None


class Stopped(Exception):
    """The person stopped the batch."""


# Names -----------------------------------------------------------------------------------------------------------------

def _clean(text: str) -> str:
    text = re.sub(r'[/\\:?*"<>|\x00-\x1f]', ' -', text).replace(' - -', ' -')
    text = re.sub(r'\s+', ' ', text).strip(' .-')
    return text.encode()[:LONGEST_NAME].decode(errors='ignore').strip(' .-') or 'Video'


def series_of(name: str) -> tuple[str | None, str]:
    """“Series — Ep 3: Title (v2)” is episode “Ep 3: Title (v2)” of “Series”. Other names have no series."""
    found = re.match(r'^(.+?)\s+[—·]\s+(.+)$', name)
    return (found.group(1), found.group(2)) if found else (None, name)


def file_for(name: str) -> Path:
    """Where a project goes inside the chosen folder: a folder a series, and numbers that sort in order."""
    series, title = series_of(name)
    if series is None:
        return Path(_clean(name) + '.mp4')
    title = re.sub(r'\s*\(v\d+\)\s*$', '', title)
    title = re.sub(r'^(Ep|Ch)\s+(\d+)\b', lambda m: f'{m.group(1)} {int(m.group(2)):02d}', title)
    title = re.sub(r'^(\d+)\s+·\s+', lambda m: f'{int(m.group(1)):02d} - ', title)
    return Path(_clean(series)) / (_clean(title.replace(':', ' -', 1)) + '.mp4')


def _beside(path: Path, number: int) -> Path:
    return path if number == 1 else path.with_name(f'{path.stem} {number}.mp4')


def _when(value: str) -> float:
    return datetime.fromisoformat(value.replace(' ', 'T')).replace(tzinfo=timezone.utc).timestamp()


def saved_file(folder: Path, project: Any) -> Path | None:
    """This project's copy in the folder as the project is now, or None. Kanaa's own record is trusted first; a file it
    has no record of (copied some other way) counts when it has the project's name and is newer than its last change."""
    with get_connection() as conn:
        rows = conn.execute('SELECT * FROM export_copies WHERE project_id=? AND version=?', (project['id'], project['updated_at'])).fetchall()
    for row in rows:
        path = Path(row['path'])
        if folder in path.parents and path.is_file() and path.stat().st_size == row['bytes']:
            return path
    path = folder / file_for(project['name'])
    if path.is_file() and path.stat().st_mtime >= _when(project['updated_at']):
        with get_connection() as conn:
            if not conn.execute('SELECT 1 FROM export_copies WHERE path=?', (str(path),)).fetchone():
                return path
    return None


# Choosing --------------------------------------------------------------------------------------------------------------

def check_folder(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(NOT_THERE)
    path = path.resolve()
    store = settings.data_dir.resolve()
    if path == store or store in path.parents:
        raise ValueError('That folder is Kanaa’s own. Choose another.')
    if not os.access(path, os.W_OK):
        raise ValueError('Kanaa can’t save in that folder. Choose another.')
    return path


def last_folder() -> str | None:
    with get_connection() as conn:
        row = conn.execute('SELECT folder FROM export_batches WHERE folder IS NOT NULL ORDER BY rowid DESC LIMIT 1').fetchone()
    return row['folder'] if row else None


def choose_folder() -> str | None:
    """The Mac's own folder window. None when it is cancelled."""
    script = 'tell me to activate\nPOSIX path of (choose folder with prompt "Where should Kanaa keep the videos?")'
    result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True, timeout=600)
    if result.returncode:
        if '-128' in result.stderr:
            return None
        raise ValueError('The folder window could not be opened.')
    return str(check_folder(result.stdout.strip()))


def describe_folder(value: str | None) -> dict[str, Any] | None:
    if not value:
        return None
    try:
        path = check_folder(value)
    except ValueError as exc:
        return {'path': value, 'free': None, 'problem': str(exc)}
    return {'path': str(path), 'free': shutil.disk_usage(path).free, 'problem': None}


def choices(folder: str | None) -> list[dict[str, Any]]:
    """Every video project that can be exported, its series, and whether it is already in the folder."""
    place = describe_folder(folder)
    root = Path(place['path']) if place and not place['problem'] else None
    with get_connection() as conn:
        projects = conn.execute("SELECT id,name,updated_at FROM projects WHERE kind='edit' ORDER BY id DESC").fetchall()
    return [{'id': project['id'], 'name': project['name'], 'series': series_of(project['name'])[0], 'updated_at': project['updated_at'],
             'saved': bool(root and saved_file(root, project))} for project in projects]


# The record ------------------------------------------------------------------------------------------------------------

def _set(item_id: int, **fields: Any) -> None:
    with get_connection() as conn:
        conn.execute(f"UPDATE export_batch_items SET {','.join(f'{name}=?' for name in fields)} WHERE id=?", (*fields.values(), item_id))
        conn.commit()


def latest() -> dict[str, Any] | None:
    with get_connection() as conn:
        batch = conn.execute('SELECT * FROM export_batches ORDER BY rowid DESC LIMIT 1').fetchone()
        if batch is None:
            return None
        rows = conn.execute('SELECT * FROM export_batch_items WHERE batch_id=? ORDER BY id', (batch['id'],)).fetchall()
    items = []
    for row in rows:
        job = get_job(row['job_id']) if row['status'] == 'exporting' and row['job_id'] else None
        items.append({**dict(row), 'progress': (job or {}).get('progress', 0)})
    return {**dict(batch), 'clear_local': bool(batch['clear_local']), 'items': items}


def recover_after_restart() -> None:
    with get_connection() as conn:
        marks = ','.join('?' * len(UNFINISHED))
        conn.execute(f"UPDATE export_batch_items SET status='failed', note=? WHERE status IN ({marks})", (INTERRUPTED, *UNFINISHED))
        conn.execute("UPDATE export_batches SET status='finished', finished_at=CURRENT_TIMESTAMP WHERE status='running'")
        conn.commit()


def running() -> bool:
    return _thread is not None and _thread.is_alive()


# Running ---------------------------------------------------------------------------------------------------------------

def start(project_ids: list[int], folder: str | None, clear_local: bool) -> str:
    if clear_local and not folder:
        raise ValueError('Choose a folder before clearing the Mac’s copies.')
    place = str(check_folder(folder)) if folder else None
    ids = list(dict.fromkeys(project_ids))
    with _lock:
        if running():
            raise ValueError('Kanaa is already exporting several videos. Wait for it, or stop it first.')
        with get_connection() as conn:
            names = {row['id']: row['name'] for row in conn.execute("SELECT id,name FROM projects WHERE kind='edit'")}
            if not ids or any(identifier not in names for identifier in ids):
                raise ValueError('Choose video projects to export.')
            batch_id = uuid.uuid4().hex
            conn.execute("INSERT INTO export_batches(id,folder,clear_local,status) VALUES(?,?,?,'running')", (batch_id, place, int(clear_local)))
            conn.executemany('INSERT INTO export_batch_items(batch_id,project_id,name) VALUES(?,?,?)', [(batch_id, identifier, names[identifier]) for identifier in ids])
            conn.commit()
        _launch(batch_id)
    return batch_id


def try_again(batch_id: str) -> None:
    """Carries on with what failed or was stopped. A video already exported is only copied."""
    with _lock:
        if running():
            raise ValueError('Kanaa is already exporting several videos. Wait for it, or stop it first.')
        with get_connection() as conn:
            changed = conn.execute("UPDATE export_batch_items SET status='waiting', note=NULL, job_id=NULL WHERE batch_id=? AND status IN ('failed','stopped')", (batch_id,)).rowcount
            if not changed:
                raise ValueError('There is nothing left to do here.')
            conn.execute("UPDATE export_batches SET status='running', finished_at=NULL WHERE id=?", (batch_id,))
            conn.commit()
        _launch(batch_id)


def stop() -> bool:
    if not running():
        return False
    _stop.set()
    return True


def _launch(batch_id: str) -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_run, args=(batch_id,), daemon=True, name='export-batch')
    _thread.start()


def _keep_awake() -> subprocess.Popen | None:
    try:
        return subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())])
    except OSError:
        return None  # Not a Mac.


def _run(batch_id: str) -> None:
    awake = _keep_awake()
    try:
        with get_connection() as conn:
            batch = conn.execute('SELECT * FROM export_batches WHERE id=?', (batch_id,)).fetchone()
            items = conn.execute("SELECT * FROM export_batch_items WHERE batch_id=? AND status='waiting' ORDER BY id", (batch_id,)).fetchall()
        folder = Path(batch['folder']) if batch['folder'] else None
        with ThreadPoolExecutor(1, thread_name_prefix='export-copy') as copier:
            copying = []
            for item in items:
                _guard(item['id'], lambda: _export(item, folder, bool(batch['clear_local']), copier, copying))
    except Exception:
        logger.exception('Exporting several videos stopped')
    finally:
        if awake:
            awake.terminate()
            awake.wait()
        from app.services import cache_service
        try:
            cache_service.trim_redrawn()
        except Exception:
            logger.exception('Could not trim the cache')
        try:
            with get_connection() as conn:
                conn.execute("UPDATE export_batch_items SET status='failed', note='Something went wrong. Try again.' WHERE batch_id=? AND status IN ('waiting','exporting','copying')", (batch_id,))
                conn.execute('UPDATE export_batches SET status=?, finished_at=CURRENT_TIMESTAMP WHERE id=?', ('stopped' if _stop.is_set() else 'finished', batch_id))
                conn.commit()
        except Exception:
            logger.exception('Could not close the batch')


def _guard(item_id: int, work: Callable[[], None]) -> None:
    """One video's trouble is written beside it, and the rest go on."""
    try:
        if _stop.is_set():
            raise Stopped
        work()
    except Stopped:
        _set(item_id, status='stopped', note=None)
    except HTTPException as exc:
        _set(item_id, status='failed', note=str(exc.detail))
    except ValueError as exc:
        _set(item_id, status='failed', note=str(exc))
    except OSError as exc:
        logger.exception('Copy failed')
        _set(item_id, status='failed', note=f'{exc.strerror or "The file could not be saved"}. The Mac’s copy is kept.')
    except Exception:
        logger.exception('Batch item %s failed', item_id)
        _set(item_id, status='failed', note='Something went wrong. Try again.')


def _finished_export(project: Any) -> Any:
    """An export of this project, asked for after it last changed (an edit made while it rendered is not in it), still
    on this Mac."""
    with get_connection() as conn:
        rows = conn.execute("""SELECT p.* FROM photos p JOIN render_jobs j ON j.output_photo_id=p.id AND j.label=? AND j.status='done'
                               WHERE p.is_export=1 AND j.created_at>? ORDER BY p.id DESC""", (f"Export: {project['name']}", project['updated_at'])).fetchall()
        # Two projects can share a name; then the name alone does not say whose export it is.
        shared = conn.execute('SELECT COUNT(*) FROM projects WHERE name=?', (project['name'],)).fetchone()[0] > 1
    return None if shared else next((row for row in rows if Path(row['absolute_path']).is_file()), None)


def _export(item: Any, folder: Path | None, clear_local: bool, copier: ThreadPoolExecutor, copying: list) -> None:
    from app.api.timeline_routes import get_timeline, project_for, start_export
    project = project_for(item['project_id'])
    if folder:
        if not folder.is_dir():
            raise ValueError(NOT_THERE)
        if found := saved_file(folder, project):
            _set(item['id'], status='skipped', note='Already in the folder', file=str(found), bytes=found.stat().st_size)
            return
    with get_connection() as conn:
        earlier = conn.execute('SELECT * FROM photos WHERE id=?', (item['media_id'],)).fetchone() if item['media_id'] and item['version'] == project['updated_at'] else None
    media = earlier if earlier and Path(earlier['absolute_path']).is_file() else _finished_export(project)
    if media is None:
        while len(copying) > 1:  # One copy beside this export, no more, so a slow drive can't fill this Mac.
            copying.pop(0).result()
        if _stop.is_set():
            raise Stopped
        job_id, _ = start_export(project, get_timeline(project['id']))
        _set(item['id'], status='exporting', job_id=job_id, version=project['updated_at'])
        media_id = _wait(job_id)
        with get_connection() as conn:
            media = conn.execute('SELECT * FROM photos WHERE id=?', (media_id,)).fetchone()
    _set(item['id'], media_id=media['id'], version=project['updated_at'], bytes=media['file_size'])
    if folder is None:
        _set(item['id'], status='done')
        return
    _set(item['id'], status='copying')
    copying.append(copier.submit(_guard, item['id'], lambda: _copy(item['id'], project, media, folder, clear_local)))


def _wait(job_id: str) -> int:
    while True:
        job = get_job(job_id) or {}
        if job.get('done'):
            break
        if _stop.wait(0.3):
            cancel_render(job_id)
            raise Stopped
    if job.get('status') == 'cancelled':
        raise Stopped
    if job.get('status') != 'done' or not job.get('output_photo_id'):
        raise ValueError(job.get('error') or 'The export did not finish.')
    return job['output_photo_id']


def _copy_and_hash(source: Path, target: Path) -> str:
    digest = hashlib.sha256()
    with source.open('rb') as read, target.open('wb') as write:
        while block := read.read(BLOCK):
            if _stop.is_set():
                raise Stopped
            write.write(block)
            digest.update(block)
        write.flush()
        os.fsync(write.fileno())
    return digest.hexdigest()


def _hash_from_drive(path: Path) -> str:
    """Reads the file from the drive itself, not from what this Mac still remembers of writing it."""
    digest = hashlib.sha256()
    with path.open('rb', buffering=0) as file:
        if hasattr(fcntl, 'F_NOCACHE'):
            fcntl.fcntl(file.fileno(), fcntl.F_NOCACHE, 1)
        while block := file.read(BLOCK):
            if _stop.is_set():
                raise Stopped
            digest.update(block)
    return digest.hexdigest()


def _copy(item_id: int, project: Any, media: Any, folder: Path, clear_local: bool) -> None:
    source = Path(media['absolute_path'])
    if not folder.is_dir():
        raise ValueError(NOT_THERE)
    size = source.stat().st_size
    if shutil.disk_usage(folder).free < size + SPARE_BYTES:
        raise ValueError('The drive is full. The Mac’s copy is kept.')
    wanted = folder / file_for(project['name'])
    wanted.parent.mkdir(exist_ok=True)
    part = wanted.with_name(f'.{wanted.stem}.part')
    try:
        written = _copy_and_hash(source, part)
        if part.stat().st_size != size or _hash_from_drive(part) != written:
            raise ValueError('The copy did not match the original, so it was removed. The Mac’s copy is kept.')
        number = 1
        while _beside(wanted, number).exists():
            number += 1
        target = _beside(wanted, number)
        # Recorded before it appears, so the next project never takes it for a copy of its own.
        with get_connection() as conn:
            conn.execute('INSERT OR REPLACE INTO export_copies(path,project_id,version,bytes,sha256) VALUES(?,?,?,?,?)', (str(target), project['id'], project['updated_at'], size, written))
            conn.commit()
        part.rename(target)
    except BaseException:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass  # The drive has gone; the leftover is replaced next time.
        raise
    note = None
    if not clear_local:
        from app.services.shelf_service import mark_downloaded  # Here, as that module names series with this one.
        mark_downloaded(media['id'])
    if clear_local:
        from app.api.routes import delete_media
        try:
            delete_media(media['id'])
        except HTTPException as exc:
            note = f'Copied. The Mac’s copy is kept: {exc.detail}'
    _set(item_id, status='done', note=note, file=str(target), bytes=size)
