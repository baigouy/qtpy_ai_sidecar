"""Developer relay (user 2026-12-14: "you would behave as the backend model so we can debug
everything efficiently on the fly"): requests go to a folder, answers come back by hand."""
import json
import threading
import time

import httpx
import pytest

from qtpy_ai_sidecar import relay


def _post(port, payload, out):
    with httpx.stream('POST', f'http://127.0.0.1:{port}/v1/chat/completions', json=payload, timeout=30) as r:
        out.extend(line for line in r.iter_lines() if line)


@pytest.fixture
def server(tmp_path):
    srv = relay.make_server(tmp_path, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, tmp_path, srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def _wait_for(path, seconds=10):
    end = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < end, f'{path} never appeared'
        time.sleep(0.05)


def test_a_request_waits_for_the_answer_and_streams_it_back(server):
    srv, folder, port = server
    assert httpx.get(f'http://127.0.0.1:{port}/v1/models').json()['data'][0]['id'] == relay.MODEL
    payload = {'messages': [{'role': 'system', 'content': 'You help.'}, {'role': 'user', 'content': 'add the paper'}],
               'tools': [{'type': 'function', 'function': {'name': 'library', 'description': 'The library.\nmore',
                                                           'parameters': {'properties': {'action': {}}}}}]}
    lines = []
    t = threading.Thread(target=_post, args=(port, payload, lines))
    t.start()
    _wait_for(folder / 'inbox' / 'req_0001.txt')
    text = relay.show(folder)
    assert 'REQUEST 0001' in text and 'add the paper' in text and '- library: The library.' in text
    with pytest.raises(ValueError):
        relay.reply(folder, 1, {'content': ''})              # nothing to send: refused before the chat sees it
    relay.reply(folder, 1, {'content': 'Looking.', 'tool_calls': [{'name': 'library', 'arguments': {'action': 'list'}}]})
    t.join(10)
    chunks = [json.loads(l[5:]) for l in lines if l.startswith('data:') and l != 'data: [DONE]']
    assert chunks[0]['choices'][0]['delta']['content'] == 'Looking.'
    call = chunks[1]['choices'][0]['delta']['tool_calls'][0]
    assert call['function'] == {'name': 'library', 'arguments': '{"action": "list"}'}
    assert chunks[-1]['choices'][0]['finish_reason'] == 'tool_calls'
    assert (folder / 'outbox' / 'sent_0001.json').exists()
    assert '(answered)' in relay.show(folder, 1)


def test_the_second_request_shows_only_what_is_new(server):
    srv, folder, port = server
    base = [{'role': 'system', 'content': 'You help.'}, {'role': 'user', 'content': 'hi'}]
    for n, messages in ((1, base), (2, base + [{'role': 'assistant', 'content': '', 'tool_calls': [
            {'id': 'c1', 'type': 'function', 'function': {'name': 'library', 'arguments': '{}'}}]},
            {'role': 'tool', 'tool_call_id': 'c1', 'content': json.dumps({'is_error': False, 'content': '{"count": 3}'})}])):
        lines = []
        t = threading.Thread(target=_post, args=(port, {'messages': messages}, lines))
        t.start()
        _wait_for(folder / 'inbox' / f'req_{n:04d}.txt')
        relay.reply(folder, n, {'content': 'ok'})
        t.join(10)
    second = (folder / 'inbox' / 'req_0002.txt').read_text(encoding='utf-8')
    assert '=== SYSTEM ===' not in second and 'CALL library {}' in second and '"count": 3' in second


def test_waiting_returns_the_next_request(server):
    srv, folder, port = server
    got = []
    waiter = threading.Thread(target=lambda: got.append(relay.wait(folder, timeout=10)))
    waiter.start()
    time.sleep(0.3)
    t = threading.Thread(target=_post, args=(port, {'messages': [{'role': 'user', 'content': 'ping'}]}, []))
    t.start()
    waiter.join(10)
    assert got and 'ping' in got[0]
    relay.reply(folder, 1, {'content': 'pong'})
    t.join(10)


def test_waiting_after_the_request_arrived_still_returns_it(server):
    """The chat's next request can arrive before `wait` is run: it must not be skipped."""
    srv, folder, port = server
    t = threading.Thread(target=_post, args=(port, {'messages': [{'role': 'user', 'content': 'early'}]}, []))
    t.start()
    _wait_for(folder / 'inbox' / 'req_0001.json')
    got = relay.wait(folder, timeout=5)
    relay.reply(folder, 1, {'content': 'ok'})
    t.join(10)
    assert got and 'early' in got
    assert relay.wait(folder, timeout=1) is None             # answered: not given twice


def test_a_web_page_cannot_post_a_request(server):
    """A page in a browser can POST text to 127.0.0.1 without asking; what it sends would be
    read by whoever answers. Only application/json (which the browser must ask for) is taken."""
    srv, folder, port = server
    url = f'http://127.0.0.1:{port}/v1/chat/completions'
    assert httpx.post(url, content='{"messages": []}', headers={'Content-Type': 'text/plain'}).status_code == 403
    assert httpx.post(url, json={'messages': []}, headers={'Host': 'evil.example'}).status_code == 403
    assert not list((folder / 'inbox').glob('req_*'))


def test_the_relay_is_a_keyless_provider_counted_as_online(tmp_path, monkeypatch):
    from qtpy_ai_sidecar.config import Config
    from qtpy_ai_sidecar.credentials import get_key, key_state
    from qtpy_ai_sidecar.model_choice import running as describe
    config = Config(provider='relay', base_url=relay.URL, model=relay.MODEL, state_dir=str(tmp_path))
    assert get_key(config) is None and key_state(config) is None
    assert config.online_host() == 'the developer relay'       # the chat says the conversation leaves
    assert describe(config).startswith('Developer relay')
    assert relay.folder_for(config) == tmp_path / 'relay'
    with pytest.raises(ValueError):
        Config(provider='relay', base_url='https://example.org/v1', state_dir=str(tmp_path))
    monkeypatch.delenv(relay.ENV, raising=False)
    assert not relay.listed(Config(state_dir=str(tmp_path))) and relay.listed(config)
    monkeypatch.setenv(relay.ENV, '1')
    assert relay.listed(Config(state_dir=str(tmp_path)))
