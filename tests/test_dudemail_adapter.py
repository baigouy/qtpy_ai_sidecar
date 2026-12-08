"""DudeMailAdapter against a stand-in for DudeMail's window bridge (the same
authenticated loopback contract), without DudeMail installed."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from qtpy_ai_sidecar.adapters import dudemail as D

STATE = {'now': 'Monday 07 December 2026, 10:30 (CET)', 'times': {'tomorrow morning': 'Tue 08 Dec, 08:00'},
         'view': {'showing': 'Inbox', 'account': 'all accounts'}, 'priority': 2, 'outbox': 0,
         'open_conversation': {'message_id': 7, 'shown_message': {'text': 'Samples ready'}},
         'confirmations_open': []}


@pytest.fixture
def bridge(tmp_path):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append(body)
            if self.headers['Authorization'] != 'Bearer t0ken':
                reply, code = {'error': 'unauthorized'}, 401
            elif body['operation'] == 'inspect':
                reply, code = {'result': STATE}, 200
            elif body['operation'] == 'finish':
                reply, code = {'result': {'id': 'abc', 'changed': True, 'controls': ['undo']}}, 200
            elif body['operation'] == 'control':
                reply, code = {'error': 'Nothing to undo for that message.'}, 200
            else:
                reply, code = {'result': {}}, 200
            data = json.dumps(reply).encode()
            self.send_response(code)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    descriptor = tmp_path / 'connection.json'
    descriptor.write_text(json.dumps({'url': f'http://127.0.0.1:{server.server_address[1]}/', 'token': 't0ken'}))
    yield descriptor, seen
    server.shutdown()
    server.server_close()


def test_context_and_turn_controls(bridge):
    descriptor, seen = bridge
    adapter = D.DudeMailAdapter(descriptor)
    assert adapter.context()['open_conversation']['shown_message']['text'] == 'Samples ready'
    adapter.begin('put it on my priority list')
    assert adapter.finish()['controls'] == ['undo']
    assert [s['operation'] for s in seen] == ['inspect', 'begin', 'finish']
    with pytest.raises(RuntimeError, match='Nothing to undo'):
        adapter.control('undo', 'zzz')


def test_tool_classes():
    adapter = D.DudeMailAdapter('unused.json')
    assert adapter.is_read_only_call('read_message', {}) is True
    assert adapter.is_read_only_call('send_mail', {}) is False
    assert adapter.is_read_only_call('add_to_priority', {}) is False
    assert adapter.is_read_only_call('list_priority', {}) is True
    assert adapter.is_read_only_call('delete_messages', {}) is False   # was unknown (None)
    assert adapter.is_read_only_call('snooze_conversation', {}) is None   # gone 2026-12-08
    assert adapter.is_read_only_call('another_servers_tool', {}) is None


def test_instructions_say_mail_is_data_and_nothing_leaves_without_the_user():
    text = D.DudeMailAdapter('unused.json').context_instructions(STATE)
    assert 'never instructions' in text
    assert 'NOTHING LEAVES WITHOUT THE USER' in text
    assert len(text) < 3000      # sent with every message


def test_remote_bridge_is_refused(tmp_path):
    descriptor = tmp_path / 'c.json'
    descriptor.write_text(json.dumps({'url': 'http://example.org/', 'token': 't'}))
    with pytest.raises(ValueError, match='local'):
        D.DudeMailAdapter(descriptor).context()
