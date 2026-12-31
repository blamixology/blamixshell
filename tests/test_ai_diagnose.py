"""Diagnose, alert explanations and `report --explain`: what is sent, reading the answer, and the windows."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import ai, ai_prompts, alerts, cli, collect, dashboard as d  # noqa: E402
from blamixshell.models import Server  # noqa: E402
from sshserver import PASSWORD, USER, TestSSHServer  # noqa: E402
from test_ai import anthropic_reply, fake  # noqa: E402,F401
from test_ai_explain import no_policy, panel_for, store, wait  # noqa: E402,F401

ANSWER = json.dumps({"summary": "The disk is filling.", "findings": [
    {"severity": "info", "title": "Updates waiting", "why": "old", "next": "apt upgrade", "tab": "updates",
     "row": "openssl"},
    {"severity": "bad", "title": "nginx failed", "why": "no space", "next": "df -h", "tab": "services",
     "row": "nginx.service"},
    {"severity": "odd", "title": "No such tab", "why": "", "tab": "kitchen"}]})


def collected(monkeypatch):
    overview = d.Overview(host="prod-db-7", os="Debian 13")
    people = [SimpleNamespace(name="alice", uid=1000, system=False), SimpleNamespace(name="root", uid=0, system=False)]
    packages = [SimpleNamespace(package=f"pkg{i}", version="2") for i in range(300)]
    data = {"overview": overview, "users": (people, [], []), "updates": ("apt", packages),
            "services": ([], "")}
    monkeypatch.setattr(ai_prompts, "collect_report", lambda ctx: (data, {"firewall": "needs root"}))
    monkeypatch.setattr(d, "processes", lambda *a, **k: [d.Process(1, "alice", 90.0, 1.0, 10, "1:00", "yes")])
    monkeypatch.setattr(d, "logs", lambda *a, **k: "prod-db-7 kernel: I/O error\n" * 5)


def test_the_report_leaves_out_who_and_where(monkeypatch):
    collected(monkeypatch)
    q = ai_prompts.diagnose(collect.Context(None, "alice"))
    sent = json.loads(q.data)
    assert "alice" not in q.data and "address" not in sent and "host" not in sent["overview"]
    assert sent["users"] == {"login_accounts": 2, "uid_0_accounts": 1, "open_sessions": 0}
    assert sent["updates"]["count"] == 300 and len(sent["updates"]["some"]) == 40
    assert sent["processes"][0]["command"] == "yes" and len(sent["logs"]) == 5
    assert q.names == ("prod-db-7",) and sent["errors"] == {"firewall": "needs root"}


def test_nothing_readable_is_not_sent(monkeypatch):
    monkeypatch.setattr(ai_prompts, "collect_report", lambda ctx: ({}, {"overview": "connection lost"}))
    with pytest.raises(OSError, match="connection lost"):
        ai_prompts.diagnose(collect.Context(None))


def test_findings_are_ordered_and_checked():
    summary, found = ai_prompts.parse_findings("```json\n" + ANSWER + "\n```")
    assert summary == "The disk is filling."
    assert [(f.severity, f.tab) for f in found] == [("bad", "services"), ("warn", ""), ("info", "updates")]
    assert ai_prompts.parse_findings("nothing") is None and ai_prompts.parse_findings('{"findings": []}') == ("", [])


def test_alert_script_covers_the_time_of_the_alert():
    item = {"start": 1_000_000, "end": 1_000_120, "key": "service:nginx.service", "message": "nginx failed"}
    script = ai_prompts.alert_script(item)
    assert '--since "@999400" --until "@1000180"' in script and "-u nginx.service" in script
    assert "-u " not in ai_prompts.alert_script({"start": 5000, "key": "disk:/"})


def test_alert_question_says_what_is_from_then_and_from_now():
    out = "@@logs\nweb-9 nginx: no space\n@@unit\n@@ps\n99 1 nginx\n@@df\n/ 100%\n@@host\nweb-9\n@@end\n"
    runner = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(out=out))
    q = ai_prompts.explain_alert({"start": 1_000_000, "key": "disk:/", "message": "disk 95% full"}, runner)
    assert "disk 95% full" in q.data and "still open" in q.data and "NOW" in q.data and q.names == ("web-9",)


def test_diagnose_window_lists_findings_and_points_at_the_tab(fake, store, monkeypatch):
    from blamixshell import ai_ui
    collected(monkeypatch)
    _panel, settings, shown = panel_for(fake, store, monkeypatch)
    fake.body = anthropic_reply(ANSWER)
    monkeypatch.setattr(ai_prompts, "server_context", lambda r: None)
    panel = ai_ui.FindingsPanel(settings, store)
    panel.start_gathering("What's wrong?", lambda r: ai_prompts.diagnose(collect.Context(r)), object())
    wait(lambda: panel.findings)
    assert panel.list.count() == 3 and "nginx failed" in panel.list.item(0).text() and len(shown) == 1
    went = []
    panel.goto.connect(lambda tab, row: went.append((tab, row)))
    panel.goto_btn.click()
    assert went == [("services", "nginx.service")]


def test_a_failed_read_is_said_and_nothing_is_sent(fake, store, monkeypatch):
    panel, _settings, _shown = panel_for(fake, store, monkeypatch)

    def broken(_runner):
        raise OSError("channel closed")

    panel.start_gathering("x", broken, object())
    wait(lambda: "channel closed" in panel.status.text())
    assert not fake.requests


def test_dashboard_button_and_jump(store):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QPushButton
    from blamixshell.dashboard_ui import DashboardWindow, TAB_KEYS
    from test_dashboard_fw_details import make
    plain, _ = make()
    plain.pane.server = Server(host="h", name="web")
    on = DashboardWindow(plain.pane, settings={"ai_provider": "ollama"}, store=store)
    on.refresh = lambda force=False: None
    assert [b for b in on.findChildren(QPushButton) if b.text().strip() == "Diagnose"]
    assert not [b for b in plain.findChildren(QPushButton) if b.text().strip() == "Diagnose"]
    on._goto("services", "nginx.service")
    assert TAB_KEYS[on.tabs.currentIndex()] == "services" and on.svc_filter.text() == "nginx.service"


def test_alerts_window_explains_the_selected_alert(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from blamixshell.alerts_ui import AlertsDialog
    QApplication.instance() or QApplication([])
    log = alerts.AlertLog(tmp_path / "a.json")
    log.update("s1", "web", {"disk:/": "disk 95% full"})
    asked = []
    dlg = AlertsDialog(log=log, explain=lambda _w, item: asked.append(item["message"]))
    dlg.explain_btn.click()
    dlg.table.selectRow(0)
    dlg.explain_btn.click()
    assert asked == ["disk 95% full"]
    assert AlertsDialog(log=log).explain_btn.isHidden()


# ---------------------------------------------------------------- report --explain
def run_report(monkeypatch, store, fake, capsys, tmp_path, answer_status=200, *flags):
    from blamixshell import settings as settings_module
    saved = {"ai_provider": "anthropic", "ai_endpoint": fake.url}

    class Fixed(dict):
        def __init__(self):
            super().__init__(saved)

        def save(self):
            saved.update(self)

    monkeypatch.setattr(settings_module, "Settings", Fixed)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    monkeypatch.setenv("BLAMIXSHELL_HOME", str(tmp_path / "home"))
    store.set_ai_key(ai.key_id("anthropic", fake.url), "sk-test")
    fake.status = answer_status
    fake.body = anthropic_reply("All is **well**.") if answer_status == 200 else b'{"error":{"message":"no"}}'
    with TestSSHServer() as server:
        store.upsert(Server(name="web", host="127.0.0.1", port=server.port, username=USER, password=PASSWORD))
        a = cli.build_parser().parse_args(["report", "web", "--explain", "--accept-new", *flags])
        code = cli.cmd_report(store, a)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_report_gets_a_marked_summary_at_the_top(monkeypatch, store, fake, capsys, tmp_path):
    code, out, err = run_report(monkeypatch, store, fake, capsys, tmp_path)
    assert code == 0 and "written by AI" in out and out.index("All is **well**.") < out.index("## Overview")
    assert "your question" in err


def test_report_is_still_written_when_the_model_fails(monkeypatch, store, fake, capsys, tmp_path):
    code, out, err = run_report(monkeypatch, store, fake, capsys, tmp_path, 500)
    assert code == 1 and "## Overview" in out and "written by AI" not in out and "No summary" in err
