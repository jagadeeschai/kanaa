"""Finishing touches on a lyric video's words: karaoke word times, gentle keep-alive waves for words that stay up. Used by the lyric builder."""
from __future__ import annotations

import unicodedata

def karaoke_words(text: str, length: float) -> list[float]:
    """When each word of a line starts, from the line's own timing: as karaokeWords in model.ts."""
    words = text.split()
    if not words:
        return []
    sung = max(length * 0.6, min(length * 0.85, length - 0.4))
    weights = [max(1, sum(1 for c in word if unicodedata.category(c)[0] in 'LMN')) for word in words]
    total, at, out = sum(weights), 0.0, []
    for weight in weights:
        out.append(round(at, 3)); at += sung * weight / total
    return out


def sung_words(line: dict, cue: dict | None, song: dict | None) -> list[float] | None:
    """When each word was heard, in the title's own seconds (it may start before or after the line is sung)."""
    heard = (cue or {}).get('words') or []
    if not song or len(heard) != len(line['text'].split()):
        return None
    shift = song['start'] - song.get('in', 0) + cue['start'] - line['start']
    out: list[float] = []
    for at in heard:
        out.append(round(max(out[-1] if out else 0.0, min(line['length'], at + shift)), 3))
    return out


def karaoke(timeline: dict, colour: str = '#ffd54a', cues: list[dict] | None = None) -> None:
    """Every lyric line lights its words as they are sung: when they were heard (a cue's `words`), else worked out
    from the line's length."""
    song = next((item for layer in timeline['layers'] if layer['kind'] == 'audio' for item in layer['items']), None)
    by_line = {f'lyric-line-{n + 1}': cue for n, cue in enumerate(cues or [])}
    for layer in timeline['layers']:
        for line in layer['items'] if layer['kind'] == 'text' else []:
            if line['id'].startswith('lyric-line'):
                line['karaoke'] = {'color': colour, 'words': sung_words(line, by_line.get(line['id']), song) or karaoke_words(line['text'], line['length'])}


def wave(length: float, a: float, b: float, period: float) -> list[dict]:
    """Back and forth between a and b every `period` seconds, eased (as titleMoves.ts wave)."""
    keys, at, step = [], 0.0, 0
    while at <= length + 1e-6:
        keys.append({'t': round(min(at, length), 4), 'v': round(b if step % 2 else a, 4), 'ease': 'easeInOut'})
        at += period / 2; step += 1
    return keys
