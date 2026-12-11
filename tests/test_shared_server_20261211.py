"""One local model server shared by the applications on this computer (user 2026-12-11: the
mail tool and PyFigures, maybe litsearch, open together). A small Python HTTP server stands in
for llama-server; the Windows job objects that end it with the last application are real."""
import asyncio
import json
import subprocess
import sys
import threading
import time

import pytest

from qtpy_ai_sidecar import runtime, shared_server
from qtpy_ai_sidecar.config import Config

REAL_POPEN = subprocess.Popen       # the fixture replaces subprocess.Popen itself

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='sharing needs Windows job objects')

FAKE = r'''
import sys, json
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv[1:]
port, key = int(args[args.index('--port') + 1]), args[args.index('--api-key') + 1]
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.headers.get('Authorization') == 'Bearer ' + key
        body = json.dumps({'status': 'ok', 'chat_template': ''}).encode()
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
HTTPServer(('127.0.0.1', port), H).serve_forever()
'''


@pytest.fixture
def setup(tmp_path, monkeypatch):
    fake = tmp_path / 'fake_server.py'
    fake.write_text(FAKE)
    executable = tmp_path / 'llama-server.exe'
    executable.write_bytes(b'')
    models = []
    for name in ('bonsai.gguf', 'other.gguf'):
        (tmp_path / name).write_bytes(b'GGUF' + b'\0' * 60)
        models.append(tmp_path / name)
    real_popen = subprocess.Popen
    commands = []

    def popen(command, **kwargs):
        commands.append(list(command))
        kwargs.pop('cwd', None)
        return real_popen([sys.executable, str(fake)] + list(command[1:]), **kwargs)
    monkeypatch.setattr(runtime.subprocess, 'Popen', popen)
    monkeypatch.setattr('qtpy_ai_sidecar.discover.fits_by_itself', lambda exe: True)
    started = []

    def app(model=models[0], context=65536, **settings):
        config = Config(state_dir=str(tmp_path), provider='local', context_tokens=context,
                        runtime=dict(executable=str(executable), model=str(model), mmproj='off', **settings))
        owned = runtime.OwnedLlama(config)
        started.append(owned)
        return owned
    yield app, commands, models
    for owned in started:
        owned.stop()


def ensure(owned):
    return asyncio.run(owned.ensure(threading.Event(), lambda *a: None))


def alive(pid):
    import ctypes
    k = ctypes.WinDLL('kernel32')
    handle = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(handle, ctypes.byref(code))
    k.CloseHandle(handle)
    return code.value == 259                            # STILL_ACTIVE


def wait_dead(pid, seconds=10):
    end = time.time() + seconds
    while time.time() < end and alive(pid):
        time.sleep(.1)
    return not alive(pid)


def test_second_application_uses_the_first_ones_server(setup):
    app, commands, _ = setup
    first, second = app(), app()
    url1, key1 = ensure(first)
    url2, key2 = ensure(second)
    assert (url1, key1) == (url2, key2) and len(commands) == 1
    command = commands[0]
    assert command[command.index('-np') + 1] == str(shared_server.DEFAULT_SLOTS) and '-kvu' in command
    assert int(command[command.index("-c") + 1]) == 65536


def test_server_lives_while_any_application_uses_it_and_stops_with_the_last(setup):
    app, _, _ = setup
    first, second = app(), app()
    ensure(first)
    ensure(second)
    pid = shared_server.read(first.config)['pid']
    first.stop()                                        # the application that started it quits
    time.sleep(.5)
    assert alive(pid)
    assert ensure(second)                               # still answers
    second.stop()
    assert wait_dead(pid)


def test_a_new_server_starts_when_the_shared_one_is_gone(setup):
    app, commands, _ = setup
    first = app()
    ensure(first)
    first.stop()
    second = app()
    ensure(second)
    assert len(commands) == 2


def test_other_settings_get_their_own_private_server(setup):
    app, commands, models = setup
    first, other = app(), app(model=models[1])
    url1, _ = ensure(first)
    url2, _ = ensure(other)
    assert url1 != url2
    assert commands[1][commands[1].index('-np') + 1] == '1' and '-kvu' not in commands[1]
    assert shared_server.read(first.config)['url'] == url1     # the shared one stays registered


def test_sharing_can_be_turned_off(setup):
    app, commands, _ = setup
    first, private = app(), app(share=False)
    url1, _ = ensure(first)
    url2, _ = ensure(private)
    assert url1 != url2 and commands[1][commands[1].index('-np') + 1] == '1'


def test_crashed_application_does_not_keep_the_server(setup, tmp_path):
    """The last user is force-quit (os._exit, as PyFigures does): Windows closes its handle."""
    app, _, _ = setup
    first = app()
    ensure(first)
    entry = shared_server.read(first.config)
    child = tmp_path / 'child.py'
    child.write_text('import os, sys\n'
                     'from qtpy_ai_sidecar import shared_server\n'
                     f'h = shared_server.open_job({entry["job"]!r})\n'
                     'print("held" if h else "none", flush=True)\n'
                     'sys.stdin.readline()\n'
                     'os._exit(1)\n')
    p = REAL_POPEN([sys.executable, str(child)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == 'held'
    first.stop()
    time.sleep(.5)
    assert alive(entry['pid'])                          # the other application still holds it
    p.stdin.write('\n')
    p.stdin.flush()
    p.wait(20)
    assert wait_dead(entry['pid'])


def test_registry_is_kept_in_the_shared_folder_and_holds_no_more_than_needed(setup, tmp_path):
    app, _, _ = setup
    first = app()
    ensure(first)
    entry = json.loads((tmp_path / 'shared' / shared_server.REGISTRY).read_text())
    assert set(entry) == {'url', 'key', 'job', 'pid', 'identity', 'context', 'slots'}
    assert '--api-key' not in entry['identity'] and entry['key'] not in entry['identity']


def test_identity_ignores_port_key_context_and_slots():
    a = ['x', '-m', 'm', '--port', '1', '--api-key', 'k', '-c', '100', '-np', '1', '--jinja']
    b = ['x', '-m', 'm', '--port', '2', '--api-key', 'j', '-c', '200', '-np', '4', '--jinja']
    assert shared_server.identity(a) == shared_server.identity(b) == ['x', '-m', 'm', '--jinja']


def test_opening_order_does_not_matter_small_context_first(setup):
    """The first app has 32k: the pool is still 64k, so a 64k app joins too."""
    app, commands, _ = setup
    small, large = app(context=32768), app(context=65536)
    assert ensure(small) == ensure(large) and len(commands) == 1
    assert large.config.usable_context() == 65536 and small.config.usable_context() == 32768


def test_app_with_a_larger_context_uses_the_pool_instead_of_a_second_copy(setup):
    app, commands, _ = setup
    first, big = app(context=65536), app(context=100000)
    assert ensure(first) == ensure(big) and len(commands) == 1
    assert big.config.usable_context() == 65536 and big.config.context_tokens == 100000   # setting unchanged
    from dataclasses import asdict
    assert 'context_cap' not in asdict(big.config)                                         # never saved
    big.stop()
    assert big.config.usable_context() == 100000
