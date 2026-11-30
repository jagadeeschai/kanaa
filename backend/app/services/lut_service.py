"""Read-only library for standard .cube LUT packs and small preview atlases for WebGL."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image

from app.core.config import settings

SOURCE = Path(os.getenv('KANAA_LUT_DIR', str(Path.home() / 'Documents' / 'CUBE')))


def _id(path: Path) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', path.stem.lower()).strip('-')[:48]
    return f'{slug}-{hashlib.sha256(str(path).encode()).hexdigest()[:8]}'


def library() -> list[dict]:
    if not SOURCE.is_dir():
        return []
    return [{'id': _id(path), 'name': path.stem} for path in sorted(SOURCE.rglob('*'), key=lambda item: item.stem.lower()) if path.is_file() and path.suffix.lower() == '.cube']


def resolve(identifier: str) -> Path:
    found = next((path for path in SOURCE.rglob('*') if path.is_file() and path.suffix.lower() == '.cube' and _id(path) == identifier), None) if SOURCE.is_dir() else None
    if found is None:
        raise ValueError('That LUT is no longer in your LUT folder.')
    return found


def read(identifier: str) -> tuple[int, np.ndarray]:
    path = resolve(identifier)
    size = 0
    lower, upper = np.zeros(3), np.ones(3)
    rows: list[list[float]] = []
    with path.open(errors='replace') as source:
        for line in source:
            clean = line.partition('#')[0].strip()
            if clean.startswith('LUT_3D_SIZE'):
                size = int(clean.split()[1])
            elif clean.startswith(('DOMAIN_MIN', 'DOMAIN_MAX')):
                values = [float(value) for value in clean.split()[1:]]
                if len(values) != 3:
                    raise ValueError(f'{path.name} has an invalid LUT domain.')
                if clean.startswith('DOMAIN_MIN'):
                    lower = np.array(values)
                else:
                    upper = np.array(values)
            elif clean and not clean.startswith('TITLE'):
                parts = clean.split()
                if len(parts) == 3:
                    rows.append([float(value) for value in parts])
    if size < 2 or size > 128 or len(rows) != size ** 3:
        raise ValueError(f'{path.name} is not a supported 3D LUT.')
    table = np.asarray(rows, np.float32)
    span = upper - lower
    if not np.all(np.isfinite(table)) or not np.all(np.isfinite(span) & (span > 0)):
        raise ValueError(f'{path.name} has an invalid colour value or domain.')
    # FFmpeg 6.1 lut3d scales each input by min(1, 1/domain_width). Fold this into
    # the shared cube so the WebGL atlas and Core Image sample the same coordinates.
    scale = np.minimum(1, 1 / span)
    if (scale < 1).any() or table.min() < 0 or table.max() > 1:
        volume = table.reshape(size, size, size, 3)
        target_size = max(size, 65)
        for axis, factor in enumerate(reversed(scale)):  # blue, green, red
            positions = np.linspace(0, (size-1)*factor, target_size, dtype=np.float32)
            low = positions.astype(np.intp)
            weight_shape = [1]*4
            weight_shape[axis] = target_size
            weight = (positions-low).astype(np.float32).reshape(weight_shape)
            volume = np.take(volume, low, axis=axis)*(1-weight) + np.take(volume, np.minimum(low+1,size-1), axis=axis)*weight
        size, table = target_size, volume.reshape(-1,3)
    return size, np.clip(table, 0, 1)


def atlas(identifier: str) -> Path:
    """Blue slices left-to-right; red across each slice, green down. Browser samples it bilinearly."""
    target = settings.data_dir / 'luts' / f'{identifier}-v2.png'
    if target.is_file():
        return target
    size, rows = read(identifier)
    # CUBE rows have red changing fastest, then green, then blue.
    volume = rows.reshape(size, size, size, 3)  # blue, green, red, rgb
    picture = np.concatenate([volume[blue] for blue in range(size)], axis=1)
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.round(picture * 255).astype(np.uint8), 'RGB').save(target, optimize=True)
    return target
