"""Closing the chat frees the GPU (user 2026-12-07, DudeMail: a hidden chat kept
the local model loaded while only reading mail). Fake llama-server only."""
import time

from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.runtime import OwnedLlama


def _gguf(path):
    path.write_bytes(b'GGUF' + b'\0' * 60)
    return path


def test_unload_stops_the_model_even_while_it_is_still_loading(monkeypatch, tmp_path):
    import qtpy_ai_sidecar.runtime as module
    processes = []

    class Process:
        def __init__(self, command, **kwargs):
            self.ended = False
            processes.append(self)

        def poll(self):
            return 0 if self.ended else None

        def terminate(self):
            self.ended = True

        def kill(self):
            self.ended = True

        def wait(self, **kwargs):
            pass

    class Client:                                  # never ready: the model is "loading"
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, **kwargs):
            return type('Response', (), {'status_code': 503})()

    monkeypatch.setattr(module.subprocess, 'Popen', Process)
    monkeypatch.setattr(module.httpx, 'AsyncClient', Client)
    monkeypatch.setattr(module, 'tie_to_this_process', lambda process: None)
    exe, model = tmp_path / 'llama-server.exe', _gguf(tmp_path / 'm.gguf')
    exe.write_bytes(b'MZ')
    llama = OwnedLlama(Config(state_dir=str(tmp_path / 'state'),
                              runtime={'executable': str(exe), 'model': str(model)}))
    llama.preload()
    deadline = time.monotonic() + 10
    while not processes and time.monotonic() < deadline:
        time.sleep(.05)
    assert len(processes) == 1
    llama.unload()
    llama.preloading.join(timeout=5)
    assert not llama.preloading.is_alive()
    assert all(p.ended for p in processes) and llama.process is None
    llama.preload()                                # shown again: loads again
    deadline = time.monotonic() + 10
    while len(processes) < 2 and time.monotonic() < deadline:
        time.sleep(.05)
    assert len(processes) == 2 and not processes[1].ended
    llama.unload()
    llama.preloading.join(timeout=5)
    assert processes[1].ended


def test_closing_the_panel_frees_the_model_and_showing_it_loads_it_again(tmp_path):
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from qtpy.QtWidgets import QApplication
    from qtpy_ai_sidecar.widgets import AssistantDock
    QApplication.instance() or QApplication([])
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path)))
    calls = []
    dock.engine.backend.preload = lambda: calls.append('preload')
    dock.engine.backend.unload = lambda: calls.append('unload')
    try:
        dock.show()
        dock.add_message('user', 'kept after closing')
        shown = dock.messages.count()
        dock.hide()
        dock.free_model()
        assert dock.engine.cancel.is_set()
        dock.show()
        assert calls == ['preload', 'unload', 'preload']
        assert dock.messages.count() == shown      # the conversation stays
        dock.shutdown()
        dock.free_model()                          # after shutdown: nothing more
        assert calls == ['preload', 'unload', 'preload']
    finally:
        dock.shutdown()
        dock.close()
        dock.deleteLater()
        QApplication.processEvents()


def test_free_model_with_a_backend_that_has_nothing_to_free(tmp_path):
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from qtpy.QtWidgets import QApplication
    from qtpy_ai_sidecar.widgets import AssistantDock
    QApplication.instance() or QApplication([])
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path)))
    dock.engine.backend = object()                 # e.g. a fake or online engine
    try:
        dock.free_model()
        assert not dock.engine.cancel.is_set()
    finally:
        dock.close()
        dock.deleteLater()
        QApplication.processEvents()
