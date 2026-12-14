"""Compact chat layout: two letters beside a tight bubble, no title line (user 2026-12-14:
"we could put 3 to 4 times more answers in the same y space")."""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from qtpy.QtWidgets import QApplication

from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.widgets import AssistantDock, MessageBrowser


def _dock(tmp_path, **kw):
    QApplication.instance() or QApplication([])
    dock = AssistantDock(Config(application='litsearch', state_dir=str(tmp_path), **kw))
    dock.resize(500, 800)
    dock.show()
    return dock


def _heights(dock):
    for _ in range(10):
        QApplication.processEvents()
    return [b.parentWidget().height() for b in dock.findChildren(MessageBrowser)]


def test_bubbles_stay_the_default():
    assert Config().chat_layout == 'bubbles'
    with pytest.raises(ValueError):
        Config(chat_layout='tiny')


def test_compact_messages_are_smaller_and_keep_their_parts(tmp_path, monkeypatch):
    monkeypatch.delenv('QTPY_AI_SIDECAR_CHAT_LAYOUT', raising=False)
    big, small = _dock(tmp_path / 'b'), _dock(tmp_path / 'c', chat_layout='compact')
    try:
        for dock in (big, small):
            layout = dock.add_message('assistant', 'Heart, kidney and liver.')
            assert isinstance(layout.itemAt(1).widget(), MessageBrowser)   # still the second item
            assert layout.parentWidget().copy_button is not None
        frame = small.findChildren(MessageBrowser)[-1].parentWidget()
        assert frame.badge.text() == 'Li' and 'litsearch Assistant' in frame.badge.toolTip()
        assert small.add_message('user', 'ok').parentWidget().badge.text() == 'Me'
        assert _heights(small)[-2] * 1.5 < _heights(big)[-1]
    finally:
        big.close()
        small.close()


def test_the_environment_can_try_compact_in_any_app(tmp_path, monkeypatch):
    monkeypatch.setenv('QTPY_AI_SIDECAR_CHAT_LAYOUT', 'compact')
    dock = _dock(tmp_path)
    try:
        assert dock.chat_layout() == 'compact'
        assert hasattr(dock.add_message('user', 'hi').parentWidget(), 'badge')
    finally:
        dock.close()
