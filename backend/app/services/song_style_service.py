"""Same style as...: the styles a new lyric video can be made in (kanaa_mcp/song_style.py reads and applies them): any
finished lyric video in Kanaa, or one saved under a name, which stays when its video is changed or deleted."""
from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.db.database import get_connection

LONGEST_NAME = 60
_lock = threading.Lock()


def has_lyrics(recipe: str | None) -> bool:
    """Whether this looks like a lyric video, without reading the whole of every recipe."""
    return bool(recipe) and bool(re.search(r'"version":\s*2\b', recipe)) and ('"lyric-line' in recipe or '"lyric-titles"' in recipe)


def _store() -> Path:
    return settings.data_dir / 'song-styles.json'


def _saved() -> list[dict[str, Any]]:
    path = _store()
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else []


def _write(styles: list[dict[str, Any]]) -> None:
    path = _store()
    fresh = path.with_suffix('.new')
    fresh.write_text(json.dumps(styles, ensure_ascii=False, indent=1), encoding='utf-8')
    fresh.replace(path)  # Whole or not at all.


def of_project(project_id: int) -> dict[str, Any]:
    """{'name', 'media_id', 'style'} of a lyric video as it was last saved. LookupError when there is none; NoStyle when it has no lyrics."""
    from kanaa_mcp import song_style
    with get_connection() as conn:
        row = conn.execute('SELECT name, media_id, recipe FROM projects WHERE id=?', (project_id,)).fetchone()
        if row is None:
            raise LookupError('That video is no longer in Projects.')
        recipe = json.loads(row['recipe'] or '{}')
        if recipe.get('version') != 2 or not recipe.get('layers'):
            raise song_style.NoStyle('This video has no lyrics to take a style from.')
        used = {int(clip['media_id']) for layer in recipe['layers'] if layer['kind'] == 'video' for clip in layer['items']}
        used |= {int(clip[link]['original_media_id']) for layer in recipe['layers'] if layer['kind'] == 'video' for clip in layer['items'] for link in ('living', 'popout') if clip.get(link)}
        names = {each['id']: each['filename'] for each in conn.execute(f"SELECT id, filename FROM photos WHERE id IN ({','.join('?' * len(used))})", sorted(used))}
    return {'name': row['name'], 'media_id': row['media_id'], 'style': song_style.read(recipe, lambda media: names.get(media, ''))}


def listing() -> dict[str, Any]:
    """The saved styles, and the lyric videos one can be taken from, newest first."""
    with get_connection() as conn:
        rows = conn.execute('SELECT id, name, media_id, recipe FROM projects ORDER BY updated_at DESC, id DESC').fetchall()
        here = {row['id'] for row in conn.execute('SELECT id FROM photos')}
    return {'saved': [{**each, 'media_id': each['media_id'] if each['media_id'] in here else None} for each in _saved()],
            'videos': [{'id': row['id'], 'name': row['name'], 'media_id': row['media_id']} for row in rows if has_lyrics(row['recipe'])]}


def save(name: str, project_id: int) -> dict[str, Any]:
    name = ' '.join(name.split())[:LONGEST_NAME]
    if not name:
        raise ValueError('Give the style a name.')
    found = of_project(project_id)
    with _lock:
        styles = _saved()
        if any(each['name'].casefold() == name.casefold() for each in styles):
            raise ValueError('There is a style with this name already.')
        kept = {'id': uuid.uuid4().hex, 'name': name, 'media_id': found['media_id'], 'style': found['style']}
        _write([kept, *styles])
    return kept


def remove(style_id: str) -> None:
    with _lock:
        styles = _saved()
        left = [each for each in styles if each['id'] != style_id]
        if len(left) == len(styles):
            raise LookupError('That style is no longer here.')
        _write(left)


def find(project_id: int | None = None, style_id: str | None = None) -> dict[str, Any]:
    """The style itself, from a video or a saved one."""
    if style_id:
        found = next((each for each in _saved() if each['id'] == style_id), None)
        if found is None:
            raise LookupError('That style is no longer here.')
        return found['style']
    return of_project(int(project_id or 0))['style']
