"""Right-click on a link in a chat message offers to open it in the browser (user, 2026-12-14:
"it does not offer me to open in the default system browser, it must"). No dock, no settings."""
from qtpy.QtCore import QPoint, QRect
from qtpy.QtGui import QDesktopServices, QTextCursor
from qtpy.QtWidgets import QApplication

from qtpy_ai_sidecar.widgets import MessageBrowser


def _link_point(browser, word):
    """The viewport point in the middle of *word*."""
    text = browser.toPlainText()
    cursor = QTextCursor(browser.document())
    cursor.setPosition(text.index(word) + 2)
    rect: QRect = browser.cursorRect(cursor)
    return rect.center()


def test_right_click_on_a_link_offers_to_open_it(monkeypatch):
    app = QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toString()) or True)
    browser = MessageBrowser()
    browser.resize(500, 200)
    browser.setMarkdown('See [the paper](https://doi.org/10.64898/x) and plain words here, '
                        'and [a program](file:///C:/Windows/notepad.exe).')
    browser.show()
    app.processEvents()
    menu = browser.link_menu(_link_point(browser, 'paper'))
    first = menu.actions()[0]
    assert first.text() == 'Open link in your browser'
    assert any('Copy' in a.text() for a in menu.actions())          # Qt's own entries stay
    first.trigger()
    assert opened == ['https://doi.org/10.64898/x']
    plain = browser.link_menu(_link_point(browser, 'plain'))
    assert not [a for a in plain.actions() if a.text().startswith('Open link')]
    # a file: link in the model's text could run a program: never offered (like a left-click)
    program = browser.link_menu(_link_point(browser, 'program'))
    assert not [a for a in program.actions() if a.text().startswith('Open link')]
    assert opened == ['https://doi.org/10.64898/x']
    for m in (menu, plain, program):
        m.deleteLater()
    browser.deleteLater()
    app.processEvents()
