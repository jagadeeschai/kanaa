"""Shared Metal worker for the moving material highlight. One short-lived buffer per visible title crop."""
import atexit
import logging
import struct
import subprocess
import sys
import threading

import numpy as np

_lock = threading.Lock()
_process = None
_failed = False


def _stop():
    global _process
    if _process is not None:
        try:
            _process.stdin.close()
        except BrokenPipeError:
            pass
        _process.wait()
        _process.stdout.close()
        _process = None


atexit.register(_stop)


def metal_sweep(rgb, alpha, origin, letters, position):
    global _process, _failed
    if sys.platform != 'darwin' or _failed:
        return None
    from app.services.cutout_service import SOURCE, helper
    with _lock:
        if _failed:
            return None
        try:
            if _process is None:
                binary = helper(SOURCE.with_name('title_sweep.swift'))
                _process = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            height, width = alpha.shape[:2]
            face = np.ascontiguousarray(np.concatenate((rgb, alpha), axis=-1), dtype=np.float32)
            header = struct.pack('=7f', width, origin[0]-letters[0], origin[1]-letters[1],
                                 max(1, letters[2]-letters[0]), max(1, letters[3]-letters[1]), position, height)
            _process.stdin.write(header)
            _process.stdin.write(memoryview(face).cast('B'))
            _process.stdin.flush()
            result = _process.stdout.read(face.nbytes)
            if len(result) != face.nbytes:
                raise OSError('Metal sweep worker stopped')
            return np.frombuffer(result, dtype=np.float32).reshape(face.shape)[..., :3]
        except (OSError, RuntimeError, subprocess.SubprocessError):
            _failed = True
            logging.getLogger(__name__).warning('Metal light sweep unavailable. Using CPU fallback.', exc_info=True)
            if _process is not None:
                _process.kill()
                _stop()
            return None
