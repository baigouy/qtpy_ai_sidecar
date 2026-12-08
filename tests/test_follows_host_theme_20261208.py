"""The chat panel takes the host application's colours, and changes with them (user
2026-12-08, litsearch screenshot: the cream chat beside the blue-grey app, "see how ugly the
color mix is ... allow theme of the sidecar to be adjusted to that of the rest of the GUI")."""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import QApplication, QFrame

from qtpy_ai_sidecar import theme
from qtpy_ai_sidecar.config import Config
from qtpy_ai_sidecar.widgets import AssistantDock

CR = QPalette.ColorRole
OLD_CREAM = ('#fbf7f1', '#fffdf9', '#b5754c', '#493c32')


def _set_palette(app, window, text, base, accent, on_accent='#ffffff'):
    p = QPalette(app.palette())
    for role, colour in ((CR.Window, window), (CR.WindowText, text), (CR.Base, base), (CR.Text, text),
                         (CR.Button, window), (CR.ButtonText, text), (CR.Highlight, accent),
                         (CR.HighlightedText, on_accent)):
        p.setColor(role, QColor(colour))
    app.setPalette(p)


def _wait():
    app = QApplication.instance()
    for _ in range(5):
        app.processEvents()


def test_the_panel_takes_the_host_colours_and_follows_a_theme_change(tmp_path):
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    _set_palette(app, '#f4f5f9', '#1f2430', '#ffffff', '#8199c9')       # litsearch
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path)))
    try:
        dock.resize(420, 640)
        dock.show()
        frame = dock.add_message('user', 'hello').parentWidget()
        _wait()
        qss = dock.widget().styleSheet()
        assert '#f4f5f9' in qss and '#8199c9' in qss
        assert not any(c in qss for c in OLD_CREAM)
        body = dock.widget().grab().toImage()
        assert body.pixelColor(1, 1) == QColor('#f4f5f9')

        _set_palette(app, '#1e1e2e', '#cdd6f4', '#181825', '#89b4fa', '#1e1e2e')   # dark theme
        _wait()
        qss = dock.widget().styleSheet()
        assert '#1e1e2e' in qss and '#89b4fa' in qss and '#f4f5f9' not in qss
        assert dock.widget().grab().toImage().pixelColor(1, 1) == QColor('#1e1e2e')
        # an existing bubble is repainted too: no light card left in a dark panel
        bubble = frame.grab().toImage()
        centre = bubble.pixelColor(bubble.width() // 2, bubble.height() - 4)
        assert theme.luminance(centre.name()) < 0.2
        # icons drawn in the text colour are redrawn light
        icon = dock.settings_button.icon().pixmap(16, 16).toImage()
        drawn = [icon.pixelColor(x, y) for x in range(16) for y in range(16) if icon.pixelColor(x, y).alpha() > 200]
        assert drawn and all(theme.luminance(c.name()) > 0.4 for c in drawn)
    finally:
        dock.shutdown()
        dock.close()
        dock.deleteLater()
        app.setPalette(original)
        _wait()


def test_clickable_bold_words_take_the_new_link_colour(tmp_path):
    """PyFigures render, Dark theme: the bold 'A' of a reply written under Light kept the light
    theme's dark blue and could hardly be read on the dark bubble."""
    from qtpy_ai_sidecar.widgets import MessageBrowser, PICK_SCHEME
    app = QApplication.instance() or QApplication([])
    original = QPalette(app.palette())
    _set_palette(app, '#ffffff', '#202020', '#ffffff', '#1e66f5')
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path)))
    try:
        dock.show()
        dock.add_message('assistant', 'Done: panel **A** is now 20 cm wide.')
        _wait()

        def pick_colours():
            colours = set()
            for browser in dock.findChildren(MessageBrowser):
                block = browser.document().begin()
                while block.isValid():
                    it = block.begin()
                    while not it.atEnd():
                        fmt = it.fragment().charFormat()
                        if fmt.isAnchor() and fmt.anchorHref().startswith(PICK_SCHEME + ':'):
                            colours.add(fmt.foreground().color().name())
                        it += 1
                    block = block.next()
            return colours

        assert pick_colours() == {theme.tokens()['link']}
        _set_palette(app, '#2d2d2d', '#dcdcdc', '#1e1e1e', '#2a64be')       # graphite dark
        _wait()
        t = theme.tokens()
        assert pick_colours() == {t['link']}
        assert theme.contrast(t['link'], t['base']) >= 3
    finally:
        dock.shutdown()
        dock.close()
        dock.deleteLater()
        app.setPalette(original)
        _wait()


def test_a_bubble_added_later_keeps_its_look_under_an_app_wide_stylesheet(tmp_path):
    """litsearch and the batoolset themes style every QWidget from the application: a bubble
    built and then put in the panel kept that look (no border, a solid text background)."""
    app = QApplication.instance() or QApplication([])
    original, sheet = QPalette(app.palette()), app.styleSheet()
    _set_palette(app, '#f4f5f9', '#1f2430', '#ffffff', '#8199c9')
    app.setStyleSheet('QMainWindow, QWidget { background: #f4f5f9; color: #1f2430; }'
                      ' QFrame { border: none; }')
    from qtpy.QtCore import Qt
    from qtpy.QtWidgets import QMainWindow
    win = QMainWindow()
    win.setCentralWidget(QFrame())
    dock = AssistantDock(Config(application='Demo', state_dir=str(tmp_path)), win)
    win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    try:
        layout = dock.add_message('user', 'hello')
        win.resize(900, 640)
        win.show()
        _wait()
        t = theme.tokens()
        image = layout.parentWidget().grab().toImage()
        assert image.pixelColor(image.width() // 2, 0) == QColor(t['border'])
        corner = layout.itemAt(1).widget().geometry().topLeft()             # the text area
        assert image.pixelColor(corner.x() + 2, corner.y() + 2) == QColor(t['accent_soft'])
    finally:
        dock.shutdown()
        win.close()
        win.deleteLater()
        app.setStyleSheet(sheet)
        app.setPalette(original)
        _wait()


def test_without_batoolset_the_copy_gives_the_same_colours(monkeypatch):
    """The sidecar does not require batoolset-gui (batoolset's tests check the copy matches)."""
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(theme, '_batoolset_tokens', None)
    t = theme.tokens(app.palette())
    assert t == theme.fallback_tokens(app.palette())
    assert theme.contrast(t['text'], t['window']) >= 7
