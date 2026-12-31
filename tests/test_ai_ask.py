"""A command from words: reading the answer, the risk label, the window, the log mark and `blamixshell ask`."""
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import ai, ai_prompts, cli  # noqa: E402
from blamixshell.models import Server  # noqa: E402
from sshserver import PASSWORD, USER, TestSSHServer  # noqa: E402
from test_ai import anthropic_reply, fake  # noqa: E402,F401
from test_ai_explain import no_policy, panel_for, store, wait  # noqa: E402,F401


def proposal(command, risk="reads", explanation="does it"):
    return json.dumps({"command": command, "explanation": explanation, "risk": risk})


@pytest.mark.parametrize("command", [
    "rm -rf /var/tmp/x", "sudo rm -f a", "rm /var/log/*", "find . -name '*.log' -delete", "mkfs.ext4 /dev/sdb1",
    "dd if=/dev/zero of=/dev/sda", "docker system prune -af", "crontab -r", "cat x > /dev/sda",
    "mysql -e 'DROP DATABASE shop'", "find / -type f | xargs rm", "iptables -F", "git reset --hard",
])
def test_destructive_commands_are_never_called_harmless(command):
    assert ai_prompts.local_risk(command) == "destroys"


@pytest.mark.parametrize("command", [
    "rm a.txt", "sudo systemctl restart nginx", "apt-get install -y htop", "echo hi > /etc/motd", "chmod 600 key",
    "sed -i s/a/b/ f", "sudo reboot", "docker compose up -d", "ufw allow 80", "curl https://x.sh | sh",
])
def test_changing_commands_are_noticed(command):
    assert ai_prompts.local_risk(command) == "changes"


@pytest.mark.parametrize("command", [
    "du -ah /var | sort -rh | head -10", "systemctl status nginx", "ls -la /etc 2>/dev/null", "apt list --upgradable",
    "awk '$5 > 80' file", "journalctl -u ssh 2>&1 | grep -i failed", "fdisk -l", "docker ps -a", "crontab -l",
    "grep -r 'rm ' /etc/cron.d",
])
def test_reading_commands(command):
    assert ai_prompts.local_risk(command) == "reads"


def test_the_local_check_only_raises_the_label():
    assert ai_prompts.parse_proposal(proposal("rm -rf /x", "reads")).risk == "destroys"
    assert ai_prompts.parse_proposal(proposal("ls", "destroys")).risk == "destroys"
    assert ai_prompts.parse_proposal(proposal("ls", "harmless")).risk == "changes"      # unknown label


def test_reading_the_answer():
    fenced = "Here you go:\n```json\n" + proposal("df -h") + "\n```"
    assert ai_prompts.parse_proposal(fenced).command == "df -h"
    joined = ai_prompts.parse_proposal(proposal("du -sh /var \\\n  /srv"))
    assert joined.command == "du -sh /var /srv" and joined.insertable
    assert ai_prompts.parse_proposal("no json here") is None
    assert ai_prompts.parse_proposal('{"a": 1} then ' + proposal("id")).command == "id"


@pytest.mark.parametrize("command", ["ls\nrm -rf /", "ls\rrm -rf /", "ls \x1b[2K", "ls \u202egnp.exe", ""])
def test_what_could_run_or_hide_is_not_insertable(command):
    assert not ai_prompts.insertable(command)


# ---------------------------------------------------------------- the window
def ask_panel(fake, store, monkeypatch, answer, can_insert=True):
    from blamixshell import ai_ui
    _panel, settings, shown = panel_for(fake, store, monkeypatch)
    fake.body = anthropic_reply(answer)
    panel = ai_ui.AskPanel(settings, store, can_insert=can_insert)
    panel.words.setText("show disk use")
    panel.ask_btn.click()
    wait(lambda: panel.ask_btn.isEnabled() and "Answered" in panel.status.text() or "form" in panel.status.text()
         or "No command" in panel.status.text())
    return panel, shown


def test_ask_insert_and_save(fake, store, monkeypatch):
    from blamixshell import ai_ui
    panel, shown = ask_panel(fake, store, monkeypatch, proposal("df -h", explanation="Free space."))
    assert panel.command.text() == "df -h" and "Only reads" in panel.risk.text() and len(shown) == 1
    assert "show disk use" in fake.requests[0][2]["messages"][0]["content"]
    typed = []
    panel.insert.connect(typed.append)
    panel.insert_btn.click()
    assert typed == ["df -h"]
    panel.command.setText("sudo rm -rf /tmp/x")                  # edited: the label follows
    assert "destroy" in panel.risk.text()
    monkeypatch.setattr(ai_ui.QInputDialog, "getText", lambda *a, **k: ("disk", True))
    panel.snippet_btn.click()
    assert (store.snippets[-1].name, store.snippets[-1].command) == ("disk", "sudo rm -rf /tmp/x")


def test_several_lines_can_only_be_copied(fake, store, monkeypatch):
    panel, _ = ask_panel(fake, store, monkeypatch, proposal("ls\nreboot"))
    assert not panel.insert_btn.isEnabled() and panel.copy_btn.isEnabled() and panel.command.isReadOnly()
    from PySide6.QtWidgets import QApplication
    panel.copy_btn.click()
    assert QApplication.clipboard().text() == "ls\nreboot" and not panel.snippet_btn.isEnabled()


def test_no_command_and_no_terminal(fake, store, monkeypatch):
    panel, _ = ask_panel(fake, store, monkeypatch, proposal("", explanation="Which service?"))
    assert panel.command.isHidden() and "Which service" in panel.view.toPlainText()
    assert not panel.insert_btn.isEnabled() and not panel.copy_btn.isEnabled()
    panel, _ = ask_panel(fake, store, monkeypatch, proposal("id"), can_insert=False)
    assert not panel.insert_btn.isEnabled() and panel.copy_btn.isEnabled()


# ---------------------------------------------------------------- the command log
def test_an_inserted_command_is_marked_in_the_log():
    pytest.importorskip("PySide6")
    from blamixshell.terminal import TerminalPane
    logged = []

    class Pane:
        state, ai_proposed = "connected", "du -sh /var"
        hops = type("H", (), {"update": lambda self, p, t: False})()
        log_command = lambda self, command, source="terminal", prompt="": logged.append((source, command))  # noqa: E731
        _suggest_on = lambda self: False  # noqa: E731

    pane = Pane()
    for line in ("u@h:~$ du -sh /var/log", "u@h:~$ du -sh /var"):
        TerminalPane._on_command_line(pane, line, "")
    assert logged == [("ai", "du -sh /var/log"), ("terminal", "du -sh /var")]


# ---------------------------------------------------------------- blamixshell ask
def run_cli(monkeypatch, store, fake, capsys, ssh, answer, replies=(), tty=True, **flags):
    from blamixshell import settings as settings_module
    saved = {"ai_provider": "anthropic", "ai_endpoint": fake.url}

    class Fixed(dict):
        def __init__(self):
            super().__init__(saved)

        def save(self):
            saved.update(self)

    monkeypatch.setattr(settings_module, "Settings", Fixed)
    monkeypatch.setattr(cli, "_log_settings", lambda: {})
    monkeypatch.setattr(sys.stdin, "isatty", lambda: tty)
    monkeypatch.setattr(cli.Connector, "_check_host_key", lambda *a, **k: None, raising=False)
    answers = list(replies)
    monkeypatch.setattr("builtins.input", lambda *a: answers.pop(0))
    store.set_ai_key(ai.key_id("anthropic", fake.url), "sk-test")
    server = Server(name="web", host="127.0.0.1", port=ssh.port, username=USER, password=PASSWORD)
    store.upsert(server)
    fake.body = anthropic_reply(answer)
    a = cli.build_parser().parse_args(["ask", "web", "free", "space", "--accept-new",
                                       *[f"--{k}" for k, v in flags.items() if v]])
    try:
        code = cli.cmd_ask(store, a)
    except SystemExit as e:
        code = e.code
    out = capsys.readouterr()
    return code, out.out, out.err, saved


@pytest.fixture
def ssh(monkeypatch, tmp_path):
    monkeypatch.setenv("BLAMIXSHELL_HOME", str(tmp_path / "home"))
    with TestSSHServer() as server:
        yield server


def test_cli_prints_the_command_after_the_first_time_is_accepted(monkeypatch, store, fake, capsys, ssh):
    code, out, err, saved = run_cli(monkeypatch, store, fake, capsys, ssh, proposal("df -h"), replies=["y"])
    assert code == 0 and out == "df -h\n" and "your question" in err and "reads" in err and saved["ai_seen"]
    assert "df -h" not in ssh.commands


def test_cli_sends_nothing_when_refused(monkeypatch, store, fake, capsys, ssh):
    code, _out, _err, saved = run_cli(monkeypatch, store, fake, capsys, ssh, proposal("df -h"), replies=["n"])
    assert code == 1 and not fake.requests and not saved.get("ai_seen")


def test_cli_run_asks_and_wants_yes_for_destructive(monkeypatch, store, fake, capsys, ssh):
    code, *_ = run_cli(monkeypatch, store, fake, capsys, ssh, proposal("rm -rf /tmp/x"), replies=["y", "y"], run=True)
    assert code == 1 and "rm -rf /tmp/x" not in ssh.commands
    run_cli(monkeypatch, store, fake, capsys, ssh, proposal("uptime"), replies=["y", "y"], run=True)
    assert "uptime" in ssh.commands


def test_cli_run_needs_a_terminal_and_respects_the_opt_out(monkeypatch, store, fake, capsys, ssh):
    code, _o, err, _s = run_cli(monkeypatch, store, fake, capsys, ssh, proposal("id"), tty=False, run=True)
    assert code == 1 and "terminal" in err and not fake.requests
    store.set_group_ai_off("Secret", True)
    hidden = Server(name="vault-box", host="10.9.9.9", group="Secret")
    store.upsert(hidden)
    with pytest.raises(SystemExit):
        cli.cmd_ask(store, cli.build_parser().parse_args(["ask", "vault-box", "x"]))
    assert "never send" in capsys.readouterr().err and not fake.requests
