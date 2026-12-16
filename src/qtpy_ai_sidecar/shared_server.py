"""One local model server shared by every application on this computer (user 2026-12-11: the
mail tool, PyFigures and litsearch open together, each loading its own copy of the model).

The first application that needs a model starts llama-server with several slots (requests from
any application take a free slot; more wait their turn) and writes its address, key and settings
to shared-llama.json in the per-user sidecar folder. Another application whose settings match
uses that server instead of starting its own.

Lifetime, on Windows: the server is in a named job object that ends it when its last handle
closes. Every application using it holds one handle, closed when its chat is closed or when it
exits, crashes or is force-quit (Windows closes the handles of a dead process), so the server
stops with the last application, as a private one stops with its own. On other systems there
is no such object, so each application keeps its own server (sharing is Windows-only)."""
import json
import os
import secrets
import sys
import time
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

REGISTRY = 'shared-llama.json'
DEFAULT_SLOTS = 4


def available():
    return sys.platform == 'win32'


def folder(config):
    """The per-user folder all applications share; a test or custom state_dir keeps its own."""
    if config.state_dir:
        return Path(config.state_dir).expanduser().resolve() / 'shared'
    from platformdirs import user_data_path
    return user_data_path('qtpy-ai-sidecar', appauthor=False) / 'shared'


def identity(command):
    """What must match for another application to use a running server: the command without
    its port, key, context size and slot count (and -kvu, which goes with the slots)."""
    skip = {'--port', '--api-key', '-c', '-np'}
    kept, drop_next = [], False
    for part in command:
        if drop_next:
            drop_next = False
            continue
        if part == '-kvu':
            continue
        if part in skip:
            drop_next = True
            continue
        kept.append(part)
    return kept


def read(config):
    try:
        return json.loads((folder(config) / REGISTRY).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def write(config, entry):
    path = folder(config) / REGISTRY
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(entry), encoding='utf-8')
    if sys.platform != 'win32':
        os.chmod(temp, 0o600)          # holds the server's key (Windows: the user folder's rights)
    os.replace(temp, path)


def forget(config, job_name=None):
    """Remove the registry entry (only the one for job_name, when given)."""
    entry = read(config)
    if entry and (job_name is None or entry.get('job') == job_name):
        try:
            (folder(config) / REGISTRY).unlink()
        except OSError:
            pass


@asynccontextmanager
async def lock(config, cancel=None, timeout=330):
    """One application at a time starts the shared server; the others wait for it, then use it."""
    path = folder(config) / 'shared-llama.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, 'a+b')
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if sys.platform == 'win32':
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if cancel is not None and cancel.is_set():
                    raise InterruptedError('Model loading stopped')
                if time.monotonic() > deadline:
                    raise TimeoutError('Another application is still loading the shared model')
                await asyncio.sleep(.2)
        yield
    finally:
        try:
            if sys.platform == 'win32':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        handle.close()


def new_job_name():
    return 'Local\\qtpy-ai-sidecar-llama-' + secrets.token_hex(8)


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k.OpenJobObjectW.restype = wintypes.HANDLE
    k.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


def create_job(process, name):
    """A named kill-on-close job holding the server; returns this application's handle."""
    from .runtime import tie_to_this_process
    return tie_to_this_process(process, name=name)


def open_job(name):
    """Another handle on the server's job: keeps the server alive while this application uses
    it. None when the job is gone (the server stopped)."""
    if not available() or not name:
        return None
    handle = _kernel32().OpenJobObjectW(0x0004, False, name)     # JOB_OBJECT_QUERY
    return handle or None


def end_job(name):
    """End the server in the job *name*, whoever else holds it (a server that stopped computing).
    False when the job is gone."""
    if not available() or not name:
        return False
    import ctypes
    from ctypes import wintypes
    k = _kernel32()
    k.TerminateJobObject.argtypes = (wintypes.HANDLE, ctypes.c_uint)
    handle = k.OpenJobObjectW(0x0008, False, name)               # JOB_OBJECT_TERMINATE
    if not handle:
        return False
    try:
        return bool(k.TerminateJobObject(handle, 1))
    finally:
        k.CloseHandle(handle)


def close_job(handle):
    """Give up this application's hold: the server stops if no other application holds it."""
    if handle and available():
        _kernel32().CloseHandle(handle)
