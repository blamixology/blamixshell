"""The two windows of `blamixshell mcp`: unlocking the vault, and allowing one command an AI assistant
wants to run. The assistant talks to us over a pipe; only a person at this computer can click here."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QInputDialog, QLabel, QLineEdit,
                               QPlainTextEdit, QVBoxLayout)

from .platform_ui import MONO_DEFAULT
from .settings import Settings
from .theme import C, apply_palette, set_theme, style_window

WAIT_SECONDS = 180           # nobody there: the answer is no
ARM_MS = 1200                # "Run it" can't be clicked before this, so a window popping up eats no stray click
_RISK = {"reads": ("Looks like it only reads", "ok"), "changes": ("Changes something on the server", "warn"),
         "destroys": ("Can destroy data or cut off access", "danger")}


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        settings = Settings()
        set_theme(settings.get("ui_theme", "Midnight"))
        apply_palette(app, settings)
        app.setQuitOnLastWindowClosed(False)
    return app


def _front(dialog: QDialog) -> None:
    """Keep it on top and bring it forward once `exec()` has shown it (shown before, it wouldn't be modal)."""
    style_window(dialog)
    dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    QTimer.singleShot(0, dialog, lambda: (dialog.raise_(), dialog.activateWindow()))


def ask_password(wrong: bool = False) -> str | None:
    _app()
    dialog = QInputDialog()
    dialog.setWindowTitle("BlamixShell: an AI assistant wants to see your servers")
    dialog.setLabelText(("Wrong password. " if wrong else "") + "Master password, to unlock the vault for it:")
    dialog.setTextEchoMode(QLineEdit.Password)
    dialog.resize(440, 140)
    QTimer.singleShot(WAIT_SECONDS * 1000, dialog, dialog.reject)
    _front(dialog)
    return dialog.textValue() if dialog.exec() == QDialog.Accepted else None


class ConfirmRun(QDialog):
    def __init__(self, server, command: str, risk: str, arm_ms: int = ARM_MS):
        super().__init__()
        self.setWindowTitle("BlamixShell: allow this command?")
        self.resize(640, 380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        head = QLabel(f"An AI assistant wants to run this on “{server.label}” "
                      f"({server.username}@{server.host}):", wordWrap=True)
        head.setTextFormat(Qt.PlainText)
        lay.addWidget(head)
        view = QPlainTextEdit(command, readOnly=True)
        view.setStyleSheet(f"font-family: {MONO_DEFAULT};")
        lay.addWidget(view, 1)
        label, color = _RISK[risk]
        lines = command.count("\n") + 1
        note = QLabel(f"● {label}" + (f"  ·  {lines} lines: read all of them" if lines > 1 else ""))
        note.setStyleSheet(f"color:{C[color]}; font-weight:600;")
        lay.addWidget(note)
        buttons = QDialogButtonBox()
        self.run_btn = buttons.addButton("Run it", QDialogButtonBox.AcceptRole)
        self.deny_btn = buttons.addButton("Don't run", QDialogButtonBox.RejectRole)
        self.run_btn.setAutoDefault(False)
        self.deny_btn.setDefault(True)                      # Enter and Esc say no
        self.run_btn.setEnabled(False)
        QTimer.singleShot(arm_ms, self, lambda: self.run_btn.setEnabled(True))
        QTimer.singleShot(WAIT_SECONDS * 1000, self, self.reject)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.deny_btn.setFocus()


def confirm_run(server, command: str, risk: str) -> bool:
    _app()
    dialog = ConfirmRun(server, command, risk)
    _front(dialog)
    return dialog.exec() == QDialog.Accepted
