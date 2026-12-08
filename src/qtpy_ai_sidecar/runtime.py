"""Optional owned llama.cpp process. Never installs globally or stops other servers."""
import asyncio
import atexit
import re
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path
import httpx

# The model server must never outlive the application (found 2026-11-23: PyFigures force-exits,
# and on Windows a child process survives its parent, keeping ~16 GB of graphics memory).
_RUNNING = set()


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


def tie_to_this_process(process):
    """Windows: put the server in a job object closed with this process, so Windows ends it
    even after a crash or a forced exit (os._exit skips atexit). Returns the job handle (kept
    open for the application's lifetime) or None."""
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
        job = kernel32.CreateJobObjectW(None, None)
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
        found = sorted(model.parent.glob('mmproj*.gguf'))
    except OSError:
        return None
    return found[0] if found else None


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

    def preload(self):
        """Load the model now, in the background, so the first message does not wait for it
        (user 2026-12-04: "the first request slow down is painful"; Qwen4 35B-A3B took 40-75 s
        to load, then read its first prompts at full speed). A message sent meanwhile waits
        for this load (ensure). Errors are left for that message to report."""
        if self.preloading and self.preloading.is_alive() or self.process and self.process.poll() is None:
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
        self.stop()
        settings = self.config.runtime
        executable, model = Path(settings['executable']), Path(settings['model'])
        from .discover import is_gguf          # an Ollama model is a GGUF without the extension
        if not executable.is_file() or not model.is_file() or not (model.suffix.lower() == '.gguf' or is_gguf(model)):
            raise ValueError('The local model or llama.cpp is missing (moved or deleted?). '
                             'Set it up again with the Model button.')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        self.url = f'http://127.0.0.1:{port}'
        folder = self.config.storage()
        folder.mkdir(parents=True, exist_ok=True)
        log_path = folder / 'llama-server.log'
        self.log = log_path.open('w', encoding='utf-8')
        command = [str(executable), '-m', str(model), '--host', '127.0.0.1', '--port', str(port),
                   '--api-key', self.key, '--jinja', '-c', str(self.config.context_tokens), '-np', '1']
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
        from .discover import runtime_environment     # LM Studio's builds need their vendor libraries
        self.process = subprocess.Popen(command, cwd=executable.parent, stdout=self.log, env=runtime_environment(executable),
            stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        _RUNNING.add(self.process)
        self.job = tie_to_this_process(self.process)     # ends with the application, whatever happens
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
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        _RUNNING.discard(self.process)
        self.process = None
        if self.log:
            self.log.close()
            self.log = None
