"""Bonsai's 1-bit file (PTQ1_0) needs PrismML's own llama.cpp. The sidecar uses that build, with
that file, only when the build is already on the computer; it never downloads it, and without it
the 1-bit files are never chosen (user 2026-12-11)."""
import sys
from pathlib import Path

from qtpy_ai_sidecar import discover, hardware
from qtpy_ai_sidecar.config import Config

BONSAI = 'prism-ml/Ternary-Bonsai-2.5-27B-GGUF'
Q2 = 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'
PTQ1 = 'Ternary-Bonsai-2.5-27B-PTQ1_0.gguf'


def build(folder, prism):
    folder.mkdir(parents=True)
    exe = folder / ('llama-server.exe' if sys.platform == 'win32' else 'llama-server')   # what find_runtimes looks for
    exe.write_bytes(b'')
    exe.chmod(0o755)
    (folder / 'ggml-base.dll').write_bytes(b'\0q2_0\0' + (b'ptq1_0\0pq2_0\0' if prism else b''))
    return exe


def models(tmp_path, *names):
    folder = tmp_path / 'models' / 'prism-ml' / 'Ternary-Bonsai-2.5-27B-GGUF'
    folder.mkdir(parents=True, exist_ok=True)
    return [(Path(n).stem, folder / n) for n in names]


def test_recognises_a_prism_build(tmp_path):
    assert discover.reads_prism(build(tmp_path / 'llama_prism' / 'b12368', prism=True))
    assert not discover.reads_prism(build(tmp_path / 'official' / 'b12977', prism=False))


def test_without_prism_the_1bit_file_is_never_picked(tmp_path):
    only_1bit = models(tmp_path, PTQ1)
    assert discover.pick_model(only_1bit, BONSAI) is None
    both = models(tmp_path, PTQ1, Q2)
    assert discover.pick_model(both, BONSAI).name == Q2


def test_with_prism_the_1bit_file_is_picked(tmp_path):
    both = models(tmp_path, PTQ1, Q2, 'Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf')
    assert discover.pick_model(both, BONSAI, prism=True).name == PTQ1


def test_prism_build_is_found_only_in_the_places_looked_at(tmp_path, monkeypatch):
    exe = build(tmp_path / 'home' / 'llama_prism' / 'b12368', prism=True)
    monkeypatch.setattr(discover, 'works', lambda e: (True, ''))
    monkeypatch.setattr(discover, 'runtime_folders', lambda storage=None: [])
    monkeypatch.setattr(discover, 'prism_folders', lambda: [tmp_path / 'home' / 'llama_prism'])
    assert discover.find_prism_runtime() == exe
    monkeypatch.setattr(discover, 'prism_folders', lambda: [])
    assert discover.find_prism_runtime() is None


def _plan(tmp_path, monkeypatch, prism_here, files):
    exe = build(tmp_path / 'llama_prism' / 'b12368', prism=True)
    official = build(tmp_path / 'runtimes' / 'llama-b12977-bin-win-cuda-x64', prism=False)
    monkeypatch.setattr(discover, 'recommendation', lambda: (BONSAI, '12 GB', 12.0, False))
    monkeypatch.setattr(discover, 'find_prism_runtime', lambda storage=None: exe if prism_here else None)
    monkeypatch.setattr(discover, 'local_models', lambda storage=None: [
        {'name': n, 'path': p, 'source': 'LM Studio', 'gb': 6} for n, p in models(tmp_path, *files)])
    monkeypatch.setattr(discover, 'find_runtimes', lambda folders: [official])
    monkeypatch.setattr(discover, 'works', lambda e: (True, ''))
    monkeypatch.setattr(discover, 'model_names', lambda path: ('qwen35', 'qwen35'))
    return discover.plan(Config(state_dir=str(tmp_path / 'state'))), exe, official


def test_plan_pairs_the_1bit_file_with_the_prism_build(tmp_path, monkeypatch):
    p, exe, _ = _plan(tmp_path, monkeypatch, True, [PTQ1, Q2])
    assert p['model'].name == PTQ1 and p['executable'] == exe and p['download_runtime'] is None


def test_plan_without_prism_uses_q2_and_the_official_build(tmp_path, monkeypatch):
    p, _, official = _plan(tmp_path, monkeypatch, False, [PTQ1, Q2])
    assert p['model'].name == Q2 and p['executable'] == official


def test_download_takes_the_1bit_file_only_with_prism_here():
    files = [{'name': n, 'size': s} for n, s in ((Q2, 7.15), (PTQ1, 5.58), ('Ternary-Bonsai-2.5-27B-PQ2_0.gguf', 6.76))]
    for prism, expected in ((False, Q2), (True, PTQ1)):
        main = [f for f in files if prism or not hardware.needs_prism(f['name'])]
        order = hardware.file_order(BONSAI, prism)
        assert sorted(main, key=lambda f: (order(f['name'])[:4], f['size']))[0]['name'] == expected


def test_load_error_says_the_file_needs_prism(tmp_path):
    from qtpy_ai_sidecar.runtime import OwnedLlama
    log = tmp_path / 'llama-server.log'
    log.write_text("E gguf_init_from_reader: tensor 'output.weight' has invalid ggml type 143. should be in [0, 44)\n"
                   'E srv load_model: failed to load model\n', encoding='utf-8')
    owned = OwnedLlama(Config(state_dir=str(tmp_path)))
    owned.log = log.open('a', encoding='utf-8')
    try:
        assert "PrismML's own llama.cpp" in owned.exit_reason(log)
    finally:
        owned.log.close()
