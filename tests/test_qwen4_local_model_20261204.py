"""User 2026-12-04: Qwen4 35B-A3B in the suggested local models ("locally I would use qwen4"),
and the two problems met running it: LM Studio's llama.cpp (2.69) was too old for it
("unknown pre-tokenizer type: 'qwen4'") and was used anyway, and its 36 GB did not fit a 24 GB
card with -ngl 99. No model runs here: fake GGUF headers, fake llama libraries."""
import asyncio
import struct
import threading
from pathlib import Path

import pytest

from qtpy_ai_sidecar import discover, hardware
from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.runtime import OwnedLlama

QWEN4 = 'lmstudio-community/Qwen4-35B-A3B-GGUF'
Q27 = 'lmstudio-community/Qwen3.8-27B-GGUF'


def _string(text):
    data = text.encode()
    return struct.pack('<Q', len(data)) + data


def _gguf(path, architecture='qwen4exp', pre='qwen4'):
    """A GGUF header as llama.cpp's converter writes it: other keys and a token list first."""
    kvs = [(_string('general.architecture'), 8, _string(architecture)),
           (_string('qwen4exp.block_count'), 4, struct.pack('<I', 41)),
           (_string('general.size'), 12, struct.pack('<d', 35.0)),
           (_string('tokenizer.ggml.tokens'), 9, struct.pack('<IQ', 8, 3) + b''.join(_string(t) for t in 'abc')),
           (_string('tokenizer.ggml.scores'), 9, struct.pack('<IQ', 6, 3) + b'\0' * 12)]
    if pre is not None:
        kvs.append((_string('tokenizer.ggml.pre'), 8, _string(pre)))
    body = b''.join(key + struct.pack('<I', kind) + value for key, kind, value in kvs)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'GGUF' + struct.pack('<IQQ', 3, 0, len(kvs)) + body)
    return path


def _runtime(folder, names=(), fit=True):
    """A llama-server build whose llama library knows these model names."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'llama-server.exe').write_bytes(b'MZ fake')
    known = [b'llama', b'qwen35', b'qwen4exp'] + [n.encode() for n in names]
    (folder / 'llama.dll').write_bytes(b'\0' + b'\0'.join(known) + b'\0')
    (folder / 'llama-common.dll').write_bytes(b'\0LLAMA_ARG_FIT\0' if fit else b'\0LLAMA_ARG_N_GPU_LAYERS\0')
    discover._LIBRARIES.clear()
    return folder / 'llama-server.exe'


def test_the_model_names_come_from_the_gguf_header(tmp_path):
    assert discover.model_names(_gguf(tmp_path / 'm.gguf')) == ('qwen4exp', 'qwen4')
    assert discover.model_names(_gguf(tmp_path / 'n.gguf', 'qwen35', None)) == ('qwen35', '')
    (tmp_path / 'bad.gguf').write_bytes(b'nope')
    assert discover.model_names(tmp_path / 'bad.gguf') == ('', '')
    assert discover.model_names(tmp_path / 'missing.gguf') == ('', '')


def test_a_llama_cpp_that_lacks_the_tokenizer_is_too_old(tmp_path):
    old = _runtime(tmp_path / 'lmstudio-2.69', names=())            # knows qwen4exp, not the qwen4 tokenizer
    new = _runtime(tmp_path / 'b12977', names=('qwen4',))
    assert not discover.reads_model(old, ('qwen4exp', 'qwen4'))     # 'qwen4' inside 'qwen4exp' does not count
    assert discover.reads_model(new, ('qwen4exp', 'qwen4'))
    assert discover.reads_model(old, ('qwen35', 'default'))
    assert discover.reads_model(old, ('', ''))                      # nothing to check: assumed fine
    empty = tmp_path / 'other' / 'llama-server.exe'
    empty.parent.mkdir()
    empty.write_bytes(b'MZ')
    discover._LIBRARIES.clear()
    assert discover.reads_model(empty, ('qwen4exp', 'qwen4'))      # no llama library to look in


def test_a_too_old_llama_cpp_is_skipped_and_a_newer_one_offered(tmp_path, monkeypatch):
    model = _gguf(tmp_path / 'models' / 'lmstudio-community' / 'Qwen4-35B-A3B-GGUF' / 'Qwen4-35B-A3B-Q4_K_M.gguf')
    backends = tmp_path / 'backends'
    _runtime(backends / 'llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.60.0')
    _runtime(backends / 'llama.cpp-win-x86_64-vulkan-avx2-2.62.1')
    _runtime(backends / 'llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.69.0')
    monkeypatch.setattr(discover, 'runtime_folders', lambda storage=None: [backends])
    monkeypatch.setattr(discover, 'find_runtimes', lambda folders: list(backends.rglob('llama-server.exe')))
    monkeypatch.setattr(discover, 'library_folders', lambda p: ([], []))
    monkeypatch.setattr(discover, 'recommendation', lambda: (QWEN4, 'Qwen4', 24, False))
    monkeypatch.setattr(discover, 'works', lambda exe: pytest.fail('a too old build is not even started'))
    p = discover.plan(Config(application='Demo', state_dir=str(tmp_path / 'state')), model, 'Qwen4')
    assert p['executable'] is None and p['download_runtime']
    # the newest is looked at; the older builds of the same folder are too old as well
    assert len(p['problems']) == 1 and '2.69.0' in p['problems'][0] and 'too old for this model' in p['problems'][0]
    assert 'llama.cpp' in discover.download_text(p)
    # a newer build on this computer is used instead, nothing downloaded
    _runtime(tmp_path / 'backends' / 'llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.70.0', names=('qwen4',))
    monkeypatch.setattr(discover, 'works', lambda exe: (True, ''))
    p = discover.plan(Config(application='Demo', state_dir=str(tmp_path / 'state')), model, 'Qwen4')
    assert p['executable'].parent.name.endswith('2.70.0') and not p['download_runtime']


def test_a_model_to_download_is_checked_against_llama_cpp_too(tmp_path, monkeypatch):
    backends = tmp_path / 'backends'
    _runtime(backends / 'llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.69.0')
    monkeypatch.setattr(discover, 'runtime_folders', lambda storage=None: [backends])
    monkeypatch.setattr(discover, 'find_runtimes', lambda folders: list(backends.rglob('llama-server.exe')))
    monkeypatch.setattr(discover, 'library_folders', lambda p: ([], []))
    monkeypatch.setattr(discover, 'local_models', lambda storage=None: [])
    monkeypatch.setattr(discover, 'recommendation', lambda: (QWEN4, 'Qwen4', 24, False))
    p = discover.plan(Config(application='Demo', state_dir=str(tmp_path / 'state')))
    assert p['download_model'] == QWEN4 and p['download_runtime']
    text = discover.download_text(p)
    assert 'Qwen4-35B-A3B' in text and '37 GB' in text and 'llama.cpp' in text


@pytest.mark.parametrize('gpu, ram, repo', [(24, 31.4, QWEN4), (24, 16, Q27), (24, None, Q27), (20, 64, QWEN4),
                                            (16, 64, 'lmstudio-community/Qwen3.5-9B-GGUF')])
def test_qwen4_is_suggested_when_the_computer_has_the_memory(gpu, ram, repo):
    assert hardware.recommended_model(gpu_gib=gpu, ram_gib=ram)[0] == repo


def test_qwen4_gets_the_64k_context_it_was_tested_with(tmp_path):
    config = Config(application='Demo', state_dir=str(tmp_path))
    discover.apply(config, tmp_path / 'Qwen4-35B-A3B-Q4_K_M.gguf', tmp_path / 'llama-server.exe')
    assert config.context_tokens == 65536


def _command(monkeypatch, tmp_path, executable, **runtime):
    import qtpy_ai_sidecar.runtime as module
    model = tmp_path / 'test.gguf'
    model.write_bytes(b'GGUF')
    seen = []

    class Process:
        def __init__(self, command, **kwargs):
            seen.extend(command)

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, **kwargs):
            pass

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, *args, **kwargs):
            return type('Response', (), {'status_code': 200, 'json': lambda self: {}})()

    monkeypatch.setattr(module.subprocess, 'Popen', Process)
    monkeypatch.setattr(module.httpx, 'AsyncClient', Client)
    monkeypatch.setattr(module, 'tie_to_this_process', lambda process: None)
    config = Config(state_dir=str(tmp_path / 'state'),
                    runtime={'executable': str(executable), 'model': str(model), **runtime})
    llama = OwnedLlama(config)
    asyncio.run(llama.ensure(threading.Event(), lambda *args: None))
    llama.stop()
    return seen


def test_llama_cpp_fits_a_model_larger_than_the_card_by_itself(monkeypatch, tmp_path):
    fits = _runtime(tmp_path / 'b12977', fit=True)
    assert '-ngl' not in _command(monkeypatch, tmp_path, fits, gpu_layers=99)
    seen = _command(monkeypatch, tmp_path, fits, gpu_layers=20)            # a number chosen by hand stays
    assert seen[seen.index('-ngl') + 1] == '20'
    seen = _command(monkeypatch, tmp_path, fits, gpu_layers=99, force_cpu=True)
    assert seen[seen.index('-ngl') + 1] == '0'
    older = _runtime(tmp_path / 'older', fit=False)                         # no --fit: all layers asked as before
    seen = _command(monkeypatch, tmp_path, older, gpu_layers=99)
    assert seen[seen.index('-ngl') + 1] == '99'


def test_a_too_old_llama_cpp_says_so_and_what_to_do(tmp_path):
    log = tmp_path / 'llama-server.log'
    log.write_text("E llama_model_load: error loading model: error loading model vocabulary: unknown pre-tokenizer "
                   "type: 'qwen4'\nE common_init_: failed to load model 'x.gguf'\nI srv operator(): cleaning up\n"
                   "E srv server_run_i: exiting due to model loading error\n", encoding='utf-8')
    llama = OwnedLlama(Config(state_dir=str(tmp_path)))
    llama.log = open(tmp_path / 'other.log', 'w', encoding='utf-8')
    reason = llama.exit_reason(log)
    llama.log.close()
    assert reason.startswith('This llama.cpp is too old for this model') and 'Model button' in reason
