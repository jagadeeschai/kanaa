"""What the Studio pages list, a page at a time: exports (ready to download, or already taken), what Kanaa has finished,
and whether a project was ever exported.

An export counts as downloaded when it was downloaded here, copied to a folder by Export several, marked by hand, or its
file is no longer on this Mac (moved to a drive). The last kind says so, as it can't be played here."""
from pathlib import Path
from typing import Any

from app.db.database import get_connection
from app.services.export_batch_service import series_of
from app.services.media_service import describe
from app.services.render_queue_service import ACTIVE_STATUSES, can_retry, describe_job

NOT_ACTIVITY = ('look', 'media_prep', 'living')  # Steps Kanaa takes by itself, dozens a song: shown only when they fail.
# Kanaa names what it makes with a word first (living-…, depth-…, ai-…); an imported file's stored name is only its id.
MADE_SQL = "(instr(replace(absolute_path, rtrim(absolute_path, replace(absolute_path, '/', '')), ''), '-') > 0 OR filename LIKE 'AI scene %')"


def add_columns(conn: Any) -> None:
    """The columns these lists need. Projects exported before Kanaa kept a record are matched to their export by name, unless
    two projects share the name and it can't be told whose it is."""
    if 'downloaded_at' not in {row['name'] for row in conn.execute('PRAGMA table_info(photos)')}:
        conn.execute('ALTER TABLE photos ADD COLUMN downloaded_at TEXT')
    if 'exported_at' not in {row['name'] for row in conn.execute('PRAGMA table_info(projects)')}:
        conn.execute('ALTER TABLE projects ADD COLUMN exported_at TEXT')
        conn.execute("""UPDATE projects SET exported_at=(SELECT MAX(created_at) FROM photos WHERE is_export=1 AND filename=projects.name || '.mp4')
                        WHERE (SELECT COUNT(*) FROM projects other WHERE other.name=projects.name)=1""")


def now() -> str:
    with get_connection() as conn:
        return conn.execute('SELECT CURRENT_TIMESTAMP').fetchone()[0]


def project_exported(project_id: int, at: str) -> None:
    """`at` is when the export was asked for: an edit made while it rendered is not in it."""
    with get_connection() as conn:
        conn.execute('UPDATE projects SET exported_at=? WHERE id=?', (at, project_id))
        conn.commit()


def mark_downloaded(media_id: int, downloaded: bool = True) -> None:
    with get_connection() as conn:
        conn.execute('UPDATE photos SET downloaded_at=' + ('CURRENT_TIMESTAMP' if downloaded else 'NULL') + ' WHERE id=? AND is_export=1', (media_id,))
        conn.commit()


def list_exports(state: str, q: str = '', series: str = '', limit: int = 24, offset: int = 0) -> dict:
    with get_connection() as conn:
        rows = conn.execute('SELECT * FROM photos WHERE is_export=1 ORDER BY id DESC').fetchall()
    split: dict[str, list[dict]] = {'ready': [], 'downloaded': []}
    for row in rows:
        here = Path(row['absolute_path']).is_file()
        split['downloaded' if row['downloaded_at'] or not here else 'ready'].append({**describe(row), 'on_this_mac': here})
    chosen = split[state]
    names: dict[str, int] = {}
    for item in chosen:
        if name := series_of(item['filename'])[0]:
            names[name] = names.get(name, 0) + 1
    needle = q.strip().casefold()
    found = [item for item in chosen if needle in item['filename'].casefold() and (not series or series_of(item['filename'])[0] == series)]
    return {'photos': found[offset:offset + limit], 'total': len(found), 'counts': {name: len(items) for name, items in split.items()},
            'series': [{'name': name, 'count': count} for name, count in sorted(names.items()) if count > 1]}


def list_activity(limit: int = 20, offset: int = 0) -> dict:
    """Finished, failed and cancelled work, newest first."""
    hidden = [*ACTIVE_STATUSES, *NOT_ACTIVITY]
    where = f"status NOT IN ({','.join('?' * len(ACTIVE_STATUSES))}) AND (status='failed' OR kind NOT IN ({','.join('?' * len(NOT_ACTIVITY))}))"
    with get_connection() as conn:
        total = conn.execute(f'SELECT COUNT(*) FROM render_jobs WHERE {where}', hidden).fetchone()[0]
        rows = conn.execute(f'SELECT * FROM render_jobs WHERE {where} ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?', [*hidden, limit, offset]).fetchall()
    return {'jobs': [{**describe_job(row), 'finished_at': row['finished_at'], 'can_retry': row['status'] != 'done' and can_retry(row['id'])} for row in rows], 'total': total}
