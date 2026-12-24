"""Each model keeps its own sampling defaults (user, 2026-12-24): the chat sent
temperature 0.2, and mistral-5-nano answered every request with HTTP 400 "temperature is
controlled by reasoning_effort for this model; omit it or use 1.0". A fake server on
127.0.0.1 answers: no provider is called."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from qtpy_ai_sidecar import embeddings as E
from qtpy_ai_sidecar.backend import ModelClient
from qtpy_ai_sidecar.config import Config

SAMPLING = {'temperature', 'top_p', 'top_k', 'min_p', 'seed', 'presence_penalty', 'frequency_penalty',
            'repeat_penalty'}


@pytest.fixture
def server(monkeypatch):
    """(address, the requests received); refuses a temperature as mistral-5-nano does."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            received.append(body)
            self.send_response(400 if 'temperature' in body else 200)
            self.end_headers()
            if 'temperature' in body:
                self.wfile.write(b'{"message": "temperature is controlled by reasoning_effort for this model"}')
            elif body.get('stream'):
                chunk = {'choices': [{'delta': {'content': 'Hello'}, 'finish_reason': 'stop'}]}
                self.wfile.write(f'data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n'.encode())
            else:
                self.wfile.write(json.dumps({'choices': [{'message': {'content': 'a cell'}}]}).encode())
    http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    monkeypatch.setenv('SIDECAR_TEST_KEY', 'test-not-a-real-api-key')
    yield f'http://127.0.0.1:{http.server_port}/v1', received
    http.shutdown()
    http.server_close()


@pytest.mark.parametrize('provider', ['mistral', 'openai', 'openrouter', 'groq', 'nvidia', 'compatible'])
def test_the_chat_sends_no_sampling_setting(server, provider):
    url, received = server
    config = Config(provider=provider, base_url=url, model='mistral-5-nano', api_key_env='SIDECAR_TEST_KEY')
    answer, _ = asyncio.run(ModelClient(config).complete(
        [{'role': 'user', 'content': 'Hi'}], [], threading.Event(), lambda *a: None))
    assert answer['content'] == 'Hello' and len(received) == 1
    assert not SAMPLING & set(received[0]) and 'reasoning_effort' not in received[0]


def test_nor_do_image_descriptions(server):
    url, received = server
    vision = E.Embedder({'source': 'local', 'model': 'm', 'base_url': url, 'vision_model': 'mistral-5-nano'})
    assert vision.describe(b'jpeg', 'Describe it.') == 'a cell'
    assert not SAMPLING & set(received[0])
