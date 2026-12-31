"""Copy and paste instead of an API: the prompt goes out masked, the pasted reply is handled like any answer."""
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import ai, ai_prompts  # noqa: E402
from test_ai_explain import no_policy, store, wait  # noqa: E402,F401


def ask(reply, user="ping db.example.com password=hunter2", **kwargs):
    cfg = ai.Config("manual", mask_hosts=True)
    request = ai.prepare(cfg, "Instructions.", user, ["db.example.com"])
    return ai.ask(cfg, request, **kwargs), request


def test_the_prompt_is_masked_and_hidden_names_come_back(monkeypatch):
    seen = []

    def bridge(prompt, cancel):
        seen.append(prompt)
        return "  Check " + prompt.split("ping ")[1].split()[0] + " first.  "

    monkeypatch.setattr(ai, "manual_bridge", bridge)
    pieces = []
    answer, _request = ask(None, on_text=pieces.append)
    assert seen[0].startswith("Instructions.") and "hunter2" not in seen[0] and "db.example.com" not in seen[0]
    assert answer.text == "Check db.example.com first." and pieces == [answer.text]


def test_giving_up_an_empty_reply_and_no_desktop(monkeypatch):
    monkeypatch.setattr(ai, "manual_bridge", lambda prompt, cancel: None)
    with pytest.raises(ai.Cancelled):
        ask(None)
    monkeypatch.setattr(ai, "manual_bridge", lambda prompt, cancel: "  \n ")
    with pytest.raises(ai.AIError, match="empty"):
        ask(None)
    monkeypatch.setattr(ai, "manual_bridge", None)
    with pytest.raises(ai.AIError, match="desktop app"):
        ask(None)


def test_the_window_takes_the_reply_into_the_panel(store):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from blamixshell import ai_ui
    app = QApplication.instance() or QApplication([])

    def dialog():
        return next((w for w in app.topLevelWidgets() if isinstance(w, ai_ui.PasteDialog) and w.isVisible()), None)

    ai.manual_bridge = ai_ui._Paste()
    panel = ai_ui.AnswerPanel({"ai_provider": "manual"}, store)
    panel.start(ai_prompts.Question("selection", "Explain", "Explain this.", "df -h"))
    wait(dialog)
    box = dialog()
    assert "df -h" in box.view.toPlainText() and not box.use_btn.isEnabled()
    box.copy_btn.click()
    assert QApplication.clipboard().text() == box.prompt
    box.reply.setPlainText(box.prompt)
    assert not box.use_btn.isEnabled()
    box.reply.setPlainText("**Disk** use.")
    box.use_btn.click()
    wait(lambda: "Answered" in panel.status.text())
    assert panel._text == "**Disk** use."

    panel.start(ai_prompts.Question("selection", "Again", "Explain this.", "free -m"))
    wait(dialog)
    dialog().reject()
    wait(lambda: "Cancelled" in panel.status.text())


def test_settings_turn_off_the_fields_it_does_not_need(store):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from blamixshell import ai_ui
    QApplication.instance() or QApplication([])
    page = ai_ui.AISettings({"ai_provider": "manual"}, store)
    assert not any(w.isEnabled() for w in (page.model, page.endpoint, page.key, page.test_btn))
    assert page.hosts.isEnabled() and "paste" in page.status.text()
