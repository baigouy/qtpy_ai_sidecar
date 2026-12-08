"""Which local model fits this computer: its graphics memory (NVIDIA, read with nvidia-smi)
or, on Apple Silicon, its unified memory. Nothing is sent anywhere."""
import os
import platform
import shutil
import subprocess

# repository, label, the memory it needs to run with the chat's 64k context (GiB, Q4_K_M)
LOCAL_MODELS = [
    # PyFigures file-MCP suite 2026-12-04: 48/50 like the 27B, faster per request (about 3B
    # parameters work per word); its 36 GB file is larger than the graphics memory: llama.cpp
    # keeps part of it in the system memory (its --fit), hence the RAM it needs below
    ('lmstudio-community/Qwen4-35B-A3B-GGUF',
     'Qwen4 35B-A3B: best and fastest, needs about 20 GB of graphics memory and 32 GB of system memory', 20),
    # same suite 2026-12-08: 50/50, the only perfect score (Qwen3.8 27B, which it replaces: 48/50;
    # Inkling 2 Mini 49/50; Flint 40B 46/50); a dense 28B, all in a 24 GB card with 64k context
    ('lmstudio-community/Muse-Glimmer-30B-GGUF',
     'Muse-Glimmer 30B: best results, needs about 20 GB of graphics memory', 20),
    ('lmstudio-community/Qwen3.5-9B-GGUF', 'Qwen3.5 9B: single requests, about 8 GB of graphics memory', 8),
    ('lmstudio-community/Qwen3.5-4B-GGUF', 'Qwen3.5 4B: small graphics cards or no graphics card (slow)', 0),
]
# a model no longer offered (repository -> the one that replaced it): one already on this computer
# is still used in its replacement's place rather than downloading the replacement
RETIRED = {'lmstudio-community/Qwen3.8-27B-GGUF': 'lmstudio-community/Muse-Glimmer-30B-GGUF'}
# system memory a model also needs (GiB; total as the system reports it, so a "32 GB" computer
# shows about 31); on Apple Silicon, the unified memory it needs instead of the graphics memory
SYSTEM_MEMORY = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 28}
UNIFIED_MEMORY = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 42}
# what llama.cpp must know to read the model (GGUF general.architecture, tokenizer.ggml.pre):
# checked before a model is downloaded, against the llama.cpp builds on this computer
MODEL_NAMES = {'lmstudio-community/Qwen4-35B-A3B-GGUF': ('qwen4exp', 'qwen4'),
               'lmstudio-community/Muse-Glimmer-30B-GGUF': ('muse-glimmer', 'llama4')}
# approximate download (Q4_K_M model + its vision projector), GB
DOWNLOAD_GB = {'lmstudio-community/Qwen4-35B-A3B-GGUF': 37, 'lmstudio-community/Muse-Glimmer-30B-GGUF': 19,
               'lmstudio-community/Qwen3.5-9B-GGUF': 7, 'lmstudio-community/Qwen3.5-4B-GGUF': 3}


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
