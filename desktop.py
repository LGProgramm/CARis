"""Standalone-Hülle. Die eigentliche Ansicht kann ein bestehendes Qt-Fenster aufnehmen."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent / "ui_lib"))

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow

from schwarz_ui.design import logo
from schwarz_ui.view import RedactionView


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CARis  ·  PDF-Prüfung")
        self.setWindowIcon(QIcon(logo()))
        self.view = RedactionView()
        self.setCentralWidget(self.view)
        self.setMinimumSize(954, 580)
        area = self.screen().availableGeometry()
        self.resize(min(1380, area.width() - 48), min(880, area.height() - 56))

    def closeEvent(self, event):
        if self.view.may_leave():
            super().closeEvent(event)
        else:
            event.ignore()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = Window()
    app.setApplicationName("CARis")
    if "--self-test" in sys.argv:
        from smoke import check
        check(win)
        sys.exit(0)
    win.show()
    sys.exit(app.exec())
