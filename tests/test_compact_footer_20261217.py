"""The space under the conversation (user 2026-12-17: "a lot of wasted space"): a message box
two lines high that grows with the text, the status and the context on one line (a small bar,
details in its tooltip), one line of warnings."""
from qtpy.QtWidgets import QApplication
from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.widgets import AssistantDock, short_count


def test_short_counts():
    assert [short_count(n) for n in (950, 7300, 73096, 327680, 1048576)] == ['950', '7.3k', '73k', '328k', '1.0M']


def test_the_box_grows_with_the_text_and_the_footer_is_one_line(tmp_path):
    app = QApplication.instance() or QApplication([])
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path), provider='mistral',
                                base_url='https://api.mistral.ai/v1', model='mistral-large-4',
                                context_tokens=327680))
    dock.resize(2200, 600)
    dock.show()
    app.processEvents()
    box = dock.input
    empty = box.height()
    assert empty < 76                                              # was a fixed 76 px
    box.setPlainText('\n'.join(['line'] * 5))
    app.processEvents()
    assert box.height() > empty
    box.setPlainText('\n'.join(['line'] * 40))
    app.processEvents()
    assert box.height() <= 8 * box.fontMetrics().lineSpacing() + 40   # stops growing, then scrolls
    box.clear()
    app.processEvents()
    assert box.height() == empty
    # status, bar and "73k / 328k" side by side
    dock.receive('context', {'estimated_tokens': 300000, 'context_tokens': 327680, 'output_tokens': 8192})
    dock.status.setText('Finished · 79.3s')
    app.processEvents()
    assert dock.context.text() == '300k / 328k' and 'output limit 8,192' in dock.context.toolTip()
    assert dock.context_bar.property('level') == 'full'
    assert abs(dock.status.geometry().center().y() - dock.context.geometry().center().y()) <= 3
    # the two warnings: one sign, one line, the whole text in the tooltip
    assert dock.notice.text().count('⚠') == 1 and '\n' not in dock.notice.text()
    assert 'outside this computer' in dock.notice.text() and 'api.mistral.ai' in dock.notice.toolTip()
    assert dock.footer.inline and dock.notice.height() <= dock.notice.fontMetrics().lineSpacing() + 6   # wide: one line
    dock.resize(500, 600)                                          # narrow: the warnings get their own line
    app.processEvents()
    assert not dock.footer.inline and dock.notice.geometry().top() > dock.status.geometry().bottom()
    dock.shutdown()
    dock.close()
