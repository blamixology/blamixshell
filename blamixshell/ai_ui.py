"""The AI parts of the desktop app: Settings → AI, the answer panel and the "what will be sent" view."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout,
                               QWidget)

from . import ai, ai_prompts, notes
from .models import Snippet, Store
from .platform_ui import MONO_DEFAULT
from .redact import Masker
from .session_log import log_root
from .settings import Settings
from .theme import C, style_window

_MODELS = {"anthropic": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]}


class PasteDialog(QDialog):
    """Copy and paste instead of an API: the prompt to take to any AI chat, and a box for its reply."""

    def __init__(self, prompt: str, parent=None):
        super().__init__(parent)
        self.prompt = prompt
        self.setWindowTitle("Ask your AI chat")
        self.resize(720, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.addWidget(QLabel("1. Copy this prompt into the chat you use. Secrets were removed by pattern "
                             "matching, which can miss some: look first.", wordWrap=True))
        self.view = QPlainTextEdit(readOnly=True)
        self.view.setPlainText(prompt)
        lay.addWidget(self.view, 3)
        self.copy_btn = QPushButton("Copy prompt")
        self.copy_btn.setObjectName("Primary")
        self.copy_btn.clicked.connect(self._copy)
        row = QHBoxLayout()
        row.addWidget(self.copy_btn)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(QLabel("2. Paste the whole reply here (the chat's own copy button keeps its formatting).",
                             wordWrap=True))
        self.reply = QPlainTextEdit()
        lay.addWidget(self.reply, 2)
        self.hint = QLabel("", objectName="Hint", wordWrap=True)
        lay.addWidget(self.hint)
        for box in (self.view, self.reply):
            box.setStyleSheet(f"font-family: {MONO_DEFAULT};")
        bb = QDialogButtonBox()
        self.use_btn = bb.addButton("Use this reply", QDialogButtonBox.AcceptRole)
        bb.addButton(QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for button in (self.copy_btn, *bb.buttons()):
            button.setAutoDefault(False)
        self.reply.textChanged.connect(self._check)
        self._check()
        style_window(self)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.prompt)
        self.hint.setText("Copied. Paste it into your AI chat, then copy the reply.")

    def _check(self) -> None:
        text = self.reply.toPlainText().strip()
        same = bool(text) and text.split() == self.prompt.split()
        if same:
            self.hint.setText("That is the prompt itself. Copy the chat's reply, then paste it here.")
        self.use_btn.setEnabled(bool(text) and not same)


class _Paste(QObject):
    """Carries a manual request from its worker thread to a PasteDialog. Created with this module, on the
    UI thread."""
    wanted = Signal(object)

    def __init__(self):
        super().__init__()
        self.wanted.connect(self._open)

    def __call__(self, prompt: str, cancel: ai.Cancel):
        job = {"prompt": prompt, "cancel": cancel, "reply": None, "done": threading.Event()}
        self.wanted.emit(job)
        job["done"].wait()
        return job["reply"]

    def _open(self, job) -> None:
        if job["cancel"].cancelled:
            job["done"].set()
            return
        dialog = PasteDialog(job["prompt"], QApplication.activeModalWidget() or QApplication.activeWindow())
        dialog.setWindowModality(Qt.ApplicationModal)
        watch = QTimer(dialog)          # the question may be dropped while the window is open
        watch.timeout.connect(lambda: job["cancel"].cancelled and dialog.reject())
        watch.start(200)

        def finished(result):
            if result == QDialog.Accepted:
                job["reply"] = dialog.reply.toPlainText()
            job["done"].set()
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.show()


ai.manual_bridge = _Paste()


class _Tester(QObject):
    done = Signal(bool, str)


class AISettings(QWidget):
    """The page's values are written by `save()`, when the Settings dialog is saved."""

    def __init__(self, settings: Settings, store: Store, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.store = store
        self._keys: dict[str, str] = {}      # typed but not saved yet: key id -> key
        self._kid = ""
        self._cancel: ai.Cancel | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        intro = QLabel("Off until you choose a provider. You use your own account or a model on your own "
                       "computer: there is no BlamixShell account or server in between.",
                       objectName="Hint", wordWrap=True)
        lay.addWidget(intro)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addLayout(form)

        self.provider = QComboBox()
        self.provider.addItem("Off", "")
        for name, p in ai.PROVIDERS.items():
            self.provider.addItem(p.label, name)
        self.provider.setCurrentIndex(max(0, self.provider.findData(settings.get("ai_provider", ""))))
        self.model = QComboBox()
        self.model.setEditable(True)
        self.endpoint = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        form.addRow("Provider", self.provider)
        form.addRow("Model", self.model)
        form.addRow("Endpoint", self.endpoint)
        form.addRow("API key", self.key)
        form.addRow("", QLabel("The key is kept in the encrypted vault, for this endpoint only.",
                               objectName="Hint", wordWrap=True))

        self.hosts = QCheckBox("Also hide host names, IP and e-mail addresses")
        self.hosts.setChecked(bool(settings.get("ai_mask_hosts", False)))
        form.addRow("Privacy", self.hosts)
        form.addRow("", QLabel("Passwords, keys and tokens are always removed before sending. This finds the "
                               "usual shapes and can miss some.", objectName="Hint", wordWrap=True))

        row = QHBoxLayout()
        self.test_btn = QPushButton("Test")
        self.test_btn.clicked.connect(self._test)
        preview = QPushButton("Try the masking…")
        preview.clicked.connect(self._preview)
        row.addWidget(self.test_btn)
        row.addWidget(preview)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = QLabel(objectName="Hint", wordWrap=True)
        self.status.setTextFormat(Qt.PlainText)      # provider error texts are shown as they are
        lay.addWidget(self.status)
        lay.addWidget(QLabel("Test sends one short fixed sentence. Server text is sent only when you ask for an "
                             "explanation; the first time for each kind, you see it before it goes.",
                             objectName="Hint", wordWrap=True))
        lay.addStretch(1)

        self._tester = _Tester()
        self._tester.done.connect(self._test_done)
        self._loaded = self.provider.currentData()
        self._fill(self._loaded, settings.get("ai_model", ""), settings.get("ai_endpoint", ""))
        self.provider.currentIndexChanged.connect(lambda _i: self._provider_changed())
        self.endpoint.editingFinished.connect(self._load_key)

    # ---- fields ---------------------------------------------------------------
    def _fill(self, provider: str, model: str, endpoint: str) -> None:
        p = ai.PROVIDERS.get(provider)
        self.model.clear()
        self.model.addItems(_MODELS.get(provider, []))
        self.model.setCurrentText(model or (p.model if p else ""))
        self.model.lineEdit().setPlaceholderText("the model's name, as your provider lists it" if p else "")
        self.endpoint.setText(endpoint)
        self.endpoint.setPlaceholderText(p.endpoint if p else "")
        for w in (self.model, self.endpoint, self.key, self.test_btn):
            w.setEnabled(bool(p) and provider != "manual")
        self.hosts.setEnabled(bool(p))
        self.status.setStyleSheet("")
        self.status.setText("Nothing is connected: each time, you copy the prompt into a chat of your choice "
                            "and paste its reply back. That chat's data settings apply."
                            if provider == "manual" else "")
        self._kid = ""
        self._load_key()

    def _provider_changed(self) -> None:
        self._remember_key()
        provider = self.provider.currentData()
        saved = provider == self.settings.get("ai_provider", "")
        self._fill(provider, self.settings.get("ai_model", "") if saved else "",
                   self.settings.get("ai_endpoint", "") if saved else "")

    def _key_id(self) -> str:
        provider = self.provider.currentData()
        return ai.key_id(provider, self.endpoint.text().strip()) if provider else ""

    def _remember_key(self) -> None:
        if self._kid:
            self._keys[self._kid] = self.key.text().strip()

    def _load_key(self) -> None:
        kid = self._key_id()
        if kid == self._kid:
            return
        self._remember_key()
        self._kid = kid
        self.key.setText(self._keys.get(kid, self.store.ai_keys.get(kid, "")) if kid else "")

    def config(self) -> ai.Config:
        return ai.Config(self.provider.currentData(), self.model.currentText(), self.endpoint.text(),
                         self.key.text(), self.hosts.isChecked())

    def save(self) -> None:
        self._load_key()
        self._remember_key()
        provider = self.provider.currentData()
        model = self.model.currentText().strip()
        default = ai.PROVIDERS[provider].model if provider else ""
        self.settings["ai_provider"] = provider
        self.settings["ai_model"] = "" if model == default else model
        self.settings["ai_endpoint"] = self.endpoint.text().strip()
        self.settings["ai_mask_hosts"] = self.hosts.isChecked()
        for kid, key in self._keys.items():
            if self.store.ai_keys.get(kid, "") != key:
                self.store.set_ai_key(kid, key)

    # ---- test and preview -----------------------------------------------------
    def _test(self) -> None:
        self._load_key()
        cfg = self.config()
        self.test_btn.setEnabled(False)
        self.status.setStyleSheet("")
        self.status.setText("Asking the model …")
        self._cancel = cancel = ai.Cancel()
        tester = self._tester                # kept alive by the thread if the dialog closes first

        def run():
            try:
                tester.done.emit(True, ai.test(cfg, cancel))
            except ai.AIError as e:
                tester.done.emit(False, str(e))
            except Exception as e:           # never leave the button disabled
                tester.done.emit(False, f"Unexpected problem: {e}")

        threading.Thread(target=run, daemon=True).start()

    def _test_done(self, ok: bool, message: str) -> None:
        self.test_btn.setEnabled(bool(self.provider.currentData()))
        self.status.setStyleSheet(f"color:{C['ok'] if ok else C['danger']}")
        self.status.setText(("✔ " if ok else "✖ ") + message)

    def _preview(self) -> None:
        names = [n for s in self.store.servers.values() for n in (s.host, s.name)]
        MaskPreview(self.hosts.isChecked(), names, self).exec()


class MaskPreview(QDialog):
    """Paste text, see it the way it would leave this computer."""

    def __init__(self, hosts: bool, names, parent=None):
        super().__init__(parent)
        self.hosts, self.names = hosts, names
        self.setWindowTitle("What would be sent")
        self.resize(640, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.addWidget(QLabel("Your text (it stays here):"))
        self.source = QPlainTextEdit()
        self.source.setPlaceholderText("Paste a log line, a config file, terminal output …")
        lay.addWidget(self.source, 1)
        lay.addWidget(QLabel("What an AI model would get:"))
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        lay.addWidget(self.result, 1)
        for box in (self.source, self.result):
            box.setStyleSheet(f"font-family: {MONO_DEFAULT};")
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.source.textChanged.connect(self._update)
        style_window(self)

    def _update(self) -> None:
        self.result.setPlainText(Masker(self.hosts, self.names).mask(self.source.toPlainText()))


# ================================================================ asking
class SendPreview(QDialog):
    """Exactly what goes (or went) to the model: already masked."""

    def __init__(self, cfg: ai.Config, request: ai.Prepared, confirm: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("What will be sent" if confirm else "What was sent")
        self.resize(720, 540)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        where = ("The prompt you were given to copy." if cfg.provider == "manual" else
                 f"To {ai.PROVIDERS[cfg.provider].label}, model {cfg.model}, at {ai.origin(cfg.endpoint)}.")
        head = QLabel(where + (" Nothing has been sent yet." if confirm else ""), wordWrap=True)
        head.setTextFormat(Qt.PlainText)
        lay.addWidget(head)
        view = QPlainTextEdit(readOnly=True)
        view.setStyleSheet(f"font-family: {MONO_DEFAULT};")
        view.setPlainText(f"--- instructions ---\n{request.system}\n\n--- your question ---\n{request.user}")
        lay.addWidget(view, 1)
        lay.addWidget(QLabel("Secrets are removed by pattern matching, which can miss some: look before you send.",
                             objectName="Hint", wordWrap=True))
        bb = QDialogButtonBox()
        if confirm:
            send = bb.addButton("Send", QDialogButtonBox.AcceptRole)
            send.setObjectName("Primary")
            bb.addButton(QDialogButtonBox.Cancel)
        else:
            bb.addButton(QDialogButtonBox.Close)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        style_window(self)


class _AnswerView(QTextBrowser):
    """Shows the model's Markdown and loads nothing it names: an image path in an answer could
    otherwise make the computer read a file or reach a network share."""

    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)

    def loadResource(self, kind, url):  # noqa: N802
        return None

    def show_markdown(self, text: str) -> None:
        self.document().setMarkdown(text, QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML)


class _Stream(QObject):
    context = Signal(int, object)
    gathered = Signal(int, object, object)       # question, context
    piece = Signal(int, str)
    done = Signal(int, bool, str)


class AnswerPanel(QWidget):
    """One question and its answer."""

    closed = Signal()

    def __init__(self, settings, store: Store, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.store = store
        self._gen = 0
        self._cancel: ai.Cancel | None = None
        self._cfg: ai.Config | None = None
        self._request: ai.Prepared | None = None
        self._text = ""
        self.setMinimumWidth(320)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        self.title = QLabel("", objectName="H2", wordWrap=True)
        self.status = QLabel("", objectName="Hint", wordWrap=True)
        self.status.setTextFormat(Qt.PlainText)
        self.view = _AnswerView()
        lay.addWidget(self.title)
        lay.addWidget(self.status)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self.stop)
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self._copy)
        self.sent_btn = QPushButton("What was sent")
        self.sent_btn.clicked.connect(self._show_sent)
        close = QPushButton("Close")
        close.clicked.connect(lambda: (self.stop(), self.closed.emit()))
        for b in (self.stop_btn, self.copy_btn, self.sent_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(close)
        for b in (self.stop_btn, self.copy_btn, self.sent_btn, close):
            b.setAutoDefault(False)          # in a dialog, Enter must not press one of these
        lay.addLayout(row)
        self._stream = _Stream()
        self._stream.context.connect(self._have_context)
        self._stream.gathered.connect(self._have_question)
        self._stream.piece.connect(self._on_piece)
        self._stream.done.connect(self._on_done)
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render)
        self._buttons(False)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self._text)

    def _buttons(self, running: bool) -> None:
        self.stop_btn.setVisible(running)
        self.copy_btn.setEnabled(bool(self._text) and not running)
        self.sent_btn.setEnabled(self._request is not None)

    def _say(self, message: str, bad: bool = False) -> None:
        self.status.setStyleSheet(f"color:{C['danger']}" if bad else "")
        self.status.setText(message)

    def start_gathering(self, title: str, gather, runner, names=()) -> None:
        """For a question that first has to read the server: `gather(runner)` builds it, off the UI thread."""
        if not self._begin(title, names):
            return
        self._say("Reading the server …")
        gen, stream = self._gen, self._stream

        def read():
            try:
                question = gather(runner)
            except Exception as e:
                stream.done.emit(gen, False, f"Could not read the server: {e}")
                return
            try:
                context = ai_prompts.server_context(runner)
            except Exception:
                context = None
            stream.gathered.emit(gen, question, context)

        threading.Thread(target=read, daemon=True).start()

    def _have_question(self, gen: int, question, context) -> None:
        if gen != self._gen:
            return
        self._question = question
        self._names += [n for n in question.names if n]
        self._have_context(gen, context)

    def _begin(self, title: str, names) -> bool:
        """Reset for a new question; False when AI isn't set up."""
        self.stop()
        self._cancel = None
        self._gen += 1
        self._question, self._names = None, list(names)
        self._text, self._request = "", None
        self.title.setText(title)
        self.view.clear()
        self._buttons(False)
        try:
            self._cfg = ai.config_from(self.settings, self.store.ai_keys)
            ai.check(self._cfg)
        except ai.AIError as e:
            self._say(str(e), bad=True)
            return False
        return True

    def start(self, question: ai_prompts.Question, runner=None, names=()) -> None:
        """`runner`: run commands on the server the question is about, to describe it to the model."""
        if not self._begin(question.title, names):
            return
        self._question = question
        self._names += [n for n in question.names if n]
        if runner is None:
            self._have_context(self._gen, None)
            return
        self._say("Reading what kind of server this is …")
        gen, stream = self._gen, self._stream

        def read():
            try:
                context = ai_prompts.server_context(runner)
            except Exception:           # the question is still worth asking without it
                context = None
            stream.context.emit(gen, context)

        threading.Thread(target=read, daemon=True).start()

    def _have_context(self, gen: int, context) -> None:
        if gen != self._gen:
            return
        try:
            request = ai.prepare(self._cfg, ai_prompts.system_prompt(context, self._question.answer),
                                 self._question.user, self._names)
        except ai.AIError as e:
            self._say(str(e), bad=True)
            return
        self._request = request
        self._buttons(False)
        seen = ai.seen_key(self._question.kind, self._cfg)
        # copy and paste needs no separate preview: its window shows the text, and only the user takes it out
        if self._cfg.provider != "manual" and seen not in self.settings.get("ai_seen", []):
            if SendPreview(self._cfg, request, True, self).exec() != QDialog.Accepted:
                if gen == self._gen:
                    self._request = None
                    self._buttons(False)
                    self._say("Not sent.")
                return
            if gen != self._gen:
                return
            self.settings["ai_seen"] = [*self.settings.get("ai_seen", []), seen]
            if hasattr(self.settings, "save"):
                self.settings.save()
        self._send(gen)

    def _send(self, gen: int) -> None:
        self._cancel = cancel = ai.Cancel()
        cfg, request, stream = self._cfg, self._request, self._stream
        self._say((f"Asking {cfg.model} …" if cfg.provider != "manual" else "Waiting for your chat's reply …") + (f"  {self._question.note}" if self._question.note else ""))
        self._buttons(True)

        def run():
            try:
                answer = ai.ask(cfg, request, on_text=lambda t: stream.piece.emit(gen, t), cancel=cancel)
                note = f"Answered by {answer.model}."
                if answer.truncated:
                    note += " The answer hit the length limit and is cut off."
                stream.done.emit(gen, True, note)
            except ai.AIError as e:
                stream.done.emit(gen, False, str(e))
            except Exception as e:
                stream.done.emit(gen, False, f"Unexpected problem: {e}")

        threading.Thread(target=run, daemon=True).start()

    def _on_piece(self, gen: int, piece: str) -> None:
        if gen != self._gen:
            return
        self._text += piece
        if not self._render_timer.isActive():
            self._render_timer.start(120)

    def _render(self) -> None:
        bar = self.view.verticalScrollBar()
        at, follow = bar.value(), bar.value() >= bar.maximum() - 4 and bar.value() > 0
        self.view.show_markdown(self._text)
        if follow:
            self.view.moveCursor(QTextCursor.End)
        else:
            bar.setValue(at)

    def _on_done(self, gen: int, ok: bool, message: str) -> None:
        if gen != self._gen:
            return
        self._cancel = None
        self._render_timer.stop()
        self._render()
        self._buttons(False)
        note = f"  {self._question.note}" if self._question and self._question.note else ""
        self._say(message + (note if ok else ""), bad=not ok)

    def stop(self) -> None:
        if self._cancel is not None:
            self._cancel.cancel()

    def _show_sent(self) -> None:
        if self._request is not None:
            SendPreview(self._cfg, self._request, False, self).exec()


class AnswerWindow(QDialog):
    """The panel as a window of its own, for dialogs and the dashboard."""

    def __init__(self, settings, store: Store, parent=None, panel=AnswerPanel):
        super().__init__(parent)
        self.setWindowTitle("AI explanation")
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = panel(settings, store)
        self.panel.closed.connect(self.close)
        lay.addWidget(self.panel)
        style_window(self)

    def hideEvent(self, e):  # noqa: N802
        if not e.spontaneous():          # closed (not just minimized): stop paying for an unread answer
            self.panel.stop()
        super().hideEvent(e)


def explain_in_window(parent, settings, store, question, runner=None, names=(), blocked: str = "") -> None:
    if blocked:
        QMessageBox.information(parent, "Not sent", blocked)
        return
    win = AnswerWindow(settings, store, parent)
    win.setAttribute(Qt.WA_DeleteOnClose)
    win.show()
    win.panel.start(question, runner, names)


# ================================================================ a command from words
_RISK_TEXT = {"reads": ("Only reads", "ok"), "changes": ("Changes something", "warn"),
              "destroys": ("Can destroy data or cut off access", "danger")}


class AskPanel(AnswerPanel):
    """Words in, a command out. Nothing here runs it: Insert only types it at the prompt."""

    insert = Signal(str)

    def __init__(self, settings, store: Store, runner_for=None, names=(), can_insert: bool = False, parent=None):
        """`runner_for()`: a Runner on the server the command is for (None: not known)."""
        super().__init__(settings, store, parent)
        self._runner_for = runner_for
        self._all_names = list(names)
        self._can_insert = can_insert
        self._proposal: ai_prompts.Proposal | None = None
        self._wanted = ""
        lay = self.layout()
        ask_row = QHBoxLayout()
        self.words = QLineEdit(placeholderText="What should it do?  e.g. show the 10 biggest files under /var")
        self.words.returnPressed.connect(self.ask)
        self.ask_btn = QPushButton("Ask", objectName="Primary")
        self.ask_btn.setAutoDefault(False)
        self.ask_btn.clicked.connect(self.ask)
        ask_row.addWidget(self.words, 1)
        ask_row.addWidget(self.ask_btn)
        lay.insertLayout(1, ask_row)
        self.command = QLineEdit()
        self.command.setStyleSheet(f"font-family: {MONO_DEFAULT};")
        self.command.textChanged.connect(lambda _t: self._show_risk())
        self.risk = QLabel()
        lay.insertWidget(3, self.command)
        lay.insertWidget(4, self.risk)
        row = lay.itemAt(lay.count() - 1).layout()
        self.insert_btn = QPushButton("Insert at the prompt")
        self.insert_btn.setToolTip("Types the command in the terminal without pressing Enter")
        self.insert_btn.clicked.connect(lambda: self.insert.emit(self.command.text().strip()))
        self.snippet_btn = QPushButton("Save as snippet")
        self.snippet_btn.clicked.connect(self._save_snippet)
        row.insertWidget(0, self.insert_btn)
        row.insertWidget(1, self.snippet_btn)
        for b in (self.insert_btn, self.snippet_btn):
            b.setAutoDefault(False)               # Enter in the question asks, nothing else
        self.title.setText("Ask for a command")
        self._reset()

    def ask(self) -> None:
        words = self.words.text().strip()
        if not words:
            return
        self._wanted = words
        self._reset()
        runner = self._runner_for() if self._runner_for else None
        self.start(ai_prompts.ask_command(words), runner, self._all_names)

    def _reset(self) -> None:
        self._proposal = None
        self.command.clear()
        self.command.hide()
        self.risk.hide()
        self.view.clear()
        self._buttons(False)

    def _copy(self) -> None:
        p = self._proposal
        # several lines are shown as one with ⏎ marks: copy the lines themselves (hidden characters spelled out)
        text = ai_prompts.visible(p.command) if p and not p.insertable else self.command.text()
        QGuiApplication.clipboard().setText(text)

    def _buttons(self, running: bool) -> None:
        super()._buttons(running)
        if not hasattr(self, "insert_btn"):        # still being built
            return
        has = self._proposal is not None and bool(self.command.text().strip()) and not running
        self.copy_btn.setEnabled(has)
        self.snippet_btn.setEnabled(has and self._proposal.insertable)
        self.insert_btn.setEnabled(has and self._can_insert and self._proposal.insertable
                                   and ai_prompts.insertable(self.command.text()))
        self.ask_btn.setEnabled(not running)

    def _on_piece(self, gen: int, piece: str) -> None:
        if gen == self._gen:
            self._text += piece                    # shown when it's whole: half a command is no use

    def _on_done(self, gen: int, ok: bool, message: str) -> None:
        if gen != self._gen:
            return
        self._cancel = None
        found = ai_prompts.parse_proposal(self._text) if ok else None
        self._proposal = found
        if not ok:
            self._say(message, bad=True)
        elif found is None:
            self.view.setPlainText(self._text)
            self._say("The answer isn't a command in the expected form; here it is as it came.", bad=True)
        else:
            self.view.setPlainText(found.explanation)
            if found.command:
                one_line = found.insertable
                self.command.setText(found.command if one_line else ai_prompts.visible(found.command)
                                     .replace("\n", " ⏎ "))
                self.command.setReadOnly(not one_line)
                self.command.show()
                note = "" if one_line else " It has more than one line, so it can only be copied."
                if "[secret]" in found.command:
                    note += " Replace [secret] with the real value."
                self._say(message + note)
            else:
                self._say("No command for that.")
        self._buttons(False)
        self._show_risk()

    def _show_risk(self) -> None:
        if self._proposal is None or not self.command.text().strip():
            self.risk.hide()
            self._buttons(self._cancel is not None)
            return
        label, color = _RISK_TEXT[ai_prompts.worst(self._proposal.risk, ai_prompts.local_risk(self.command.text()))]
        self.risk.setText(f"● {label}")
        self.risk.setStyleSheet(f"color:{C[color]}; font-weight:600;")
        self.risk.show()
        self._buttons(self._cancel is not None)

    def _save_snippet(self) -> None:
        command = self.command.text().strip()
        name, ok = QInputDialog.getText(self, "Save as snippet", "Name:", text=self._wanted[:60])
        if ok and name.strip() and command:
            self.store.snippets.append(Snippet(name.strip(), command))
            self.store.save()
            self._say("Saved to your snippets.")


class AskWindow(QDialog):
    def __init__(self, settings, store: Store, parent=None, runner_for=None, names=(), can_insert: bool = False,
                 about: str = ""):
        super().__init__(parent)
        self.setWindowTitle(f"Ask for a command{f' · {about}' if about else ''}")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = AskPanel(settings, store, runner_for, names, can_insert)
        self.panel.closed.connect(self.close)
        lay.addWidget(self.panel)
        style_window(self)
        self.panel.words.setFocus()

    def hideEvent(self, e):  # noqa: N802
        if not e.spontaneous():
            self.panel.stop()
        super().hideEvent(e)


# ================================================================ diagnose
_SEVERITY = {"bad": ("●", "danger"), "warn": ("●", "warn"), "info": ("○", "muted")}


class FindingsPanel(AnswerPanel):
    """The model's findings as a list, each one leading back to the dashboard tab it came from."""

    goto = Signal(str, str)          # tab key, text of the row

    def __init__(self, settings, store: Store, parent=None):
        super().__init__(settings, store, parent)
        self.findings: list[ai_prompts.Finding] = []
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show)
        self.layout().insertWidget(2, self.list, 1)
        row = self.layout().itemAt(self.layout().count() - 1).layout()
        self.goto_btn = QPushButton("Show in the dashboard")
        self.goto_btn.setAutoDefault(False)
        self.goto_btn.clicked.connect(self._go)
        self.list.itemDoubleClicked.connect(lambda _i: self._go())
        row.insertWidget(0, self.goto_btn)
        self._clear()

    def _begin(self, title: str, names) -> bool:
        self._clear()
        return super()._begin(title, names)

    def _clear(self) -> None:
        self.findings = []
        self.list.clear()
        self.list.hide()
        self.goto_btn.setEnabled(False)

    def _on_piece(self, gen: int, piece: str) -> None:
        if gen == self._gen:
            self._text += piece                        # shown when it's whole

    def _on_done(self, gen: int, ok: bool, message: str) -> None:
        if gen != self._gen:
            return
        self._cancel = None
        found = ai_prompts.parse_findings(self._text) if ok else None
        if not ok:
            self._say(message, bad=True)
        elif found is None:
            self.view.setPlainText(self._text)
            self._say("The answer isn't in the expected form; here it is as it came.", bad=True)
        else:
            summary, self.findings = found
            self._say(f"{message}  {summary}")
            for f in self.findings:
                mark, color = _SEVERITY[f.severity]
                self.list.addItem(f"{mark}  {f.title}" + (f"   ({f.tab.title()})" if f.tab else ""))
                self.list.item(self.list.count() - 1).setForeground(QColor(C[color]))
            if self.findings:
                self.list.show()
                self.list.setCurrentRow(0)
            else:
                self.view.setPlainText("Nothing wrong was found in what was read.")
            self._text = "\n\n".join([summary] + [f"[{f.severity}] {f.title}\n{f.text}" for f in self.findings])
        self._buttons(False)

    def _show(self, i: int) -> None:
        if 0 <= i < len(self.findings):
            f = self.findings[i]
            self.view.setPlainText(f.text + (f"\n\nSeen in: {f.tab.title()}  {f.row}" if f.tab else ""))
            self.goto_btn.setEnabled(bool(f.tab))

    def _go(self) -> None:
        i = self.list.currentRow()
        if 0 <= i < len(self.findings) and self.findings[i].tab:
            self.goto.emit(self.findings[i].tab, self.findings[i].row)


class FindingsWindow(AnswerWindow):
    def __init__(self, settings, store: Store, parent=None):
        super().__init__(settings, store, parent, FindingsPanel)
        self.setWindowTitle("What's wrong with this server?")
        self.resize(660, 600)


def explain_alert(parent, settings, store, item: dict, runner, names=(), blocked: str = "") -> None:
    if blocked or runner is None:
        QMessageBox.information(parent, "Not sent" if blocked else "Explain the alert",
                                blocked or "Connect to this server first: what happened is read from its logs.")
        return
    win = AnswerWindow(settings, store, parent)
    win.setAttribute(Qt.WA_DeleteOnClose)
    win.show()
    win.panel.start_gathering("Explain the alert", lambda r: ai_prompts.explain_alert(item, r), runner, names)


# ================================================================ words into a form
class _WordsEdit(QLineEdit):
    """Enter asks. It must not reach the dialog, whose default button would create the thing."""

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.returnPressed.emit()
            e.accept()
            return
        super().keyPressEvent(e)


class FillBar(AnswerPanel):
    """A line of words above a form. `question(words)` builds the request; `apply(answer)` puts the checked
    values in the form and returns what to say (ValueError: why nothing was filled in)."""

    def __init__(self, settings, store: Store, question, apply, placeholder: str, runner=None, names=(),
                 parent=None):
        super().__init__(settings, store, parent)
        self._make, self._apply = question, apply
        self._fill_runner, self._fill_names = runner, list(names)
        self.setMinimumWidth(0)
        lay = self.layout()
        lay.setContentsMargins(0, 0, 0, 6)
        self.title.hide()
        self.view.hide()
        self.copy_btn.hide()
        buttons = lay.itemAt(lay.count() - 1).layout()
        for i in reversed(range(buttons.count())):
            w = buttons.itemAt(i).widget()
            if w is not None and w.text() == "Close":
                w.hide()
        row = QHBoxLayout()
        self.words = _WordsEdit()
        self.words.setPlaceholderText(placeholder)
        self.words.returnPressed.connect(self.ask)
        self.ask_btn = QPushButton("Fill with AI")
        self.ask_btn.setAutoDefault(False)
        self.ask_btn.clicked.connect(self.ask)
        row.addWidget(self.words, 1)
        row.addWidget(self.ask_btn)
        lay.insertLayout(0, row)
        self._buttons(False)

    def ask(self) -> None:
        words = self.words.text().strip()
        if words and self.ask_btn.isEnabled():
            self.start(self._make(words), self._fill_runner, self._fill_names)

    def _buttons(self, running: bool) -> None:
        super()._buttons(running)
        if hasattr(self, "ask_btn"):
            self.ask_btn.setEnabled(not running)
            self.sent_btn.setVisible(self._request is not None)

    def _on_piece(self, gen: int, piece: str) -> None:
        if gen == self._gen:
            self._text += piece

    def _on_done(self, gen: int, ok: bool, message: str) -> None:
        if gen != self._gen:
            return
        self._cancel = None
        self._buttons(False)
        if not ok:
            self._say(message, bad=True)
            return
        try:
            said = self._apply(self._text)
        except ValueError as e:
            self._say(str(e), bad=True)
            return
        self._say(f"Filled in by AI: check it before you go on. {said}")


# ================================================================ session notes
class SnippetPanel(AnswerPanel):
    """Proposed snippets with a tick box each; nothing is saved until "Save ticked"."""

    def __init__(self, settings, store: Store, parent=None):
        super().__init__(settings, store, parent)
        self.ideas: list[ai_prompts.SnippetIdea] = []
        self.list = QListWidget()
        self.list.itemChanged.connect(lambda _i: self._buttons(self._cancel is not None))
        self.layout().insertWidget(2, self.list, 1)
        self.view.hide()
        row = self.layout().itemAt(self.layout().count() - 1).layout()
        self.save_btn = QPushButton("Save ticked")
        self.save_btn.setAutoDefault(False)
        self.save_btn.clicked.connect(self._save)
        row.insertWidget(0, self.save_btn)
        self.copy_btn.hide()
        self._buttons(False)

    def _ticked(self) -> list:
        return [idea for i, idea in enumerate(self.ideas) if self.list.item(i).checkState() == Qt.Checked]

    def _buttons(self, running: bool) -> None:
        super()._buttons(running)
        if hasattr(self, "save_btn"):
            self.save_btn.setEnabled(not running and bool(self.ideas) and bool(self._ticked()))

    def _on_piece(self, gen: int, piece: str) -> None:
        if gen == self._gen:
            self._text += piece

    def _on_done(self, gen: int, ok: bool, message: str) -> None:
        if gen != self._gen:
            return
        self._cancel = None
        found = ai_prompts.parse_snippets(self._text) if ok else None
        if not ok:
            self._say(message, bad=True)
        elif found is None:
            self.view.setPlainText(self._text)
            self.view.show()
            self._say("The answer isn't in the expected form; here it is as it came.", bad=True)
        else:
            have = {s.command for s in self.store.snippets}
            self.ideas = [x for x in found if x.command not in have]
            for idea in self.ideas:
                label = _RISK_TEXT[idea.risk][0]
                item = QListWidgetItem(f"{idea.name}\n    {idea.command}\n    {label}. {idea.why}")
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                self.list.addItem(item)
            self._say(message if self.ideas else "Nothing new worth keeping was found.")
        self._buttons(False)

    def _save(self) -> None:
        chosen = self._ticked()
        for idea in chosen:
            self.store.snippets.append(Snippet(idea.name, idea.command))
        self.store.save()
        for i, idea in enumerate(self.ideas):
            if idea in chosen:
                item = self.list.item(i)
                item.setCheckState(Qt.Unchecked)
                item.setFlags(Qt.NoItemFlags)
        self._say(f"Saved {len(chosen)} to your snippets.")
        self._buttons(False)


class SessionNotesDialog(QDialog):
    """Pick a recording or a day of the command log, then what to make of it."""

    def __init__(self, settings, store: Store, parent=None):
        super().__init__(parent)
        self.settings, self.store = settings, store
        self.setWindowTitle("Session notes")
        self.resize(640, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.addWidget(QLabel("Sessions from your recordings and command log, newest first:"))
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.items = notes.sessions(log_root(settings))
        self.list.addItems([s.label for s in self.items])
        self.hint = QLabel("", objectName="Hint", wordWrap=True)
        lay.addWidget(self.hint)
        if not self.items:
            self.hint.setText("Nothing recorded yet. Turn on the command log in Settings, or record a session with "
                              "the record button of a terminal.")
        row = QHBoxLayout()
        self.buttons = []
        for text, what in (("Ticket note", "ticket"), ("Runbook", "runbook"), ("Suggest snippets", "snippets")):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _c=False, w=what: self.make(w))
            row.addWidget(button)
            self.buttons.append(button)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)
        self.list.currentRowChanged.connect(self._sync)
        self.list.setCurrentRow(0 if self.items else -1)
        self._sync()
        style_window(self)

    def _sync(self, *_a) -> None:
        for button in self.buttons:
            button.setEnabled(0 <= self.list.currentRow() < len(self.items))

    def make(self, what: str) -> None:
        session = self.items[self.list.currentRow()]
        try:
            text = notes.read(session)
        except OSError as e:
            self.hint.setText(f"Could not read it: {e}")
            return
        if not text.strip():
            self.hint.setText("That session is empty.")
            return
        blocked = notes.block_reason(self.store, session, text)
        if blocked:
            QMessageBox.information(self, "Not sent", blocked)
            return
        if what == "snippets":
            question, panel = ai_prompts.suggest_snippets(text, session.kind), SnippetPanel
        else:
            question, panel = ai_prompts.summarize_session(text, session.kind, what), AnswerPanel
        win = AnswerWindow(self.settings, self.store, self, panel)
        win.setWindowTitle(question.title)
        win.setAttribute(Qt.WA_DeleteOnClose)
        win.show()
        win.panel.start(question, None, [*ai_prompts.known_names(self.store), session.server, session.host])
