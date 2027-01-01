"""Kanaa MCP server: an AI agent can find a clip or title in a project, look at it, and animate it.

It talks to a running Kanaa over HTTP (KANAA_API_URL, default http://127.0.0.1:8010/api), so it changes exactly what the
editor would: the project's saved timeline. Every change is checked against Kanaa's own timeline rules before it is
saved, and the timeline as it was is kept first (KANAA_MCP_HISTORY), so `undo` puts it back. An editor with the project
open picks the change up within a few seconds, with its own Undo. Nothing here touches media files: Kanaa's exports go to
its own export folder.

Run: cd backend && .venv/bin/python -m kanaa_mcp
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

DEFAULT_API_URL = 'http://127.0.0.1:8010/api'
HISTORY = Path(os.getenv('KANAA_MCP_HISTORY', str(Path.home() / 'Library' / 'Application Support' / 'Kanaa' / 'agent-history')))
KEEP = 50  # Undo steps kept per project.
READ_ONLY = ToolAnnotations(readOnlyHint=True)
CHANGES = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False)

Surface = Literal['floor', 'wall', 'upright', 'sky']
Property = Literal['x', 'y', 'scale', 'rotation', 'opacity', 'tilt_x', 'tilt_y']
Ease = Literal['linear', 'easeOut', 'easeInOut']

INSTRUCTIONS = """\
Kanaa is a video editor. These tools animate titles and clips in a Kanaa project; the person watches the result in Kanaa.

To make a video from scratch: list_media (and look_at_media to see what each clip shows), best_moments to pick the best
stretch of long clips, create_project, add_clips in the order of the story (each with a transition if wanted), add_title
for an opening or names, list_music and add_music, then look at a few moments and export. Keep it simple: a transition
on some cuts, not every one; 0.5-1 s. Photos show 4 s unless told otherwise.

Workflow for changing a project:
1. list_projects, then get_project to see its clips and titles (with ids, names, times). find_items searches by name or words.
2. look renders a stretch (up to 10 s) and shows you frames: use it before and after changing anything visual.
3. Change things with update_item, set_keyframes, set_animation, add_title, place_in_scene, add_graphic, add_overlay,
   virtual_background and match_colour. Each is one undoable step;
   undo puts the last one back. Small steps, then look again.
4. Before handing a project back: check_project finds black gaps, words off the picture or too small, things covering
   each other and words hard to read; contact_sheet shows the whole video at a glance. find_words says when a phrase
   is spoken, to time titles and graphics to the voice; set_layer hides, locks or renames a layer.

Coordinates: x and y are shares of the frame (0 left/top, 1 right/bottom); the item's x, y is its middle. scale 1 is the
title's own size. tilt_x leans a title back (top away, degrees), tilt_y turns it (right side away). Times: start and
length are timeline seconds; keyframe t is seconds from the item's own start. Kanaa draws in true perspective, so for a
title on a wall, the ground or the sky prefer place_in_scene over writing tilt keyframes by hand.
Keep the person's style: change what was asked, leave the rest.

Explainers and documentaries: add_graphic puts arrows, highlights, callouts, a spotlight, lower thirds, count-up numbers,
chapter cards, bar/line/pie charts, step lists, timeline bars and icons on the Graphics layer, animated as in the editor.
add_overlay puts a clip above the main track (before_after=True makes a before / after split). virtual_background puts a
presenter on a picture or video; then match_colour. Only show numbers you have a real source for, and look after each.

Lyric videos: add_song, read_lrc (the bracketed directions tell you the style and singer), plan_lyric_scenes with a
brief, rewrite each scene's prompt to fit its words, make_scene_pictures, look_at_media, build_lyric_video, then look.
Do not export unless asked: the person reviews first.

Cinematic and music: look_options lists the looks, film stocks and settings. set_cinematic_looks gives video clips
looks or a film stock (preview_looks first; make_it_cinematic asks the AI director). song_beats, velocity_edit and
beat_pulse follow the project's song; auto_duck dips music under speech; set_finish grades the whole video.
sync_lyrics finds when lines are really sung (an LRC is often off). picture_forms gives a picture as a sketch, a
painting and a 3D glide, so it can return without repeating; cut_out_person makes hero cards and pop-outs.
set_title_on_fire sets a title's letters burning (glow, blaze, inferno).
"""


class KanaaApi:
    def __init__(self, http: httpx.Client):
        self.http = http

    def _check(self, response: httpx.Response) -> Any:
        if response.status_code >= 400:
            try:
                detail = response.json().get('detail')
            except ValueError:
                detail = response.text
            raise ToolError(f'Kanaa said: {detail or response.status_code}')
        return response.json()

    def get(self, path: str) -> Any:
        return self._check(self.http.get(path))

    def post(self, path: str, body: Any = None) -> Any:
        return self._check(self.http.post(path, json=body))

    def put(self, path: str, body: Any) -> Any:
        return self._check(self.http.put(path, json=body))

    def patch(self, path: str, body: Any) -> Any:
        return self._check(self.http.patch(path, json=body))

    def upload(self, path: str, file: Path) -> Any:
        with file.open('rb') as handle:
            return self._check(self.http.post(path, files={'file': (file.name, handle)}, timeout=600))

    def wait(self, job_id: str, timeout: float = 600) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.get(f'/jobs/{job_id}/status')
            if status.get('status') in ('done', 'failed', 'cancelled'):
                if status['status'] != 'done':
                    raise ToolError(f"Kanaa could not finish: {status.get('error') or status['status']}")
                return status
            time.sleep(0.5)
        raise ToolError('Kanaa is still working on it; try again in a moment.')


def validate(timeline: dict) -> None:
    """Kanaa's own rules (timeline_schema.py), so a bad change is refused here rather than breaking the project."""
    from pydantic import ValidationError

    from app.services.timeline_schema import Timeline
    try:
        Timeline.model_validate(timeline)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = '.'.join(str(part) for part in first.get('loc', ()))
        raise ToolError(f"That change breaks the timeline ({where}): {str(first.get('msg', 'not valid')).removeprefix('Value error, ')}") from exc


def find(timeline: dict, item_id: str) -> tuple[dict, dict]:
    for layer in timeline.get('layers', []):
        for item in layer.get('items', []):
            if item.get('id') == item_id:
                return layer, item
    raise ToolError(f'No item {item_id!r} in this project. get_project lists them.')


def length_of(item: dict) -> float:
    if 'length' in item:
        return float(item['length'])
    return (float(item.get('out', 0)) - float(item.get('in', 0))) / float(item.get('speed', 1) or 1)


def merge(base: dict, changes: dict) -> dict:
    """Changes into an item: nested objects (transform, adjust...) merge key by key; null removes a setting."""
    out = copy.deepcopy(base)
    for key, value in changes.items():
        if key == 'id':
            continue
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def build_server(api: KanaaApi) -> MCPServer:
    server = MCPServer('kanaa', instructions=INSTRUCTIONS)
    media_cache: dict[int, dict] = {}

    def media(media_id: int) -> dict:
        if media_id not in media_cache:
            media_cache[media_id] = api.get(f'/photos/{media_id}')
        return media_cache[media_id]

    def timeline_of(project_id: int) -> dict:
        timeline = api.get(f'/projects/{project_id}/timeline')
        if not timeline or not timeline.get('layers'):
            raise ToolError('This project has no timeline yet: open it in Kanaa once.')
        return timeline

    def history_file(project_id: int) -> Path:
        return HISTORY / f'{project_id}.json'

    def save(project_id: int, before: dict, after: dict, what: str) -> None:
        """Checks the new timeline, keeps the old one for undo, then saves."""
        validate(after)
        path = history_file(project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        steps = json.loads(path.read_text()) if path.is_file() else []
        steps.append({'what': what, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'timeline': before})
        path.write_text(json.dumps(steps[-KEEP:]))
        api.put(f'/projects/{project_id}/recipe', {'recipe': after})

    def describe(timeline: dict, item: dict, layer: dict) -> dict:
        out: dict[str, Any] = {'id': item['id'], 'layer': layer.get('name') or layer['kind'], 'start': round(item.get('start', 0), 3), 'length': round(length_of(item), 3)}
        if 'media_id' in item:
            facts = media(item['media_id'])
            out.update(kind='clip', name=item.get('name') or facts.get('filename'), file=facts.get('filename'), media=facts.get('media_type'))
            if item.get('enabled') is False:
                out['off'] = True
            if item.get('transition_in'):
                out['transition_in'] = item['transition_in']
        elif 'text' in item:
            if (item.get('graphic') or {}).get('kind') == 'diagram':
                out['diagram_boxes'] = [{'id': n['id'], 'label': n['label']} for n in item['graphic']['diagram_nodes']]
            out.update(kind='title', text=item['text'], subtitle=item.get('subtitle'), position=item.get('position'), size=item.get('size'))
            if item.get('pin'):
                out['locked_to_scene'] = item['pin']
        else:
            out['kind'] = layer['kind']
        transform = item.get('transform') or {}
        if transform:
            out['transform'] = {key: value for key, value in transform.items() if key != 'keyframes'}
            if transform.get('keyframes'):
                out['keyframes'] = {key: len(keys) for key, keys in transform['keyframes'].items() if keys}
        for key in ('enter', 'exit'):
            if item.get(key):
                out[key] = item[key]
        return out

    @server.tool(annotations=READ_ONLY)
    def propose_spoken_scene(project_id: int, clip_id: str, source_start: float, source_cue: float,
                             source_end: float, labels: list[str], style: Literal['warm-paper', 'whiteboard', 'dark-band', 'cards'],
                             action: Literal['Reveal', 'Move', 'Connect']) -> dict:
        """Build an editable scene proposal from a transcript phrase. Times are seconds in the original clip.
        Supply the trigger word's start as source_cue. Returns a timeline text item for review without saving."""
        main = next((layer for layer in timeline_of(project_id)['layers'] if layer['kind'] == 'video'), {})
        clip = next((item for item in main.get('items', []) if item['id'] == clip_id), None)
        if not clip or clip.get('reverse') or clip.get('ramp') or clip.get('freeze') is not None:
            raise ToolError('Choose a spoken passage on a forward-playing main clip.')
        if not clip.get('in', 0) <= source_start <= source_cue < source_end <= clip['out']:
            raise ToolError('The passage and cue must be within the source trim.')
        if not (1 if action == 'Reveal' else 2) <= len(labels) <= 4 or any(not label.strip() or len(label) > 60 for label in labels):
            raise ToolError('Choose up to four short labels. Move and Connect need at least two.')
        params = {'clip': {'start': 0, 'in': 0, 'speed': 1, **clip},
                  'anchor': {'clip_id': clip_id, 'from': source_start, 'cue': source_cue, 'to': source_end},
                  'labels': labels, 'style': style, 'action': action, 'id': uuid.uuid4().hex}
        result = subprocess.run(['node', 'scripts/spoken-scene.mjs'], input=json.dumps(params), text=True,
                                capture_output=True, cwd=Path(__file__).resolve().parents[2] / 'frontend', timeout=15)
        if result.returncode:
            raise ToolError('Kanaa could not build the scene proposal.')
        return json.loads(result.stdout)

    @server.tool(annotations=READ_ONLY)
    def propose_diagram_comparison(project_id: int, diagram_id: str, clip_id: str,
                                   source_start: float, source_cue: float, source_end: float,
                                   right_labels: dict[str, str]) -> dict:
        """Compare a selected diagram against new right-side labels keyed by diagram node ID. Supply original
        media seconds for the spoken passage and trigger word. Returns an editable proposal without saving. Until the
        word each changed box shows “?”; the comparison lasts as long as the diagram did and replaces it (end the diagram
        0.3 s after the comparison starts, with a 0.3 s fade, as the editor does)."""
        timeline = timeline_of(project_id)
        diagram = next((item for layer in timeline['layers'] if layer['kind'] == 'text' for item in layer['items']
                        if item['id'] == diagram_id and (item.get('graphic') or {}).get('kind') == 'diagram'), None)
        main = next((layer for layer in timeline['layers'] if layer['kind'] == 'video'), {})
        clip = next((item for item in main.get('items', []) if item['id'] == clip_id), None)
        if not diagram or not clip or clip.get('reverse') or clip.get('ramp') or clip.get('freeze') is not None:
            raise ToolError('Choose a diagram and a forward-playing main clip.')
        if not clip.get('in', 0) <= source_start <= source_cue < source_end <= clip['out']:
            raise ToolError('Choose a passage and trigger word inside the source trim.')
        params = {'source': diagram, 'replacements': right_labels, 'clip': {'start': 0, 'in': 0, 'speed': 1, **clip},
                  'anchor': {'clip_id': clip_id, 'from': source_start, 'cue': source_cue, 'to': source_end},
                  'id': uuid.uuid4().hex}
        result = subprocess.run(['node', 'scripts/compare-ideas.mjs'], input=json.dumps(params), text=True,
                                capture_output=True, cwd=Path(__file__).resolve().parents[2] / 'frontend', timeout=15)
        if result.returncode:
            raise ToolError('Change at least one existing box label to 1–60 characters.')
        return json.loads(result.stdout)

    @server.tool(annotations=READ_ONLY)
    def propose_passage_music(project_id: int, start: float, end: float, sound_ids: list[str]) -> dict:
        """Preview a half-volume music edit for timeline seconds start–end. Pass only the chosen music
        sound IDs from get_project. Returns source-time dips by sound ID without changing the project."""
        return api.post('/agent/passage-music', {'timeline': timeline_of(project_id), 'start': start,
                                                 'end': end, 'sound_ids': sound_ids})

    @server.tool(annotations=READ_ONLY)
    def list_projects() -> list[dict]:
        """Kanaa's projects, newest first: id, name and when each was last changed."""
        projects = api.get('/projects')
        projects = projects.get('projects', projects) if isinstance(projects, dict) else projects
        return [{key: project.get(key) for key in ('id', 'name', 'kind', 'updated_at')} for project in projects]

    @server.tool(annotations=READ_ONLY)
    def get_project(project_id: int) -> dict:
        """A project's frame (width, height, fps), length, and every clip and title by layer, with ids and times."""
        timeline = timeline_of(project_id)
        layers = [{'id': layer['id'], 'kind': layer['kind'], 'name': layer.get('name'), 'items': [describe(timeline, item, layer) for item in layer.get('items', [])]}
                  for layer in timeline['layers']]
        main = next((layer for layer in timeline['layers'] if layer['kind'] == 'video'), {'items': []})
        end = max([item.get('start', 0) + length_of(item) for layer in timeline['layers'] for item in layer.get('items', [])] or [0])
        return {'format': timeline.get('format'), 'duration': round(end, 3), 'main_layer': main.get('id'), 'layers': layers}

    @server.tool(annotations=READ_ONLY)
    def find_items(project_id: int, query: str) -> list[dict]:
        """Clips and titles whose name, file name or words contain `query` (any case)."""
        timeline = timeline_of(project_id)
        needle = query.lower()
        found = []
        for layer in timeline['layers']:
            for item in layer.get('items', []):
                summary = describe(timeline, item, layer)
                words = ' '.join(str(summary.get(key) or '') for key in ('name', 'file', 'text', 'subtitle')).lower()
                if needle in words:
                    found.append(summary)
        return found

    @server.tool(annotations=READ_ONLY)
    def get_item(project_id: int, item_id: str) -> dict:
        """Everything about one clip or title, as Kanaa stores it (the shape update_item takes)."""
        _, item = find(timeline_of(project_id), item_id)
        return item

    @server.tool(annotations=READ_ONLY)
    def look(project_id: int, start: float, end: float | None = None, frames: int = 3) -> list[Image]:
        """Renders the project from `start` to `end` (timeline seconds, up to 10 s; default 1 s) as it will export, with
        titles and effects, and returns `frames` (1-6) evenly spaced pictures, 640 pixels wide. Takes a few seconds."""
        end = start + 1 if end is None else end
        if not 0 <= start < end or end - start > 10:
            raise ToolError('Look at a stretch of up to 10 seconds, with end after start.')
        frames = max(1, min(6, frames))
        status = api.wait(api.post(f'/projects/{project_id}/look', {'start': start, 'end': end})['job_id'])
        video = Path(status['path'])
        span = end - start
        pictures = []
        with tempfile.TemporaryDirectory() as folder:
            for index in range(frames):
                at = span * (index + 0.5) / frames
                target = Path(folder) / f'{index}.jpg'
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{at:.3f}', '-i', str(video), '-frames:v', '1', '-vf', 'scale=640:-2', '-q:v', '4', str(target)], check=False)
                if target.is_file():
                    pictures.append(Image(data=target.read_bytes(), format='jpeg'))
        if not pictures:
            raise ToolError('Kanaa rendered nothing for that stretch: is it inside the video?')
        return pictures

    @server.tool(annotations=READ_ONLY)
    def check_project(project_id: int) -> dict:
        """What a viewer would notice, found before an export: a black gap, words running off the picture or too small
        for a phone, titles and graphics covering each other, titles over the captions, words hard to read on the
        picture behind them, and long stretches where a still picture has nothing over it. Each issue has its kind,
        start and end (timeline seconds), the item and layer, and a sentence; look at a moment to see it. Changes nothing.
        Each item is judged at its middle moment, and contrast against the main track's own frame."""
        return api.get(f'/projects/{project_id}/check')

    @server.tool(annotations=READ_ONLY)
    def find_words(project_id: int, query: str | None = None, start: float | None = None, end: float | None = None) -> dict:
        """When words are spoken, in timeline seconds: from the captions (narration's timed captions) and from the
        transcripts of main-track videos (made in Kanaa's Words tab); narration's caption lines give each word's time
        by where it falls in its line, so those are close, not exact. With `query` (any case, punctuation ignored), each
        place that phrase is said: its start and end. Without, every word between `start` and `end` (default the whole
        video; at most 400 words): use it to time a title or graphic to what is said."""
        timeline = timeline_of(project_id)
        words: list[dict] = []
        for layer in timeline['layers']:
            if layer['kind'] == 'captions':
                for caption in layer['items']:
                    spoken = caption['words']
                    for index, word in enumerate(spoken):
                        at = caption['start'] + word['s']
                        until = caption['start'] + (spoken[index + 1]['s'] if index + 1 < len(spoken) else caption['length'])
                        words.append({'w': word['w'], 's': round(at, 3), 'e': round(until, 3), 'from': 'captions'})
            elif layer['kind'] == 'text' and (layer.get('name') or '').lower().startswith('captions'):
                # Narration's caption lines: one item a line, each word placed by where it falls in the line's letters.
                for line in layer['items']:
                    text = line.get('text') or ''
                    if line.get('graphic') or not text.strip():
                        continue
                    places = [(match.start(), match.end(), match.group()) for match in re.finditer(r'\S+', text)]
                    for begin, finish, word in places:
                        words.append({'w': word, 's': round(line['start'] + line['length'] * begin / len(text), 3),
                                      'e': round(line['start'] + line['length'] * finish / len(text), 3), 'from': 'caption lines'})
        main = next((layer for layer in timeline['layers'] if layer['kind'] == 'video'), {'items': []})
        for clip in main['items']:
            if media(clip['media_id']).get('media_type') != 'video' or clip.get('reverse') or clip.get('ramp') or clip.get('freeze') is not None:
                continue
            said = None
            for language in ('auto', 'en', 'ta', 'hi', 'te', 'ml', 'kn'):
                said = api.get(f"/photos/{clip['media_id']}/words?language={language}").get('words')
                if said:
                    break
            for word in said or []:
                if clip.get('in', 0) <= word['s'] < clip['out']:
                    speed = clip.get('speed', 1)
                    words.append({'w': word['w'], 's': round(clip['start'] + (word['s'] - clip.get('in', 0)) / speed, 3),
                                  'e': round(clip['start'] + (min(word['e'], clip['out']) - clip.get('in', 0)) / speed, 3), 'from': 'speech'})
        words.sort(key=lambda word: word['s'])
        if not words:
            return {'words': [], 'note': 'No timed words: add captions or narration, or transcribe a clip in the Words tab.'}
        if query:
            def plain(text: str) -> str:
                return ''.join(ch for ch in text.lower() if ch.isalnum() or ch.isspace() or ord(ch) > 127).strip()
            wanted = plain(query).split()
            said = [plain(word['w']) for word in words]
            found = [{'start': words[i]['s'], 'end': words[i + len(wanted) - 1]['e'], 'words': ' '.join(word['w'] for word in words[i:i + len(wanted)])}
                     for i in range(len(words) - len(wanted) + 1) if said[i:i + len(wanted)] == wanted]
            return {'found': found} if found else {'found': [], 'note': 'Not said in those words; list the words around the moment to find it.'}
        chosen = [word for word in words if (start is None or word['e'] > start) and (end is None or word['s'] < end)]
        return {'words': chosen[:400], **({'more': len(chosen) - 400} if len(chosen) > 400 else {})}

    @server.tool(annotations=CHANGES)
    def set_layer(project_id: int, layer_id: str, hidden: bool | None = None, locked: bool | None = None,
                  muted: bool | None = None, name: str | None = None) -> dict:
        """Hides or shows, locks or unlocks, mutes or unmutes, or renames a layer (ids and names from get_project; "main"
        is the main track). A hidden layer is left out of the preview and export; a locked one can't be edited in Kanaa.
        undo takes it back."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        main = next((layer for layer in after['layers'] if layer['kind'] == 'video'), None)
        layer = main if layer_id == 'main' else next((l for l in after['layers'] if l['id'] == layer_id or (l.get('name') and l.get('name') == layer_id)), None)
        if layer is None:
            raise ToolError(f'No layer {layer_id!r}: get_project lists them.')
        for key, value in (('hidden', hidden), ('locked', locked), ('muted', muted)):
            if value is not None:
                layer[key] = value
        if name is not None:
            layer['name'] = name.strip()[:80]
        save(project_id, before, after, f"Layer {layer.get('name') or layer['id']}")
        return {key: layer.get(key) for key in ('id', 'name', 'kind', 'hidden', 'locked', 'muted')}

    @server.tool(annotations=READ_ONLY)
    def contact_sheet(project_id: int, times: list[float] | None = None, count: int = 12) -> Image:
        """One picture of many moments, as they will export, each labelled with its time: for reviewing a whole video at
        a glance. `times` (timeline seconds, up to 16) or `count` moments spread evenly through it (default 12).
        Takes a second or two a moment."""
        from PIL import Image as Picture, ImageDraw
        timeline = timeline_of(project_id)
        length = max((item.get('start', 0) + length_of(item) for layer in timeline['layers'] for item in layer['items']), default=0)
        if length <= 0:
            raise ToolError('This project is empty.')
        if not times:
            count = max(1, min(16, count))
            times = [length * (index + 0.5) / count for index in range(count)]
        times = [t for t in times if 0 <= t < length][:16]
        if not times:
            raise ToolError('Choose moments inside the video.')
        tiles = []
        with tempfile.TemporaryDirectory() as folder:
            for index, at in enumerate(times):
                status = api.wait(api.post(f'/projects/{project_id}/look', {'start': at, 'end': min(length, at + 0.2)})['job_id'])
                target = Path(folder) / f'{index}.png'
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', status['path'], '-frames:v', '1', '-vf', 'scale=480:-2', str(target)], check=False)
                tile = Picture.open(target).convert('RGB') if target.is_file() else Picture.new('RGB', (480, 270))
                draw = ImageDraw.Draw(tile)
                label = f'{int(at // 60)}:{at % 60:04.1f}'
                draw.rectangle((0, 0, 9 * len(label) + 10, 20), fill=(0, 0, 0))
                draw.text((5, 4), label, fill=(255, 255, 255))
                tiles.append(tile)
        columns = 4 if len(tiles) > 6 else min(3, len(tiles))
        width, height = tiles[0].size
        rows = -(-len(tiles) // columns)
        sheet = Picture.new('RGB', (columns * width + (columns - 1) * 4, rows * height + (rows - 1) * 4), (40, 40, 40))
        for index, tile in enumerate(tiles):
            sheet.paste(tile.resize((width, height)), ((index % columns) * (width + 4), (index // columns) * (height + 4)))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'sheet.jpg'
            sheet.save(target, quality=82)
            return Image(data=target.read_bytes(), format='jpeg')

    @server.tool(annotations=CHANGES)
    def update_item(project_id: int, item_id: str, changes: dict) -> dict:
        """Changes settings of a clip or title. `changes` merges into the item as get_item shows it: nested objects merge
        key by key, null removes a setting. Examples: {"text": "Hello"}, {"transform": {"y": 0.3, "scale": 1.4}},
        {"start": 2.5, "length": 3}, {"name": "Opening shot"}, {"enabled": false}. Returns the item as saved."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer, item = find(after, item_id)
        index = layer['items'].index(item)
        layer['items'][index] = merge(item, changes)
        save(project_id, before, after, f'Changed {item_id}: {", ".join(changes)}')
        return layer['items'][index]

    @server.tool(annotations=CHANGES)
    def set_keyframes(project_id: int, item_id: str, property: Property, keyframes: list[dict]) -> dict:
        """Animates one property of a clip or title over its time: keyframes [{"t": seconds from the item's start,
        "v": value, "ease": "linear" | "easeOut" | "easeInOut"}], replacing that property's keyframes. An empty list
        stops animating it (it keeps its plain value). Values: x, y shares of the frame; scale; rotation, tilt_x, tilt_y
        degrees; opacity 0-1. Between keyframes Kanaa moves smoothly; before the first and after the last it holds."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer, item = find(after, item_id)
        length = length_of(item)
        keys = sorted(({'t': round(float(key['t']), 3), 'v': float(key['v']), 'ease': key.get('ease', 'easeInOut')} for key in keyframes), key=lambda key: key['t'])
        if any(not 0 <= key['t'] <= length + 1e-6 for key in keys):
            raise ToolError(f'Keyframe times run from 0 to the item\'s length, {length:.2f} s.')
        transform = item.setdefault('transform', {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1})
        frames = dict(transform.get('keyframes') or {})
        if keys:
            frames[property] = keys
        else:
            frames.pop(property, None)
        transform['keyframes'] = frames
        save(project_id, before, after, f'Keyframes for {property} of {item_id}')
        return {'id': item_id, 'property': property, 'keyframes': keys}

    @server.tool(annotations=CHANGES)
    def set_animation(project_id: int, item_id: str, enter: dict | None = None, exit: dict | None = None, clear: bool = False) -> dict:
        """How a clip or title comes in and goes out: {"preset": name, "duration": seconds 0.1-3}. Presets: fade,
        slide-up, slide-down, slide-left, slide-right, zoom, pop, blur, bounce; for titles also reveal, soft-edge, line,
        chromatic, prism, echo, pop-letters, gravity, split, expand, blur-sideways, blast, magic-form, magic-vanish, fly-through, rapid-zoom,
        particle-form, dust (letters gather out of gold dust, or blow away as it), shatter (letters break
        like glass, or come together out of the pieces), light-write (a point of light writes each letter along its own
        strokes, word by word as sung when the title has karaoke times; give it 1.2-2.5 s), molten-gold (liquid gold is
        poured into the letters and sets; the title stays gold), lightning (bolts strike the words alight and they stay
        charged), marigold, roses, jasmine (flowers fly in on the wind and the words stay made of them; as an exit they
        blow away), paint (a brush sweeps a stroke behind the words, or behind each word as it is sung; band_color is
        the paint's colour, 0.6-1.2 s), wood (words carved in a pale, slightly see-through board; each fills with paint
        as it is sung, in the title's word_colors in turn, up to 8; enter 0.6-2 s, exit 0.3 s), ink (written by hand along each letter's
        strokes, word by word as sung, the wet ink in band_color; as an exit, 0.9-1.4 s, the line blows away from its first
        word to its last as small petals); give the others 1.6-2.6 s and big words, flat titles only, rise-behind, push-through, ground-rise. clear=true removes both."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        _, item = find(after, item_id)
        if clear:
            item['enter'] = item['exit'] = None
        if enter is not None:
            item['enter'] = enter
        if exit is not None:
            item['exit'] = exit
        save(project_id, before, after, f'Animation of {item_id}')
        return {'id': item_id, 'enter': item.get('enter'), 'exit': item.get('exit')}

    @server.tool(annotations=CHANGES)
    def add_title(project_id: int, text: str, start: float, length: float = 3, subtitle: str | None = None,
                  x: float = 0.5, y: float = 0.5, size: int = 34, color: str = '#ffffff', style: Literal['outline', 'shadow', 'band'] = 'shadow') -> dict:
        """A new title on a text layer with room at that time (a new layer when none has): its words, when, where its middle goes (x, y
        shares of the frame), size (about 20-60 reads well), colour and style. Returns it, with its id."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        # The first text layer with room at that time, else a new one: titles on one layer may not overlap.
        fits = lambda layer: all(start + length <= item['start'] + 1e-6 or item['start'] + length_of(item) <= start + 1e-6 for item in layer['items'])
        layer = next((layer for layer in after['layers'] if layer['kind'] == 'text' and fits(layer)), None)
        if layer is None:
            layer = {'id': f'text-{uuid.uuid4().hex[:8]}', 'kind': 'text', 'items': []}
            after['layers'].append(layer)
        title = {'id': f'title-{uuid.uuid4().hex[:8]}', 'start': start, 'length': length, 'text': text, 'style': style, 'position': 'center',
                 'color': color, 'size': size, 'transform': {'x': x, 'y': y, 'scale': 1, 'opacity': 1}}
        if subtitle:
            title['subtitle'] = subtitle
        layer['items'].append(title)
        save(project_id, before, after, f'Added title {text!r}')
        return title

    @server.tool(annotations=CHANGES)
    def add_graphic(project_id: int, kind: Literal['arrow-straight', 'arrow-curved', 'circle', 'box', 'callout', 'spotlight', 'lower-third', 'count-up', 'chapter-card',
                                                 'bar-chart', 'line-chart', 'pie-chart', 'step-list', 'timeline-bar', 'icon', 'compare-divider', 'map', 'source', 'diagram', 'code', 'doodle', 'birds'],
                    start: float, length: float = 3, text: str | None = None, x: float = .5, y: float = .5, colour: str | None = None, settings: dict | None = None) -> dict:
        """An explainer graphic on the Graphics layer, made as the editor's Add graphic makes it (its animation, style and
        sample content), then `settings` changes any of its fields. x, y: what an arrow, highlight, callout, spotlight or
        icon points at (shares of the frame). `text`: the arrow/callout label, the lower third's name, the chapter title.
        settings by kind (all optional; style: clean, documentary, dark-band, bold-colour, also hand-drawn and neon for arrows):
          lower-third: role. count-up: count_from, count_to, label, prefix, suffix, indian_grouping, tamil_numerals.
          chapter-card: card_mode full|corner. bar-chart / line-chart / pie-chart: data [{label, value}] (bars <= 8, line
          points <= 12, slices <= 6, pie values > 0), chart_orientation horizontal|vertical, highlight_index, show_values,
          indian_grouping, donut. step-list: steps [2-8 lines], step_times [seconds from its start, increasing],
          highlight_current, step_bullets. timeline-bar: points [{date, label}] (2-8), timeline_vertical. icon: icon (pin,
          warning, tick, cross, question, star, heart, trend-up, trend-down), icon_badge. spotlight: dim, width, height.
          map: map_places [{name,lat,lon}] (1–8), map_region world|india|tamil-nadu, map_route, map_zoom. Uses installed Natural Earth outlines, never downloads.
          diagram (boxes and arrows that build step by step, for technical explanations): diagram_nodes [{id, label,
          sub, x, y (shares of the graphic's own area), w, h, shape box|round|cylinder|cloud|person|tile|brick|puzzle (brick: a toy building brick in its color, studs on top, that drops in and snaps onto the one below; stack bottom-up, listing lower bricks first; puzzle: a jigsaw piece, socket on the left and knob on the right, that slides in from the right; place pieces edge to edge (x apart by w) and they lock; a resolve 'wrong' piece is pushed down out of its slot, so a right piece can take the same place at a later step; tile: big icon above
          the words, for architecture), icon (snowflake, database, cloud, server, user, lock, key, table, warehouse,
          stream, task, pipe, stage, bucket, queue, api, function, container, ai, dashboard, laptop, file, network, sync,
          firewall, mobile, mail; agentic AI: agent, llm, tool, memory, vector-store, retrieval, mcp, guardrail, prompt,
          orchestrator, human-review, evaluation, embedding), logo (an official cloud icon id from find_cloud_icons, e.g.
          aws:lambda, azure:openai, gcp:bigquery, drawn in its own colours in the icon's place), badge, label_size, step 0-7, resolve wrong|right with resolve_step (the answer
          reveal: wrong boxes fade with a ✕ and resolve_note replaces sub, the right one turns green with a ✓)}] (1–12),
          diagram_edges [{source, target, label, step, flow (data moves along it), dashed, both, route straight|elbow}] (≤16),
          diagram_groups [{id, label, x, y, w, h, step, icon, logo, color, dashed}] (≤6; dashed boundaries such as an account,
          region or VPC, drawn behind the boxes), focus_dim 0.1-0.95 (dims what the current step does not touch),
          focus_release (one last step lights everything again),
          step_times [seconds from its start when each step begins] (else evenly over 70% of its length).
          code (SQL or other code typed in step by step, syntax coloured): code_lines [≤24 lines], code_language
          sql|python|bash|json|yaml|text, code_title (e.g. a file name), code_steps [lines shown after each step, increasing],
          code_result {columns ≤5, rows ≤6, highlight_rows} (a result table that slides in under the code as one more
          step), code_rows 3-24 (lines shown at once: longer code is drawn larger and scrolls to the step being explained; about
          8 to 10 keeps code readable on a phone), focus_dim and focus_release as for diagrams (earlier lines dim while new ones are typed), step_times as for diagrams.
          doodle (a small hand-drawn mark, written on and then alive; good beside someone who plays, laughs or has an idea):
          doodle (note, notes, pair, heart, hearts, love, sparkle, sparkles, burst, ring, strum, swirl, coil, drops, puff, idea,
          waves, shiver, swoosh, wow, what, boom, stitches, arrow), height (its size), line_width, colors (taken in turn), style
          hand-drawn|clean|neon. Keep marks off faces and few. birds: birds 1-6, bird bird|egret (a white kokku)|butterfly|bee, facing right|left, from_above (a shadow on the
          ground), colors, height (one bird's length); they fly across at y for `length` seconds.
          compare-divider (before / after): compare_clip (an overlay clip's id; it shows right of the line), split_from,
          split_to, split_delay, split_move, before_label, after_label; its start and length follow that clip.
        Numbers on screen must be real: only put figures you have a source for. Returns the item, with its id."""
        from kanaa_mcp.graphics import add_to_graphics, graphic_item
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        if kind == 'compare-divider':
            clip_id = (settings or {}).get('compare_clip')
            if not clip_id:
                raise ToolError('A before / after divider needs settings.compare_clip: the overlay clip it reveals (add_overlay makes one).')
            layer, clip = find(after, clip_id)
            if layer is next(each for each in after['layers'] if each['kind'] == 'video') or 'media_id' not in clip:
                raise ToolError('compare_clip must be a clip on a layer above the main track (add_overlay).')
            start, length = clip['start'], length_of(clip)
        fmt = after['format']
        try:
            item = graphic_item(kind, start, length, (x, y), fmt['height'] / fmt['width'], text, colour, settings)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        add_to_graphics(after, item)
        save(project_id, before, after, f'Added {kind}')
        return item

    @server.tool(annotations=READ_ONLY)
    def narration_estimate(script:str,voice:str,speed:float=1,pitch:float=0)->dict:
        """Review Google's estimated charge before calling narrate. No speech is generated."""
        return api.post('/voice/estimate',{'script':script,'voice':voice,'speed':speed,'pitch':pitch})

    @server.tool()
    def narration_spoken(script:str)->dict:
        """How the voice will say each line (free, no speech): capitalised words read as words, technical terms as
        engineers say them (SQL "sequel", ACCOUNTADMIN "account admin"), names with underscores in parts. Check this
        before narrate; fix a word with set_pronunciation."""
        return api.post('/voice/spoken',{'script':script})

    @server.tool(annotations=CHANGES)
    def set_pronunciation(term:str,say:str|None=None)->dict:
        """How the voice says `term` (exactly as written, e.g. "QAS" -> "query acceleration"), for every narration from
        now on; say=null goes back to the built-in way. Lines already voiced are voiced again only if regenerated."""
        return api.put('/voice/pronunciations',{'term':term,'say':say})

    @server.tool(annotations=CHANGES)
    def narrate(project_id:int,script:str,voice:str,start:float=0,speed:float=1,pitch:float=0,max_cost:float=0)->dict:
        """Add cached Google narration and timed captions. First call narration_estimate and obtain the owner's cost
        approval; max_cost is that approved USD amount. Default zero permits cached lines only. Never substitute voices."""
        before=timeline_of(project_id)
        params={'script':script,'voice':voice,'speed':speed,'pitch':pitch}
        price=api.post('/voice/estimate',params)
        if price['usd']>max_cost+1e-8:raise ToolError('Review narration_estimate and obtain approval for the Google charge, then pass max_cost.')
        result=api.post('/voice/generate',{**params,'quote':price['quote'],'max_cost':max_cost,'timeline':before,'start':start})
        save(project_id,before,result['timeline'],'Added narration')
        return {'lines':result['lines'],'estimated_usd':price['usd']}

    @server.tool(annotations=CHANGES)
    def add_overlay(project_id: int, media_id: int, start: float, source_in: float = 0, out: float | None = None, x: float = .5, y: float = .5,
                    scale: float = 1, name: str | None = None, before_after: bool = False) -> dict:
        """A video or photo on a layer above the main track at `start` (picture in picture, a presenter, a logo, the
        "after" of a comparison): source_in/out as in add_clips, x, y its middle and scale its size (1 fills the frame).
        before_after: the clip becomes the "after" of a before / after split over what is below it (a sliding divider
        with முன் / பின் labels; change it with update_item on the divider's graphic). Returns the clip (and divider)."""
        from kanaa_mcp.graphics import add_overlay as place, add_to_graphics, graphic_item, new_clip
        item = media(media_id)
        photo = item.get('media_type') != 'video'
        end = round(float(out if out is not None else source_in + 4 if photo else float(item.get('duration') or source_in + 4)), 3)
        if not photo and item.get('duration') and end > float(item['duration']) + 1e-3:
            raise ToolError(f"{item.get('filename')} is only {float(item['duration']):.2f} s long.")
        if end <= source_in:
            raise ToolError('out must be after source_in.')
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        clip = new_clip(item, start, source_in, end)
        clip['transform'].update(x=x, y=y, scale=scale)
        if name:
            clip['name'] = str(name)[:80]
        place(after, clip, 'Before / after' if before_after else 'Overlay')
        made: dict[str, Any] = {'clip': {'id': clip['id'], 'start': clip['start'], 'length': round(length_of(clip), 3)}}
        if before_after:
            fmt = after['format']
            divider = graphic_item('compare-divider', clip['start'], length_of(clip), (.5, .5), fmt['height'] / fmt['width'], settings={'compare_clip': clip['id']})
            add_to_graphics(after, divider)
            made['divider'] = divider['id']
        save(project_id, before, after, f"Added {item.get('filename')} as an overlay")
        return made

    @server.tool(annotations=CHANGES)
    def add_credits(project_id: int, title: str, roles: list[dict], rights: str = '',
                    kind: Literal['whole', 'opening', 'corner', 'ending', 'rolling', 'people', 'poster', 'sequence'] = 'whole', rolling: bool = False, drawings: bool = False,
                    picture: int | None = None, at: float | None = None, seconds: float = 6, style: Literal['gold', 'moon', 'ember'] = 'gold') -> dict:
        """Film-style credits, as the editor's Credits templates. roles: [{"label": "Lyrics", "name": "...", "picture": media id
        or none}], most important first; only names you were given. rights: e.g. "℗ 2026 Name".
        kind: whole replaces every older credit with the title over its makers at the opening, one corner credit and an ending (rolling: the
        names roll up), wherever the singing leaves room; opening, corner, ending and rolling place one of these; people
        (up to three round pictures over their names) and poster (one `picture` beside the names) go at `at` for `seconds`.
        sequence is a movie title sequence in place of the opening credits: the camera flies past the names in 3D through
        dust and light (`style`) to the title and out into the first scene; it needs 5 s or more before the first words.
        drawings: pictures become line drawings. `shown` says when each part shows, or none where there was no room."""
        from kanaa_mcp import film_credits
        given = [{'label': str(role.get('label') or '')[:40], 'name': str(role.get('name') or '').strip()[:160], 'picture': role.get('picture')} for role in roles]
        if not any(role['name'] for role in given):
            raise ToolError('Give at least one name.')
        if kind == 'people' and not any(role['picture'] for role in given):
            raise ToolError('People needs a picture (a media id) for at least one person.')
        if kind == 'poster' and picture is None:
            raise ToolError('Poster needs `picture`, a media id.')
        if kind in ('people', 'poster') and (at is None or at < 0 or not 2 <= seconds <= 60):
            raise ToolError('Say when with `at`, for 2 to 60 seconds.')
        whole = None
        if kind == 'poster':
            item = media(int(picture))
            whole = film_credits.cameo(api, int(picture), True, 'whole') if drawings else {'media_id': int(picture), 'width': item['width'], 'height': item['height']}
        before = timeline_of(project_id)
        if kind == 'sequence':
            try:
                after, plan = film_credits.sequence(api, copy.deepcopy(before), title, given, style)
            except ValueError as problem:
                raise ToolError(str(problem)) from problem
            save(project_id, before, after, 'Added a movie title sequence')
            return {'shown': {'opening': [plan['start'], plan['start'] + plan['length']]}, 'names_without_time': plan['left']}
        made = film_credits.dress(api, copy.deepcopy(before), title, given, rights, kind=kind, rolling=rolling, drawings=drawings, picture=whole, at=at, seconds=seconds, mark=uuid.uuid4().hex[:8])
        if made['timeline'] is None or (kind == 'whole' and not any((made['shown'] or {}).values())):
            raise ToolError('There is no moment free of singing long enough for these credits.')
        save(project_id, before, made['timeline'], 'Added film credits')
        return {'shown': made['shown']}

    @server.tool(annotations=CHANGES)
    def make_tall_version(project_id: int) -> dict:
        """A tall (9:16) version of a finished wide lyric video, as a new project; this one is not changed. Every shot
        keeps its people in the frame, the lyrics are larger and clear of faces, and the credits, lights, logo and
        whatever the person changed come along. Moving pictures made by an older Kanaa are made again, which can take
        minutes. Look at the new project afterwards; it is never exported. Returns its id, its name and what was done:
        `let_go` titles no longer follow somebody, `kept_whole` cards have bars, `graphics` keep their old places."""
        from kanaa_mcp import tall_version
        problem = tall_version.why_not(timeline_of(project_id))
        if problem:
            raise ToolError(problem)
        return tall_version.create(api, project_id)

    @server.tool(annotations=CHANGES)
    def virtual_background(project_id: int, clip_id: str, background_media_id: int) -> dict:
        """Puts the person in a main-track clip on a new background, as right-click > Virtual background does: the
        background takes the clip's place (same time, silent), the person moves to a layer just above, keyed out of their
        green or blue screen when the frame shows one, otherwise cut out by the AI (videos only), with the edge tightened
        and light-wrapped. Then match_colour, and look. Returns the person's new clip id and how they were keyed."""
        from kanaa_mcp.graphics import virtual_background as apply
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        _, person = find(after, clip_id)
        if 'media_id' not in person:
            raise ToolError('virtual_background is for a clip.')
        middle = float(person.get('in', 0)) + length_of(person) * float(person.get('speed', 1) or 1) / 2
        screen = api.get(f"/photos/{person['media_id']}/screen-colour?at={middle:.3f}").get('colour')
        if not screen and media(person['media_id']).get('media_type') != 'video':
            raise ToolError('This picture has no green or blue screen to remove. A video of someone works without one: Kanaa cuts them out.')
        try:
            front = apply(after, clip_id, media(background_media_id), screen)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        save(project_id, before, after, f'Virtual background for {clip_id}')
        return {'person': front['id'], 'background': clip_id, 'keyed': f'green/blue screen {screen}' if screen else 'AI cut-out'}

    @server.tool(annotations=CHANGES)
    def match_colour(project_id: int, clip_id: str, at: float | None = None, amount: float = .7) -> dict:
        """Measures a keyed or cut-out overlay clip against what is behind it (at timeline second `at`, default its middle)
        and sets its colour match: amount 0-1 of the way toward the background's colour and light. Also on the clip, with
        update_item: composite.choke (0-0.9, tightens the edge) and composite.wrap (0-1, light wrap). Takes a few seconds."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        _, clip = find(after, clip_id)
        if not clip.get('chroma') and clip.get('cutout') != 'remove':
            raise ToolError('Colour match is for a green-screen or cut-out clip on a layer above its background.')
        when = clip['start'] + length_of(clip) / 2 if at is None else at
        gain = api.post('/timeline/colour-match', {'timeline': before, 'clip_id': clip_id, 'at': when})['gain']
        clip['composite'] = {**{'choke': 0, 'wrap': 0}, **(clip.get('composite') or {}), 'match_gain': gain, 'match': max(0.0, min(1.0, amount))}
        save(project_id, before, after, f'Matched the colour of {clip_id}')
        return {'id': clip_id, 'gain': gain, 'match': clip['composite']['match']}

    @server.tool(annotations=CHANGES)
    def place_in_scene(project_id: int, title_id: str, x: float, y: float, at: float | None = None, surface: Surface | None = None,
                       people_in_front: bool = True) -> dict:
        """Puts a title on the surface at a spot of the video, as Kanaa's Place in scene does: (x, y) shares of the
        frame at time `at` (default the title's start). Kanaa reads the surface there (or uses `surface`: floor, wall,
        upright, sky), tilts the title to lie on it, centres the words on the spot, locks it to that surface as the camera
        moves, and (people_in_front) lets people pass in front. look afterwards: the lock is made when Kanaa first draws it."""
        from types import SimpleNamespace

        from app.services.timeline_schema import Timeline
        from app.services.title3d import clip_placement, source_seconds
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer, title = find(after, title_id)
        if 'text' not in title:
            raise ToolError('place_in_scene is for titles.')
        when = title['start'] if at is None else at
        main = next(layer for layer in after['layers'] if layer['kind'] == 'video')
        clip = next((item for item in main['items'] if item['start'] <= when < item['start'] + length_of(item)), None)
        if clip is None or media(clip['media_id']).get('media_type') != 'video':
            raise ToolError('Place in scene needs a video on the main layer at that time.')
        parsed = Timeline.model_validate(after)
        placed = next(item for item in parsed.layers[after['layers'].index(main)].items if item.id == clip['id'])
        facts = media(clip['media_id'])
        matrix = clip_placement(placed, SimpleNamespace(width=facts.get('width'), height=facts.get('height')), parsed.format, when - clip['start'])
        fx, fy = x * parsed.format.width, y * parsed.format.height
        sx, sy = (fx - matrix[0][2]) / matrix[0][0], (fy - matrix[1][2]) / matrix[1][1]
        if not (0 <= sx <= 1 and 0 <= sy <= 1):
            raise ToolError('That spot is outside the video picture (on the bars around it).')
        pose = api.post(f"/photos/{clip['media_id']}/surface", {'t': source_seconds(placed, when), 'x': sx, 'y': sy, 'kind': surface})
        transform = {**(title.get('transform') or {}), 'x': x, 'y': y, 'rotation': pose['turn'], 'tilt_x': pose['tilt_x'], 'tilt_y': pose['tilt_y']}
        transform.pop('keyframes', None)
        title.update(transform=transform, position='center', keep_clear=None,
                     pin={'clip_id': clip['id'], 'at': when, 'region': [sx, sy], 'surface': pose['kind']})
        if people_in_front and pose['kind'] != 'sky':
            index = after['layers'].index(layer)
            above = after['layers'][index + 1] if index + 1 < len(after['layers']) else None
            if not (above and above['kind'] == 'video' and above.get('name') in ('Person', 'Object', 'Land', 'In front')):
                copy_clip = {**copy.deepcopy(clip), 'id': f'clip-{uuid.uuid4().hex[:8]}', 'cutout': 'remove', 'cutout_pick': None, 'muted': True,
                             'enter': None, 'exit': None, 'transition_in': None, 'fade_in': 0, 'fade_out': 0}
                after['layers'].insert(index + 1, {'id': f'layer-{uuid.uuid4().hex[:8]}', 'kind': 'video', 'name': 'Person', 'items': [copy_clip]})
        save(project_id, before, after, f'Placed {title_id} in the scene ({pose["kind"]})')
        return {'id': title_id, 'surface': pose['kind'], 'read_from_picture': pose['found'], 'tilt_x': pose['tilt_x'], 'tilt_y': pose['tilt_y'], 'turn': pose['turn']}

    def relay(timeline: dict) -> None:
        """Main-track clips play one after another: each starts where the one before ends (transitions overlap the cut)."""
        main = next(layer for layer in timeline['layers'] if layer['kind'] == 'video')
        at = 0.0
        for clip in main['items']:
            clip['start'] = round(at, 3)
            at += length_of(clip)

    @server.tool(annotations=READ_ONLY)
    def list_media(kind: Literal['video', 'image'] | None = None, query: str = '', folder: str | None = None, limit: int = 100) -> list[dict]:
        """Videos and photos in Kanaa's media library, newest first: id, file name, type, length (s), size and folder.
        query matches file names; folder narrows to one of the library's folders."""
        params = {'limit': max(1, min(500, limit)), 'collection': 'imports'}
        if kind:
            params['media_type'] = kind
        if query:
            params['q'] = query
        if folder:
            params['folder'] = folder
        found = api.http.get('/photos', params=params)
        rows = api._check(found)['photos']
        keys = ('id', 'filename', 'media_type', 'duration', 'width', 'height', 'folder', 'recorded_at', 'created_at')
        return [{key: row.get(key) for key in keys if row.get(key) is not None} for row in rows]

    @server.tool(annotations=READ_ONLY)
    def look_at_media(media_id: int, times: list[float] | None = None, frames: int = 4) -> list[Image]:
        """Pictures from a video in the library (or the photo itself), 480 pixels wide, to see what it shows before
        using it: at `times` (seconds into the file), or `frames` (1-8) evenly spread."""
        item = media(media_id)
        path = item.get('absolute_path')
        if not path or not Path(path).is_file():
            raise ToolError('That file is not on this Mac any more.')
        if item.get('media_type') != 'video':
            times = [0.0]
        elif not times:
            duration = float(item.get('duration') or 1)
            count = max(1, min(8, frames))
            times = [duration * (index + 0.5) / count for index in range(count)]
        pictures = []
        with tempfile.TemporaryDirectory() as folder:
            for index, at in enumerate(times[:8]):
                target = Path(folder) / f'{index}.jpg'
                seek = ['-ss', f'{max(0.0, at):.3f}'] if item.get('media_type') == 'video' else []
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', *seek, '-i', path, '-frames:v', '1', '-vf', 'scale=480:-2', '-q:v', '5', str(target)], check=False)
                if target.is_file():
                    pictures.append(Image(data=target.read_bytes(), format='jpeg'))
        if not pictures:
            raise ToolError('Could not read pictures from that file.')
        return pictures

    @server.tool(annotations=READ_ONLY)
    def best_moments(items: list[dict]) -> list[dict]:
        """The best stretch of each video for a story, as Kanaa's Story templates pick them (steady, sharp, faces,
        movement): items [{"media_id": id, "length": seconds wanted}] in, each with "start" (seconds into the file, or
        null for a photo) out. Takes a while for long videos."""
        status = api.wait(api.post('/best-moments', {'items': items})['job_id'], timeout=1800)
        starts = status.get('starts') or status.get('result', {}).get('starts') or []
        return [{**item, 'start': start} for item, start in zip(items, starts)]

    @server.tool(annotations=CHANGES)
    def create_project(name: str, width: int = 1920, height: int = 1080, fps: int = 30) -> dict:
        """A new, empty edit project: 1920x1080 for YouTube, 1080x1920 for Reels and Shorts, 1080x1080 square. Returns its id."""
        anything = next(iter(list_media(limit=1)), None)
        if anything is None:
            raise ToolError('Kanaa has no media yet: import some videos or photos first.')
        project = api.post('/projects', {'name': name, 'kind': 'edit', 'media_id': anything['id'], 'media_ids': []})
        timeline = {'version': 2, 'format': {'width': width, 'height': height, 'fps': fps}, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': []}]}
        validate(timeline)
        api.put(f"/projects/{project['id']}/recipe", {'recipe': timeline})
        return {'id': project['id'], 'name': name, 'format': timeline['format']}

    @server.tool(annotations=CHANGES)
    def add_clips(project_id: int, clips: list[dict], at: int | None = None) -> list[dict]:
        """Adds videos or photos to the main track, in this order, after the last clip (or before position `at`).
        Each: {"media_id": id, "in": seconds into the file (default 0), "out": where it stops (default its end; for a
        photo, in + 4), "name": what it is for, "transition": {"kind": ..., "duration": 0.6} into this clip, and optionally
        "speed" (0.25-4; 0.5 plays it at half speed, twice as long), "muted": true, "adjust": {"brightness", "contrast",
        "saturation", "temperature", ...} (a grade, as set_adjust)}. Transition
        kinds: crossfade, cross-blur, dip, flash, wipe, slide, whip, zoom, cross-zoom, circle-open, circle-close, spin-in,
        spin-out, doorway, mosaic, puzzle-left, puzzle-right, ripple, swap, cube, page-curl-left, page-curl-right, shatter (the
        picture breaks like glass; give it 1.2-1.5 s), portal (a ring of sparks opens onto the next clip and the camera flies
        through it; 1.6-2 s, with "direction" left or right to open it to a side and "color" for its light, fire if none), dream (the picture sways in
        long soft waves and melts into the next, for a dream or a memory; 1.8-2 s).
        Returns
        the clips added, with ids and start times."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        main = next(layer for layer in after['layers'] if layer['kind'] == 'video')
        made = []
        for entry in clips:
            item = media(int(entry['media_id']))
            photo = item.get('media_type') != 'video'
            start_in = float(entry.get('in', 0))
            out = round(float(entry.get('out', start_in + 4 if photo else float(item.get('duration') or start_in + 4))), 3)
            if not photo and item.get('duration') and out > float(item['duration']) + 1e-3:
                raise ToolError(f"{item.get('filename')} is only {float(item['duration']):.2f} s long.")
            clip = {'id': f'clip-{uuid.uuid4().hex[:8]}', 'media_id': item['id'], 'start': 0, 'in': start_in, 'out': out, 'speed': 1, 'volume': 1, 'muted': False,
                    'fade_in': 0, 'fade_out': 0, 'transform': {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1, 'rotation': 0}, 'frame_locked': True}
            if entry.get('name'):
                clip['name'] = str(entry['name'])[:80]
            if entry.get('speed') is not None:
                clip['speed'] = float(entry['speed'])
            if entry.get('muted'):
                clip['muted'] = True
            if isinstance(entry.get('adjust'), dict):
                clip['adjust'] = dict(entry['adjust'])
            if entry.get('transition'):
                clip['transition_in'] = {'kind': entry['transition']['kind'], 'duration': float(entry['transition'].get('duration', 0.6))}
            made.append(clip)
        if not main['items'] and made:
            made[0].pop('transition_in', None)  # Nothing to come in from.
        position = len(main['items']) if at is None else max(0, min(at, len(main['items'])))
        main['items'][position:position] = made
        relay(after)
        save(project_id, before, after, f'Added {len(made)} clip(s)')
        return [{'id': clip['id'], 'name': clip.get('name') or media(clip['media_id']).get('filename'), 'start': clip['start'], 'length': round(length_of(clip), 3),
                 'transition_in': clip.get('transition_in')} for clip in made]

    @server.tool(annotations=CHANGES)
    def set_transition(project_id: int, clip_id: str, kind: str | None, duration: float = 0.6, direction: Literal['left', 'right', 'up', 'down'] | None = None, split_panels: Literal[2,3,4] = 2, split_direction: Literal['horizontal','vertical','diagonal'] = 'horizontal', split_style: Literal['clean','gap','shadow'] = 'clean', color: str | None = None) -> dict:
        """The transition into a main-track clip from the one before it (kinds as in add_clips), or none (kind null).
        direction is for wipe, slide and portal (left or right: the side it opens on; none is the middle). color (#rrggbb) is
        what a dip or flash passes through, or a portal's light. Split accepts split_panels (2–4), split_direction and split_style."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        _, clip = find(after, clip_id)
        clip['transition_in'] = None if kind is None else {'kind': kind, 'duration': duration, **({'direction': direction} if direction and (direction != 'left' or kind == 'portal') else {}), **({'color': color} if color else {})}
        if kind == 'split':clip['transition_in'].update(split_panels=split_panels,split_direction=split_direction,split_style=split_style)
        save(project_id, before, after, f'Transition into {clip_id}: {kind or "none"}')
        return {'id': clip_id, 'transition_in': clip['transition_in']}

    @server.tool(annotations=CHANGES)
    def remove_item(project_id: int, item_id: str) -> dict:
        """Takes a clip, title or sound out of the project (the main track closes up behind a clip). undo brings it back."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer, item = find(after, item_id)
        layer['items'].remove(item)
        if layer['kind'] == 'video' and layer is next(entry for entry in after['layers'] if entry['kind'] == 'video'):
            if layer['items']:
                layer['items'][0].pop('transition_in', None)
            relay(after)
        save(project_id, before, after, f'Removed {item_id}')
        return {'removed': item_id}

    @server.tool(annotations=READ_ONLY)
    def list_music(mood: str | None = None) -> list[dict]:
        """Tracks in the person's own music library (the Music app's folder), sorted into moods: id, name, artist,
        length (s) and mood. mood narrows the list (for example calm, happy, energetic, emotional, cinematic)."""
        tracks = api.get('/music-library')['tracks']
        return [{key: track.get(key) for key in ('id', 'name', 'artist', 'seconds', 'mood')} for track in tracks if not mood or track.get('mood') == mood]

    @server.tool(annotations=READ_ONLY)
    def find_cloud_icons(query: str, vendor: str | None = None) -> dict:
        """Official AWS, Google Cloud and Azure architecture icons on this Mac whose name matches `query` (for example
        "s3", "lambda", "bedrock", "openai", "bigquery", "vpc"), best first: id (use it as a diagram box's or group's
        `logo`), name and vendor. vendor narrows it to aws, gcp or azure. AWS group frames (region, VPC, account, cloud)
        are aws:group-…, with -dark versions for dark backgrounds. Show the product's name beside its icon."""
        from urllib.parse import urlencode
        return api.get('/cloud-icons?' + urlencode({k: v for k, v in {'q': query, 'vendor': vendor, 'limit': 20}.items() if v}))

    @server.tool(annotations=CHANGES)
    def add_music(project_id: int, track_id: str, start: float = 0, volume: float = 0.6, fade_in: float = 1.0, fade_out: float = 2.0,
                  duck: bool = True, until_end: bool = True) -> dict:
        """A track from list_music under the video, on its own sound layer: from `start` (s), at `volume` (0-2; 0.6
        sits under voices), fading in and out, ducking under people talking. until_end stops it where the video ends."""
        song = api.post(f'/music-library/{track_id}/use')
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        end = max([item.get('start', 0) + length_of(item) for layer in after['layers'] if layer['kind'] == 'video' for item in layer.get('items', [])] or [0])
        out = float(song['duration'])
        if until_end and end > start:
            out = min(out, end - start)
        if out <= 0:
            raise ToolError('Add clips first: the music would end before it starts.')
        sound = {'id': f'sound-{uuid.uuid4().hex[:8]}', 'asset_id': song['asset_id'], 'start': start, 'in': 0, 'out': round(out, 3), 'speed': 1,
                 'volume': volume, 'muted': False, 'fade_in': fade_in, 'fade_out': min(fade_out, out / 2), 'duck': duck, 'name': song['name'][:120],
                 'source_length': float(song['duration'])}
        after['layers'].append({'id': f'music-{uuid.uuid4().hex[:8]}', 'kind': 'audio', 'name': 'Music', 'volume': 1, 'items': [sound]})
        save(project_id, before, after, f'Added music {song["name"]!r}')
        return {'id': sound['id'], 'name': song['name'], 'start': start, 'length': sound['out']}

    @server.tool(annotations=READ_ONLY)
    def history(project_id: int) -> list[dict]:
        """The changes made through these tools to a project that undo can take back, newest last."""
        path = history_file(project_id)
        return [{'what': step['what'], 'at': step['at']} for step in (json.loads(path.read_text()) if path.is_file() else [])]

    @server.tool(annotations=CHANGES)
    def undo(project_id: int) -> dict:
        """Takes back the last change made through these tools to this project: the timeline goes back to how it was."""
        path = history_file(project_id)
        steps = json.loads(path.read_text()) if path.is_file() else []
        if not steps:
            raise ToolError('Nothing to undo from these tools for this project.')
        step = steps.pop()
        api.put(f'/projects/{project_id}/recipe', {'recipe': step['timeline']})
        path.write_text(json.dumps(steps))
        return {'undone': step['what'], 'left': len(steps)}

    # ---- Lyric videos: song, timed lyrics, AI scene pictures, then a finished, dynamic editor project. ----

    def look_up(job: dict, key: str):
        return job.get(key) if job.get(key) is not None else (job.get('result') or {}).get(key)

    MEDIA_SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp', '.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi'}  # As /api/media takes.

    @server.tool(annotations=CHANGES)
    def import_media(paths: list[str], folder: str | None = None) -> list[dict]:
        """Imports videos and pictures from this Mac into Kanaa's library, so add_clips and add_overlay can use them.
        Each path is a file, or a folder whose supported files (not its subfolders) are all imported. The files are
        copied; the originals are only read. `folder`: the library folder to put them in (made if new). Returns each one's
        media_id, kind, size and length; files Kanaa can't use are listed with the reason instead."""
        files: list[Path] = []
        for raw in paths[:200]:
            place = Path(raw).expanduser()
            if place.is_dir():
                files += sorted(item for item in place.iterdir() if item.is_file() and item.suffix.lower() in MEDIA_SUFFIXES)
            elif place.is_file():
                files.append(place)
            else:
                raise ToolError(f'There is no file or folder at {raw}.')
        if not files:
            raise ToolError('No videos or pictures there. Kanaa takes JPG, PNG, WebP, TIFF, MP4, MOV, M4V, WebM, MKV and AVI.')
        made: list[dict] = []
        for file in files[:200]:
            if file.suffix.lower() not in MEDIA_SUFFIXES:
                made.append({'path': str(file), 'skipped': f'{file.suffix or "no extension"} is not a video or picture Kanaa takes'})
                continue
            try:
                item = api.upload('/media', file)
            except ToolError as problem:
                made.append({'path': str(file), 'skipped': str(problem)})
                continue
            made.append({'media_id': item['id'], 'kind': item.get('media_type'), 'name': item.get('filename'), 'width': item.get('width'), 'height': item.get('height'),
                         'seconds': item.get('duration')})
        ids = [item['media_id'] for item in made if 'media_id' in item]
        if folder and ids:
            api.patch('/photos/folder', {'ids': ids, 'folder': folder})
            for item in made:
                if 'media_id' in item:
                    item['folder'] = folder
        return made

    @server.tool(annotations=CHANGES)
    def add_song(path: str) -> dict:
        """Adds a song (wav, mp3, m4a...) from this Mac to Kanaa for a lyric video. The file is copied; the original is
        only read. Returns its asset id and length in seconds."""
        file = Path(path).expanduser()
        if not file.is_file():
            raise ToolError(f'There is no file at {path}.')
        made = api.upload('/video-audio', file)
        return {'asset_id': made['asset_id'], 'seconds': made['duration'], 'name': file.stem}

    @server.tool(annotations=READ_ONLY)
    def read_lrc(path: str) -> list[dict]:
        """Timed lyric lines from an LRC file on this Mac: [{"start", "end", "text"}] in seconds. Stage directions in
        brackets ([Chorus], [Soft Rhodes...]) are left out; read them yourself for the song's style and singer."""
        from kanaa_mcp.lyrics import read_lrc as parse
        file = Path(path).expanduser()
        if not file.is_file():
            raise ToolError(f'There is no file at {path}.')
        return parse(file.read_text(encoding='utf-8', errors='replace'))

    @server.tool(annotations=CHANGES)
    def plan_lyric_scenes(name: str, cues: list[dict], count: int = 6, brief: str = '', canvas: Literal['landscape', 'portrait', 'square'] = 'landscape',
                          lyric_project_id: int | None = None) -> dict:
        """Splits the song into `count` scenes (1-8) by its lyrics, each with a picture prompt, in a lyric project (made
        if not given). `brief`: the look of the whole video, in English: style (K-pop MV, moonlit R&B...), colours, who
        sings (male, female, group) and the recurring people. Returns the lyric project, the plan id and each scene's
        id, start, end, lyrics and prompt. Rewrite the prompts to fit each scene's words before make_scene_pictures."""
        if lyric_project_id is None:
            lyric_project_id = api.post('/projects', {'name': name, 'kind': 'lyric', 'media_ids': []})['id']
        plan = api.post(f'/projects/{lyric_project_id}/image-scenes/plan', {'lyrics': '\n'.join(cue['text'] for cue in cues), 'cues': cues, 'count': max(1, min(8, count)),
                                                                          'style': 'cinematic', 'canvas': canvas, 'purpose': 'scenes', 'brief': brief[:1500]})
        return {'lyric_project_id': lyric_project_id, 'plan_id': plan['id'],
                'scenes': [{'id': scene['id'], 'start': scene['start'], 'end': scene['end'], 'lyrics': scene['lyric'], 'prompt': scene['prompt']} for scene in plan['scenes']]}

    @server.tool(annotations=CHANGES)
    def make_scene_pictures(lyric_project_id: int, plan_id: str, scenes: list[dict], quality: Literal['low', 'medium', 'high'] = 'medium') -> list[dict]:
        """Makes each planned scene's picture with Kanaa's image AI (this costs the AI provider credit, a picture each):
        scenes [{"id", "prompt"}]. Waits, then returns [{"id", "media_id", "start", "end"}]. look_at_media shows them.
        To change pictures that are already made, plan again and make the new plan's pictures."""
        job = api.post(f'/projects/{lyric_project_id}/image-scenes/generate', {'batch_id': plan_id, 'scenes': [{'id': s['id'], 'prompt': s['prompt']} for s in scenes], 'quality': quality})['job_id']
        api.wait(job, timeout=1800)
        batch = api.get(f'/projects/{lyric_project_id}/image-scenes')['batch']
        return [{'id': s['id'], 'media_id': s['media_id'], 'start': s['start'], 'end': s['end'], 'status': s['status'], 'error': s.get('error')} for s in batch['scenes']]

    def intro_for(logo_media_id: int, fmt: dict, tamil: str = 'வழங்கும்', english: str = 'PRESENTS') -> int:
        made = api.post('/brand-intro', {'logo_media_id': logo_media_id, 'width': fmt['width'], 'height': fmt['height'], 'tamil': tamil, 'english': english})
        return int(made['media_id'] if made.get('status') == 'ready' else look_up(api.wait(made['job_id']), 'media_id'))

    @server.tool(annotations=CHANGES)
    def make_brand_intro(project_id: int, logo_media_id: int, tamil: str = 'வழங்கும்', english: str = 'PRESENTS') -> dict:
        """Puts the animated brand intro at the very start of a project (5.5 s): a leaf falls among music notes and
        becomes the logo (a transparent picture in the library), with `tamil` and `english` lines beneath. Everything
        else moves 5.5 s later. An earlier brand intro is replaced. Undoable."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        media_id = intro_for(logo_media_id, after['format'], tamil, english)
        main = next(layer for layer in after['layers'] if layer['kind'] == 'video')
        old = next((clip for clip in main['items'] if clip['id'].startswith('brand-intro')), None)
        gap = 0.0 if old else 5.5
        if old:
            main['items'].remove(old)
        for layer in after['layers']:
            if layer is not main:
                for item in layer['items']:
                    item['start'] = round(item['start'] + gap, 3)
        main['items'].insert(0, {'id': f'brand-intro-{uuid.uuid4().hex[:6]}', 'name': 'Brand intro', 'media_id': media_id, 'start': 0, 'in': 0, 'out': 5.5, 'speed': 1, 'volume': 0,
                                 'muted': True, 'fade_in': 0, 'fade_out': 0, 'transform': {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1, 'rotation': 0}})
        relay(after)
        save(project_id, before, after, 'Added the brand intro')
        return {'media_id': media_id, 'seconds': 5.5, 'replaced': bool(old)}

    @server.tool(annotations=CHANGES)
    def build_lyric_video(name: str, song_asset_id: str, song_seconds: float, cues: list[dict], scenes: list[dict],
                          look: Literal['energetic', 'romantic', 'calm'] = 'romantic', lyric_motion: Literal['into_clear', 'plain', 'in_scene'] = 'into_clear', three_d: bool = False, lights: bool = True,
                          lyric_font: Literal['standard', 'elegant', 'modern', 'playful', 'handwritten'] = 'elegant', lyric_colour: str = '#ffffff', lyric_size: int = 50,
                          canvas: Literal['landscape', 'portrait', 'square'] = 'landscape', presents: str | None = None, song_by: str | None = None,
                          music: str | None = None, presented_by: str | None = None, footer: str | None = None, accent: str = '#e8b04a',
                          logo_media_id: int | None = None, brand_intro: bool = True, project_id: int | None = None, house_style: bool = False,
                          shots: bool = True, painted: bool = True, gentle: bool = True, karaoke: bool = False, night_sky: bool = True, lamp_glow: bool = True,
                          arranged_by: str | None = None, singers: str | None = None, song_details: bool = True, signature: str | None = None,
                          living: bool = True, credit_ending: Literal['still', 'rolling'] = 'still', credit_pictures: dict[str, int] | None = None, credit_drawings: bool = False) -> dict:
        """Builds a finished lyric video as an editor project, ready for the person to review (it is not exported):
        - scenes [{"media_id", "start"}]: pictures in order, each from `start` seconds of the song (the first from 0).
        - lyric_motion: into_clear (default): each line starts behind the person nearest the clear space and glides into
          it within 1.6 s, then nothing covers it; long lines split onto two. People are found with Apple Vision in each
          picture, and the pictures fill the frame and hold still so the space stays where it was measured.
          plain: lines simply fade in and out. in_scene: what stands up in a 3D picture covers the lyrics the whole time
          (the owner found this hides the words; use only if asked).
        - three_d: each picture becomes a 3D camera glide (push, pull, drift, sweep, crane and more, never the same twice in a row). Not with into_clear.
        - look: lyric entrances and light overlays. energetic (blast, prism, chromatic...; sun rays, flares), romantic
          (lines rising from behind the people, magic form...; fireflies, bokeh, lanterns), calm (soft reveals; dust, fog).
          Every line keeps solid 3D letters; each scene adds a slow pan or zoom.
        - Credits, film style: an 8 s opening (`presents`, "A SONG BY" `song_by`, then the title `name` with `footer`) and a
          closing card (LYRICS `song_by`, MUSIC `music`, PRESENTED BY `presented_by`, `footer`); `accent` colours the roles.
          Leave out what you do not know rather than guess.
        - logo_media_id: a picture with transparency, small in the bottom-right corner and large on the closing card.
        - brand_intro: open with the animated brand intro made from that logo (a leaf falls among music notes and
          becomes it, with வழங்கும் and PRESENTS); it replaces the `presents` card.
        - project_id: update that editor project instead of making a new one (do this when redoing a video).
        - house_style: finish in the owner's house style (two answering lyric layers gliding from the centre, particle
          entrances, a touch on each scene). Use with lyric_motion plain.
        - shots: a long scene becomes wide, medium and close shots of the same picture, cut on the beat (not with
          into_clear or three_d); painted: every other scene's middle shot painted (watercolour, pencil, oil, dream).
        - living: every picture shot becomes a living picture: a real camera move through the scene (people, things and
          background at their own distances) instead of a flat zoom, stronger in the chorus. About 15 s for each new picture
          and a few seconds a shot. Not with into_clear or three_d; it takes the place of night_sky and lamp_glow, whose
          flat lights would slide off a moving scene. A picture that can't be made keeps its zoom (`living` in the result).
        - gentle (into_clear): pictures breathe a little; karaoke: words light up gold as they are sung.
        - night_sky: stars twinkle in a night sky; lamp_glow: oil lamps and lanterns flicker. Both on this Mac.
        - signature: a saved signature's name (e.g. the lyricist's): the song opens with that title card.
        - song_details: film-style credits with `arranged_by`, `singers`: names over the opening, one corner credit, and an
          ending over the darkened scene (`credit_ending`). `credit_pictures` {"song_by": media id, ...} adds that person's
          round photo at the end (`credit_drawings` for line drawings). add_credits does the same to any project.
        After building: sync_lyrics checks the lyric times against the singing; picture_forms, velocity_edit,
        beat_pulse, set_cinematic_looks (video clips), set_finish and auto_duck take it further.
        Takes a few minutes the first time (3D pictures). Returns the project id; look at it, then the person exports."""
        from kanaa_mcp.lyric_builder import build_lyric_video as build
        return build(api, media, list_media, timeline_of, save, look_up, intro_for, name=name, song_asset_id=song_asset_id, song_seconds=song_seconds, cues=cues, scenes=scenes, look=look, lyric_motion=lyric_motion, three_d=three_d, lights=lights, lyric_font=lyric_font, lyric_colour=lyric_colour, lyric_size=lyric_size, canvas=canvas, presents=presents, song_by=song_by, music=music, presented_by=presented_by, footer=footer, accent=accent, logo_media_id=logo_media_id, brand_intro=brand_intro, project_id=project_id, house_style=house_style,
                     shots=shots, painted=painted, gentle=gentle, karaoke=karaoke, night_sky=night_sky, lamp_glow=lamp_glow, arranged_by=arranged_by, singers=singers, song_details=song_details, living=living, signature=signature,
                     credit_ending=credit_ending, credit_pictures=credit_pictures, credit_drawings=credit_drawings)

    @server.tool(annotations=CHANGES)
    def export(project_id: int) -> dict:
        """Exports the project as Kanaa does (full quality) and waits for it: returns where the video is. Can take minutes."""
        status = api.wait(api.post(f'/projects/{project_id}/export', timeline_of(project_id))['job_id'], timeout=3600)
        return {'media_id': status.get('output_photo_id'), 'file': media(status['output_photo_id']).get('absolute_path') if status.get('output_photo_id') else None}

    from kanaa_mcp import cinematic_tools
    cinematic_tools.register(server, api, media, timeline_of, save, find, look_up, list_media, READ_ONLY, CHANGES)
    cinematic_tools.register_fire(server, api, timeline_of, save, find, look_up, CHANGES)
    from kanaa_mcp import voice_tools
    voice_tools.register(server, api, timeline_of, save, CHANGES)
    from kanaa_mcp import camera_tools
    camera_tools.register(server, api, timeline_of, save, CHANGES)

    # For Kanaa itself (the lyric screen's Build video), the same helpers the build_lyric_video tool uses.
    server.lyric_helpers = (media, list_media, timeline_of, save, look_up, intro_for)  # type: ignore[attr-defined]
    return server


def main() -> None:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    # Kanaa's own rules come from the backend package beside this one.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    http = httpx.Client(base_url=os.getenv('KANAA_API_URL', DEFAULT_API_URL), timeout=120)
    build_server(KanaaApi(http)).run('stdio')
