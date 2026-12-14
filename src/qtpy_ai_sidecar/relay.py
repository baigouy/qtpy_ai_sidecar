"""Developer relay: the chat's "model" is a person or a coding agent (Claude Code) answering by hand.

For debugging an application's tools (user, 2026-12-14): the sidecar sends its requests to a
small OpenAI-compatible server on this computer; each one is written to a folder and the
server waits for the answer file, sending keep-alives meanwhile. No API call, no key; every
request and answer is kept, so a session can become a recorded test.

    folder/inbox/req_0001.json   the request as sent (messages, tools)
    folder/inbox/req_0001.txt    readable: what changed in the system prompt / tools, then
                                 the new messages since the last answer
    folder/outbox/resp_0001.json the answer: {"content": "...",
                                 "tool_calls": [{"name": "...", "arguments": {...}}]}
                                 (renamed sent_0001.json once sent)

The developer answers with the command line:
    python -m qtpy_ai_sidecar.relay wait   FOLDER          waits for the next request, prints it
    python -m qtpy_ai_sidecar.relay show   FOLDER [N]      a request (default: the last), with the
                                                           tool results decoded
    python -m qtpy_ai_sidecar.relay reply  FOLDER N FILE   FILE holds the answer JSON
    python -m qtpy_ai_sidecar.relay serve  FOLDER [PORT]   a standalone server (else the sidecar
                                                           starts one in the application)

The conversation goes to whoever answers: the sidecar counts the relay as online.
"""
import itertools
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MODEL = 'claude-code'
PORT = 8765
URL = f'http://127.0.0.1:{PORT}/v1'
LABEL = 'Developer relay (answered by Claude Code)'
ENV = 'QTPY_AI_SIDECAR_RELAY'          # =1 lists the relay among the providers
KEEPALIVE_SECONDS = 10

_servers = {}                           # port -> (server, folder)
_lock = threading.Lock()


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(p.get('text', '') if p.get('type') == 'text' else f'[{p.get("type")}]'
                         for p in content if isinstance(p, dict))
    return '' if content is None else str(content)


def readable(payload, previous=None):
    """The request as text: the system prompt and tools when they differ from *previous*
    (the last request's payload), then the messages since the last assistant turn."""
    messages = payload.get('messages') or []
    out = []
    system = '\n\n'.join(_text(m.get('content')) for m in messages if m.get('role') == 'system')
    old_system = '\n\n'.join(_text(m.get('content')) for m in (previous or {}).get('messages') or []
                             if m.get('role') == 'system') if previous else None
    if system != old_system:
        out += ['=== SYSTEM ===', system]
    tools = payload.get('tools') or []
    if previous is None or tools != (previous.get('tools') or []):
        out.append(f'=== TOOLS ({len(tools)}) ===')
        for t in tools:
            f = t.get('function', {})
            out.append(f'- {f.get("name", "")}: {(f.get("description") or "").splitlines()[0][:200] if f.get("description") else ""}')
            out.append('  arguments: ' + json.dumps((f.get('parameters') or {}).get('properties', {}))[:600])
    last = max([i for i, m in enumerate(messages) if m.get('role') == 'assistant'] or [0])
    out.append(f'=== MESSAGES {last}..{len(messages) - 1} (max_tokens {payload.get("max_tokens")}) ===')
    for m in messages[last:]:
        if m.get('role') == 'system':
            continue
        out.append(f'--- {m.get("role")}' + (f' ({m["tool_call_id"]})' if m.get('tool_call_id') else '') + ' ---')
        out.append(_decoded(_text(m.get('content'))) if m.get('role') == 'tool' else _text(m.get('content')))
        for call in m.get('tool_calls') or []:
            f = call.get('function', {})
            out.append(f'  CALL {f.get("name", "")} {f.get("arguments", "")}')
    return '\n'.join(out)


def _decoded(text):
    """A tool result as the sidecar sends it ({"is_error", "content": "<json>"}), made readable."""
    try:
        outer = json.loads(text)
        inner = outer.get('content')
        try:
            inner = json.dumps(json.loads(inner), indent=1, ensure_ascii=False)
        except (TypeError, ValueError):
            pass
        return ('ERROR ' if outer.get('is_error') else '') + str(inner)
    except (TypeError, ValueError, AttributeError):
        return text


def stream_lines(answer, name):
    """The SSE lines of *answer* (content and/or tool_calls), as an OpenAI stream."""
    base = {'id': 'relay-' + name, 'object': 'chat.completion.chunk', 'model': MODEL}
    content = answer.get('content') or ''
    calls = answer.get('tool_calls') or []
    if not content and not calls:
        raise ValueError('An answer needs "content" or "tool_calls".')
    lines = []
    if content:
        lines.append({**base, 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': content}}]})
    for i, call in enumerate(calls):
        if not isinstance(call, dict) or not call.get('name'):
            raise ValueError('Each tool call needs a "name" (and "arguments").')
        arguments = call.get('arguments', {})
        arguments = arguments if isinstance(arguments, str) else json.dumps(arguments)
        lines.append({**base, 'choices': [{'index': 0, 'delta': {'tool_calls': [
            {'index': i, 'id': f'call_{name}_{i}', 'type': 'function',
             'function': {'name': call['name'], 'arguments': arguments}}]}}]})
    lines.append({**base, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls' if calls else 'stop'}],
                  'usage': {'prompt_tokens': 0, 'completion_tokens': len(content) // 4 + 1, 'total_tokens': 0}})
    return ['data: ' + json.dumps(line) + '\n\n' for line in lines] + ['data: [DONE]\n\n']


def _next_number(folder):
    numbers = [int(p.stem[4:]) for p in (folder / 'inbox').glob('req_*.json') if p.stem[4:].isdigit()]
    return max(numbers, default=0) + 1


def make_server(folder, port=PORT):
    """A relay server (not started) writing to *folder*; port 0 picks a free one."""
    folder = Path(folder)
    (folder / 'inbox').mkdir(parents=True, exist_ok=True)
    (folder / 'outbox').mkdir(parents=True, exist_ok=True)
    counter = itertools.count(_next_number(folder))
    state = {'previous': None}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):
            pass

        def _json(self, code, value):
            body = json.dumps(value).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip('/').endswith('/models'):
                self._json(200, {'object': 'list', 'data': [{'id': MODEL, 'object': 'model', 'owned_by': 'relay'}]})
            else:
                self._json(404, {'error': 'not found'})

        def _send(self, text):
            self.wfile.write(text.encode())
            self.wfile.flush()

        def do_POST(self):
            if not self.path.rstrip('/').endswith('/chat/completions'):
                self._json(404, {'error': 'not found'})
                return
            body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
            # whoever answers reads the request: a web page must not be able to send one. A
            # browser asks first (a preflight, never granted here) for application/json, and
            # the Host check stops a site whose name was re-pointed at 127.0.0.1
            host = urlsplit('//' + (self.headers.get('Host') or '')).hostname
            if (self.headers.get_content_type() != 'application/json'
                    or host not in ('127.0.0.1', 'localhost', '::1')):
                self._json(403, {'error': 'only local application/json requests'})
                return
            payload = json.loads(body or b'{}')
            with _lock:
                name = f'{next(counter):04d}'
                previous, state['previous'] = state['previous'], payload
            inbox, outbox = folder / 'inbox', folder / 'outbox'
            # the .txt first: wait() and show() find a request by its .json, then read the .txt
            (inbox / f'req_{name}.txt').write_text(readable(payload, previous), encoding='utf-8')
            (inbox / f'req_{name}.json').write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding='utf-8')
            (inbox / 'latest.txt').write_text(name, encoding='utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'close')
            self.end_headers()
            answer_path = outbox / f'resp_{name}.json'
            last = 0.0
            try:
                while True:
                    if answer_path.exists():
                        try:
                            lines = stream_lines(json.loads(answer_path.read_text(encoding='utf-8')), name)
                            break
                        except ValueError as e:         # half-written or wrong: say so, keep waiting
                            (inbox / f'req_{name}.answer_error').write_text(str(e), encoding='utf-8')
                            answer_path.rename(outbox / f'bad_{name}_{int(time.time())}.json')
                    if time.monotonic() - last > KEEPALIVE_SECONDS:
                        self._send(': waiting for the developer\n\n')
                        last = time.monotonic()
                    time.sleep(0.3)
                for line in lines:
                    self._send(line)
                answer_path.replace(outbox / f'sent_{name}.json')
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                (inbox / f'req_{name}.cancelled').write_text('The chat stopped waiting (Stop, timeout or closed).',
                                                             encoding='utf-8')

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    return server


def ensure_running(folder, base_url=URL):
    """Start the relay in this process (once per port) and return its base URL. A relay
    already serving that port (a standalone `serve`) is used as it is."""
    port = urlsplit(base_url).port or PORT
    with _lock:
        if port in _servers:
            return base_url
        try:
            server = make_server(folder, port)
        except OSError:
            if _is_relay(base_url):
                return base_url
            raise RuntimeError(f'Port {port} is used by another program: the developer relay cannot start.') from None
        threading.Thread(target=server.serve_forever, name='sidecar-relay', daemon=True).start()
        _servers[port] = (server, Path(folder))
    return base_url


def stop_all():
    with _lock:
        for server, _folder in _servers.values():
            server.shutdown()
            server.server_close()
        _servers.clear()


def _is_relay(base_url):
    import httpx
    try:
        reply = httpx.get(base_url.rstrip('/') + '/models', timeout=2)
        return any(m.get('id') == MODEL for m in reply.json().get('data', []))
    except Exception:
        return False


def folder_for(config):
    return config.storage() / 'relay'


def listed(config=None):
    """Whether the connection dialog offers the relay: when asked for (QTPY_AI_SIDECAR_RELAY=1)
    or already in use."""
    import os
    return os.environ.get(ENV) == '1' or getattr(config, 'provider', '') == 'relay'


# ---- the developer's side ---------------------------------------------------------------

def _latest(folder):
    numbers = sorted(int(p.stem[4:]) for p in (Path(folder) / 'inbox').glob('req_*.json') if p.stem[4:].isdigit())
    return f'{numbers[-1]:04d}' if numbers else None


def show(folder, name=None):
    name = name or _latest(folder)
    if not name:
        return 'No request yet.'
    name = f'{int(name):04d}'
    text = (Path(folder) / 'inbox' / f'req_{name}.txt').read_text(encoding='utf-8')
    answered = (Path(folder) / 'outbox' / f'sent_{name}.json').exists()
    return f'REQUEST {name}' + (' (answered)' if answered else '') + '\n' + text


def _pending(folder, name):
    """Whether request *name* still has no answer (nor was cancelled)."""
    return not any((folder / sub).exists() for sub in (f'outbox/resp_{name}.json', f'outbox/sent_{name}.json',
                                                       f'inbox/req_{name}.cancelled'))


def wait(folder, after=None, timeout=None):
    """Block until a request newer than *after* is there, then return it as text. Without
    *after*: the last request if it has no answer yet (it may have arrived before this call),
    else the next one."""
    folder = Path(folder)
    if not after:
        latest = _latest(folder)
        after = int(latest or 0) - bool(latest and _pending(folder, latest))
    after = int(after)
    started = time.monotonic()
    while timeout is None or time.monotonic() - started < timeout:
        latest = _latest(folder)
        if latest and int(latest) > after:
            time.sleep(0.2)
            return show(folder, latest)
        time.sleep(0.5)
    return None


def reply(folder, name, answer):
    """Write the answer to request *name*; checked first, so a wrong answer never reaches the chat."""
    if isinstance(answer, str):
        answer = json.loads(answer)
    name = f'{int(name):04d}'
    stream_lines(answer, name)                # raises ValueError when it is not a valid answer
    target = Path(folder) / 'outbox' / f'resp_{name}.json'
    partial = target.with_suffix('.part')
    partial.write_text(json.dumps(answer, ensure_ascii=False), encoding='utf-8')
    partial.replace(target)
    return target


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ('serve', 'show', 'wait', 'reply'):
        print(__doc__)
        return 2
    command, folder = argv[0], Path(argv[1])
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if command == 'serve':
        port = int(argv[2]) if len(argv) > 2 else PORT
        server = make_server(folder, port)
        print(f'relay on http://127.0.0.1:{server.server_address[1]}/v1, model {MODEL}, folder {folder}', flush=True)
        server.serve_forever()
    elif command == 'show':
        print(show(folder, argv[2] if len(argv) > 2 else None))
    elif command == 'wait':
        print(wait(folder, argv[2] if len(argv) > 2 else None))
    else:
        if len(argv) < 4:
            print('reply FOLDER N FILE')
            return 2
        print(reply(folder, argv[2], Path(argv[3]).read_text(encoding='utf-8')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
