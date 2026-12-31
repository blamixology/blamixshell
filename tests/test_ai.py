"""The AI core against a fake provider on localhost. No test talks to a real one."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from blamixshell import ai, ai_prompts, updater
from blamixshell.models import Server, Store, merge_vault_data
from blamixshell.vault import Vault


@pytest.fixture(autouse=True)
def no_policy(monkeypatch, tmp_path):
    monkeypatch.delenv("BLAMIXSHELL_AI", raising=False)
    monkeypatch.setattr(updater, "_registry_policy", lambda name="UpdateCheck": None)
    monkeypatch.setattr(updater, "_policy_files", lambda: [tmp_path / "policy.ini"])


def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def anthropic_reply(*pieces, stop="end_turn", model="claude-opus-5-6"):
    return sse({"type": "message_start", "message": {"model": model}},
               {"type": "content_block_start", "content_block": {"type": "thinking"}},
               {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "hm"}},
               *[{"type": "content_block_delta", "delta": {"type": "text_delta", "text": p}} for p in pieces],
               {"type": "message_delta", "delta": {"stop_reason": stop}},
               {"type": "message_stop"})


class Fake(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests = []
        self.status, self.body, self.headers = 200, "", {}
        self.hang = threading.Event()
        self.hanging = False
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        self.server.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()},
                                     json.loads(self.rfile.read(length))))
        self.send_response(self.server.status)
        for k, v in self.server.headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(self.server.body.encode())
        self.wfile.flush()
        if self.server.hanging:
            self.server.hang.wait(30)


@pytest.fixture
def fake():
    server = Fake()
    yield server
    server.hang.set()
    server.shutdown()
    server.server_close()


def cfg(fake, provider="anthropic", **kw):
    kw.setdefault("model", "claude-opus-5-6" if provider == "anthropic" else "m1")
    if provider == "anthropic":
        kw.setdefault("api_key", "sk-test")
    return ai.Config(provider, endpoint=fake.url, **kw)


def ask(c, user="hello", **kw):
    return ai.ask(c, ai.prepare(c, "be brief", user), **kw)


def test_anthropic(fake):
    fake.body = anthropic_reply("Hel", "lo")
    seen = []
    answer = ask(cfg(fake), on_text=seen.append)
    assert answer.text == "Hello" == "".join(seen) and not answer.truncated
    path, headers, body = fake.requests[0]
    assert path == "/v1/messages" and headers["x-api-key"] == "sk-test"
    assert headers["anthropic-version"] == ai.ANTHROPIC_VERSION
    assert body["system"] == "be brief" and body["messages"] == [{"role": "user", "content": "hello"}]
    assert body["stream"] and body["output_config"] == {"effort": "medium"}
    assert "fallbacks" not in body and "temperature" not in body      # not the real API address


def test_fallbacks_only_on_the_real_api():
    c = ai.Config("anthropic", api_key="k")
    _url, headers, body = ai._request(c, ai.prepare(c, "s", "u"), 10, "low")
    assert body["fallbacks"] == "default" and headers["anthropic-beta"] == ai.FALLBACK_BETA
    c = ai.Config("anthropic", model="claude-haiku-4-5", api_key="k")
    _url, headers, body = ai._request(c, ai.prepare(c, "s", "u"), 10, "low")
    assert "fallbacks" not in body and "output_config" not in body


def test_openai_compatible(fake):
    fake.body = ('data: {"model":"m1","choices":[{"delta":{"content":"Hi"}}]}\n\n'
                 'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n')
    answer = ask(cfg(fake, "openai", api_key="k1"))
    assert answer.text == "Hi" and answer.truncated
    path, headers, body = fake.requests[0]
    assert path == "/chat/completions" and headers["authorization"] == "Bearer k1"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_ollama_needs_no_key(fake):
    fake.body = ('{"model":"m1","message":{"content":"O"},"done":false}\n'
                 '{"message":{"content":"K"},"done":true,"done_reason":"stop"}\n')
    assert ask(cfg(fake, "ollama")).text == "OK"
    path, headers, _body = fake.requests[0]
    assert path == "/api/chat" and "authorization" not in headers


def test_ollama_is_asked_for_enough_context(fake):
    fake.body = '{"message":{"content":"OK"},"done":true,"done_reason":"stop"}\n'
    for size in (10, 30_000, ai_prompts.MAX_DATA):
        ask(cfg(fake, "ollama"), user="a" * size)
    assert [body["options"]["num_ctx"] for _path, _headers, body in fake.requests] == [8192, 16384, 32768]


def test_what_is_sent_is_masked_and_the_answer_restored(fake):
    c = cfg(fake, mask_hosts=True)
    fake.body = anthropic_reply("check [ho", "st-1] at [ip-1]")
    answer = ai.ask(c, ai.prepare(c, "s", "web-1 10.0.0.9 password=hunter2", names=["web-1"]))
    sent = json.dumps(fake.requests[0][2])
    assert "hunter2" not in sent and "web-1" not in sent and "10.0.0.9" not in sent
    assert answer.text == "check web-1 at 10.0.0.9"


@pytest.mark.parametrize("status,words", [(401, "rejected"), (404, "model name"), (429, "limit"),
                                          (529, "overloaded"), (500, "problem")])
def test_http_errors_in_plain_words(fake, status, words):
    fake.status, fake.body = status, json.dumps({"error": {"message": "bad sk-test"}})
    with pytest.raises(ai.AIError) as e:
        ask(cfg(fake))
    assert words in str(e.value) and "sk-test" not in str(e.value)


def test_redirect_is_not_followed(fake):
    other = Fake()
    try:
        fake.status, fake.headers = 307, {"Location": other.url + "/v1/messages"}
        with pytest.raises(ai.AIError, match="redirect"):
            ask(cfg(fake))
        assert not other.requests
    finally:
        other.shutdown()
        other.server_close()


def test_refusal_cut_off_and_stream_error(fake):
    fake.body = anthropic_reply("par", stop="refusal")
    with pytest.raises(ai.AIError, match="declined"):
        ask(cfg(fake))
    fake.body = sse({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "half"}})
    with pytest.raises(ai.AIError, match="ended before"):
        ask(cfg(fake))
    fake.body = sse({"type": "error", "error": {"message": "Overloaded"}})
    with pytest.raises(ai.AIError, match="Overloaded"):
        ask(cfg(fake))
    fake.body = "data: <html>\n\n"
    with pytest.raises(ai.AIError, match="expected format"):
        ask(cfg(fake))


def test_cancel_a_stalled_answer(fake):
    fake.hanging = True
    fake.body = sse({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "x"}})
    cancel = ai.Cancel()
    with pytest.raises(ai.Cancelled):
        ask(cfg(fake), cancel=cancel, timeout=20, on_text=lambda _t: threading.Timer(0.2, cancel.cancel).start())


def test_silence_times_out(fake):
    fake.hanging = True
    with pytest.raises(ai.AIError, match="in time"):
        ask(cfg(fake), timeout=0.5)


def test_test_button(fake):
    fake.body = anthropic_reply("OK")
    assert ai.test(cfg(fake)) == "claude-opus-5-6 answered."


def test_nothing_is_sent_when_it_must_not_be(fake, monkeypatch, tmp_path):
    with pytest.raises(ai.AIError, match="No API key"):
        ask(cfg(fake, api_key=""))
    with pytest.raises(ai.AIError, match="model name"):
        ask(cfg(fake, "ollama", model=""))
    with pytest.raises(ai.AIError, match="unencrypted"):
        ask(ai.Config("anthropic", endpoint="http://gateway.example.com", api_key="k"))
    with pytest.raises(ai.AIError, match="http"):
        ask(ai.Config("ollama", "m", "file:///etc/passwd"))
    with pytest.raises(ai.AIError, match="too much text"):
        ask(cfg(fake), user="a" * (ai.MAX_INPUT_CHARS + 1))
    (tmp_path / "policy.ini").write_text("[policy]\nai = 0\n", encoding="utf-8")
    with pytest.raises(ai.AIError, match="administrator"):
        ask(cfg(fake))
    assert not fake.requests


def test_policy(monkeypatch, tmp_path):
    on = {"ai_provider": "ollama"}
    assert ai.policy() is None and ai.enabled(on) and not ai.enabled({"ai_provider": ""})
    monkeypatch.setenv("BLAMIXSHELL_AI", "1")
    assert ai.policy() is True and not ai.enabled({})          # "on" still needs a provider
    monkeypatch.setattr(updater, "_registry_policy", lambda name="UpdateCheck": "0" if name == "AI" else None)
    assert ai.policy() is False and not ai.enabled(on)          # the user's variable can't undo it
    assert updater.update_check_policy() is None                # and the two policies don't mix


def test_key_is_bound_to_its_endpoint():
    keys = {ai.key_id("anthropic"): "sk-1"}
    assert ai.config_from({"ai_provider": "anthropic"}, keys).api_key == "sk-1"
    moved = {"ai_provider": "anthropic", "ai_endpoint": "https://elsewhere.example.com"}
    assert ai.config_from(moved, keys).api_key == ""
    assert "sk-1" not in repr(ai.config_from({"ai_provider": "anthropic"}, keys))
    with pytest.raises(ai.AIError, match="off"):
        ai.config_from({}, keys)


def test_vault_keeps_the_key_and_opt_outs(tmp_path):
    path = tmp_path / "v.sdv"
    store = Store(Vault.create(path, "pw"), {}, backup_dir=tmp_path / "b")
    store.set_ai_key("anthropic|https://api.anthropic.com", "sk-secret")
    a, b = Server(host="a", group="Prod/EU"), Server(host="b", group="Dev", ai_off=True)
    store.upsert(a)
    store.upsert(b)
    store.set_group_ai_off("Prod", True)
    assert b"sk-secret" not in path.read_bytes()
    _v, data = Vault.open(path, "pw")
    again = Store(_v, data, backup_dir=tmp_path / "b")
    assert again.ai_keys and not again.ai_allowed(again.servers[a.id]) and not again.ai_allowed(again.servers[b.id])
    again.rename_group("Prod", "Live")
    assert not again.ai_allowed(again.servers[a.id]) and again.group_ai_off == {"Live"}
    again.delete_group("Live/EU")
    again.delete_group("Live")
    assert not again.ai_allowed(again.servers[a.id])            # moving up never opts back in


def test_merge_of_keys_and_opt_outs():
    base = {"ai_keys": {"a": "1", "b": "2"}, "group_ai_off": ["Old"]}
    ours = {"ai_keys": {"a": "1", "b": "2", "c": "3"}, "group_ai_off": ["Old", "Mine"]}
    theirs = {"ai_keys": {"a": "9"}, "group_ai_off": ["Theirs"]}
    out, _ = merge_vault_data(base, ours, theirs)
    assert out["ai_keys"] == {"a": "9", "c": "3"}               # their change and removal, our addition
    assert out["group_ai_off"] == ["Mine", "Theirs"]


def test_server_context():
    c = ai_prompts.parse_context("@@os\nRocky Linux 9.4\n@@kernel\nLinux 5.14\n@@arch\nx86_64\n@@init\nsystemd\n"
                                 "@@pm\ndnf\n@@firewall\nfirewall-cmd\nnft\n@@containers\npodman\n@@uid\n1000\n@@end\n")
    text = c.describe()
    assert "Rocky Linux 9.4" in text and "firewalld, nftables" in text and "Package manager: dnf" in text
    assert "not root" in text and ai_prompts.parse_context("").describe() == ""
