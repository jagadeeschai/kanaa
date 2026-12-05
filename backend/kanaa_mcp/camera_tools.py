"""MCP tools for the camera (camera.py): one move over the whole video, each layer at a depth so near layers move more
than far ones (parallax), and pictures away from the focus going soft. Like every tool, the change goes through save(),
so it is checked against Kanaa's timeline rules and `undo` takes it back."""
from __future__ import annotations

import copy

from mcp.server.mcpserver.exceptions import ToolError

from app.services import camera
from app.services.timeline_schema import Timeline


def register(server, api, timeline_of, save, CHANGES) -> None:

    @server.tool(annotations=CHANGES)
    def set_camera(project_id: int, move: str = 'drift', depth_blur: float = 0.0, keyframes: dict | None = None) -> dict:
        """A camera over the whole video. move: push (a slow push in), left or right (a drift), drift (back and forth,
        turning at each main-track cut), off; or custom with `keyframes` ({x, y, zoom, focus: [{t, v, ease}]}, t in
        timeline seconds; x and y -0.3 to 0.3, zoom 1 to 2, focus a depth). depth_blur 0-1 softens picture layers away
        from the focus (depth 1). Set layer depths with set_layer_depth."""
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        if move == 'custom':
            after['camera'] = {'move': 'custom', 'depth_blur': depth_blur, 'keyframes': keyframes or {}}
        else:
            length = Timeline.model_validate(before).duration
            main = next((layer for layer in before['layers'] if layer['kind'] == 'video'), None)
            cuts = [item['start'] for item in (main or {}).get('items', [])[1:]]
            try:
                after['camera'] = camera.preset(move, length, cuts, depth_blur)
            except ValueError as error:
                raise ToolError(str(error)) from error
        save(project_id, before, after, f'Camera: {move}')
        return {'camera': after['camera']}

    @server.tool(annotations=CHANGES)
    def set_layer_depth(project_id: int, layer_id: str, depth: str | float = 'back') -> dict:
        """How far back a picture or text layer sits from the camera (layer_id "main" is the main track): near (0.6), main (1), back (2), far (4), or a number
        0.25-10. Further layers move less with the camera, and soften with depth_blur."""
        value = camera.DEPTHS.get(depth) if isinstance(depth, str) else float(depth)
        if value is None:
            raise ToolError('depth is near, main, back, far or a number.')
        before = timeline_of(project_id)
        after = copy.deepcopy(before)
        layer = next((layer for layer in after['layers'] if layer['id'] == layer_id), None)
        if layer is None and layer_id == 'main':  # The main track, whatever its id.
            layer = next((layer for layer in after['layers'] if layer['kind'] == 'video'), None)
        if layer is None or layer['kind'] not in ('video', 'text'):
            raise ToolError('Choose a picture or text layer.')
        layer['depth'] = value
        save(project_id, before, after, f'Depth of {layer.get("name") or layer_id}')
        return {'layer': layer_id, 'depth': value}


    @server.tool(annotations=CHANGES)
    def light_explainer(project_id: int, colour: str = '#3aa3c9', strength: float = 0.55, off: bool = False) -> dict:
        """Lights a talk-over-graphics video like a modern documentary: a vignette, soft glow and grain over it all (never
        weaker than set), and a soft backlight in `colour` behind each big graphic (step lists, diagrams, code, charts,
        chapter cards), breathing gently while it stays. Again replaces the backlights; off=true removes them."""
        from app.services.lighting import light
        before = timeline_of(project_id)
        after = light(before, colour, strength, off)
        save(project_id, before, after, 'Lights off' if off else 'Lit the explainer')
        return {'backlights': sum(len(layer['items']) for layer in after['layers'] if layer['id'].startswith('backlights')), 'finish': after.get('finish')}

    @server.tool(annotations=CHANGES)
    def reveal_sounds(project_id: int, off: bool = False) -> dict:
        """Places a soft pop as each step of a step list, each box of a diagram and each line of a code graphic appears,
        on its own 'Reveal sounds' layer (ordinary clips: move, turn down or delete them). Again places them afresh;
        off=true removes them. Steps that appear with their graphic are skipped when the documentary whoosh is on."""
        from app.services.reveal_sounds import PREFIX, place
        before = timeline_of(project_id)
        after = place(before, off)
        save(project_id, before, after, 'Reveal sounds off' if off else 'Added reveal sounds')
        return {'pops': sum(len(layer['items']) for layer in after['layers'] if layer['id'].startswith(PREFIX))}
