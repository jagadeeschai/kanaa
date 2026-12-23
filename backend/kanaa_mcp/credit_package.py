"""Credits the way music labels present a lyric video (advice from a music producer and a label, Nov 2026):

- an opening card over the intro, gone before the singing: the song in Tamil (gold) and English (small spaced capitals),
  then each role, Tamil label over the name;
- a slow ticker along the bottom, on one line, three times (after the opening, at the instrumental break, in the last chorus), never
  on the lyrics;
- an end card in the left part of the frame, keeping the right side and bottom free for YouTube's end-screen buttons.

No boxes behind text (soft shadows only), one font family, gold for the title alone, off-white for the rest, gentle
fades. A person can be credited with a small line portrait (portrait_sketch.py) beside their name."""
from __future__ import annotations

FONT = {'font': 'Gill Sans', 'tamil_font': 'Arima'}
GOLD, WHITE, SOFT = '#f2c46d', '#f5efe6', '#d9cfbf'
LAYERS = ('credits-opening', 'credits-ticker', 'credits-end')
PORTRAIT_LAYER = 'credits-portraits'
fade = lambda seconds: {'preset': 'fade', 'duration': seconds}
MIN_CARD = 2.5  # Seconds a credit card needs to be read; with less room (singing from the first second), it is left out.


def _text(id_: str, start: float, length: float, text: str, y: float, size: int, color: str = WHITE, x: float = 0.5, subtitle: str | None = None, extra: dict | None = None) -> dict:
    item = {'id': id_, 'start': round(start, 3), 'length': round(length, 3), 'text': text, 'style': 'shadow', 'position': 'center', 'align': 'center', 'color': color,
            'size': size, **FONT, 'enter': fade(0.6), 'exit': fade(0.6), 'transform': {'x': x, 'y': y, 'scale': 1, 'opacity': 1, 'rotation': 0}}
    if subtitle:
        item.update(subtitle=subtitle, subtitle_size=max(10, round(size * 0.5)), subtitle_color=SOFT, subtitle_above=True, subtitle_spacing=0)
    return {**item, **(extra or {})}


TICKER_SPEED = 0.1  # Frame widths a second: slow enough to read Tamil.
TICKER_GAP = 0.07
TICKER_Y = 0.94
END_STEP = 0.12  # Between the end card's names: room for the small label over each.
LETTER = 0.0175  # About the widest a letter (a code point) of the ticker is at size 20, as a share of a landscape frame.


def _pieces(ticker: str, aspect: float = 16 / 9) -> list[tuple[str, float, int]]:
    """The ticker's parts (between its dots), each with its width and size. A title wider than the frame wraps onto more
    lines, down over the bottom edge, so each part crosses by itself, following the one before."""
    letter = LETTER * (16 / 9) / aspect
    found = []
    waiting = [part.strip() for part in ticker.split('•') if part.strip()]
    while waiting:
        words = waiting.pop(0)
        size = min(20, int(20 * 0.8 / (len(words) * letter)))
        if size < 14 and ' ' in words:  # A tall frame: a long name crosses in two parts rather than tiny.
            half = min((n for n, mark in enumerate(words) if mark == ' '), key=lambda n: abs(n - len(words) / 2))
            waiting[:0] = [words[:half].strip(), words[half:].strip()]
            continue
        size = max(8, size)
        found.append((words, round(min(0.85, len(words) * letter * size / 20), 4), size))
    return found


def _logo(timeline: dict, name: str) -> dict | None:
    return next((item for layer in timeline['layers'] if layer['kind'] == 'video' for item in layer['items'] if item['id'] == name), None)


def _logo_clear(timeline: dict, times: list[float], run: float) -> None:
    """The corner logo rises a little while the ticker passes under it."""
    logo = _logo(timeline, 'brand-logo')
    if not logo or not times or logo['transform'].get('keyframes'):
        return
    rest = logo['transform']['y']
    length = logo['out'] - logo['in']
    keys = [{'t': 0, 'v': rest, 'ease': 'easeInOut'}]
    for at in times:
        begin = at - logo['start']
        for t, v in ((begin - 0.8, rest), (begin, rest - 0.07), (begin + run, rest - 0.07), (begin + run + 0.8, rest)):
            if keys[-1]['t'] < t < length:
                keys.append({'t': round(t, 3), 'v': round(v, 4), 'ease': 'easeInOut'})
    logo['transform']['keyframes'] = {'y': keys}


def _sung(timeline: dict) -> list[dict]:
    """Every lyric on screen: all items on the lyric layers, including lines a person added or split by hand (their ids
    are the editor's own, not lyric-line-...)."""
    lyric_layers = [layer for layer in timeline['layers'] if layer['kind'] == 'text' and (layer.get('id') in ('lyric-titles', 'lyrics-answer')
                    or any(item['id'].startswith('lyric-line') for item in layer['items']))]
    return sorted((item for layer in lyric_layers for item in layer['items'] if not item['id'].startswith(('credit', 'house-', 'closing-', 'opening-'))), key=lambda item: item['start'])


def add(timeline: dict, title: str, english: str, roles: list[tuple[str, str, str]], ticker: str, rights: str | None = None,
        portrait: tuple[int, int] | None = None, opening: tuple[float, float] | None = None) -> dict:
    """roles: (Tamil label, English label, name), most important first. portrait: (media id, index of the role it goes
    beside). opening: when the opening card shows; by default the intro before the first sung line. Returns when each
    part shows."""
    sung = _sung(timeline)
    if not sung:
        return {}
    for layer in [layer for layer in timeline['layers'] if (layer.get('id') or '').startswith(LAYERS + (PORTRAIT_LAYER,))]:
        timeline['layers'].remove(layer)
    end = max(item['start'] + item.get('length', (item.get('out', 0) - item.get('in', 0))) for layer in timeline['layers'] for item in layer['items'])
    first, last = sung[0]['start'], sung[-1]['start'] + sung[-1]['length']
    # The intro, between the brand intro and the song's title card (or the first sung line).
    intro = max((clip['start'] + (clip['out'] - clip['in']) / clip.get('speed', 1) for clip in timeline['layers'][0]['items'] if clip['id'].startswith('brand-intro')), default=0.0)
    title_card = min((item['start'] for layer in timeline['layers'] if layer['kind'] == 'text' for item in layer['items'] if item['id'] == 'house-title'), default=first)
    finish = min(first, title_card) - 0.8
    start, finish = opening or (max(intro + 0.8, finish - 7.0), finish)
    pictures = []
    room = finish - start >= MIN_CARD
    # Opening card: centred, a gentle column.
    card = [_text('credit-open-title', start, finish - start, title, 0.34, 64, GOLD),
            _text('credit-open-english', start + 0.15, finish - start - 0.15, english.upper(), 0.43, 18, SOFT, extra={'spacing': 6})]
    shown = roles[:3]
    for n, (tamil, english_role, name) in enumerate(shown):
        card.append(_text(f'credit-open-{n + 1}', start + 0.3 + 0.15 * n, finish - start - 0.3 - 0.15 * n, name, 0.55 + 0.1 * n, 22, WHITE, subtitle=f'{tamil} · {english_role.upper()}'))
    if not room:
        card = []
    if room and portrait and portrait[1] < len(shown):
        pictures.append((portrait[0], start + 0.3, finish - start - 0.3, 0.5 - 0.2, 0.55 + 0.1 * portrait[1] - 0.012))
    # Ticker: after the opening, at the longest break between lines, and in the last stretch of singing.
    gaps = sorted(((b['start'] - (a['start'] + a['length']), b['start']) for a, b in zip(sung, sung[1:])), reverse=True)
    times = [first + 8.0]
    if gaps and gaps[0][0] > 6:
        times.append(gaps[0][1] + 2.0)
    times.append(max(first, last - 30.0))
    fmt = timeline.get('format') or {'width': 16, 'height': 9}
    pieces = _pieces(ticker, fmt['width'] / fmt['height'])
    run = round((1 + sum(width for _, width, _ in pieces) + TICKER_GAP * (len(pieces) - 1)) / TICKER_SPEED, 2)
    times = [at for n, at in enumerate(sorted(times)) if at + run < end and all(abs(at - other) > run + 5 for other in sorted(times)[:n])]
    crawls = []
    wait = 0.0
    for part, (words, width, size) in enumerate(pieces):
        across = (1 + width) / TICKER_SPEED  # From just off the right edge to just off the left.
        crawls.append([_text(f'credit-ticker-{n + 1}' + (f'-{part + 1}' if part else ''), at + wait, across, words, TICKER_Y, size, WHITE, extra={'enter': fade(0.5), 'exit': fade(0.5),
                       'transform': {'x': 0.5, 'y': TICKER_Y, 'scale': 1, 'opacity': 1, 'rotation': 0,
                                     'keyframes': {'x': [{'t': 0, 'v': round(1 + width / 2, 4), 'ease': 'linear'}, {'t': round(across, 3), 'v': round(-width / 2, 4), 'ease': 'linear'}]}}})
                       for n, at in enumerate(times)])
        wait += (width + TICKER_GAP) / TICKER_SPEED
    _logo_clear(timeline, times, run)
    # End card: the last part, after the singing, in the left 40% of the frame.
    begin = max(last + 0.5, end - 18.0)
    closing = [_text('credit-end-title', begin, end - begin, title, 0.24, 30, GOLD, x=0.24)]
    for n, (tamil, english_role, name) in enumerate(roles[:4]):
        closing.append(_text(f'credit-end-{n + 1}', begin + 0.2 + 0.12 * n, end - begin - 0.2 - 0.12 * n, name, 0.37 + END_STEP * n, 20, WHITE, x=0.24,
                             subtitle=f'{tamil} · {english_role.upper()}'))
    if rights:
        closing.append(_text('credit-end-rights', begin + 0.8, end - begin - 0.8, '℗', 0.8 if len(roles) < 4 else 0.87, 20, SOFT, x=0.24, extra={'subtitle': rights.removeprefix('℗').strip(), 'subtitle_size': 10, 'subtitle_color': SOFT, 'subtitle_above': False}))
    if end - begin < MIN_CARD:
        closing = []
    if closing and portrait and portrait[1] < 4:
        pictures.append((portrait[0], begin + 0.2, end - begin - 0.2, 0.24 - 0.16, 0.37 + END_STEP * portrait[1] - 0.01))
    # Lines shown together each need their own layer: a layer holds one item at a time.
    timeline['layers'] += [{'id': f'credits-opening-{n + 1}', 'kind': 'text', 'name': f'Opening credits {n + 1}', 'items': [item]} for n, item in enumerate(card)]
    timeline['layers'] += [{'id': 'credits-ticker' + (f'-{part + 1}' if part else ''), 'kind': 'text', 'name': 'Ticker' + (f' {part + 1}' if part else ''), 'items': items}
                           for part, items in enumerate(crawls)]
    logo = _logo(timeline, 'closing-logo')
    if closing and logo:  # Over the end card's title, in its column.
        logo['transform'].update(x=0.24, y=0.12, scale=round(logo['transform'].get('scale', 0.26) * 0.65, 4))
    timeline['layers'] += [{'id': f'credits-end-{n + 1}', 'kind': 'text', 'name': f'End credits {n + 1}', 'items': [item]} for n, item in enumerate(closing)]
    if pictures:
        clips = [{'id': f'credit-portrait-{n + 1}', 'media_id': media, 'start': round(at, 3), 'in': 0, 'out': round(length, 3), 'speed': 1, 'volume': 0, 'muted': True,
                  'fade_in': 0.6, 'fade_out': 0.6, 'adjust': {'rotation': 0, 'flip_horizontal': False, 'flip_vertical': False, 'brightness': 1, 'contrast': 1, 'saturation': 1},
                  'transform': {'x': x, 'y': y, 'scale': 0.08, 'opacity': 1, 'rotation': 0}} for n, (media, at, length, x, y) in enumerate(pictures)]
        top = max(index for index, layer in enumerate(timeline['layers']) if layer['kind'] == 'video') + 1
        timeline['layers'].insert(top, {'id': PORTRAIT_LAYER, 'kind': 'video', 'name': 'Credit portraits', 'items': clips})
    return {'opening': (round(start, 2), round(finish, 2)), 'ticker': [round(at, 2) for at in times], 'end': (round(begin, 2), round(end, 2))}
