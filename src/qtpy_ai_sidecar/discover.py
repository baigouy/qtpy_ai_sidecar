"""Set up the local model by itself (user 2026-11-23: "all of this is hard, can't it be
automated" / "search LM Studio default folder and or Ollama for models ... so that if the user
already has some models on his computer he can easily reuse them"): list the GGUF models and
llama-server builds already on this computer (the sidecar's own downloads, LM Studio, Ollama,
the Hugging Face cache), pick the ones this computer runs best, and when none is there,
download the recommended model and the official llama.cpp runtime."""
import json
import os
import platform
import re
import shutil
from pathlib import Path

from . import hardware

HOME = Path.home()


def lmstudio_folders():
    """LM Studio's model folders: its default ones and the one chosen in its settings."""
    folders = [HOME / '.lmstudio' / 'models', HOME / '.cache' / 'lm-studio' / 'models']
    try:
        chosen = json.loads((HOME / '.lmstudio' / 'settings.json').read_text(encoding='utf-8')).get('downloadsFolder')
        if chosen:
            folders.insert(0, Path(chosen))
    except (OSError, ValueError, AttributeError):
        pass
    return folders


def huggingface_folder():
    """The Hugging Face hub cache (same place on Windows, macOS and Linux unless moved)."""
    if os.environ.get('HF_HUB_CACHE'):
        return Path(os.environ['HF_HUB_CACHE'])
    if os.environ.get('HF_HOME'):
        return Path(os.environ['HF_HOME']) / 'hub'
    return HOME / '.cache' / 'huggingface' / 'hub'


def model_folders(storage=None):
    folders = [Path(storage) / 'models'] if storage else []
    folders += lmstudio_folders() + [huggingface_folder()]
    unique = []
    for f in folders:
        if f.is_dir() and f not in unique:
            unique.append(f)
    return unique


def runtime_folders(storage=None):
    folders = [Path(storage) / 'runtimes'] if storage else []
    folders += [HOME / '.lmstudio' / 'extensions' / 'backends',
                HOME / '.cache' / 'lm-studio' / 'extensions' / 'backends']
    return [f for f in folders if f.is_dir()]


def ollama_folders():
    """Ollama's model folders: OLLAMA_MODELS, else ~/.ollama/models (Windows, macOS, Linux user
    install) and the Linux service install's /usr/share/ollama/.ollama/models."""
    if os.environ.get('OLLAMA_MODELS'):
        return [Path(os.environ['OLLAMA_MODELS'])]
    folders = [HOME / '.ollama' / 'models']
    if platform.system() == 'Linux':
        folders.append(Path('/usr/share/ollama/.ollama/models'))
    return folders


def ollama_models(root=None):
    """(name, path) of Ollama's models: its manifests name the blob holding each GGUF."""
    found = []
    for folder in ([Path(root)] if root else ollama_folders()):
        found += _ollama_models(folder)
    return found


def _ollama_models(root):
    manifests = root / 'manifests'
    found = []
    try:
        if not manifests.is_dir():
            return found
    except OSError:                       # a folder this user may not read
        return found
    for here, _dirs, files in os.walk(manifests):
        for tag in files:
            path = Path(here) / tag
            try:
                layers = json.loads(path.read_text(encoding='utf-8')).get('layers', [])
            except (OSError, ValueError, AttributeError):
                continue
            for layer in layers:
                if layer.get('mediaType') == 'application/vnd.ollama.image.model':
                    blob = root / 'blobs' / str(layer.get('digest', '')).replace(':', '-')
                    if blob.is_file() and is_gguf(blob):     # (Ollama's newer engine has other formats)
                        found.append((path.parent.name + ':' + tag, blob))
    return found


def is_gguf(path):
    """A GGUF file, by its first bytes (Ollama's blobs have no .gguf extension)."""
    try:
        with open(path, 'rb') as f:
            return f.read(4) == b'GGUF'
    except OSError:
        return False


_GGUF_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def model_names(path):
    """(architecture, pre-tokenizer) a GGUF model needs llama.cpp to know, read from its header;
    '' for one it does not give or a file that cannot be read."""
    import struct
    found = {}
    wanted = ('general.architecture', 'tokenizer.ggml.pre')
    try:
        with open(path, 'rb') as f:
            def read(fmt):
                size = struct.calcsize(fmt)
                return struct.unpack(fmt, f.read(size))[0]

            def text():
                return f.read(read('<Q')).decode('utf-8', errors='replace')

            def skip(kind):
                if kind == 8:
                    f.seek(read('<Q'), 1)
                elif kind == 9:
                    inner, count = read('<I'), read('<Q')
                    if inner in _GGUF_SIZES:
                        f.seek(_GGUF_SIZES[inner] * count, 1)
                    else:
                        for _ in range(count):
                            skip(inner)
                else:
                    f.seek(_GGUF_SIZES[kind], 1)

            if f.read(4) != b'GGUF' or read('<I') < 2:
                return '', ''
            read('<Q')                               # tensor count
            for _ in range(read('<Q')):
                key, kind = text(), read('<I')
                if key in wanted and kind == 8:
                    found[key] = text()
                    if len(found) == len(wanted):
                        break
                else:
                    skip(kind)
    except (OSError, struct.error, KeyError, ValueError):
        pass
    return tuple(found.get(k, '') for k in wanted)


_LIBRARIES = {}


def _library_bytes(executable):
    """The bytes of a llama-server build's llama libraries (and of the program itself, for a
    single-file build), where the names of the models it knows are written; b'' when none."""
    executable = Path(executable)
    key = str(executable)
    if key not in _LIBRARIES:
        folders = [executable.parent, executable.parent.parent / 'lib']      # Homebrew: ../lib
        files = [executable] + [p for folder in folders if folder.is_dir() for p in sorted(folder.iterdir())
                                if 'llama' in p.name.lower() and p != executable
                                and p.suffix.lower() in ('.dll', '.so', '.dylib', '')]
        data = b''
        for p in files:
            try:
                if p.is_file() and p.stat().st_size < 400 * 1024**2:
                    data += p.read_bytes()
            except OSError:
                pass
        _LIBRARIES[key] = data
    return _LIBRARIES[key]


def _knows(data, name):
    """The name is written in the build as a word of its own (C string)."""
    return re.search(rb'(?<![A-Za-z0-9_.\-])' + re.escape(name.encode()) + rb'\x00', data) is not None


def reads_model(executable, names):
    """False when this llama.cpp does not know the model's architecture or pre-tokenizer: too
    old for it (2026-12-04: LM Studio's 2.69 build and Qwen4, "unknown pre-tokenizer type:
    'qwen4'", a day after llama.cpp added it). True when it knows both, or when that cannot be
    told. `names`: model_names() of the file, or hardware.MODEL_NAMES of a model to download."""
    data = _library_bytes(executable)
    wanted = [n for n in (names or ()) if n and n != 'default']
    if not data or not wanted or not _knows(data, 'llama'):
        return True
    return all(_knows(data, n) for n in wanted)


def reads_prism(executable):
    """This llama.cpp is PrismML's: it knows the 1-bit ternary type of Bonsai's smallest file
    (written in its ggml library; the official builds do not have it)."""
    executable = Path(executable)
    for folder in (executable.parent, executable.parent.parent / 'lib'):
        try:
            files = [p for p in folder.iterdir() if p.name.lower().startswith(('ggml-base', 'libggml-base'))]
        except OSError:
            continue
        for p in files:
            try:
                if b'ptq1_0\x00' in p.read_bytes():
                    return True
            except OSError:
                pass
    return False


def prism_folders():
    """Where a PrismML llama.cpp unpacked by hand may be: folders of the home folder with
    'prism' in their name (e.g. ~/llama_prism)."""
    try:
        return [p for p in HOME.iterdir() if p.is_dir() and 'prism' in p.name.lower()]
    except OSError:
        return []


def find_prism_runtime(storage=None):
    """A working PrismML llama-server already on this computer (never downloaded), else None."""
    candidates = find_runtimes(runtime_folders(storage) + prism_folders())
    for executable in sorted(candidates, key=lambda p: tuple(-v for v in _version(p))):
        if reads_prism(executable) and works(executable)[0]:
            return executable
    return None


def fits_by_itself(executable):
    """This llama.cpp can fit a model in the graphics memory by itself (its --fit, on by default
    but only when -ngl is not given): a model larger than the graphics memory then keeps part
    of it in the system memory instead of failing (Qwen4 35B-A3B, 36 GB, on 24 GB, 2026-12-04)."""
    return b'LLAMA_ARG_FIT\x00' in _library_bytes(executable)


def works(executable):
    """(True, '') when this llama-server starts (--version, with its libraries); else (False, why)."""
    import subprocess
    try:
        r = subprocess.run([str(executable), '--version'], cwd=str(Path(executable).parent),
                           env=runtime_environment(executable), capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=60,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if r.returncode == 0:
        return True, ''
    text = (r.stdout + r.stderr).strip().splitlines()
    return False, (text[-1] if text else f'exit code {r.returncode}, no message (a missing library?)')


def _walk(folders, match, depth=6):
    """Files under the folders whose name matches; links are followed (the Hugging Face cache
    keeps its files as links), at most `depth` levels down."""
    found = []
    for root in folders:
        base = len(Path(root).parts)
        for here, dirs, files in os.walk(root, followlinks=True):
            if len(Path(here).parts) - base >= depth:
                dirs[:] = []
            found += [Path(here) / f for f in files if match(f)]
    return found


def find_models(folders):
    """Single-file GGUF models (not vision projectors, not split sets)."""
    return _walk(folders, lambda f: f.lower().endswith('.gguf') and not hardware.is_projector(f)
                 and not re.search(r'-\d{5}-of-\d{5}\.gguf$', f, re.I))


def library_folders(executable):
    """Folders a llama-server needs on its library path: an LM Studio backend's
    backend-manifest.json names vendor packages (CUDA, Vulkan libraries) kept in
    backends/vendor/<name>; without them it exits at once with nothing in its log."""
    folder = Path(executable).parent
    try:
        manifest = json.loads((folder / 'backend-manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return [], []
    names = manifest.get('vendor_lib_package_names') or []
    wanted = [folder.parent / 'vendor' / n for n in names]
    return [w for w in wanted if w.is_dir()], [w for w in wanted if not w.is_dir()]


def runtime_environment(executable, base=None):
    """The environment to start this llama-server with (its vendor libraries on the path)."""
    env = dict(os.environ if base is None else base)
    found, _missing = library_folders(executable)
    if found:
        system = platform.system()
        var = 'PATH' if system == 'Windows' else ('DYLD_LIBRARY_PATH' if system == 'Darwin' else 'LD_LIBRARY_PATH')
        env[var] = os.pathsep.join([str(f) for f in found] + ([env[var]] if env.get(var) else []))
    return env


def find_runtimes(folders):
    """llama-server builds: in the folders, on PATH, and where Homebrew / Linux packages put it
    (apps started from the macOS Finder do not get the shell's PATH)."""
    windows = platform.system() == 'Windows'
    name = 'llama-server.exe' if windows else 'llama-server'
    found = _walk(folders, lambda f: f == name)
    on_path = shutil.which('llama-server')
    found += [Path(on_path)] if on_path else []
    if not windows:
        found += [p for p in (Path('/opt/homebrew/bin/llama-server'), Path('/usr/local/bin/llama-server'),
                              Path('/usr/bin/llama-server')) if p.is_file()]
        found = [p for p in found if os.access(p, os.X_OK)]
    unique = []
    for p in found:
        if p not in unique:
            unique.append(p)
    return unique


def where(path):
    text = str(path).lower().replace('\\', '/')
    if '.ollama' in text or '/blobs/sha256-' in text:
        return 'Ollama'
    if 'lmstudio' in text or 'lm-studio' in text:
        return 'LM Studio'
    if 'huggingface' in text or ('/models--' in text and '/snapshots/' in text):
        return 'the Hugging Face cache'
    return 'the sidecar folder'


def local_models(storage=None):
    """Every model on this computer, as {'name', 'path', 'source', 'gb'}, largest first."""
    items = [(p.stem, p) for p in find_models(model_folders(storage))] + ollama_models()
    seen, out = set(), []
    for name, path in items:
        if path in seen:
            continue
        seen.add(path)
        try:
            gb = path.stat().st_size / 1024**3
        except OSError:
            continue
        out.append({'name': name, 'path': path, 'source': where(path), 'gb': gb})
    return sorted(out, key=lambda m: -m['gb'])


def _short(repo):
    return repo.split('/')[-1].replace('-GGUF', '').lower()


def _named(item):
    """(name, path) of a Path, a (name, path) pair or a local_models entry."""
    if isinstance(item, dict):
        return item['name'], item['path']
    if isinstance(item, tuple):
        return item
    return item.name, item


def pick_model(items, recommended, prism=False):
    """The recommended model, else the next smaller one of the list (never a larger one: it
    would not fit); Q4_K_M preferred. A retired model (hardware.RETIRED) already here stands in
    for the one that replaced it. None when none of the list is there. `prism`: a PrismML
    llama.cpp is here, so the files only it reads may be used (else they are left out)."""
    names = [repo for repo, _label, _need in hardware.LOCAL_MODELS]
    recommended = hardware.RETIRED.get(recommended, recommended)
    start = names.index(recommended) if recommended in names else 0
    pairs = [_named(i) for i in items]
    for repo in names[start:]:
        for each in [repo] + [old for old, new in hardware.RETIRED.items() if new == repo]:
            mine = [(n, p) for n, p in pairs if is_model(n, each) and not hardware.is_projector(n)
                    and (prism or not hardware.needs_prism(n))]
            if mine:
                order = hardware.file_order(each, prism)
                return sorted(mine, key=lambda np: order(np[0]))[0][1]
    return None


def _version(path):
    numbers = re.findall(r'\d+', path.parent.name)
    return tuple(int(n) for n in numbers[-3:]) if numbers else (0,)


def runtime_kind(path):
    text = Path(path).parent.name.lower()
    for kind in ('cuda', 'vulkan', 'metal', 'rocm', 'cpu'):
        if kind in text:
            return kind
    return 'unknown'


def ranked_runtimes(paths, gpu_gib=None, mac=False):
    """llama-server builds, best first: CUDA on an NVIDIA card, then Vulkan (any card), Metal
    on a Mac, a CPU build last; the newest first within each kind."""
    if mac:
        order = ['metal', 'unknown', 'cpu']
    elif gpu_gib:
        order = ['cuda', 'vulkan', 'unknown', 'cpu']
    else:
        order = ['vulkan', 'unknown', 'cpu']
    usable = [p for p in paths if runtime_kind(p) in order and not library_folders(p)[1]]
    return sorted(usable, key=lambda p: (order.index(runtime_kind(p)), tuple(-v for v in _version(p))))


def pick_runtime(paths, gpu_gib=None, mac=False):
    ranked = ranked_runtimes(paths, gpu_gib, mac)
    return ranked[0] if ranked else None


def apply(config, model, executable, name=None):
    """Use this model and llama-server for the chat (as the Model library does). `name`: the
    model's name when its file does not say it (an Ollama blob)."""
    if config.provider != 'local':          # given back when an online model is chosen again
        config.runtime['online_context_tokens'] = config.context_tokens
        config.runtime['online_output_tokens'] = config.output_tokens
    config.runtime['model'] = str(model)
    config.runtime['model_name'] = name or Path(model).stem
    config.runtime['executable'] = str(executable)
    config.runtime['gpu_layers'] = 0 if runtime_kind(executable) == 'cpu' else 99
    config.provider = 'local'
    config.base_url = 'http://127.0.0.1:1234/v1'
    config.api_key_env = ''
    config.thinking_backend = 'llama_cpp'
    # its own context, not an online model's (chat 2026-11-23: Mistral's 200,000 tokens were
    # kept, so llama.cpp reserved memory for 200k): 64k for the 27B, 30B and 35B-A3B models, as
    # they were tested, 32k for the smaller ones
    big = ('27b', '30b', '35b-a3b', '35b:a3b')
    config.context_tokens = 65536 if any(b in config.runtime['model_name'].lower() for b in big) else 32768
    config.output_tokens = min(config.output_tokens, config.context_tokens // 4)
    config.model = config.runtime['model_name']          # not the online model's name


def recommendation():
    """(recommended repo, why, graphics memory or None, Apple Silicon)."""
    mac = hardware.apple_silicon()
    gpu = None if mac else hardware.gpu_memory_gib()
    repo, why = (hardware.recommended_model(ram_gib=hardware.system_memory_gib(), unified=True)
                 if mac else hardware.recommended_model(gpu_gib=gpu, ram_gib=hardware.system_memory_gib()))
    return repo, why, gpu, mac


def official_backend(gpu, mac):
    """The official llama.cpp build to download. `gpu` is an NVIDIA card's memory (nvidia-smi):
    CUDA then, on Windows and Linux x64 (user 2026-12-04, Qwen4 35B-A3B on an RTX 5090 laptop,
    b12977: a 29k-token prompt read at 2,665 vs 2,070 tokens/s, written at 72 vs 61, loaded in
    35 vs 71 s against Vulkan; about 770 MB instead of 40)."""
    system = platform.system()
    if mac or system == 'Darwin':
        return 'metal'
    if gpu and system in ('Windows', 'Linux') and platform.machine().lower() in ('amd64', 'x86_64'):
        return 'cuda'
    return 'vulkan' if gpu or system == 'Windows' else 'cpu'


RUNTIME_SIZES = {'cuda': 'about 800 MB'}


def is_model(name, repo):
    """True when a model file or Ollama tag `name` is the repository `repo`'s model."""
    return _short(repo) in str(name).lower().replace(':', '-')


def plan(config, model=None, name=None, say=lambda text: None, fetch=False):
    """What the local set-up will use, without downloading anything: a dict with 'model',
    'name', 'executable' (None when missing), 'download_model' (the repository to fetch, or
    None), 'download_runtime' (the official llama.cpp build to fetch, or None), 'better' (the
    recommended repository when the model found here is another one: the user chooses, user
    2026-12-08 "always leave the user the final word and choice"), 'notes', 'why' and
    'problems' (llama-server builds found here that do not start, and why). `fetch`: download
    the recommended model even when another one is here (the user chose it)."""
    storage = config.storage()
    recommended, why, gpu, mac = recommendation()
    out = {'model': None, 'name': name, 'executable': None, 'download_model': None,
           'download_runtime': None, 'better': None, 'notes': [], 'why': why, 'problems': [], 'prism': None}
    prism = None if mac else find_prism_runtime(storage)     # used only when already here
    out['prism'] = prism
    if model is not None:
        out['model'] = Path(model)
        out['notes'].append(f'{name or Path(model).stem} from {where(model)}')
    else:
        say('Looking for models on this computer…')
        models = local_models(storage)
        best = None if fetch else pick_model(models, recommended, prism=bool(prism))
        if best is None:
            out['download_model'] = recommended
        else:
            out['model'] = best
            out['name'] = next((m['name'] for m in models if m['path'] == best), best.stem)
            out['notes'].append(f"{out['name']} found in {where(best)}")
            if not is_model(_named(next((m for m in models if m['path'] == best), best))[0], recommended):
                out['better'] = recommended
    wants_prism = (hardware.needs_prism(Path(out['model']).name) if out['model'] is not None
                   else bool(prism) and out['download_model'] in hardware.PRISM_FILE)
    if wants_prism:
        if prism is None:
            out['problems'].append(f"{Path(out['model']).name}: only PrismML's llama.cpp reads this file, "
                                   'and it is not on this computer')
        else:
            out['executable'] = prism
            out['notes'].append(f"PrismML's llama.cpp found in {where(prism)} (it reads the 1-bit file)")
            return out
    say('Checking llama.cpp on this computer…')
    names = model_names(out['model']) if out['model'] else hardware.MODEL_NAMES.get(out['download_model'])
    too_old = []           # (folder of builds, version): its older builds are too old as well
    for executable in ranked_runtimes(find_runtimes(runtime_folders(storage)), gpu, mac):
        family, version = Path(executable).parent.parent, _version(Path(executable))
        if any(family == f and version <= v for f, v in too_old):
            continue                                 # LM Studio keeps ~20 builds: 23 s to look in all
        if not reads_model(executable, names):       # a newer one is downloaded instead (after asking)
            out['problems'].append(f'{executable}: too old for this model')
            too_old.append((family, version))
            continue
        ok, problem = works(executable)
        if ok:
            out['executable'] = executable
            out['notes'].append(f'llama.cpp ({runtime_kind(executable)}) found in {where(executable)}')
            break
        out['problems'].append(f'{executable}: {problem}')
    if out['executable'] is None:
        out['download_runtime'] = official_backend(gpu, mac)
    return out


def download_text(p):
    """What a plan will download, for the user to agree to first; '' when nothing."""
    lines = []
    if p['download_model']:
        repo = p['download_model']
        size = hardware.DOWNLOAD_GB.get(repo)
        lines.append(f"• the model {repo.split('/')[-1].replace('-GGUF', '')}"
                     + (f' (about {size} GB)' if size else '') + ' from Hugging Face (huggingface.co)')
    if p['download_runtime']:
        backend = p['download_runtime']
        kind = 'CUDA build, the fastest on NVIDIA cards' if backend == 'cuda' else backend + ' build'
        lines.append(f"• llama.cpp, which runs the model (official {kind}, {RUNTIME_SIZES.get(backend, 'about 50 to 200 MB')})"
                     ' from GitHub (github.com/ggml-org/llama.cpp)')
    return '\n'.join(lines)


def run_plan(config, p, emit=lambda progress: None, cancel=None, say=lambda text: None):
    """Download what the plan lacks (the user has agreed), check llama.cpp starts, use it all.
    Returns a sentence saying what was chosen; raises with a plain message on failure."""
    import threading
    from . import downloads
    cancel = cancel or threading.Event()
    storage = config.storage()
    model, name, executable, notes = p['model'], p['name'], p['executable'], list(p['notes'])
    if p['download_model']:
        say('Asking Hugging Face for the model files…')
        try:
            files = downloads.model_files(p['download_model'])
        except Exception as exc:
            raise RuntimeError(f'Could not reach Hugging Face to download the model ({exc}). '
                               'Check the internet connection, or use a model already on this computer.') from exc
        main = [f for f in files if not hardware.is_projector(f['name'])]
        # the preferred file (Bonsai: the Q2_0 tested), else Q4_K_M, never -mtp, the smallest
        prism = bool(p.get('prism')) and p['executable'] == p.get('prism')
        main = [f for f in main if prism or not hardware.needs_prism(f['name'])]
        order = hardware.file_order(p['download_model'], prism)
        item = sorted(main, key=lambda f: (order(f['name'])[:4], f['size']))[0]
        projectors = sorted((f for f in files if hardware.is_projector(f['name'])), key=lambda f: f['size'])
        say(f"Downloading the model {item['name']} ({item['size'] / 1024**3:.1f} GB)…")
        model = downloads.download_model(item, storage, emit, cancel)
        if projectors:           # lets the model see the figure previews
            say(f"Downloading its image reader {projectors[0]['name']} ({projectors[0]['size'] / 1024**3:.1f} GB)…")
            downloads.download_model(projectors[0], storage, emit, cancel)
        name = Path(model).stem
        notes.insert(0, f'downloaded {Path(model).name}')
    if p['download_runtime']:
        backend = p['download_runtime']
        while True:
            say('Asking GitHub for the official llama.cpp build…')
            try:
                release = downloads.check_runtime(backend)
            except Exception as exc:
                if backend == 'cuda':        # no CUDA build in the recent releases: the Vulkan one
                    backend = 'vulkan'
                    continue
                raise RuntimeError(f'Could not reach GitHub to download llama.cpp ({exc}). '
                                   'Check the internet connection.') from exc
            say(f"Downloading llama.cpp {release.get('tag', '')} ({backend})…")
            executable = downloads.install_runtime(release, storage, emit, cancel)
            ok, problem = works(executable)
            if ok or backend != 'cuda':
                break
            # the CUDA build needs a recent NVIDIA driver; the Vulkan one (about 40 MB) runs on any card
            notes.append(f'the CUDA build does not start here ({problem}), so the Vulkan one is used')
            backend = 'vulkan'
        if not ok:
            raise RuntimeError(f'The downloaded llama.cpp does not start on this computer: {problem}')
        p = dict(p, download_runtime=backend)
        if model is not None and not reads_model(executable, model_names(model)):
            raise RuntimeError('Even the newest llama.cpp cannot read this model yet. '
                               'Choose another model with the Model button, or use an online service.')
        notes.append(f"installed llama.cpp ({p['download_runtime']})")
    if model is None or executable is None:
        raise RuntimeError('Nothing to run: no model or no llama.cpp.')
    apply(config, model, executable, name)
    why = p.get('why')
    return 'Local model set up: ' + '; '.join(notes) + '.' + (f' Recommended for this computer: {why}.' if why else '')


def setup(config, emit=lambda progress: None, cancel=None, download=True, model=None, name=None):
    """plan + run_plan in one call. With download False, LookupError when something would
    have to be downloaded (nothing is fetched without the user's yes)."""
    p = plan(config, model, name)
    if not download and (p['download_model'] or p['download_runtime']):
        raise LookupError('Not found on this computer:\n' + download_text(p))
    return run_plan(config, p, emit, cancel)


# Model servers another program runs on this computer (user 2026-11-23: "for the API in fact
# it can also be local through LM Studio local server"): OpenAI-compatible, no key, nothing
# sent online; for Ollama users the simplest way (no llama.cpp to download).
LOCAL_SERVERS = (('LM Studio', 'http://127.0.0.1:1234/v1', 'http://127.0.0.1:1234/api/v0/models'),
                 ('Ollama', 'http://127.0.0.1:11434/v1', 'http://127.0.0.1:11434/api/ps'))


def server_name(base_url):
    """'LM Studio' / 'Ollama' for their usual local address, else None."""
    for name, url, _loaded in LOCAL_SERVERS:
        if str(base_url or '').rstrip('/') == url:
            return name
    return None


def local_servers(timeout=0.6):
    """[{'name', 'base_url', 'models', 'loaded'}] of the model servers answering on this
    computer; the models loaded now come first (embedding models are left out)."""
    import httpx
    found = []
    for name, url, loaded_url in LOCAL_SERVERS:
        try:
            ids = [m.get('id') for m in httpx.get(url + '/models', timeout=timeout).json().get('data', [])]
        except Exception:
            continue
        ids = [i for i in ids if i and 'embed' not in i.lower()]
        loaded = []
        try:
            reply = httpx.get(loaded_url, timeout=timeout).json()
            if name == 'LM Studio':
                loaded = [m['id'] for m in reply.get('data', []) if m.get('state') == 'loaded'
                          and m.get('type') in ('llm', 'vlm')]
            else:
                loaded = [m.get('name') or m.get('model') for m in reply.get('models', [])]
        except Exception:
            pass
        loaded = [m for m in loaded if m]
        ids = loaded + [i for i in ids if i not in loaded]
        if ids:
            found.append({'name': name, 'base_url': url, 'models': ids, 'loaded': loaded})
    return found
