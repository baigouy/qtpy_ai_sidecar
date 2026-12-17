"""The chat panel's colours, taken from the host application's palette (user 2026-12-08:
"allow theme of the sidecar to be adjusted to that of the rest of the GUI").

The host sets its QApplication palette (batoolset.theme.apply_theme does, so do PyFigures,
litsearch and DudeMail); the panel reads it through tokens() and rebuilds its stylesheet
when the palette changes. The tokens come from batoolset.theme, the one place theming
lives; the copy below is used only when batoolset-gui is not installed (the sidecar does
not require it) and is kept identical by batoolset's tests."""
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import QApplication

try:
    from batoolset.theme import tokens as _batoolset_tokens
except Exception:                        # not installed, or an older batoolset-gui
    _batoolset_tokens = None


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def luminance(colour):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(colour)
    return 0.2126 * channel(c.red()) + 0.7152 * channel(c.green()) + 0.0722 * channel(c.blue())


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


_STATUS = {
    False: dict(success='#2e7d32', danger='#b3261e', warning='#a15c00', info='#3d7ab8',
                purple='#9a5fb8', danger_bg='#fdecea', flash='#ffe9a8'),
    True: dict(success='#81c995', danger='#f28b82', warning='#fbbc66', info='#8ab4f8',
               purple='#d7aefb', danger_bg='#4a2b2b', flash='#6b5a1e'),
}


def fallback_tokens(palette):
    """Same as batoolset.theme.tokens (see there)."""
    CR = QPalette.ColorRole
    window = QColor(palette.color(CR.Window)).name()
    base = QColor(palette.color(CR.Base)).name()
    text = QColor(palette.color(CR.WindowText)).name()
    accent = QColor(palette.color(CR.Highlight)).name()
    on_accent = QColor(palette.color(CR.HighlightedText)).name()
    dark = luminance(window) < 0.2
    if base == window:
        base = mix(window, '#ffffff', 0.06 if dark else 0.6)
    t = dict(
        dark=dark, window=window, base=base, text=text,
        muted=mix(text, window, 0.4),
        border=mix(text, window, 0.75),
        hover=mix(text, window, 0.9),
        accent=accent, on_accent=on_accent,
        accent_hover=mix(accent, '#ffffff' if dark else '#000000', 0.15),
        accent_soft=mix(accent, base, 0.82 if dark else 0.86),
        disabled_bg=mix(text, window, 0.85),
        disabled_text=mix(text, window, 0.5),
        link=accent if contrast(accent, base) >= 4.5 else mix(accent, text, 0.45),
    )
    t.update(_STATUS[dark])
    return t


def tokens(palette=None):
    if palette is None:
        palette = QApplication.instance().palette()
    if _batoolset_tokens is not None:
        return _batoolset_tokens(palette)
    return fallback_tokens(palette)


def panel_qss(t):
    """The chat panel's stylesheet in the colours *t* (from tokens())."""
    return f'''QLabel#modelNotice {{color:{t['warning']};}}
        QLabel#chatStatus, QLabel#contextLabel {{color:{t['muted']};}}
        QProgressBar#contextBar {{background:{t['border']};border:0;border-radius:3px;}}
        QProgressBar#contextBar::chunk {{background:{t['accent']};border-radius:3px;}}
        QProgressBar#contextBar[level="high"]::chunk {{background:{t['warning']};}}
        QProgressBar#contextBar[level="full"]::chunk {{background:{t['danger']};}}
        QLabel#composeNote {{color:{t['muted']};font-style:italic;}}
        QWidget#sidecarBody {{background:{t['window']};color:{t['text']};}}
        QFrame#composerFrame {{background:{t['base']};border:1px solid {t['border']};border-radius:18px;}}
        QPlainTextEdit#composerInput {{background:transparent;border:0;border-radius:0;padding:5px;color:{t['text']};}}
        QPlainTextEdit#composerInput:disabled {{background:transparent;color:{t['disabled_text']};}}
        QFrame#composerFrame QComboBox {{background:transparent;border:0;padding:3px;color:{t['muted']};}}
        QPushButton#composerSend {{background:{t['accent']};border:0;border-radius:18px;padding:0;}}
        QPushButton#composerSend:hover {{background:{t['accent_hover']};}}
        QPushButton#composerSend:disabled {{background:{t['disabled_bg']};}}
        QPlainTextEdit {{background:{t['base']};color:{t['text']};border:1px solid {t['border']};border-radius:9px;padding:9px;}}
        QPlainTextEdit:disabled {{background:{t['disabled_bg']};color:{t['disabled_text']};}}
        QPushButton {{padding:7px;border:1px solid {t['border']};border-radius:7px;background:{t['base']};color:{t['text']};}}
        QPushButton:hover {{background:{t['hover']};}}
        QPushButton:disabled {{color:{t['disabled_text']};}}
        QScrollArea {{border:0;background:transparent;}}
        QScrollArea > QWidget > QWidget {{background:transparent;}}
        QFrame[role="assistant"] {{background:{t['base']};border:1px solid {t['border']};border-radius:12px;}}
        QFrame[role="user"] {{background:{t['accent_soft']};border:1px solid {t['border']};border-radius:12px;}}
        QFrame[compact="true"] {{border-radius:8px;}}
        QLabel#roleBadge {{color:{t['muted']};background:{t['base']};border:1px solid {t['border']};border-radius:9px;font-size:8pt;font-weight:600;}}
        QLabel#roleBadge[role="user"] {{background:{t['accent_soft']};}}
        QFrame#bubbleHeader, QFrame#bubbleActions {{background:transparent;border:0;}}
        QLabel#bubbleTitle {{color:{t['muted']};font-weight:600;background:transparent;}}
        QTextBrowser {{background:transparent;border:0;color:{t['text']};}}'''
