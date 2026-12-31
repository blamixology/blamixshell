"""A5: which sessions can be summarized, what of them is sent, and saving proposed snippets."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import ai_prompts, notes, session_log  # noqa: E402
from blamixshell.models import Server, Snippet  # noqa: E402
from test_ai import anthropic_reply, fake  # noqa: E402,F401
from test_ai_explain import no_policy, panel_for, store, wait  # noqa: E402,F401


@pytest.fixture
def logs(tmp_path):
    root = tmp_path / "logs"
    web = Server(name="web", host="web.example.com", username="deploy")
    log = session_log.CommandLog(root)
    log.add(web, "systemctl restart nginx", "terminal", "deploy@web:~$")
    log.add(web, "show services", "mcp")
    log.add(web, "df -h", "ai")
    rec = session_log.Recorder(root, web)
    rec.write(b"deploy@web:~$ \x1b[32muptime\x1b[0m\r\n up 3 days\r\n")
    rec.close()
    return root, web


def test_sessions_hold_what_was_done_and_not_who(logs):
    root, web = logs
    found = {s.kind: s for s in notes.sessions(root)}
    assert set(found) == {"recording", "commands"}
    assert all(s.server == "web" and s.host == "web.example.com" for s in found.values())
    commands = notes.read(found["commands"])
    assert "systemctl restart nginx" in commands and "df -h" in commands
    assert "show services" not in commands and "deploy" not in commands
    text = notes.read(found["recording"])
    assert "uptime" in text and "up 3 days" in text and "\x1b" not in text and "BlamixShell" not in text


def test_opted_out_servers_and_hops_to_them_are_refused(logs, store):
    root, web = logs
    session = notes.sessions(root)[0]
    assert notes.block_reason(store, session, "ls") == ""
    store.upsert(Server(name="vault-box", host="10.9.9.9", ai_off=True))
    assert "vault-box" in notes.block_reason(store, session, "$ ssh admin@10.9.9.9\nok")
    assert notes.block_reason(store, session, "ping 10.9.9.91") == ""
    web.ai_off = True
    store.upsert(web)
    assert "never send" in notes.block_reason(store, session, "ls")


def test_snippet_proposals_are_filtered():
    answer = json.dumps({"snippets": [
        {"name": "Restart", "command": "sudo systemctl restart nginx", "why": "often"},
        {"name": "twice", "command": "sudo systemctl restart nginx"},
        {"name": "two lines", "command": "ls\nrm -rf /"}, {"name": "hidden", "command": "curl -H [secret] x"},
        {"name": "", "command": "df -h"}, "junk"]})
    found = ai_prompts.parse_snippets(answer)
    assert [(x.name, x.command, x.risk) for x in found] == [
        ("Restart", "sudo systemctl restart nginx", "changes"), ("df -h", "df -h", "reads")]
    assert ai_prompts.parse_snippets("nothing") is None


def test_only_ticked_snippets_are_saved(fake, store, monkeypatch):
    from PySide6.QtCore import Qt
    from blamixshell import ai_ui
    _panel, settings, shown = panel_for(fake, store, monkeypatch)
    store.snippets.append(Snippet("have it", "uptime"))
    fake.body = anthropic_reply(json.dumps({"snippets": [{"name": n, "command": c} for n, c in
                                                         (("a", "du -sh /var"), ("b", "free -m"), ("c", "uptime"))]}))
    panel = ai_ui.SnippetPanel(settings, store)
    panel.start(ai_prompts.suggest_snippets("df -h", "commands"))
    wait(lambda: panel.list.count())
    assert panel.list.count() == 2 and not panel.save_btn.isEnabled() and len(shown) == 1
    panel.list.item(1).setCheckState(Qt.Checked)
    panel.save_btn.click()
    added = [s.command for s in store.snippets]
    assert added.count("free -m") == 1 and "du -sh /var" not in added and added.count("uptime") == 1
    assert not panel.save_btn.isEnabled()


def test_the_window_lists_sessions_and_asks_for_a_note(fake, logs, store, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QPushButton
    from blamixshell import ai_ui
    root, _web = logs
    _panel, settings, shown = panel_for(fake, store, monkeypatch)
    settings["log_dir"] = str(root)
    fake.body = anthropic_reply("**Done.**")
    dialog = ai_ui.SessionNotesDialog(settings, store)
    assert dialog.list.count() == 2
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Ticket note").click()
    window = dialog.findChild(ai_ui.AnswerWindow)
    wait(lambda: "Answered" in window.panel.status.text())
    assert "ticket note" in fake.requests[0][2]["messages"][0]["content"] and len(shown) == 1


def test_an_empty_log_folder_says_how_to_start(tmp_path, store):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from blamixshell import ai_ui
    QApplication.instance() or QApplication([])
    dialog = ai_ui.SessionNotesDialog({"log_dir": str(tmp_path)}, store)
    assert "command log" in dialog.hint.text() and not dialog.buttons[0].isEnabled()
