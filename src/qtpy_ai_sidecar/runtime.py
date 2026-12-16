"""Optional owned llama.cpp process. Never installs globally or stops other servers."""
import asyncio
import atexit
import logging
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
import httpx

# The model server must never outlive the application (found 2026-11-23: PyFigures force-exits,
# and on Windows a child process survives its parent, keeping ~16 GB of graphics memory).
_RUNNING = set()
logger = logging.getLogger(__name__)


def stop_all():
    """Stop every model server this process started (application exit)."""
    for process in list(_RUNNING):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
        _RUNNING.discard(process)


atexit.register(stop_all)


def tie_to_this_process(process, name=None):
    """Windows: put the server in a job object closed with this process, so Windows ends it
    even after a crash or a forced exit (os._exit skips atexit). Returns the job handle (kept
    open for the application's lifetime) or None. A named job (shared server) can be opened by
    other applications: it ends when the last of them closes its handle."""
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

        class Basic(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', Basic), ('IoInfo', ctypes.c_uint64 * 6),
                        ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
        job = kernel32.CreateJobObjectW(None, name)
        if not job:
            return None
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))   # extended limits
        handle = kernel32.OpenProcess(0x0001 | 0x0100, False, process.pid)   # TERMINATE | SET_QUOTA
        if handle:
            kernel32.AssignProcessToJobObject(job, handle)
            kernel32.CloseHandle(handle)
        return job
    except (OSError, AttributeError, ValueError):
        return None


def reasoning_control(template):
    """How a chat template lets reasoning be steered: 'toggle' (enable_thinking), 'strength'
    (only a 'Reasoning strength: <level>' system line, e.g. Muse-Glimmer; reasoning cannot be
    switched off) or None (unknown)."""
    if 'enable_thinking' in template:
        return 'toggle'
    if re.search(r'reasoning[ _]strength', template, re.I):
        return 'strength'
    return None


# Past this context a local model is reading whole documents: the KV cache goes to q8_0 (half
# the memory) and the image projector is left out (Qwen4 35B-A3B at 327,680 tokens used 22.7 of
# 24 GB with both choices, 2026-12-07; its projector is another 0.9 GB)
LONG_CONTEXT = 131072
KV_CACHE_TYPES = ('f16', 'q8_0', 'q4_0')
# the shared server's memory pool, in conversations of the application's context. One: on
# Bonsai (2026-12-11) a 64k pool for 4 slots took 13.3 GB, about what one private server takes;
# a 128k pool 17.5 GB, too much for a 12 GB card. An idle slot's conversation goes to the system
# memory (llama.cpp's --cache-ram) when the pool is needed and comes back when that app asks again
SHARED_CONTEXT_SLOTS = 1
# the smallest shared pool, whatever the first application's own context: the applications
# then share whichever opens first (64k: what the automatic set-up gives a 27B model)
SHARED_MIN_CONTEXT = 65536


def kv_cache_type(settings, context_tokens):
    """settings['cache_type']: one of KV_CACHE_TYPES, else ('auto', the default) q8_0 past
    LONG_CONTEXT and llama.cpp's own below it (None)."""
    choice = settings.get('cache_type', 'auto')
    if choice in KV_CACHE_TYPES:
        return choice
    return 'q8_0' if context_tokens > LONG_CONTEXT else None


def vision_projector(settings, context_tokens=0):
    """The multimodal projector the owned llama-server loads so the model sees
    images: settings['mmproj'] when it names a file, none when it is '' / False /
    'off', else ('auto', the default) an mmproj*.gguf next to the model, as LM
    Studio and Hugging Face ship them. Without it every local model was text-only
    and asked the user for coordinates it could have read from the preview."""
    choice = settings.get('mmproj', 'auto')
    if choice in ('', False, None, 'off', 'none'):
        return None
    if choice != 'auto':
        path = Path(choice)
        return path if path.is_file() else None
    if context_tokens > LONG_CONTEXT:      # 'auto': the graphics memory goes to the context
        return None
    model = Path(settings.get('model') or '')
    if not model.name:
        return None
    try:
        # 'mmproj-...' or '...-mmproj-BF16.gguf' (Bonsai); the smallest (Bonsai: Q8_0, 0.6 GB
        # instead of 0.9 for BF16), as the download takes
        found = sorted(model.parent.glob('*mmproj*.gguf'), key=lambda p: (p.stat().st_size, p.name))
    except OSError:
        return None
    return found[0] if found else None


FROZEN_PROBE_SECONDS = 30     # a server that cannot write one token in this long is stuck


class OwnedLlama:
    def __init__(self, config):
        self.config = config
        self.process = None
        self.log = None
        self.url = None
        self.key = secrets.token_urlsafe(32)
        self.reasoning_control = None   # 'toggle', 'strength' or None, read from the loaded chat template
        self.preloading = None          # the thread loading the model before the first message
        self.preload_cancel = threading.Event()
        self.shared = None              # the shared server's entry, when this application uses one
        self.job = None
        self._shared_in_use_by_others = False

    def preload(self):
        """Load the model now, in the background, so the first message does not wait for it
        (user 2026-12-04: "the first request slow down is painful"; Qwen4 35B-A3B took 40-75 s
        to load, then read its first prompts at full speed). A message sent meanwhile waits
        for this load (ensure). Errors are left for that message to report."""
        if self.preloading and self.preloading.is_alive() or self.shared or self.process and self.process.poll() is None:
            return
        settings = self.config.runtime
        if not (settings.get('model') and settings.get('executable')):
            return

        self.preload_cancel = cancel = threading.Event()

        def load():
            try:
                asyncio.run(self.ensure(cancel, lambda *args: None))
            except BaseException:
                pass

        self.preloading = threading.Thread(target=load, daemon=True, name='preload local model')
        self.preloading.start()

    async def _read_template(self, client):
        try:
            response = await client.get(self.url + '/props', headers={'Authorization': 'Bearer ' + self.key})
            self.reasoning_control = reasoning_control(response.json().get('chat_template') or '')
        except (httpx.HTTPError, ValueError, AttributeError):
            self.reasoning_control = None

    @property
    def raw_qwen(self):
        protocol = self.config.runtime.get('protocol', 'auto')
        named = str(self.config.runtime.get('model_name') or '') + ' ' + str(self.config.runtime.get('model', ''))
        return protocol == 'qwen_xml' or (protocol == 'auto' and 'qwen3.5' in named.lower())

    async def ensure(self, cancel, emit):
        loading = self.preloading
        while loading and loading.is_alive() and loading is not threading.current_thread():
            if cancel.is_set():
                raise InterruptedError('Model loading stopped')
            emit('status', 'Loading local model…')          # started when the chat opened
            await asyncio.sleep(.2)
        if self.process and self.process.poll() is None:
            return self.url, self.key
        if self.shared and await self._healthy(self.url, self.key):
            return self.url, self.key
        self.stop()
        settings = self.config.runtime
        executable, model = Path(settings['executable']), Path(settings['model'])
        from .discover import is_gguf          # an Ollama model is a GGUF without the extension
        if not executable.is_file() or not model.is_file() or not (model.suffix.lower() == '.gguf' or is_gguf(model)):
            raise ValueError('The local model or llama.cpp is missing (moved or deleted?). '
                             'Set it up again with the Model button.')
        from . import shared_server
        if settings.get('share', True) and shared_server.available():
            async with shared_server.lock(self.config, cancel):
                if await self._use_shared(executable, model, emit):
                    return self.url, self.key
                if not self._shared_in_use_by_others:
                    return await self._start(executable, model, cancel, emit, shared=True)
        return await self._start(executable, model, cancel, emit, shared=False)

    def command(self, executable, model, port, key, slots=1, context=None):
        """The llama-server command line."""
        settings = self.config.runtime
        command = [str(executable), '-m', str(model), '--host', '127.0.0.1', '--port', str(port),
                   '--api-key', key, '--jinja', '-c', str(context or self.config.context_tokens), '-np', str(slots)]
        if slots > 1:                 # one memory pool for all slots, each may use all of it
            command += ['-kvu']
        layers = 0 if settings.get('force_cpu') else settings.get('gpu_layers', 99)
        from .discover import fits_by_itself
        # "all on the graphics card" (99): a llama.cpp that fits the model by itself is left to
        # do it, as it does only when -ngl is not given; a model larger than the graphics memory
        # then keeps part of it in the system memory (Qwen4 35B-A3B, 36 GB on 24 GB, 2026-12-04:
        # -ngl 99 filled the card to 23.8 GB; by itself 22.7 GB and faster, 57 vs 34 words/s)
        if layers != 99 or not fits_by_itself(executable):
            command += ['-ngl', str(layers)]
        if settings.get('force_cpu'):
            command += ['--device', 'none', '--no-op-offload', '--no-kv-offload']
        cache_type = kv_cache_type(settings, self.config.context_tokens)
        if cache_type:
            command += ['-ctk', cache_type, '-ctv', cache_type]
        projector = vision_projector(settings, self.config.context_tokens)
        if projector is not None:            # the model can see the previews tools return
            command += ['--mmproj', str(projector)]
            if settings.get('force_cpu'):
                command += ['--no-mmproj-offload']
        template = settings.get('chat_template')
        if self.raw_qwen:
            command += ['--skip-chat-parsing', '--reasoning-format', 'none']
            template = template or Path(__file__).parent / 'resources' / 'qwen_tools.jinja'
        if template:
            command += ['--chat-template-file', str(template)]
        if settings.get('threads', 0) > 0:
            command += ['--threads', str(settings['threads'])]
        if self.config.thinking_budget >= 0:
            command += ['--reasoning-budget', str(self.config.thinking_budget)]
        return command

    def shared_context(self):
        """The shared server's memory pool, in tokens: SHARED_CONTEXT_SLOTS conversations of
        this application's size, at least SHARED_MIN_CONTEXT (settings['shared_context'] to
        change it)."""
        return int(self.config.runtime.get('shared_context')
                   or max(self.config.context_tokens * SHARED_CONTEXT_SLOTS, SHARED_MIN_CONTEXT))

    async def _healthy(self, url, key):
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                return (await client.get(url + '/health', headers={'Authorization': 'Bearer ' + key})).status_code == 200
        except httpx.HTTPError:
            return False

    async def responds(self, cancel, timeout=None):
        """Whether the server still computes: it is asked for one token. Its /health page answers
        even when the model is stuck, so that would not tell."""
        if not self.url:
            return True
        timeout = timeout or FROZEN_PROBE_SECONDS

        async def probe():
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(self.url + '/v1/chat/completions',
                                             headers={'Authorization': 'Bearer ' + self.key},
                                             json=dict(messages=[{'role': 'user', 'content': 'ok'}], max_tokens=1))
                # refused as a request (4xx) or still loading (503): alive; a 500 cannot compute
                return response.status_code != 500

        try:
            answer = await self._within(probe(), cancel, timeout)
        except httpx.TimeoutException:
            answer = None
        except httpx.HTTPError:              # refused: the process has ended
            return False
        if answer is None and self.shared:
            # the token did not come in time: a shared server may only be busy, all its slots
            # writing for other applications (the check waits in the queue then)
            return await self.others_progress(cancel)
        return bool(answer)

    async def others_progress(self, cancel, wait=3.0):
        """Whether the server's busy slots move on: /slots is read twice, *wait* seconds apart.
        It is answered between two computing steps, so a server stuck in one does not answer it."""
        async def slots():
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(self.url + '/slots', headers={'Authorization': 'Bearer ' + self.key})
                found = response.json() if response.status_code == 200 else None
                return [s for s in found if s.get('is_processing')] if isinstance(found, list) else None
        try:
            before = await self._within(slots(), cancel, 6)
            if not before:
                return False             # nothing to wait for, yet our token did not come
            await self._within(asyncio.sleep(wait), cancel, wait + 1)
            after = await self._within(slots(), cancel, 6)
        except (httpx.HTTPError, ValueError, AttributeError):
            return False
        return bool(after) and after != before

    @staticmethod
    async def _within(work, cancel, timeout):
        """Await *work*; None after *timeout* seconds; the Stop button raises InterruptedError."""
        task = asyncio.ensure_future(work)
        try:
            started = time.monotonic()
            while not task.done():
                if cancel.is_set():
                    raise InterruptedError('Generation stopped; inspect completed edits before continuing')
                if time.monotonic() - started > timeout:
                    return None
                await asyncio.sleep(.1)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, httpx.HTTPError):
                    pass

    def kill(self):
        """End a server that no longer answers -- a shared one too, although other applications hold
        it: theirs cannot use it either, and their next message starts or joins a new one."""
        if self.shared:
            from . import shared_server
            job = self.shared.get('job')
            shared_server.end_job(job)
            shared_server.forget(self.config, job)
        self.stop()
        self.url = None

    async def _use_shared(self, executable, model, emit):
        """Use the server another application started, when its settings are this one's.
        Sets _shared_in_use_by_others when a server runs with other settings (this
        application then starts a private one, as before sharing)."""
        from . import shared_server
        self._shared_in_use_by_others = False
        entry = shared_server.read(self.config)
        if not entry:
            return False
        job = shared_server.open_job(entry.get('job'))
        if not job:                         # its last application closed it: the server is gone
            shared_server.forget(self.config, entry.get('job'))
            return False
        if not await self._healthy(entry['url'], entry['key']):
            shared_server.close_job(job)
            return False
        wanted = shared_server.identity(self.command(executable, model, 0, ''))
        if entry.get('identity') != wanted:
            shared_server.close_job(job)
            self._shared_in_use_by_others = True
            return False
        self.job, self.shared = job, entry
        self.url, self.key = entry['url'], entry['key']
        # a pool smaller than this application's context: it uses the pool rather than a second
        # copy of the model (its conversation is compressed sooner); the setting is unchanged
        pool = int(entry.get('context') or 0)
        self.config.context_cap = pool if 0 < pool < self.config.context_tokens else 0
        async with httpx.AsyncClient(timeout=3) as client:
            await self._read_template(client)
        emit('status', 'Local model ready (shared with another application'
             + (f', {self.config.context_cap:,}-token context)' if self.config.context_cap else ')'))
        return True

    async def _start(self, executable, model, cancel, emit, shared):
        from . import shared_server
        self.key = secrets.token_urlsafe(32)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}'
        folder = self.config.storage()
        folder.mkdir(parents=True, exist_ok=True)
        log_path = folder / 'llama-server.log'
        self.log = log_path.open('w', encoding='utf-8')
        slots = int(self.config.runtime.get('shared_slots') or shared_server.DEFAULT_SLOTS) if shared else 1
        context = self.shared_context() if shared else None
        command = self.command(executable, model, port, self.key, slots, context)
        from .discover import runtime_environment     # LM Studio's builds need their vendor libraries
        self.process = subprocess.Popen(command, cwd=executable.parent, stdout=self.log, env=runtime_environment(executable),
            stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        job_name = shared_server.new_job_name() if shared else None
        _RUNNING.add(self.process)       # until it is shared (then its job ends it with the last application)
        self.job = tie_to_this_process(self.process, name=job_name)     # ends with the application(s), whatever happens
        try:
            async with httpx.AsyncClient(timeout=1) as client:
                for _ in range(600):
                    if cancel.is_set():
                        raise InterruptedError('Model loading stopped')
                    if self.process.poll() is not None:
                        raise RuntimeError(self.exit_reason(log_path))
                    try:
                        response = await client.get(self.url + '/health', headers={'Authorization': 'Bearer ' + self.key})
                        if response.status_code == 200:
                            await self._read_template(client)
                            if shared and self.job:
                                self.shared = dict(url=self.url, key=self.key, job=job_name, pid=self.process.pid,
                                                   identity=shared_server.identity(command), context=context, slots=slots)
                                shared_server.write(self.config, self.shared)
                                _RUNNING.discard(self.process)   # not stopped when this application quits
                                self.process = None      # from now on the job, not this application, owns it
                            emit('status', 'Local model ready')
                            return self.url, self.key
                    except httpx.HTTPError:
                        pass
                    emit('status', 'Loading local model…')
                    await asyncio.sleep(.5)
            raise TimeoutError('Model loading exceeded five minutes')
        except BaseException:
            self.stop()
            raise

    def exit_reason(self, log_path):
        """Why llama.cpp stopped while loading, in plain words (user 2026-11-23: "Owned llama.cpp
        exited" with an empty log told nothing)."""
        try:
            self.log.flush()
            lines = [l for l in Path(log_path).read_text(encoding='utf-8', errors='replace').splitlines() if l.strip()]
        except OSError:
            lines = []
        tail = ' '.join(lines[-3:])[-400:]
        low = tail.lower()
        if not lines:
            why = 'llama.cpp could not start (a missing library?).'
        elif 'out of memory' in low or 'failed to allocate' in low or 'cudamalloc' in low:
            why = ('The model does not fit in the graphics memory. Close other programs using it (LM Studio, '
                   'games), or choose a smaller model.')
        elif any(m in line.lower() for line in lines for m in ('unknown model architecture', 'unknown pre-tokenizer')):
            # said a few lines before the end (2026-12-04: the last ones were "exiting due to model loading error")
            why = ('This llama.cpp is too old for this model. Set the model up again with the Model button: '
                   'it offers to download a newer llama.cpp.')
        elif any('invalid ggml type' in line.lower() for line in lines):
            # 2026-12-11: Bonsai's 1-bit PTQ1_0 file (type 143) in an official / LM Studio build
            why = ("This model file uses a format this llama.cpp does not know (Bonsai's 1-bit files need "
                   "PrismML's own llama.cpp). Choose the model's Q2_0 file, or another model.")
        elif 'failed to load model' in low:
            why = 'This llama.cpp cannot read this model (too old for it, or not a supported model).'
        else:
            why = 'llama.cpp stopped while loading the model.'
        return (why + (f' Last message: {tail}' if tail else '') + f' Full log: {log_path}. '
                'Choose another model or set it up again with the Model button, or use an online service.')

    def unload(self):
        """Free the graphics memory now; the next preload or message loads the model again
        (user 2026-12-07: a hidden chat kept the GPU busy while only reading mail). A load
        still in progress is stopped too: it ends itself at its next check."""
        self.preload_cancel.set()
        self.stop()

    def stop(self):
        if self.shared:                  # only give up this application's hold on the shared server
            from . import shared_server
            shared_server.close_job(self.job)
            self.job = self.shared = None
            self.config.context_cap = 0
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    # stuck in the graphics driver: the log and job are still let go below; closing
                    # the job ends it once it can be ended, or stop_all tries again at exit
                    logger.warning('llama-server (pid %s) did not end within 6 s', self.process.pid)
        if self.process is None or self.process.poll() is not None:
            _RUNNING.discard(self.process)
        if self.process is not None and self.job:
            from . import shared_server
            shared_server.close_job(self.job)   # this server's job (its process has ended)
            self.job = None
        self.process = None
        if self.log:
            self.log.close()
            self.log = None
