"""A whole PDF in a local model's long context (2026-12-07, Qwen4 35B-A3B at 327,680 tokens).
Fakes only: no model, no server."""
import asyncio
import json
import subprocess
import threading
from types import SimpleNamespace

import pytest

from qtpy_ai_sidecar import backend, vision
from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.engine import Engine, WHOLE_DOCUMENT, size_estimate
from qtpy_ai_sidecar.runtime import OwnedLlama, kv_cache_type, vision_projector

DOCUMENT = WHOLE_DOCUMENT + ' {"title": "T"}]\n' + 'a line of the thesis\n' * 5000     # ~105,000 characters


class Hub:
    instructions = []

    def __init__(self, text):
        self.text = text
        self.tools = {'id': ('demo', None, SimpleNamespace(name='read_it', annotations=SimpleNamespace(readOnlyHint=True)))}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    def model_tools(self):
        return []

    def direct_ids(self):
        return {'read_it': 'id'}

    def is_discovery(self, ident):
        return False

    async def execute(self, *a):
        return {'is_error': False, 'content': self.text}


class Model:
    def __init__(self):
        self.sent = []

    async def complete(self, messages, tools, cancel, emit, **kw):
        self.sent.append(messages)
        if len(self.sent) == 1:
            call = {'id': '1', 'type': 'function', 'function': {'name': 'read_it', 'arguments': '{}'}}
            return {'role': 'assistant', 'content': '', 'tool_calls': [call]}, {}
        return {'role': 'assistant', 'content': 'Read.'}, {}


def _chat(tmp_path, text, context_tokens=131072):
    model, hub = Model(), Hub(text)
    engine = Engine(Config(state_dir=str(tmp_path), context_tokens=context_tokens), backend=model,
                    hub_factory=lambda *a: hub)
    asyncio.run(engine.turn('Read the thesis', lambda *a: None))
    return engine, model


def _tool_message(messages):
    return next(m for m in messages if m['role'] == 'tool')['content']


def test_a_whole_document_is_sent_in_full_and_stays_for_the_next_question(tmp_path):
    engine, model = _chat(tmp_path, DOCUMENT)
    assert _tool_message(model.sent[1]) == DOCUMENT
    asyncio.run(engine.turn('And chapter 8?', lambda *a: None))
    first, later = backend.cache_friendly(model.sent[1]), backend.cache_friendly(model.sent[2])
    assert _tool_message(later).startswith(DOCUMENT)
    # the prompt up to the document is unchanged, so a local model does not read it again
    end = next(i for i, m in enumerate(first) if m['role'] == 'tool')
    assert later[:end] == first[:end] and later[end]['content'].startswith(first[end]['content'])


def test_an_ordinary_long_result_goes_whole_when_it_fits(tmp_path):
    """2026-12-16: the fixed 24,000-character cut is gone."""
    _, model = _chat(tmp_path, 'x' * 100000)
    sent = _tool_message(model.sent[1])
    assert sent.count('x') >= 100000 and '[CUT' not in sent


@pytest.mark.parametrize('characters', [24_001, 90_000, 600_000])
def test_no_fixed_cap_on_tool_results_ever_again(tmp_path, characters):
    """User 2026-12-16, about the 24,000-character cut: "i never asked for that and i don't want
    that". Whatever its size, a result the context holds reaches the model to its last character."""
    text = 'x' * characters + ' THE-END'
    _, model = _chat(tmp_path, text, context_tokens=327680)
    assert 'THE-END' in _tool_message(model.sent[1])


def test_a_result_the_context_cannot_hold_is_cut_and_both_are_told(tmp_path):
    seen = []
    model, hub = Model(), Hub('x' * 200000)
    engine = Engine(Config(state_dir=str(tmp_path), context_tokens=32768), backend=model, hub_factory=lambda *a: hub)
    asyncio.run(engine.turn('Read it', lambda kind, value: seen.append((kind, value))))
    sent = _tool_message(model.sent[1])
    assert 24000 <= len(sent) < 200000 and '[CUT: only the first' in sent
    cut = next(value for kind, value in seen if kind == 'result_cut')
    assert cut['shown'] < cut['total']


def test_a_document_larger_than_the_context_is_cut_and_says_so(tmp_path):
    _, model = _chat(tmp_path, DOCUMENT, context_tokens=32768)
    sent = _tool_message(model.sent[1])
    assert len(sent) < len(DOCUMENT) and '[CUT: only the first' in sent


def test_a_500_page_document_fits_the_estimate_at_327680_tokens():
    message = {'role': 'tool', 'content': WHOLE_DOCUMENT + 'x' * 1_107_098}
    assert size_estimate([message]) + 8192 < 327680


def test_long_prompts_get_more_time_and_ordinary_ones_none():
    assert backend.reading_allowance([{'content': 'hello'}]) == 0
    assert backend.reading_allowance([{'content': 'x' * 1_100_000}]) > 600


def test_long_context_uses_a_q8_kv_cache_and_no_projector(tmp_path, monkeypatch):
    folder = tmp_path / 'Qwen4-35B-A3B-GGUF'
    folder.mkdir()
    model, projector, exe = folder / 'Qwen4.gguf', folder / 'mmproj-Qwen4.gguf', tmp_path / 'llama-server.exe'
    for path in (model, projector, exe):
        path.write_bytes(b'x')
    settings = {'executable': str(exe), 'model': str(model)}
    assert kv_cache_type(settings, 65536) is None and kv_cache_type(settings, 327680) == 'q8_0'
    assert kv_cache_type(dict(settings, cache_type='f16'), 327680) == 'f16'
    assert vision_projector(settings, 65536) == projector and vision_projector(settings, 327680) is None
    assert vision_projector(dict(settings, mmproj=str(projector)), 327680) == projector
    config = Config(state_dir=str(tmp_path), provider='local', context_tokens=327680, runtime=settings)
    assert vision.detect(config) is False
    seen = []

    class Stop(Exception):
        pass

    def popen(command, **kw):
        seen.append(command)
        raise Stop
    monkeypatch.setattr(subprocess, 'Popen', popen)
    with pytest.raises(Stop):
        asyncio.run(OwnedLlama(config).ensure(threading.Event(), lambda *a: None))
    command = seen[0]
    assert command[command.index('-c') + 1] == '327680'
    assert command[command.index('-ctk') + 1] == 'q8_0' and command[command.index('-ctv') + 1] == 'q8_0'
    assert '--mmproj' not in command
