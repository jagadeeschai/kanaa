"""Official AWS, Google Cloud and Azure architecture icons for diagrams.

The packs are downloaded once (with the owner's yes) into `<data>/icons/{aws,gcp,azure}` and never committed: the
vendors allow them in architecture diagrams and training material, shown unchanged beside the product's name. Each icon
gets an id such as `aws:lambda`, `azure:openai` or `gcp:bigquery`; `find` searches them by name and `picture` gives a
transparent square, drawn once from the SVG by AppKit (`native/svg_raster.swift`) and kept as a PNG."""
from __future__ import annotations

import re
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

from PIL import Image

from app.core.config import settings

VENDORS = {'aws': 'AWS', 'gcp': 'Google Cloud', 'azure': 'Azure'}
ID = re.compile(r'^(aws|gcp|azure):[a-z0-9][a-z0-9-]{0,80}$')
DRAWN = 256  # Pixels each icon is drawn at once; smaller sizes are scaled down from it.
# Everyday short names for services whose official names are long.
ALIASES = {
    'aws:s3': 'aws:simple-storage-service', 'aws:glacier': 'aws:simple-storage-service-glacier',
    'aws:sqs': 'aws:simple-queue-service', 'aws:sns': 'aws:simple-notification-service', 'aws:ses': 'aws:simple-email-service',
    'aws:iam': 'aws:identity-and-access-management', 'aws:vpc': 'aws:virtual-private-cloud', 'aws:privatelink': 'aws:privatelink',
    'aws:kms': 'aws:key-management-service', 'aws:eks': 'aws:elastic-kubernetes-service', 'aws:ecs': 'aws:elastic-container-service',
    'aws:msk': 'aws:managed-streaming-for-apache-kafka', 'aws:emr': 'aws:emr', 'aws:cloudfront': 'aws:cloudfront',
    'azure:blob': 'azure:storage-accounts', 'azure:adls': 'azure:data-lake-storage-gen1', 'azure:entra': 'azure:entra-id-protection',
    'gcp:gcs': 'gcp:cloud-storage', 'gcp:gke': 'gcp:gke', 'gcp:pub-sub': 'gcp:pubsub',
}


def root() -> Path:
    return settings.data_dir / 'icons'


def _slug(text: str) -> str:
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', text.lower())).strip('-')


def _words(name: str) -> str:
    return re.sub(r'\s+', ' ', name.replace('-', ' ').replace('_', ' ')).strip()


def _catalogue(base: Path) -> dict[str, tuple[str, Path]]:
    """id -> (name shown beside it, SVG). Earlier entries win, so main service icons beat resource and legacy ones."""
    found: dict[str, tuple[str, Path]] = {}

    def add(key: str, name: str, path: Path):
        if ID.match(key) and key not in found:
            found[key] = (name, path)

    aws = base / 'aws'
    for path in sorted(aws.glob('Architecture-Service-Icons_*/*/64/Arch_*_64.svg')):
        name = _words(path.name[len('Arch_'):-len('_64.svg')])
        add('aws:' + _slug(re.sub(r'^(Amazon|AWS)\s+', '', name)), name, path)
        add('aws:' + _slug(name), name, path)
    for path in sorted(aws.glob('Architecture-Group-Icons_*/*_32.svg')):
        name = _words(path.name[:-len('_32.svg')])
        add('aws:group-' + _slug(re.sub(r'^AWS\s+', '', name)), name, path)
    for path in sorted(aws.glob('Architecture-Group-Icons_*/*_32_Dark.svg')):  # Light lettering, for dark backgrounds.
        name = _words(path.name[:-len('_32_Dark.svg')])
        add('aws:group-' + _slug(re.sub(r'^AWS\s+', '', name)) + '-dark', name + ' (dark)', path)
    for path in sorted(aws.glob('Resource-Icons_*/*/Res_*_48.svg')):
        name = _words(path.name[len('Res_'):-len('_48.svg')])
        add('aws:res-' + _slug(re.sub(r'^(Amazon|AWS)\s+', '', name)), name, path)
    for path in sorted((base / 'azure').glob('**/Icons/*/*.svg')):
        name = _words(re.sub(r'^\d+-icon-service-', '', path.stem))
        add('azure:' + _slug(re.sub(r'^(Azure|Microsoft)\s+', '', name)), name, path)
        add('azure:' + _slug(name), name, path)
    gcp = base / 'gcp'
    for path in sorted(gcp.glob('Unique Icons/*/SVG/*.svg')):
        add('gcp:' + _slug(path.parent.parent.name), path.parent.parent.name, path)
    for path in sorted(gcp.glob('Category Icons/*/SVG/*.svg')):
        name = path.parent.parent.name.replace(' _ ', ' & ')
        add('gcp:category-' + _slug(name), name, path)
    for path in sorted(gcp.glob('legacy/*/*.svg')):
        name = _words(path.stem).title().replace('Api', 'API').replace('Gpu', 'GPU').replace('Sql', 'SQL')
        add('gcp:' + _slug(path.stem), name, path)
    return found


@lru_cache(maxsize=4)
def _cached(base: str, stamp: float) -> dict[str, tuple[str, Path]]:
    return _catalogue(Path(base))


def catalogue() -> dict[str, tuple[str, Path]]:
    base = root()
    stamps = [(base / vendor).stat().st_mtime for vendor in VENDORS if (base / vendor).is_dir()]
    return _cached(str(base), max(stamps, default=0.0)) if stamps else {}


def installed() -> dict[str, int]:
    """How many icons each vendor has on this Mac (0 when its pack is not here)."""
    counts = {vendor: 0 for vendor in VENDORS}
    for key in catalogue():
        counts[key.split(':')[0]] += 1
    return counts


def resolve(key: str) -> str:
    return ALIASES.get(key, key)


def name_of(key: str) -> str | None:
    entry = catalogue().get(resolve(key))
    return entry[0] if entry else None


def find(query: str, vendor: str | None = None, limit: int = 20) -> list[dict]:
    """Icons whose id or name matches every word of the query, best first (whole words, then main service icons)."""
    words = [w for w in re.split(r'[^a-z0-9]+', query.lower()) if w]
    aliases = {alias for alias, target in ALIASES.items() if alias.split(':')[1] in words}
    hits = []
    for key, (name, _) in catalogue().items():
        if vendor and not key.startswith(vendor + ':'):
            continue
        hay = f'{key} {name.lower()}'
        tokens = set(re.split(r'[^a-z0-9]+', hay))
        if not all(w in hay for w in words) and not any(resolve(a) == key for a in aliases):
            continue
        score = sum(2 if w in tokens else 1 for w in words) - (1 if ':res-' in key or ':group-' in key else 0) - len(hay) / 400
        if any(resolve(a) == key for a in aliases):
            score += 5
        hits.append((-score, key, name))
    seen, out = set(), []
    for _, key, name in sorted(hits):
        path = catalogue()[key][1]
        if path in seen:  # The short and the full id of one icon: list it once.
            continue
        seen.add(path)
        out.append({'id': key, 'name': name, 'vendor': VENDORS[key.split(':')[0]]})
        if len(out) >= limit:
            break
    return out


_draw_lock = threading.Lock()


def _drawn(key: str) -> Path | None:
    """The icon drawn once at DRAWN pixels (on a Mac); None when the icon or the drawing tool is not here."""
    entry = catalogue().get(resolve(key))
    if not entry:
        return None
    target = root() / '_png' / f"{resolve(key).replace(':', '-')}-{DRAWN}.png"
    if target.is_file():
        return target
    with _draw_lock:
        if target.is_file():
            return target
        try:
            from app.services.cutout_service import helper
            tool = helper(Path(__file__).resolve().parents[2] / 'native' / 'svg_raster.swift')
            target.parent.mkdir(parents=True, exist_ok=True)
            done = subprocess.run([str(tool)], input=f'{entry[1]}\t{target}\t{DRAWN}\n', capture_output=True, text=True, timeout=60)
            return target if done.stdout.strip() == 'ok' and target.is_file() else None
        except Exception:
            return None


@lru_cache(maxsize=256)
def _picture(key: str, side: int) -> Image.Image | None:
    drawn = _drawn(key)
    if drawn is None:
        return None
    image = Image.open(drawn).convert('RGBA')
    return image if side == image.width else image.resize((side, side), Image.LANCZOS)


def picture(key: str, side: int) -> Image.Image | None:
    """The icon as a transparent square of `side` pixels, or None if it is not on this Mac."""
    return _picture(resolve(key), max(8, min(1024, int(round(side)))))
