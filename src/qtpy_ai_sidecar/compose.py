"""Compose inbox: text for the chat's input box, written from outside the application.

For a coding agent (Claude Code) or a script helping the user (user, 2026-12-16: "you check
the chat log and remind me what my last question was, then I paste it into the AI sidecar;
simpler if you could send it directly"). The text lands in the input box of the panel, with a
note saying where it came from; it is not sent: the user reads it and presses Send.

To talk to the model from outside while following what it does (user, same day: "send from
here and read the answers at the same time, a parallel analysis of what the 3rd party model
does"), --send asks the panel to send the text itself. The panel does so only while its user
has ticked Tools > "Let outside programs send messages" (off at every start, never saved);
otherwise the text only fills the box. --watch prints the conversation as it happens (the
panel's chat log: messages, replies, tool calls and results, errors).

    <sidecar folder>/compose/next.txt    a text for the box (UTF-8); taken within a second
    <sidecar folder>/compose/send.txt    a text to send (waits while a reply is running)
    <sidecar folder>/compose/panel.json  this panel's process id and when it was last used

    python -m qtpy_ai_sidecar.compose "text"               the panel used most recently
    python -m qtpy_ai_sidecar.compose --app PyFigures "text"
    python -m qtpy_ai_sidecar.compose --file message.txt   (or - for standard input)
    python -m qtpy_ai_sidecar.compose --send "text"        sent, if the panel allows it
    python -m qtpy_ai_sidecar.compose --watch [--from-start] [--seconds S] [--all]
    python -m qtpy_ai_sidecar.compose --send --watch "text"   send, then follow the reply
    python -m qtpy_ai_sidecar.compose --list               the panels, running or not

A text written while the application is closed waits for it, at most MAX_AGE_SECONDS.
QTPY_AI_SIDECAR_COMPOSE=0 turns the inbox off in the panels.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

FOLDER = 'compose'
TEXT = 'next.txt'
SEND = 'send.txt'               # to be sent, when the panel allows it (else put in the box)
PANEL = 'panel.json'
MAX_CHARACTERS = 20000
MAX_AGE_SECONDS = 3600          # a text older than this is dropped, not put in a later session's box
ENV = 'QTPY_AI_SIDECAR_COMPOSE'


def enabled():
    return os.environ.get(ENV, '1').strip().lower() not in ('0', 'false', 'no', 'off')


def root():
    """The folder holding every application's sidecar folder."""
    from platformdirs import user_data_path
    return user_data_path('qtpy-ai-sidecar', appauthor=False)


def app_folder_name(application):
    return re.sub(r'[^a-zA-Z0-9_-]', '_', application)


def folder(config):
    """This application's compose folder (Config.storage(), with root() for the default)."""
    base = Path(config.state_dir).expanduser().resolve() if config.state_dir else root() / app_folder_name(config.application)
    return base / FOLDER


def clean(text):
    """The text as the input box takes it: control characters out (tabs and new lines kept),
    at most MAX_CHARACTERS."""
    text = str(text).replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(c for c in text if c in '\n\t' or ord(c) >= 32 and not 0x7f <= ord(c) < 0xa0)
    return text.strip()[:MAX_CHARACTERS]


# ---- the panel's side ------------------------------------------------------------------

def mark_used(path, application):
    """Note that this panel runs and was just used (which panel a text without --app goes to)."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        (path / PANEL).write_text(json.dumps({'application': application, 'pid': os.getpid(),
                                              'used': time.time()}), encoding='utf-8')
    except OSError:
        pass


def unmark(path):
    """This panel closed: a text without --app goes elsewhere."""
    try:
        entry = json.loads((path / PANEL).read_text(encoding='utf-8'))
        if entry.get('pid') == os.getpid():
            (path / PANEL).unlink()
    except (OSError, ValueError, AttributeError):
        pass


def waiting(path, name=TEXT):
    return (path / name).is_file()


def take(path, name=TEXT):
    """The waiting text, removed from the folder; None when there is none (or it is too old)."""
    file = path / name
    try:
        age = time.time() - file.stat().st_mtime
    except OSError:
        return None
    claimed = path / f'taking-{os.getpid()}.txt'
    try:
        os.replace(file, claimed)               # only one panel takes it
        raw = claimed.read_bytes()
    except OSError:
        return None
    finally:
        try:
            claimed.unlink()
        except OSError:
            pass
    if age > MAX_AGE_SECONDS:
        return None
    text = clean(raw.decode('utf-8', errors='replace'))
    return text or None


# ---- the writer's side -----------------------------------------------------------------

def _alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(k.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(handle)
    try:
        os.kill(pid, 0)                 # POSIX only: signal 0 tests, sends nothing
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def panels(base=None):
    """Every application with a compose folder: [{application, folder, running, used}],
    the most recently used first."""
    base = Path(base) if base else root()
    found = []
    try:
        apps = [p for p in base.iterdir() if (p / FOLDER).is_dir()]
    except OSError:
        return []
    for app in apps:
        path = app / FOLDER
        try:
            entry = json.loads((path / PANEL).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            entry = {}
        found.append({'application': entry.get('application') or app.name, 'folder': path,
                      'running': _alive(entry.get('pid')), 'used': float(entry.get('used') or 0)})
    return sorted(found, key=lambda p: (p['running'], p['used']), reverse=True)


def choose(application=None, base=None):
    """The panel entry for *application* (default: the running panel used most recently)."""
    known = panels(base)
    if application:
        wanted = app_folder_name(application).lower()
        chosen = next((p for p in known if p['folder'].parent.name.lower() == wanted
                       or p['application'].lower() == application.lower()), None)
        if chosen is None:
            path = (Path(base) if base else root()) / app_folder_name(application) / FOLDER
            chosen = {'application': application, 'folder': path, 'running': False, 'used': 0}
    else:
        chosen = next((p for p in known if p['running']), None)
        if chosen is None:
            raise LookupError('No chat panel is open. Name the application with --app '
                              '(the text then waits for it, up to an hour).')
    return chosen


def write(text, application=None, base=None, send=False):
    """Put *text* in the compose folder of *application* (default: the running panel used most
    recently). With *send*, the panel sends it, if its user has allowed outside programs to
    send this session (else it only fills the box). Returns the panel entry it went to;
    raises LookupError when there is none."""
    text = clean(text)
    if not text:
        raise ValueError('Nothing to write: the text is empty.')
    chosen = choose(application, base)
    path = chosen['folder']
    path.mkdir(parents=True, exist_ok=True)
    temp = path / f'writing-{os.getpid()}.tmp'
    temp.write_text(text, encoding='utf-8')
    os.replace(temp, path / (SEND if send else TEXT))     # the panel never reads half a text
    return chosen


# ---- following the conversation --------------------------------------------------------

SHOWN = {'user': 'YOU', 'assistant': 'MODEL'}
NOTED = ('error', 'server_restart', 'step_limit', 'output_limit', 'compression', 'vision')


def _short(value, limit):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def readable(event, limit=400, everything=False):
    """One journal event as a line, or None for the ones not followed."""
    kind, value = event.get('kind'), event.get('value')
    try:                                         # the log is in UTC: shown in local time
        from datetime import datetime
        stamp = datetime.fromisoformat(str(event.get('time'))).astimezone().strftime('%H:%M:%S')
    except (TypeError, ValueError):
        stamp = '--:--:--'
    if kind == 'outside_message':
        return f'{stamp} (the next message was sent from outside the application)'
    if kind in SHOWN:
        text = value.get('content', value) if isinstance(value, dict) else value
        return f'{stamp} {SHOWN[kind]}: {text if kind == "assistant" else _short(text, 4000)}'
    if kind == 'tool_call':
        value = value or {}
        return f'{stamp}   -> {value.get("name")}({_short(value.get("arguments"), limit)})'
    if kind == 'tool_result':
        return f'{stamp}   <- {_short(value, limit)}'
    if kind in NOTED or kind.endswith(('_stopped', '_recovery', '_timeout')) or everything:
        return f'{stamp} [{kind}] {_short(value, limit)}'
    return None


def journals(path):
    """The chat logs of a sidecar folder, newest last."""
    try:
        return sorted((path.parent / 'chats').glob('*.jsonl'), key=lambda p: p.stat().st_mtime)
    except OSError:
        return []


def follow(application=None, base=None, from_start=False, seconds=None, everything=False,
           out=print, poll=.25):
    """Print the conversation of a panel as it happens: the newest chat log, followed into the
    next one when the panel starts another (a restarted application). Ends after *seconds*
    (None: until interrupted)."""
    path = choose(application, base)['folder']
    current, offset, partial = None, 0, b''
    started = time.monotonic()
    while seconds is None or time.monotonic() - started < seconds:
        logs = journals(path)
        if logs and logs[-1] != current:
            first = current is None
            current, partial = logs[-1], b''
            offset = current.stat().st_size if first and not from_start else 0
            out(f'--- {current.name}')
        if current is not None:
            try:
                with current.open('rb') as log:
                    log.seek(offset)
                    data = log.read()
            except OSError:
                data = b''
            offset += len(data)
            *lines, partial = (partial + data).split(b'\n')
            for line in lines:
                try:
                    shown = readable(json.loads(line), everything=everything)
                except (ValueError, AttributeError):
                    continue
                if shown:
                    out(shown)
        time.sleep(poll)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m qtpy_ai_sidecar.compose',
                                     description='Put text in a sidecar chat input box (never sent).')
    parser.add_argument('text', nargs='?', help='the text (or use --file)')
    parser.add_argument('--app', help='the application (default: the open panel used most recently)')
    parser.add_argument('--file', help='read the text from this UTF-8 file, - for standard input')
    parser.add_argument('--send', action='store_true',
                        help='send it (only if the panel allows outside programs to send this session)')
    parser.add_argument('--watch', action='store_true', help='follow the conversation as it happens')
    parser.add_argument('--from-start', action='store_true', help='--watch: the whole current chat first')
    parser.add_argument('--seconds', type=float, help='--watch: stop after this long')
    parser.add_argument('--all', action='store_true', help='--watch: every event, not only the conversation')
    parser.add_argument('--list', action='store_true', help='list the chat panels')
    args = parser.parse_args(argv)
    if args.list:
        for p in panels():
            print(f"{p['application']}\t{'open' if p['running'] else 'closed'}\t{p['folder']}")
        return 0
    if args.watch and args.text is None and not args.file:
        for stream in (sys.stdout, sys.stderr):           # a cp1252 console must not stop on a µm
            try:
                stream.reconfigure(errors='replace')
            except AttributeError:
                pass
        try:
            follow(args.app, from_start=args.from_start, seconds=args.seconds, everything=args.all,
                   out=lambda line: print(line, flush=True))
        except LookupError as exc:
            print(exc, file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            pass
        return 0
    if args.file:
        text = sys.stdin.buffer.read().decode('utf-8', errors='replace') if args.file == '-' \
            else Path(args.file).read_text(encoding='utf-8')
    elif args.text is not None:
        text = args.text
    else:
        parser.error('give the text, or --file')
    try:
        chosen = write(text, args.app, send=args.send)
    except (LookupError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    state = 'within a second' if chosen['running'] else 'when it opens (within an hour)'
    if args.send:
        print(f"For {chosen['application']} to send {state}, if its chat allows outside programs to send "
              "(Tools menu); else it only fills the message box.")
    else:
        print(f"Written for {chosen['application']}: in its message box {state}. It is not sent: press Send there.")
    if args.watch:
        try:
            follow(args.app or chosen['application'], seconds=args.seconds, everything=args.all,
                   out=lambda line: print(line, flush=True))
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
