"""An MCP tool to lay a recorded or generated voice-over (a wav, mp3 or m4a on this Mac) on the timeline, for agents
that make the narration themselves (Kanaa Studio's Gemini voice). Like every tool, the change goes through save(), so it
is checked against Kanaa's timeline rules and `undo` takes it back."""
from __future__ import annotations

import copy
import uuid
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError


def register(server, api, timeline_of, save, CHANGES) -> None:

    @server.tool(annotations=CHANGES)
    def add_voice(project_id: int, path: str, start: float = 0, name: str = 'Voice', volume: float = 1.0) -> dict:
        """A voice-over from this Mac on the project's Voice sound layer (made if new) at `start` seconds, at `volume`
        (0-2). Music set to duck dips under it. The file is copied; the original is only read. Returns its id and length."""
        file = Path(path).expanduser()
        if not file.is_file():
            raise ToolError(f'There is no file at {path}.')
        if start < 0 or not 0 <= volume <= 2:
            raise ToolError('start must be 0 or more, volume 0 to 2.')
        made = api.upload('/video-audio', file)
        length = float(made['duration'])
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer = next((l for l in after['layers'] if l['kind'] == 'audio' and l.get('name') == 'Voice'), None)
        if layer is None:
            layer = {'id': f'voice-{uuid.uuid4().hex[:8]}', 'kind': 'audio', 'name': 'Voice', 'volume': 1, 'items': []}
            after['layers'].append(layer)
        sound = {'id': f'sound-{uuid.uuid4().hex[:8]}', 'asset_id': made['asset_id'], 'start': round(start, 3), 'in': 0, 'out': round(length, 3),
                 'speed': 1, 'volume': volume, 'muted': False, 'fade_in': 0, 'fade_out': 0, 'duck': False, 'name': name[:120], 'source_length': length}
        layer['items'].append(sound)
        save(project_id, before, after, f'Added voice {name[:40]!r}')
        return {'id': sound['id'], 'start': sound['start'], 'length': round(length, 3)}
