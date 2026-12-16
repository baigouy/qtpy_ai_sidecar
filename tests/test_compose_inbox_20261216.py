"""Compose inbox: text written from outside lands in the chat input box (sent, and tools run, only when allowed)
(user, 2026-12-16: Claude Code reminds the user of their last question; pasting it by hand was
one step too many). Temp folders only; no model."""
import os
import time

import pytest
from qtpy.QtWidgets import QApplication

from qtpy_ai_sidecar import compose, widgets
from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.widgets import AssistantDock


def dock(application='Demo'):
    # the default folder layout, under compose.root() (a temp folder in tests)
    folder = compose.root() / compose.app_folder_name(application)
    return AssistantDock(Config(application=application, state_dir=str(folder)))


def test_a_written_text_fills_the_input_box_and_is_not_sent(monkeypatch):
    panel = dock()
    sent = []
    monkeypatch.setattr(panel, 'run', lambda work: sent.append(work))
    chosen = compose.write('What was the scale bar length again?')
    assert chosen['application'] == 'Demo' and chosen['running']
    panel.check_compose()
    assert panel.input.toPlainText() == 'What was the scale bar length again?'
    assert not panel.compose_note.isHidden() and 'Nothing was sent' in panel.compose_note.text()
    assert sent == [] and not (chosen['folder'] / compose.TEXT).exists()
    panel.input.clear()                                     # sent or cleared: the note goes
    assert panel.compose_note.isHidden()
    panel.shutdown()


def test_what_the_user_typed_is_kept():
    panel = dock()
    panel.input.setPlainText('my own draft')
    compose.write('the reminded question')
    panel.check_compose()
    assert panel.input.toPlainText() == 'my own draft\n\nthe reminded question'
    panel.shutdown()


def test_the_app_is_chosen_by_name_or_by_last_use():
    first, second = dock('PyFigures'), dock('litsearch')
    time.sleep(.05)                                          # Windows clock steps of ~16 ms
    compose.mark_used(first.compose_folder, 'PyFigures')    # PyFigures used last
    assert compose.write('a')['application'] == 'PyFigures'
    first.check_compose()
    assert compose.write('b', application='litsearch')['application'] == 'litsearch'
    second.check_compose()
    assert first.input.toPlainText() == 'a' and second.input.toPlainText() == 'b'
    first.shutdown()
    second.shutdown()


def test_no_open_panel_needs_a_name_and_the_text_then_waits(tmp_path):
    with pytest.raises(LookupError):
        compose.write('hello')
    chosen = compose.write('hello', application='DudeMail')
    assert not chosen['running']
    panel = dock('DudeMail')                                 # opened later: the text is there
    panel.check_compose()
    assert panel.input.toPlainText() == 'hello'
    panel.shutdown()


def test_an_old_text_is_dropped():
    panel = dock()
    path = compose.write('stale')['folder'] / compose.TEXT
    old = time.time() - compose.MAX_AGE_SECONDS - 10
    os.utime(path, (old, old))
    panel.check_compose()
    assert panel.input.toPlainText() == '' and not path.exists()
    panel.shutdown()


def test_control_characters_and_length_are_cleaned():
    assert compose.clean('a\x00b\x1b[31mc\r\nd\te') == 'ab[31mc\nd\te'
    assert len(compose.clean('x' * (compose.MAX_CHARACTERS + 50))) == compose.MAX_CHARACTERS
    with pytest.raises(ValueError):
        compose.write('  \n ', application='Demo')


def test_a_closed_panel_is_not_chosen_and_can_be_turned_off(monkeypatch):
    panel = dock()
    panel.shutdown()
    assert not (panel.compose_folder / compose.PANEL).exists()
    with pytest.raises(LookupError):
        compose.write('hello')
    monkeypatch.setenv(compose.ENV, '0')
    off = dock()
    assert off.compose_folder is None
    off.shutdown()


def test_the_command_line(capsys, tmp_path):
    panel = dock('PyFigures')
    message = tmp_path / 'q.txt'
    message.write_text('Où est la barre d’échelle ?', encoding='utf-8')     # not ASCII: the file keeps it
    assert compose.main(['--file', str(message)]) == 0
    assert 'not sent' in capsys.readouterr().out
    panel.check_compose()
    assert panel.input.toPlainText() == 'Où est la barre d’échelle ?'
    assert compose.main(['--list']) == 0
    assert 'PyFigures\topen' in capsys.readouterr().out
    panel.shutdown()


# ---- sending from outside, only when allowed; following the conversation ----

def sending_panel(monkeypatch, allowed=True):
    panel = dock()
    turns = []
    monkeypatch.setattr(panel, 'run', lambda work: turns.append(work))      # no model: the turn is recorded
    panel.outside_send_action.setChecked(allowed)
    return panel, turns


def outside_events(panel):
    import json
    return [json.loads(line)['kind'] for line in panel.engine.journal.path.read_text(encoding='utf-8').splitlines()]


def test_sending_is_off_by_default_and_the_text_only_fills_the_box(monkeypatch):
    panel, turns = sending_panel(monkeypatch, allowed=False)
    assert not dock().outside_send_action.isChecked()                       # every new panel: off
    compose.write('What did I ask?', send=True)
    panel.check_compose()
    assert turns == [] and panel.input.toPlainText() == 'What did I ask?'
    assert 'Nothing was sent' in panel.compose_note.text()
    panel.shutdown()


def test_an_allowed_text_is_sent_and_marked_in_the_log(monkeypatch):
    panel, turns = sending_panel(monkeypatch)
    compose.write('Make the letters bold', send=True)
    panel.check_compose()
    assert len(turns) == 1 and panel.input.toPlainText() == ''
    assert 'outside_message' in outside_events(panel)
    assert 'Sent from outside' in panel.status.text()
    panel.shutdown()


def test_a_running_reply_is_waited_for_and_a_draft_kept(monkeypatch):
    panel, turns = sending_panel(monkeypatch)
    panel.input.setPlainText('my half-written question')
    panel.busy = True
    compose.write('second question', send=True)
    panel.check_compose()
    assert turns == [] and compose.waiting(panel.compose_folder, compose.SEND)   # still waiting
    panel.busy = False
    panel.check_compose()
    assert len(turns) == 1 and panel.input.toPlainText() == 'my half-written question'
    panel.shutdown()


def test_a_refused_send_leaves_the_text_in_the_box(monkeypatch):
    panel, turns = sending_panel(monkeypatch)
    monkeypatch.setattr(AssistantDock, 'local_model_ready', lambda self: False)
    panel.input.setPlainText('draft')
    compose.write('refused one', send=True)
    panel.check_compose()
    assert turns == [] and panel.input.toPlainText() == 'draft\n\nrefused one'
    assert not panel.compose_note.isHidden()
    panel.shutdown()


def test_the_conversation_is_followed_as_it_happens(monkeypatch):
    import threading
    panel, _ = sending_panel(monkeypatch)
    journal = panel.engine.journal
    journal.record('user', 'old question')                  # before the watch: not shown
    lines = []
    watcher = threading.Thread(target=compose.follow, kwargs=dict(seconds=1.5, out=lines.append, poll=.05))
    watcher.start()
    time.sleep(.3)
    journal.record('outside_message', {'source': 'compose'})
    journal.record('user', 'Make the letters bold')
    journal.record('tool_call', {'name': 'edit_panel_letters', 'arguments': {'bold': True, 'x': 'y' * 900}})
    journal.record('tool_result', {'ok': True})
    journal.record('model_usage', {'prompt_tokens': 10})     # not part of the conversation
    journal.record('server_restart', {'cause': 'timeout', 'retried': True})
    journal.record('assistant', 'Done: the letters are bold.')
    watcher.join()
    text = '\n'.join(lines)
    assert 'old question' not in text and 'model_usage' not in text
    for part in ('sent from outside', 'YOU: Make the letters bold', '-> edit_panel_letters({"bold": true',
                 '<- {"ok": true}', '[server_restart]', 'MODEL: Done: the letters are bold.'):
        assert part in text
    assert max(len(line) for line in lines) < 500                       # long arguments cut
    panel.shutdown()


# ---- takeover: the outside program runs the application's tools itself ----

class FakeHub:
    """The application's MCP servers: edit_panel_letters works, crop_panel fails."""
    calls = []

    def __init__(self, servers):
        from types import SimpleNamespace
        self.tools = {'a': (None, None, SimpleNamespace(name='edit_panel_letters')),
                      'b': (None, None, SimpleNamespace(name='crop_panel'))}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, ident, arguments, emit):
        FakeHub.calls.append((self.tools[ident][2].name, arguments))
        if ident == 'b':
            return {'is_error': True, 'content': 'ERROR: panel z does not exist'}
        return {'is_error': False, 'content': 'letters of a: bold'}


def takeover_panel(monkeypatch, allowed=True):
    panel = dock()
    panel.engine.hub_factory = FakeHub
    FakeHub.calls = []
    panel.outside_tools_action.setChecked(allowed)
    return panel


def test_tools_are_run_only_when_allowed(monkeypatch):
    panel = takeover_panel(monkeypatch, allowed=False)
    assert not dock().outside_tools_action.isChecked()                     # off at every start
    chosen, ident = compose.write_calls({'tool_calls': [{'name': 'edit_panel_letters', 'arguments': {'bold': True}}]})
    panel.check_compose()
    result = compose.wait_result(chosen['folder'], ident, seconds=1)
    assert 'Let outside programs run tools' in result['refused'] and FakeHub.calls == []
    panel.shutdown()


def test_a_takeover_runs_through_the_application_and_the_model_learns_of_it(monkeypatch):
    panel = takeover_panel(monkeypatch)
    before = len(panel.engine.messages)
    chosen, ident = compose.write_calls({'content': 'The model forgot the bold: done here.',
                                         'tool_calls': [{'name': 'edit_panel_letters', 'arguments': {'bold': True}},
                                                        {'name': 'crop_panel', 'arguments': {'panel': 'z'}}]})
    panel.check_compose()
    result = compose.wait_result(chosen['folder'], ident, seconds=1)
    assert FakeHub.calls == [('edit_panel_letters', {'bold': True}), ('crop_panel', {'panel': 'z'})]
    assert result['ran'][0] == {'name': 'edit_panel_letters', 'ok': True, 'result': 'letters of a: bold'}
    assert not result['ran'][1]['ok'] and 'does not exist' in result['ran'][1]['error']
    note, reply = panel.engine.messages[before:]
    assert note['role'] == 'user' and 'not the user' in note['content'] and 'letters of a: bold' in note['content']
    assert reply == {'role': 'assistant', 'content': 'The model forgot the bold: done here.'}
    events = outside_events(panel)
    assert events.count('outside_tool_call') == 2 and 'outside_reply' in events
    assert not panel.busy and panel.input.isEnabled()
    panel.shutdown()


def test_the_send_permission_is_kept_after_a_restart_only_when_the_user_asks(tmp_path):
    """User 2026-12-16: "I wanted you to send things directly not have me be just a press
    button" (every restart switched the permission off)."""
    def panel():
        return AssistantDock(Config(application='Demo', state_dir=str(tmp_path)))
    first = panel()
    first.outside_send_action.setChecked(True)          # this session only
    first.shutdown()
    second = panel()
    assert not second.outside_send_action.isChecked()
    second.outside_keep_action.setChecked(True)
    assert second.outside_send_action.isChecked()
    second.shutdown()
    third = panel()
    assert third.outside_send_action.isChecked() and third.outside_keep_action.isChecked()
    assert not third.outside_tools_action.isChecked()   # running tools: never kept
    third.outside_send_action.setChecked(False)         # revoked
    third.shutdown()
    last = panel()
    assert not last.outside_send_action.isChecked() and not last.outside_keep_action.isChecked()
    last.shutdown()


def test_the_model_gets_an_outside_result_whole(monkeypatch):
    """User 2026-12-16: no fixed cuts (outside results were cut to 4,000 characters)."""
    async def long_result(self, ident, arguments, emit):
        return {'is_error': False, 'content': 'x' * 30000 + ' THE-END'}
    monkeypatch.setattr(FakeHub, 'execute', long_result)
    panel = takeover_panel(monkeypatch)
    chosen, ident = compose.write_calls({'tool_calls': [{'name': 'edit_panel_letters', 'arguments': {}}]})
    panel.check_compose()
    result = compose.wait_result(chosen['folder'], ident, seconds=1)
    assert result['ran'][0]['result'].endswith('THE-END')
    assert 'THE-END' in panel.engine.messages[-2]['content']
    panel.shutdown()


def test_several_outside_results_are_sized_together_for_the_model(monkeypatch):
    # each fits alone, not both: the second is cut for the model (and the chat says so);
    # the outside program still gets both whole
    async def long_result(self, ident, arguments, emit):
        return {'is_error': False, 'content': 'x' * 45000 + ' THE-END'}
    monkeypatch.setattr(FakeHub, 'execute', long_result)
    panel = takeover_panel(monkeypatch)
    panel.engine.config.context_tokens, panel.engine.config.output_tokens = 25000, 1000
    shown = []
    monkeypatch.setattr(panel, 'add_message', lambda role, text: shown.append(text) or widgets.QVBoxLayout())
    chosen, ident = compose.write_calls({'tool_calls': [{'name': 'edit_panel_letters', 'arguments': {}}] * 2})
    panel.check_compose()
    result = compose.wait_result(chosen['folder'], ident, seconds=1)
    assert all(r['result'].endswith('THE-END') for r in result['ran'])
    note = panel.engine.messages[-2]['content']
    assert note.count('THE-END') == 1 and 'CUT: only the first' in note
    assert any("did not fit this model's context" in t for t in shown)
    panel.shutdown()


def test_a_small_context_keeps_at_most_a_quarter_of_it_for_a_result():
    # the 24,000-character floor alone overflowed a model with an 8k context
    panel = dock()
    engine = panel.engine
    engine.config.context_tokens, engine.config.output_tokens = 8000, 3000   # no free room left: the floor applies
    fitted = engine._fitted('x' * 30000, lambda *a: None)
    assert 'CUT: only the first' in fitted and fitted.index('\n[CUT') <= 8000 * 3 // 4   # a quarter, 3 characters a token
    engine.config.context_tokens = 200000                       # a large context: the result goes whole
    assert engine._fitted('x' * 30000, lambda *a: None) == 'x' * 30000
    panel.shutdown()


def test_a_takeover_waits_for_a_running_reply_and_bad_requests_are_refused(monkeypatch):
    panel = takeover_panel(monkeypatch)
    panel.busy = True
    chosen, ident = compose.write_calls({'tool_calls': [{'name': 'edit_panel_letters', 'arguments': {}}]})
    panel.check_compose()
    assert FakeHub.calls == [] and compose.waiting(panel.compose_folder, compose.TOOLS)
    panel.busy = False
    panel.check_compose()
    assert compose.wait_result(chosen['folder'], ident, seconds=1)['ran'][0]['ok']
    with pytest.raises(ValueError):
        compose.write_calls({'tool_calls': [{'arguments': {}}]})          # no name
    (panel.compose_folder / compose.TOOLS).write_text('not json', encoding='utf-8')
    panel.check_compose()
    assert 'refused' in compose.wait_result(panel.compose_folder, 'unreadable', seconds=1)
    panel.shutdown()


def test_the_takeover_command_line(monkeypatch, capsys):
    import threading
    panel = takeover_panel(monkeypatch)
    answer = {}

    def command():
        answer['code'] = compose.main(['--call', 'edit_panel_letters', '--args', '{"bold": true}', '--wait', '5'])
    runner = threading.Thread(target=command)
    runner.start()
    deadline = time.monotonic() + 5
    while runner.is_alive() and time.monotonic() < deadline:
        panel.check_compose()
        QApplication.processEvents()
        time.sleep(.05)
    runner.join()
    out = capsys.readouterr().out
    assert answer['code'] == 0 and '"ok": true' in out and FakeHub.calls == [('edit_panel_letters', {'bold': True})]
    panel.shutdown()


def test_the_copilot_menu_sets_the_permissions_and_copies_a_prompt_for_the_level():
    # user 2026-12-16: one click to start a coding-agent copilot, its prompt on the clipboard
    panel = dock('My App')
    labels = [a.text() for a in panel.tools_button.menu().actions()[-1].menu().actions()]
    assert labels == ['Watch only', 'Watch and send messages', 'Watch, send and take over tools']
    expected = {'watch': (False, False), 'send': (True, False), 'takeover': (True, True)}
    for level in ('takeover', 'send', 'watch'):                 # each level also turns the others off
        prompt = panel.start_copilot(level)
        assert (panel.outside_send_action.isChecked(), panel.outside_tools_action.isChecked()) == expected[level]
        assert QApplication.clipboard().text() == prompt and 'Copilot prompt copied' in panel.status.text()
        assert '--watch --from-start --app "My App"' in prompt and 'key, token or password' in prompt
        assert ('--send --app' in prompt) == (level != 'watch')
        assert ('--call TOOL' in prompt) == (level == 'takeover')
    # said in the chat too, with a button to copy it again (easy to miss in the status line)
    shown = panel.messages.parentWidget().findChildren(widgets.MessageBrowser)[-1].toPlainText()
    assert 'copilot prompt is on your clipboard' in shown and 'Ctrl+V' in shown
    assert panel.engine.messages == [] or 'copilot' not in str(panel.engine.messages)   # not told to the model
    QApplication.clipboard().setText('something else')
    panel.copilot_copy_button.click()
    assert QApplication.clipboard().text() == prompt
    with pytest.raises(ValueError):
        compose.agent_prompt('Demo', 'everything')
    assert compose.agent_prompt('Demo', python='C:/My Python/python.exe').startswith('Be my copilot')
    assert '"C:/My Python/python.exe" -m qtpy_ai_sidecar.compose --watch --from-start --app Demo' in \
        compose.agent_prompt('Demo', python='C:/My Python/python.exe')
    panel.shutdown()
