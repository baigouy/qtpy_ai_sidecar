"""Standalone branding; embedded docks preserve the host identity."""
import sys
from pathlib import Path
from qtpy.QtGui import QIcon


def _window_fixes():
    """batoolset.window_fixes, shared by every Qt app; None without batoolset-gui
    (the sidecar does not require it)."""
    try:
        from batoolset import window_fixes
    except ImportError:
        return None
    return window_fixes


def initialize_standalone():
    """Before the QApplication: the sidecar's own taskbar button (Windows)."""
    fixes = _window_fixes()
    if fixes is not None:
        fixes.set_app_id('QtPyAISidecar.Desktop.0.1')
    elif sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('QtPyAISidecar.Desktop.0.1')


def install_window_fixes(app):
    """After the QApplication: title bar in the window's light/dark and the right
    scale between screens with different scaling (only with batoolset-gui)."""
    fixes = _window_fixes()
    if fixes is not None:
        fixes.install_window_fixes(app)


def application_icon():
    return QIcon(str(Path(__file__).parent / 'resources' / 'sidecar.svg'))
