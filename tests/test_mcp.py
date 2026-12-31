"""`blamixshell mcp`: the protocol, what an assistant can and can't reach, the confirmation and the log."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

from blamixshell import mcp_server as mcp  # noqa: E402
from blamixshell.models import Server, Store  # noqa: E402
from blamixshell.vault import Vault  # noqa: E402
from sshserver import PASSWORD, USER, TestSSHServer  # noqa: E402
from test_ai_explain import no_policy, store, wait  # noqa: E402,F401

ROOT = Path(__file__).parent.parent


@pytest.fixture
def ssh(monkeypatch, tmp_path, store):
    monkeypatch.setenv("BLAMIXSHELL_HOME", str(tmp_path / "home"))
    with TestSSHServer() as server:
        from blamixshell.ssh_core import UnknownHostKey, open_client, trust_host_key
        web = Server(name="web", host="127.0.0.1", port=server.port, username=USER, password=PASSWORD)
        try:
            open_client(web, lambda _i: None)
        except UnknownHostKey as e:
            trust_host_key(e.host_id, e.key)
        store.upsert(web)
        server.server = web
        yield server


def service(store, confirm=None, logged=None, **settings):
    logged = [] if logged is None else logged
    return mcp.Service(lambda: store, lambda: settings, lambda s, t: logged.append((s.label, t)), confirm)


def rpc(svc, method, params=None, mid=1):
    return mcp.handle(svc, {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})


def call(svc, name, **args):
    result = rpc(svc, "tools/call", {"name": name, "arguments": args})["result"]
    return result["content"][0]["text"], result["isError"]


def test_handshake_and_tools(store):
    hello = rpc(service(store), "initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert hello["protocolVersion"] == "2025-06-18" and hello["serverInfo"]["name"] == "blamixshell"
    names = [t["name"] for t in rpc(service(store), "tools/list")["result"]["tools"]]
    assert names == ["list_servers", "show", "report", "read_log"]
    allowed = rpc(service(store, confirm=lambda *a: True), "tools/list")["result"]["tools"]
    assert allowed[-1]["name"] == "run_command" and allowed[-1]["annotations"]["destructiveHint"]
    assert mcp.handle(service(store), {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert rpc(service(store), "nope")["error"]["code"] == -32601


def test_the_list_has_no_addresses_and_no_opted_out_servers(store):
    store.upsert(Server(name="web", host="10.1.2.3", username="root", password="pw-1"))
    store.upsert(Server(name="hidden", host="10.9.9.9", ai_off=True))
    store.set_group_ai_off("Secret", True)
    store.upsert(Server(name="vault-box", host="10.8.8.8", group="Secret"))
    store.upsert(Server(name="twin", host="10.9.9.9"))                 # another entry for an opted-out machine
    logged = []
    svc = service(store, logged=logged)
    text, failed = call(svc, "list_servers")
    assert not failed and [x["name"] for x in json.loads(text)] == ["web"]
    assert "10.1.2.3" not in text and "root" not in text and logged == [("(all)", "list_servers")]
    for name in ("hidden", "vault-box", "twin", "root@evil.example"):
        text, failed = call(svc, "show", server=name, tab="overview")
        assert failed and "available" in text


def test_arguments_are_checked(store):
    svc = service(store)
    for args in ({"server": "web", "tab": "nope"}, {"server": "web"}, {"server": 3, "tab": "overview"},
                 {"server": "web", "tab": "overview", "extra": "x"}):
        assert call(svc, "show", **args)[1]
    assert "no tool" in call(svc, "run_command", server="web", command="id")[0]


def test_the_policy_switches_it_off(store, monkeypatch):
    monkeypatch.setenv("BLAMIXSHELL_AI", "0")
    svc = service(store)
    assert rpc(svc, "tools/list")["result"]["tools"] == []
    text, failed = call(svc, "list_servers")
    assert failed and "policy" in text


def test_nothing_runs_without_a_yes(store, ssh):
    asked, logged = [], []
    answers = [False, True]
    svc = service(store, confirm=lambda s, c, r: asked.append((s.name, c, r)) or answers.pop(0), logged=logged)
    text, failed = call(svc, "run_command", server="web", command="rm -rf /tmp/x")
    assert failed and "did not allow" in text and "rm -rf /tmp/x" not in ssh.commands
    text, failed = call(svc, "run_command", server="web", command="uptime")
    assert not failed and "[exit status" in text and "uptime" in ssh.commands
    assert asked == [("web", "rm -rf /tmp/x", "destroys"), ("web", "uptime", "reads")]
    assert ("web", "refused by the user: rm -rf /tmp/x") in logged and ("web", "uptime") in logged


@pytest.mark.parametrize("command", ["ls \x1b[2K", "ls \u202egnp.exe", "ls\rrm x", "echo [secret]", "x" * 5000])
def test_what_could_mislead_is_not_even_asked(store, ssh, command):
    svc = service(store, confirm=lambda *a: pytest.fail("asked"))
    assert call(svc, "run_command", server="web", command=command)[1]


def test_output_is_masked_and_hidden_names_work_in_commands(store, ssh):
    store.upsert(Server(name="db-primary", host="db.corp.internal"))
    seen = []
    svc = service(store, confirm=lambda s, c, r: seen.append(c) or True, ai_mask_hosts=True)
    svc._store()
    assert svc.masker.mask("password=hunter2 db.corp.internal") == "password=[secret] [host-1]"
    call(svc, "run_command", server="web", command="ping -c1 [host-1]")
    assert seen == ["ping -c1 db.corp.internal"]


def test_a_tab_over_ssh(store, ssh):
    logged = []
    text, failed = call(service(store, logged=logged), "show", server="web", tab="processes")
    assert not failed and "PID" in text and logged == [("web", "show processes")]


def test_the_stream_survives_rubbish(store):
    source = io.BytesIO(b'not json\n\n[1]\n{"jsonrpc":"2.0","id":7,"method":"ping"}\n')
    sink = io.BytesIO()
    mcp.serve(service(store), source, sink)
    replies = [json.loads(x) for x in sink.getvalue().splitlines()]
    assert [r.get("id") for r in replies] == [None, None, 7] and replies[2]["result"] == {}


def test_the_vault_is_reread_and_the_password_asked_once(tmp_path, monkeypatch):
    from blamixshell import oskey, paths
    path = tmp_path / "v.sdv"
    Store(Vault.create(path, "pw"), {}, backup_dir=tmp_path / "b").save()
    monkeypatch.setattr(paths, "vault_path", lambda: path)
    monkeypatch.setattr(oskey, "recall", lambda p: None)
    asked = []
    vaults = mcp.Vaults(lambda wrong: asked.append(wrong) or ("nope" if not wrong else "pw"))
    first = vaults()
    assert vaults() is first and asked == [False, True]
    os.utime(path, ns=(1, 1))
    assert vaults() is not first and len(asked) == 2
    locked = mcp.Vaults(lambda wrong: None)
    for _ in range(2):
        with pytest.raises(mcp.ToolError, match="locked"):
            locked()
    with pytest.raises(mcp.ToolError, match="desktop app"):
        mcp.Vaults()()


def test_over_real_pipes(tmp_path):
    env = dict(os.environ, BLAMIXSHELL_HOME=str(tmp_path), PYTHONPATH=str(ROOT))
    env.pop("BLAMIXSHELL_AI", None)
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_servers"}}]
    r = subprocess.run([sys.executable, "-m", "blamixshell", "mcp"], cwd=ROOT, env=env, timeout=60,
                       input="".join(json.dumps(x) + "\n" for x in lines).encode(), capture_output=True)
    replies = [json.loads(x) for x in r.stdout.splitlines()]
    assert r.returncode == 0 and [x["id"] for x in replies] == [1, 2]
    assert "no BlamixShell vault" in replies[1]["result"]["content"][0]["text"]


def test_the_window_says_no_unless_clicked():
    pytest.importorskip("PySide6")
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog
    from blamixshell.mcp_ui import ConfirmRun
    QApplication.instance() or QApplication([])
    server = SimpleNamespace(label="web", username="root", host="h")
    dialog = ConfirmRun(server, "reboot", "changes", arm_ms=200)
    dialog.show()
    assert not dialog.run_btn.isEnabled()
    QTest.keyClick(dialog, Qt.Key_Return)
    assert dialog.result() != QDialog.Accepted
    dialog.show()
    wait(dialog.run_btn.isEnabled)
    dialog.run_btn.click()
    assert dialog.result() == QDialog.Accepted
