"""What leaves the computer: secrets removed, names swapped for placeholders and back."""
import pytest

from blamixshell.redact import Masker, StreamRestorer, mask_secrets


@pytest.mark.parametrize("text,secret", [
    ("password=hunter2", "hunter2"),
    ("MYSQL_ROOT_PASSWORD: s3cr3t!", "s3cr3t!"),
    ('{"client_secret": "abc def", "x": 1}', "abc def"),
    ("export API_KEY='k-123456'", "k-123456"),
    ("app --password s3cret --port 1", "s3cret"),
    ("app --token=tk_998877", "tk_998877"),
    ("sshpass -p 'pa ss' ssh a@b", "pa ss"),
    ("mysql -u root -phunter2 db", "hunter2"),
    ("curl -u admin:hunter2 https://x", "hunter2"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ("curl -H 'Authorization: Bearer abcdefghijklmnop'", "abcdefghijklmnop"),
    ("Cookie: session=deadbeef; a=b", "deadbeef"),
    ("postgres://app:p@ss:word@db:5432/x", "p@ss:word"),
    ("key AKIAIOSFODNN7EXAMPLE here", "AKIAIOSFODNN7EXAMPLE"),
    ("ghp_" + "a1" * 18, "a1a1a1"),
    ("sk-ant-api03-" + "Z" * 30, "ZZZZZ"),
    ("root:$6$saltsalt$" + "h" * 43 + ":19000:0:::", "saltsalt"),
    ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNza\n-----END OPENSSH PRIVATE KEY-----", "b3BlbnNza"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAK (cut off", "MIIEpA"),
])
def test_secrets_are_removed(text, secret):
    assert secret not in mask_secrets(text)


@pytest.mark.parametrize("text", [
    "PasswordAuthentication yes",
    "PermitEmptyPasswords: no",
    "Failed password for invalid user admin from port 22",
    "/etc/passwd: Permission denied",
    "password: $DB_PASSWORD",
    "private_key: /etc/ssl/private/site.key",
    "ssh -p 2222 web",
    "mkdir -p /srv/app",
])
def test_harmless_text_stays(text):
    assert mask_secrets(text) == text


def test_hosts_become_placeholders_and_come_back():
    m = Masker(hosts=True, names=["web-1", "shop.example.com", "localhost"])
    text = ("web-1 (10.0.0.5) reached db.prod.internal and 10.0.0.5 again; admin@example.com; "
            "shop.example.com on 2001:db8::7; 127.0.0.1 localhost 255.255.255.0 at 12:30:45 nginx.service")
    out = m.mask(text)
    for hidden in ("web-1", "10.0.0.5", "db.prod.internal", "admin@example.com", "shop.example.com", "2001:db8::7"):
        assert hidden not in out
    for kept in ("127.0.0.1", "localhost", "255.255.255.0", "12:30:45", "nginx.service"):
        assert kept in out
    assert out.count("[ip-1]") == 2
    assert m.restore(out) == text


def test_hosts_stay_when_the_option_is_off():
    assert Masker(hosts=False, names=["web-1"]).mask("web-1 10.0.0.5") == "web-1 10.0.0.5"


def test_placeholder_cut_in_two_by_the_stream():
    m = Masker(hosts=True)
    masked = m.mask("ping 10.1.2.3 [ok]")
    r = StreamRestorer(m)
    assert "".join(r.feed(c) for c in masked) + r.flush() == "ping 10.1.2.3 [ok]"
