"""Atomic replacement using a unique temporary file in the target directory."""
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

_WRITE_LOCK=RLock()

def atomic_json(target, data):
    with _WRITE_LOCK:
        _atomic_json(target,data)

def _atomic_json(target,data):
    target=Path(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,
                                         prefix=target.name+'.',suffix='.tmp',delete=False) as stream:
            temporary=Path(stream.name)
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary,target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
