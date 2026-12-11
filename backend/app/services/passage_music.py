"""The local agent's read-only proposal for a selected passage. The editor owns Apply and Undo."""
from pydantic import Field
from app.services.timeline_schema import MusicDip, Strict, Timeline


class PassageRequest(Strict):
    timeline: Timeline
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    sound_ids: list[str] = Field(min_length=1, max_length=2000)


def propose(request: PassageRequest) -> dict:
    if request.end <= request.start:
        raise ValueError('Select a spoken passage first.')
    wanted = set(request.sound_ids)
    found = set()
    changes = {}
    for layer in request.timeline.layers:
        if layer.kind != 'audio' or layer.locked or layer.muted or layer.hidden or layer.volume == 0:
            continue
        for sound in layer.items:
            if sound.id not in wanted or sound.muted or sound.volume == 0:
                continue
            lo = max(request.start, sound.start)
            hi = min(request.end, sound.start + sound.length)
            if hi <= lo:
                continue
            found.add(sound.id)
            span = MusicDip(start=max(sound.in_, sound.in_ + (lo - sound.start) * sound.speed),
                            end=min(sound.out, sound.in_ + (hi - sound.start) * sound.speed))
            merged = []
            for dip in sorted([*sound.music_dips, span], key=lambda d: d.start):
                if merged and dip.start <= merged[-1].end:
                    merged[-1] = MusicDip(start=merged[-1].start, end=max(merged[-1].end, dip.end))
                else:
                    merged.append(dip)
            if len(merged) > 256:
                raise ValueError('This music clip has reached its passage limit.')
            if merged != sound.music_dips:
                changes[sound.id] = [dip.model_dump() for dip in merged]
    if wanted != found:
        raise ValueError('Choose audible, unlocked music that overlaps this passage.')
    if not changes:
        raise ValueError('The music is already lowered throughout this passage.')
    return {'dips': changes}
