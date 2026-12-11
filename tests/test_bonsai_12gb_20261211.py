"""Bonsai 2.5 27B (ternary) is the local model for a 12 GB graphics card (user 2026-12-11:
49/50 on the PyFigures file-MCP suite at 37 s per request), with its tested Q2_0 file."""
from qtpy_ai_sidecar import discover, hardware

BONSAI = 'prism-ml/Ternary-Bonsai-2.5-27B-GGUF'


def test_12_gb_card_gets_bonsai():
    for gib in (11.99, 12.0, 16.0):
        assert hardware.recommended_model(gpu_gib=gib, ram_gib=32)[0] == BONSAI


def test_other_cards_keep_their_models():
    assert hardware.recommended_model(gpu_gib=24, ram_gib=16)[0] == 'lmstudio-community/Qwen3.8-27B-GGUF'
    assert hardware.recommended_model(gpu_gib=24, ram_gib=64)[0] == 'lmstudio-community/Qwen4-35B-A3B-GGUF'
    assert hardware.recommended_model(gpu_gib=8, ram_gib=32)[0] == 'lmstudio-community/Qwen3.5-9B-GGUF'
    assert hardware.recommended_model(gpu_gib=None, ram_gib=32)[0] == 'lmstudio-community/Qwen3.5-4B-GGUF'


def test_the_tested_q2_0_file_is_picked_never_mtp_or_the_smallest():
    names = ['Ternary-Bonsai-2.5-27B-PQ2_0-mtp.gguf', 'Ternary-Bonsai-2.5-27B-PQ2_0.gguf',
             'Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf', 'Ternary-Bonsai-2.5-27B-PTQ1_0.gguf',
             'Ternary-Bonsai-2.5-27B-Q2_0-mtp.gguf', 'Ternary-Bonsai-2.5-27B-Q2_0.gguf']
    assert sorted(names, key=hardware.file_order(BONSAI))[0] == 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'
    items = [(n, f'C:/models/prism-ml/Ternary-Bonsai-2.5-27B-GGUF/{n}') for n in names]
    assert discover.pick_model(items, BONSAI).endswith('/Ternary-Bonsai-2.5-27B-Q2_0.gguf')


def test_other_repositories_still_prefer_q4_k_m():
    order = hardware.file_order('lmstudio-community/Qwen3.5-9B-GGUF')
    assert sorted(['Qwen3.5-9B-Q8_0.gguf', 'Qwen3.5-9B-Q4_K_M.gguf'], key=order)[0] == 'Qwen3.5-9B-Q4_K_M.gguf'


def test_its_image_reader_is_never_taken_for_the_model(tmp_path):
    """Bonsai names it '...-mmproj-BF16.gguf'; local_models gives names without .gguf."""
    folder = tmp_path / 'prism-ml' / 'Ternary-Bonsai-2.5-27B-GGUF'
    folder.mkdir(parents=True)
    for n in ('Ternary-Bonsai-2.5-27B-mmproj-BF16.gguf', 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'):
        (folder / n).write_bytes(b'GGUF')
    found = discover.find_models([tmp_path])
    assert [p.name for p in found] == ['Ternary-Bonsai-2.5-27B-Q2_0.gguf']
    stems = [(p.stem, p) for p in folder.iterdir()]
    assert discover.pick_model(stems, BONSAI).name == 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'


def test_its_smallest_image_reader_is_loaded(tmp_path):
    from qtpy_ai_sidecar.runtime import vision_projector
    model = tmp_path / 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'
    model.write_bytes(b'GGUF')
    (tmp_path / 'Ternary-Bonsai-2.5-27B-mmproj-BF16.gguf').write_bytes(b'x' * 900)
    (tmp_path / 'Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf').write_bytes(b'x' * 600)
    assert vision_projector({'model': str(model)}).name == 'Ternary-Bonsai-2.5-27B-mmproj-Q8_0.gguf'


def test_bonsai_architecture_is_checked_against_llama_cpp():
    assert hardware.MODEL_NAMES[BONSAI] == ('qwen35', 'qwen35')
    assert hardware.DOWNLOAD_GB[BONSAI] == 8
