"""Which local model fits this computer: its graphics memory (NVIDIA, read with nvidia-smi)
or, on Apple Silicon, its unified memory. Nothing is sent anywhere."""
import os
import platform
import shutil
from pathlib import Path
import subprocess

# repository, label, the memory it needs to run with the chat's 64k context (GiB, Q4_K_M)
LOCAL_MODELS = [
    # PyFigures file-MCP suite 2026-12-04: 48/50 like the 27B, faster per request (about 3B
    # parameters work per word); its 36 GB file is larger than the graphics memory: llama.cpp
    # keeps part of it in the system memory (its --fit), hence the RAM it needs below
    ('lmstudio-community/Qwen4-35B-A3B-GGUF',
     'Qwen4 35B-A3B: best and fastest, needs about 20 GB of graphics memory and 32 GB of system memory', 20),
    # kept by the user 2026-12-08 over Muse-Glimmer 30B (file-MCP suite 50/50 vs 48/50)
    ('lmstudio-community/Qwen3.8-27B-GGUF', 'Qwen3.8 27B: best results, needs about 20 GB of graphics memory', 20),
    # user 2026-12-11: the 12 GB model. File-MCP suite 49/50 at 37 s per request, the fastest
    # local model so far; a ternary 27B (Qwen3.5 base) of 7 GB, 11.7 GB in use with the 64k
    # context. 11.5: a "12 GB" card reports a little under 12 GiB. Too slow on the processor alone
    ('prism-ml/Ternary-Bonsai-2.5-27B-GGUF',
     'Bonsai 2.5 27B (ternary): fast, about 12 GB of graphics memory', 11.5),
    ('lmstudio-community/Qwen3.5-9B-GGUF', 'Qwen3.5 9B: single requests, about 8 GB of graphics memory', 8),
    ('lmstudio-community/Qwen3.5-4B-GGUF', 'Qwen3.5 4B: small graphics cards or no graphics card (slow)', 0),
]
# a model no longer offered (repository -> the one that replaced it): one already on this computer
# is still used in its replacement's place rather than downloading the replacement
RETIRED = {}
# system memory a model also needs (GiB; total as the system reports it, so a "32 GB" computer
# shows about 31); on Apple Silicon, the unified memory it needs instead of the graphics memory
SYSTEM_MEMORY = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 28}
# Bonsai: never suggested on Apple Silicon (its ternary Q2_0 untested on Metal; only an NVIDIA
# card was measured, the processor alone is far too slow)
UNIFIED_MEMORY = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 42, 'prism-ml/Ternary-Bonsai-2.5-27B-GGUF': 10**6}
# what llama.cpp must know to read the model (GGUF general.architecture, tokenizer.ggml.pre):
# checked before a model is downloaded, against the llama.cpp builds on this computer
MODEL_NAMES = {'lmstudio-community/Qwen4-35B-A3B-GGUF': ('qwen4exp', 'qwen4'),
               'prism-ml/Ternary-Bonsai-2.5-27B-GGUF': ('qwen35', 'qwen35')}
# the file to use when a repository has no Q4_K_M (the one tested; never the -mtp variants)
PREFERRED_FILE = {'prism-ml/Ternary-Bonsai-2.5-27B-GGUF': 'Ternary-Bonsai-2.5-27B-Q2_0.gguf'}
# approximate download (Q4_K_M model + its vision projector), GB
DOWNLOAD_GB = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 37, 'lmstudio-community/Qwen3.8-27B-GGUF': 18,
               'prism-ml/Ternary-Bonsai-2.5-27B-GGUF': 8,
               'lmstudio-community/Qwen3.5-9B-GGUF': 7, 'lmstudio-community/Qwen3.5-4B-GGUF': 3}


# Bonsai's 1-bit file (PTQ1_0) and PQ2_0 use ggml types only PrismML's own llama.cpp knows
# (type 143: "invalid ggml type" in the official and LM Studio builds). With that build: 1.4 GB
# less graphics memory than the Q2_0 file at the same context (2026-12-11, 4 slots: 11.9 vs
# 13.3 GB at 64k, 13.6 vs 15.0 at 90k). The sidecar never downloads that llama.cpp; it uses
# it, with the 1-bit file, only when the build is already on the computer (user 2026-12-11)
PRISM_FILE = {'prism-ml/Ternary-Bonsai-2.5-27B-GGUF': 'Ternary-Bonsai-2.5-27B-PTQ1_0.gguf'}
PRISM_TYPES = ('ptq1_0', 'pq2_0')


def is_projector(name):
    """A vision projector (image reader), not a model: 'mmproj-...' (Qwen, LM Studio) or
    '...-mmproj-BF16.gguf' (Bonsai, 2026-12-11: taken for the model, and never loaded as the
    image reader, while only 'mmproj*' names were looked for)."""
    return 'mmproj' in Path(str(name)).name.lower()


def _stem(name):
    n = Path(str(name)).name.lower()
    return n[:-5] if n.endswith('.gguf') else n


def needs_prism(name):
    """A model file only PrismML's llama.cpp reads (by its name)."""
    n = str(name).lower()
    return any(t in n for t in PRISM_TYPES)


def file_order(repo, prism=False):
    """Sort key for a repository's model files: its preferred file first (with a PrismML
    llama.cpp here: its 1-bit file), then Q4_K_M, then any file without -mtp (slower here),
    then by name. Files only PrismML's llama.cpp reads come last without it (callers drop them)."""
    preferred = _stem((PRISM_FILE if prism else {}).get(repo) or PREFERRED_FILE.get(repo, ''))

    def key(name):
        n = _stem(name)          # a file name or a model name without .gguf (local_models)
        return (needs_prism(n) and not prism, n != preferred, 'q4_k_m' not in n, '-mtp' in n, n)
    return key


def gpu_memory_gib():
    """Total memory of the largest NVIDIA graphics card, in GiB; None when none is found."""
    exe = shutil.which('nvidia-smi')
    if not exe:
        return None
    try:
        out = subprocess.run([exe, '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
        sizes = [float(line) / 1024 for line in out.split() if line.strip().replace('.', '', 1).isdigit()]
        return max(sizes) if sizes else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def system_memory_gib():
    """Total system memory in GiB, or None."""
    try:
        import psutil
        return psutil.virtual_memory().total / 1024**3
    except Exception:
        pass
    if hasattr(os, 'sysconf'):
        try:
            return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1024**3
        except (ValueError, OSError):
            pass
    return None


def apple_silicon():
    return platform.system() == 'Darwin' and platform.machine() in ('arm64', 'aarch64')


def recommended_model(gpu_gib=None, ram_gib=None, unified=False):
    """(repository, why) of the largest model this memory runs. On Apple Silicon the graphics
    share the system memory, of which about 3/4 can be given to the model. A model that also
    needs system memory is left out when that memory is unknown."""
    usable = (ram_gib or 0) * 0.75 if unified else gpu_gib
    for repo, label, need in LOCAL_MODELS:
        if unified:
            need = UNIFIED_MEMORY.get(repo, need)
        elif repo in SYSTEM_MEMORY and (ram_gib is None or ram_gib < SYSTEM_MEMORY[repo]):
            continue
        if usable is not None and usable >= need and need:
            kind = 'unified memory' if unified else 'graphics memory'
            return repo, f'{label} (this computer: {usable / (0.75 if unified else 1):.0f} GB of {kind})'
    repo, label, _ = LOCAL_MODELS[-1]
    if usable is None:
        return repo, f'{label} (no graphics card found)'
    return repo, f'{label} (this computer: {usable / (0.75 if unified else 1):.0f} GB)'


def recommend_for_this_computer():
    if apple_silicon():
        return recommended_model(ram_gib=system_memory_gib(), unified=True)
    return recommended_model(gpu_gib=gpu_memory_gib(), ram_gib=system_memory_gib())
