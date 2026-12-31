"""A4: words fill the cron, timer, service and firewall forms; the forms stay the gate."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import ai, ai_prompts, cron  # noqa: E402
from blamixshell.models import Server  # noqa: E402
from test_ai import anthropic_reply, fake  # noqa: E402,F401
from test_ai_explain import no_policy, panel_for, store, wait  # noqa: E402,F401


def reply(**fields):
    return json.dumps({"explanation": "done", "problem": "", **fields})


def test_cron_answers_are_checked():
    f = ai_prompts.parse_cron_form(reply(schedule="30 6 * * 1-5", command="/opt/b.sh"))
    assert (f["schedule"], f["command"]) == ("30 6 * * 1-5", "/opt/b.sh")
    for bad in (reply(schedule="61 * * * *", command="x"), reply(schedule="", command="x"),
                reply(schedule="@daily", command="ls\n* * * * * rm -rf /"), reply(problem="Which script?"), "no"):
        with pytest.raises(ValueError):
            ai_prompts.parse_cron_form(bad)
    assert ai_prompts.parse_cron_form(reply(schedule="@daily", command="x --token=[secret]"))["command"] == ""


def test_service_and_firewall_answers_are_checked():
    f = ai_prompts.parse_service_form(reply(name="shop.service", command="/usr/bin/node a.js", restart="sometimes",
                                            env=["PORT=1", "BAD", "K=[secret]", "A=1\nExecStartPre=/bin/rm"]))
    assert f["name"] == "shop" and f["restart"] == "on-failure" and f["env"] == ["PORT=1"]
    with pytest.raises(ValueError):
        ai_prompts.parse_service_form(reply(name="x", command="/bin/a", user="root\nExecStartPre=/bin/rm"))
    with pytest.raises(ValueError):
        ai_prompts.parse_service_form(reply(name="bad name", command="/bin/a"))
    f = ai_prompts.parse_firewall_form(reply(kind="port", port="8080", proto="UDP", zone="nope"), "ufw", [])
    assert (f["kind"], f["port"], f["proto"], f["zone"]) == ("port", "8080", "udp", "")
    for bad in (reply(kind="port", port="99999"), reply(kind="service", service="http")):   # ufw has no services here
        with pytest.raises(ValueError):
            ai_prompts.parse_firewall_form(bad, "ufw", [])
    assert ai_prompts.parse_firewall_form(reply(kind="service", service="http"), "firewalld", [])["kind"] == "service"


def test_compose_secrets_are_masked():
    q = ai_prompts.review_compose("compose.yml", "environment:\n  POSTGRES_PASSWORD: hunter2\n")
    request = ai.prepare(ai.Config("ollama", "m"), "s", q.user)
    assert "hunter2" not in request.user and "[secret]" in request.user


def dashboard(fake, store, monkeypatch, answer):
    pytest.importorskip("PySide6")
    from blamixshell.dashboard_ui import DashboardWindow
    from test_dashboard_fw_details import make
    _panel, settings, shown = panel_for(fake, store, monkeypatch)
    fake.body = anthropic_reply(answer)
    monkeypatch.setattr(ai_prompts, "server_context", lambda r: None)
    plain, _ = make()
    plain.pane.server = Server(host="h", name="web")
    dash = DashboardWindow(plain.pane, settings=settings, store=store)
    dash._runner = lambda: None
    return dash


def ask(dlg, words="do it"):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    dlg.fill_bar.words.setText(words)
    QTest.keyClick(dlg.fill_bar.words, Qt.Key_Return)
    wait(lambda: dlg.fill_bar.ask_btn.isEnabled() and dlg.fill_bar.status.text()
         and not dlg.fill_bar.status.text().startswith("Asking"))


def test_enter_fills_the_cron_form_and_creates_nothing(fake, store, monkeypatch):
    from blamixshell.dashboard_ui import _CronJobDialog
    dash = dashboard(fake, store, monkeypatch, reply(schedule="30 6 * * 1-5", command="rm -rf /tmp/cache"))
    dlg = _CronJobDialog(None, None, "", dash)
    dash._ai_cron(dlg)
    dlg.show()
    ask(dlg)
    assert dlg.isVisible() and dlg.result() == 0                       # Enter didn't press OK
    schedule, command, _on = dlg.values()
    assert schedule == "30 6 * * 1-5" and command == "rm -rf /tmp/cache"
    assert "destroy" in dlg.fill_bar.status.text()


def test_a_refused_answer_leaves_the_form_alone(fake, store, monkeypatch):
    from blamixshell.dashboard_ui import _CronJobDialog
    dash = dashboard(fake, store, monkeypatch, reply(problem="Which script?"))
    dlg = _CronJobDialog(None, None, "", dash)
    before = dlg.schedule()
    dash._ai_cron(dlg)
    ask(dlg)
    assert dlg.schedule() == before and not dlg.command.text() and "Which script" in dlg.fill_bar.status.text()


def test_the_set_schedule_method_round_trips():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from blamixshell.dashboard_ui import _CronJobDialog
    QApplication.instance() or QApplication([])
    for expr in ("*/10 * * * *", "15 * * * *", "0 2 * * *", "30 6 * * 0", "0 0 5 * *", "@reboot", "*/5 9-17 * * 1-5"):
        dlg = _CronJobDialog(cron.parse_line(f"{expr} /bin/true"), None, "")
        assert cron.classify(dlg.schedule()) == cron.classify(expr)
        dlg.set_schedule(expr)
        assert cron.classify(dlg.schedule()) == cron.classify(expr)


def test_service_and_firewall_forms(fake, store, monkeypatch):
    from blamixshell import firewall as fw
    from blamixshell.dashboard_ui import _FirewallRuleDialog, _NewServiceDialog
    dash = dashboard(fake, store, monkeypatch,
                     reply(name="shop", command="/usr/bin/node /srv/shop/app.js", user="shop", env=["PORT=80"]))
    dlg = _NewServiceDialog(dash)
    dash._ai_service(dlg)
    ask(dlg)
    name, text, *_ = dlg.values()
    assert name == "shop" and "User=shop" in text and 'Environment="PORT=80"' in text
    fake.body = anthropic_reply(reply(kind="port", port="443", proto="tcp"))
    dash._fw = fw.Firewall(manager="ufw")
    dlg = _FirewallRuleDialog("ufw", [], "", dash)
    dash._ai_firewall(dlg, [])
    ask(dlg)
    assert dlg.values()[:3] == ("port", "443", "tcp")


def test_no_box_without_ai_or_for_an_opted_out_server(fake, store, monkeypatch):
    from blamixshell.dashboard_ui import _NewServiceDialog
    dash = dashboard(fake, store, monkeypatch, "{}")
    dash.settings = {}
    dlg = _NewServiceDialog(dash)
    dash._ai_service(dlg)
    assert not hasattr(dlg, "fill_bar")
    dash.settings = {"ai_provider": "ollama"}
    dash.pane.server.ai_off = True
    store.servers[dash.pane.server.id] = dash.pane.server
    dash._ai_service(dlg)
    assert not hasattr(dlg, "fill_bar")


def test_compose_has_a_review_button_only_with_ai():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QPushButton
    from blamixshell.dashboard_ui import _ComposeFileDialog
    QApplication.instance() or QApplication([])
    asked = []
    dlg = _ComposeFileDialog("p", {"/a/compose.yml": "services: {}"}, review=asked.append)
    next(b for b in dlg.findChildren(QPushButton) if b.text() == "Review with AI").click()
    assert asked == [dlg]
    plain = _ComposeFileDialog("p", {"/a/compose.yml": "x"})
    assert not [b for b in plain.findChildren(QPushButton) if b.text() == "Review with AI"]
