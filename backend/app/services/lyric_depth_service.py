"""Cinematic depth for the lyrics of a video (lyric_depth.py), with the people found and cut out on this Mac."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from app.core.config import settings
from app.services import cutout_service, lyric_depth
from app.services.job_service import JobCancelled


def ink_of(line: dict, fmt: dict, size: tuple[int, int]) -> np.ndarray | None:
    from app.services import ass_masks
    from app.services.timeline_schema import Format, Text
    from app.services.timeline_service import title_masks
    plain = {key: part for key, part in line.items() if key not in ('fill', 'knockout', 'karaoke', 'transform', 'enter', 'exit', 'lyric_depth')}
    found = title_masks(Text.model_validate(plain), Format.model_validate(fmt))
    if not found:
        return None
    return cv2.resize(ass_masks.compose(found, (fmt['width'], fmt['height']))[..., 3], size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def make(timeline: dict, ids: list[str], facts_of: Callable, row_of: Callable[[int], dict], on_progress: Callable[..., None], should_cancel: Callable[[], bool]) -> list[dict]:
    from app.services.face_service import MODEL_NAME
    from app.services.focus_service import cached_people
    faces = (settings.model_cache_dir / 'face' / MODEL_NAME).is_file()  # Never downloaded for this.
    known: dict[int, object] = {}
    readers: OrderedDict[int, cv2.VideoCapture | None] = OrderedDict()

    def facts(media_id: int):
        if media_id not in known:
            known[media_id] = facts_of(media_id)
        return known[media_id]

    def people_in(media_id: int, at: float) -> dict | None:
        if should_cancel():
            raise JobCancelled()
        try:
            row = row_of(media_id)
            path = Path(row['absolute_path'])
            still = row['media_type'] == 'image'
            return cached_people(str(path), row['media_type'], int(row['width'] or 1920), int(row['height'] or 1080), 0.0 if still else round(max(0.0, at), 2), path.stat().st_mtime, faces)
        except JobCancelled:
            raise
        except Exception:  # noqa: BLE001 - A picture that can't be looked through only means its lines come from the front.
            return None

    def cover_at(clip: dict, at: float) -> np.ndarray | None:
        if should_cancel():
            raise JobCancelled()
        media_id = int(clip['media_id'])
        if media_id not in readers:
            readers[media_id] = None
            try:
                of = facts(media_id)
                if of.media_type == 'video':
                    # The see-through preview copy too, so the video plays at once when this lands.
                    cutout_service.prepare(of, 'remove', lambda _: None, should_cancel)
                    readers[media_id] = cv2.VideoCapture(str(cutout_service.files(of.path)[cutout_service.MASK]))
            except JobCancelled:
                raise
            except Exception:  # noqa: BLE001
                return None
        reader = readers[media_id]
        if reader is None:
            return None
        last = max(0, int(reader.get(cv2.CAP_PROP_FRAME_COUNT)) - 1)
        reader.set(cv2.CAP_PROP_POS_FRAMES, min(last, max(0, round(at * (reader.get(cv2.CAP_PROP_FPS) or 30)))))
        ok, frame = reader.read()
        return frame[..., 0].astype(np.float32) / 255 if ok else None

    def heard(phase: str, percent: int) -> None:
        if should_cancel():
            raise JobCancelled()
        on_progress(phase=phase, progress=percent)

    try:
        return lyric_depth.plan(timeline, ids, people_in, cover_at, ink_of, heard=heard)
    finally:
        for reader in readers.values():
            if reader is not None:
                reader.release()
