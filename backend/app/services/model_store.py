"""The AI models that run on this Mac (ONNX Runtime), each loaded when first used, shared by everything that uses it, and
let go after a few idle minutes, so they don't hold memory for as long as Kanaa is open."""
from __future__ import annotations

import ctypes
import gc
import sys
import threading
import time
from pathlib import Path

IDLE_SECONDS = 180.0
_lock = threading.Lock()
_models: dict[Path, list] = {}  # By file: [the session, when it was last asked for].
_timer: threading.Timer | None = None


def _load(path: Path):
    import onnxruntime
    # The plain processor: for these models it is as quick as CoreML or quicker, in far less memory.
    return onnxruntime.InferenceSession(str(path), providers=['CPUExecutionProvider'])


def session(path: Path):
    """The model at `path`, ready to run. Ask each time it is run, rather than keeping it: work under way keeps its own
    hold, so letting an idle model go never stops anything."""
    with _lock:
        if path not in _models:
            _models[path] = [_load(path), 0.0]
        _models[path][1] = time.monotonic()
        _watch(IDLE_SECONDS)
        return _models[path][0]


def _watch(seconds: float) -> None:
    """Looks again in `seconds`. Called with the lock held; one timer at a time."""
    global _timer
    if _timer is None:
        _timer = threading.Timer(seconds, _let_go)
        _timer.daemon = True
        _timer.start()


def _let_go() -> None:
    global _timer
    with _lock:
        _timer = None
        now = time.monotonic()
        for path in [path for path, (_, used) in _models.items() if now - used >= IDLE_SECONDS - 0.01]:
            del _models[path]
        if _models:
            _watch(max(0.05, IDLE_SECONDS - (now - min(used for _, used in _models.values()))))
    gc.collect()
    _hand_back()


def _hand_back() -> None:
    """Freed memory given back to the Mac now: its allocator otherwise often keeps it for this process."""
    if sys.platform == 'darwin':
        relief = ctypes.CDLL(None).malloc_zone_pressure_relief
        relief.argtypes, relief.restype = [ctypes.c_void_p, ctypes.c_size_t], ctypes.c_size_t
        relief(None, 0)
