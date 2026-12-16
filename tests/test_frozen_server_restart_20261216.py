"""A local model server that stops computing is restarted and asked once more (2026-12-15:
llama-server took a request and logged nothing for 120 s, then kept the next one waiting; its
/health page would still have answered). Fake servers only: no model, no network outside this
computer."""
import asyncio
import json
import subprocess
import sys
import threading
import time

import pytest

from qtpy_ai_sidecar import backend, runtime, shared_server
from qtpy_ai_sidecar.config import Config

windows = pytest.mark.skipif(sys.platform != 'win32', reason='sharing needs Windows job objects')

# the first server started hangs on every reply (its /health keeps answering); later ones work
FAKE = r'''
import sys, json, time, pathlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
args = sys.argv[1:]
port = int(args[args.index('--port') + 1])
count = pathlib.Path(__file__).with_name('launches.txt')
launch = int(count.read_text()) + 1 if count.exists() else 1
count.write_text(str(launch))
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({'status': 'ok', 'chat_template': ''}).encode())
    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if launch == 1:
            time.sleep(600)
        self.send_response(200)
        self.end_headers()
        chunk = {'choices': [{'delta': {'content': 'Answer from the new server.'}, 'finish_reason': 'stop'}]}
        self.wfile.write(('data: ' + json.dumps(chunk) + '\n\ndata: [DONE]\n\n').encode())
    def log_message(self, *a):
        pass
server = ThreadingHTTPServer(('127.0.0.1', port), H)
server.daemon_threads = True
server.serve_forever()
'''


class Runtime:
    """What ModelClient asks of its local server."""

    def __init__(self, answers):
        self.answers, self.probes, self.kills = answers, 0, 0

    async def responds(self, cancel):
        self.probes += 1
        return self.answers

    def kill(self):
        self.kills += 1


def client(replies, answers, provider='local'):
    """A ModelClient whose replies are given: an exception to raise, or a message."""
    subject = backend.ModelClient.__new__(backend.ModelClient)
    subject.config = Config(provider='local')
    subject.config.provider = provider
    subject.runtime = Runtime(answers)
    subject.restarts = []
    subject.on_restart = subject.restarts.append
    subject.sent = 0

    async def reply(*_):
        subject.sent += 1
        value = replies.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value, {}
    subject._complete = reply
    return subject


def ask(subject, emit=lambda *a: None):
    return asyncio.run(subject.complete([{'role': 'user', 'content': 'hi'}], [], threading.Event(), emit))


def timeout():
    return backend.GenerationTimeout('Model response exceeded 120s.')


def test_a_stuck_server_is_restarted_and_asked_once_more():
    said = []
    subject = client([timeout(), {'content': 'fine'}], answers=False)
    message, _ = ask(subject, lambda kind, value: said.append((kind, value)))
    assert message['content'] == 'fine' and subject.sent == 2 and subject.runtime.kills == 1
    assert subject.restarts == [{'cause': 'Model response exceeded 120s.', 'retried': True}]
    assert any(kind == 'status' and 'restarting' in value for kind, value in said)


def test_a_server_that_still_answers_is_left_alone():
    subject = client([timeout()], answers=True)          # only a long reply: the usual recovery follows
    with pytest.raises(backend.GenerationTimeout):
        ask(subject)
    assert subject.runtime.probes == 1 and subject.runtime.kills == 0 and subject.sent == 1


def test_the_request_is_retried_only_once():
    subject = client([timeout(), timeout()], answers=False)
    with pytest.raises(backend.GenerationTimeout):
        ask(subject)
    assert subject.sent == 2 and subject.runtime.kills == 1


def test_an_online_service_is_never_probed():
    subject = client([timeout()], answers=False, provider='mistral')
    with pytest.raises(backend.GenerationTimeout):
        ask(subject)
    assert subject.runtime.probes == 0 and subject.sent == 1


@pytest.fixture
def servers(tmp_path, monkeypatch):
    fake = tmp_path / 'fake_server.py'
    fake.write_text(FAKE)
    executable = tmp_path / 'llama-server.exe'
    executable.write_bytes(b'')
    model = tmp_path / 'bonsai.gguf'
    model.write_bytes(b'GGUF' + b'\0' * 60)
    real_popen, started, apps = subprocess.Popen, [], []

    def popen(command, **kwargs):
        kwargs.pop('cwd', None)
        process = real_popen([sys.executable, str(fake)] + list(command[1:]), **kwargs)
        started.append(process)
        return process
    monkeypatch.setattr(runtime.subprocess, 'Popen', popen)
    monkeypatch.setattr('qtpy_ai_sidecar.discover.fits_by_itself', lambda exe: True)
    monkeypatch.setattr(runtime, 'FROZEN_PROBE_SECONDS', 2)

    def config(**settings):
        return Config(state_dir=str(tmp_path), provider='local',
                      runtime=dict(executable=str(executable), model=str(model), mmproj='off', **settings))

    def app(**settings):
        apps.append(backend.ModelClient(config(**settings)))
        return apps[-1]
    yield app, started
    for subject in apps:
        subject.close()
    for process in started:
        if process.poll() is None:
            process.kill()


@pytest.mark.parametrize('share', [False, True])
def test_a_really_stuck_server_process_is_replaced_and_the_reply_comes(servers, share):
    app, started = servers
    subject = app(share=share)
    subject.config.generation_timeout_seconds = 3          # below the settings' floor: a quick test
    message, _ = ask(subject)
    assert message['content'] == 'Answer from the new server.'
    assert len(started) == 2
    assert started[0].wait(timeout=10) is not None         # the stuck one was ended


def test_the_probe_tells_a_stuck_server_from_a_working_one(servers):
    app, _ = servers
    subject = app(share=False)
    cancel = threading.Event()

    async def probe():
        await subject.runtime.ensure(cancel, lambda *a: None)
        return await subject.runtime.responds(cancel)
    assert asyncio.run(probe()) is False                   # the first server: /health yes, replies never
    subject.runtime.kill()
    assert asyncio.run(probe()) is True
    cancel.set()
    with pytest.raises(InterruptedError):                  # Stop also ends the check
        asyncio.run(subject.runtime.responds(cancel))


@pytest.fixture
def busy_server():
    """A server whose replies never come; /slots as each test sets it."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    state = {'slots': lambda count: (501, None), 'reads': 0}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            state['reads'] += 1
            code, body = state['slots'](state['reads'])
            self.send_response(code)
            self.end_headers()
            if body is not None:
                self.wfile.write(json.dumps(body).encode())

        def do_POST(self):
            time.sleep(8)

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), H)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    subject = runtime.OwnedLlama(Config(provider='local'))
    subject.url = f'http://127.0.0.1:{server.server_address[1]}'
    yield subject, state
    subject.url = None
    server.shutdown()


def check(subject):
    return asyncio.run(subject.responds(threading.Event(), timeout=1))


def writing(count):          # other applications' replies move on
    return 200, [{'id': 0, 'is_processing': True, 'next_token': [{'n_decoded': count}]},
                 {'id': 1, 'is_processing': False}]


def frozen(count):           # a slot "processing" that never moves
    return 200, [{'id': 0, 'is_processing': True, 'next_token': [{'n_decoded': 7}]}]


def test_a_shared_server_busy_with_other_applications_is_not_taken_for_stuck(busy_server):
    subject, state = busy_server
    subject.shared = {'job': None}
    state['slots'] = writing
    assert check(subject) is True


@pytest.mark.parametrize('slots', [frozen, lambda count: (501, None), lambda count: (200, [{'is_processing': False}])])
def test_a_shared_server_whose_slots_do_not_move_is_stuck(busy_server, slots):
    subject, state = busy_server
    subject.shared = {'job': None}
    state['slots'] = slots
    assert check(subject) is False


def test_a_private_server_has_no_other_work_to_wait_for(busy_server):
    subject, state = busy_server
    state['slots'] = writing
    assert check(subject) is False and state['reads'] == 0


def test_a_process_that_does_not_end_still_lets_go_of_its_log_and_job(tmp_path, monkeypatch):
    class Unkillable:
        pid = 1234

        def poll(self):
            return None

        def terminate(self):
            pass

        def kill(self):
            pass

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired('llama-server', timeout)
    closed = []
    monkeypatch.setattr(shared_server, 'close_job', closed.append)
    subject = runtime.OwnedLlama(Config(provider='local'))
    subject.process, subject.job = Unkillable(), 'job handle'
    subject.log = (tmp_path / 'llama-server.log').open('w')
    log = subject.log
    runtime._RUNNING.add(subject.process)
    try:
        subject.kill()
        assert subject.process is None and subject.job is None and subject.url is None
        assert log.closed and closed == ['job handle']
        assert any(isinstance(p, Unkillable) for p in runtime._RUNNING)    # stop_all tries again at exit
    finally:
        runtime._RUNNING.difference_update([p for p in runtime._RUNNING if isinstance(p, Unkillable)])


@windows
def test_a_stuck_shared_server_is_ended_although_another_application_holds_it(servers):
    app, started = servers
    first, second = app(), app()

    def ensure(subject):
        return asyncio.run(subject.runtime.ensure(threading.Event(), lambda *a: None))
    url, _ = ensure(first)
    assert ensure(second)[0] == url and len(started) == 1
    second.runtime.kill()
    assert started[0].wait(timeout=10) is not None
    assert shared_server.read(second.config) is None       # nobody else joins the dead one
    assert ensure(first)[0] != url and len(started) == 2   # the other application gets a new one
