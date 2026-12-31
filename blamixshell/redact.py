"""Masks secrets (and optionally machine names) in text before it is sent to an AI model.

Secrets are replaced for good. Host names, IP and e-mail addresses become placeholders such as
[host-1] that `Masker.restore` turns back into the real value in the answer. Qt-free.

This is pattern matching: it catches the usual shapes, not every possible secret."""
from __future__ import annotations

import ipaddress
import re

SECRET = "[secret]"

# names whose value is a secret, in `name=value`, `name: value` and "name": "value"
_SECRET_NAME = (r"(?:pass(?:word|wd|phrase)?|_pass|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|"
                r"secret[_-]?key|private[_-]?key|client[_-]?secret|credentials?)")
# values that say something about a setting and aren't secrets
_PLAIN_VALUES = {"", "yes", "no", "true", "false", "none", "null", "on", "off", "required", "disabled",
                 "enabled", "x", "*", "!", SECRET}

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?"
                          r"(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S)
_HEADER = re.compile(r"(?im)\b((?:proxy-)?authorization|x-api-key|x-auth-token|set-cookie|cookie)"
                     r"([\"']?[ \t]*[:=][ \t]*)([^\r\n\"']+|\"[^\"\r\n]*\"|'[^'\r\n]*')")
_BEARER = re.compile(r"(?i)\b(bearer)([ \t]+)([A-Za-z0-9._~+/=-]{12,})")
_URL_CRED = re.compile(r"\b([a-z][a-z0-9+.-]*://[^\s/:@]*:)([^\s/]+)(@)", re.I)
_ASSIGN = re.compile(r"(?i)(?<![/])(" + _SECRET_NAME + r"[A-Za-z0-9_.-]*[\"']?[ \t]*[:=][ \t]*)"
                     r"(\"(?:\\.|[^\"\\\r\n])*\"|'[^'\r\n]*'|[^\s\"',;&]+)")
_FLAG = re.compile(r"(?i)((?<![\w-])--?[A-Za-z0-9-]*(?:password|passwd|secret|token|api-?key)(?:=|[ \t]+))"
                   r"(\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s\"'-][^\s\"']*)")
_TOOL_PW = (re.compile(r"(\bsshpass[ \t]+-p[ \t]*)(\"[^\"\r\n]*\"|'[^'\r\n]*'|\S+)"),
            re.compile(r"(\b(?:mysql|mysqldump|mariadb)\b[^\r\n|;]*?[ \t]-p)(\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s-]\S*)"),
            re.compile(r"(\bcurl\b[^\r\n|;]*?[ \t](?:-u|--user)[ \t]+[^\s:\"']+:)([^\s\"']+)"))
_TOKENS = re.compile(r"\b(?:"
                     r"(?:AKIA|ASIA)[0-9A-Z]{16}"                              # AWS access key id
                     r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
                     r"|glpat-[A-Za-z0-9_-]{20,}"
                     r"|sk-[A-Za-z0-9_-]{20,}"                                 # Anthropic, OpenAI
                     r"|xox[abprs]-[A-Za-z0-9-]{10,}"
                     r"|AIza[0-9A-Za-z_-]{35}"
                     r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{5,}"  # JWT
                     r")")
_HASH = re.compile(r"\$(?:1|5|6|2[aby]|y|argon2[id]{1,2})\$[A-Za-z0-9./,=+$-]{20,}")

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w]|\.\d)")
_IPV6 = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])")
_INTERNAL_HOST = re.compile(r"(?i)(?<![\w.-])(?:[a-z0-9_](?:[a-z0-9_-]*[a-z0-9])?\.)+"
                            r"(?:local|lan|internal|corp|intra|home\.arpa)(?![\w-]|\.\w)")
_PLACEHOLDER = re.compile(r"\[(?:host|ip|email)-\d+\]")
_KEEP_NAMES = {"localhost", "root", "server", "host"}


def mask_secrets(text: str) -> str:
    text = _PRIVATE_KEY.sub("[private key]", text)
    text = _HEADER.sub(lambda m: m[1] + m[2] + SECRET, text)
    text = _BEARER.sub(lambda m: m[1] + m[2] + SECRET, text)
    text = _URL_CRED.sub(lambda m: m[1] + SECRET + m[3], text)
    for rx in _TOOL_PW:
        text = rx.sub(lambda m: m[1] + SECRET, text)
    text = _FLAG.sub(lambda m: m[1] + SECRET, text)

    def assigned(m):
        value = m[2]
        bare = value.strip("\"'")
        if bare.lower() in _PLAIN_VALUES or bare.startswith(("[secret]", "$", "/")):
            return m[0]                      # a setting, a variable or a file path: not the secret itself
        quote = value[0] if value[0] in "\"'" else ""
        return m[1] + quote + SECRET + quote

    text = _ASSIGN.sub(assigned, text)
    text = _TOKENS.sub(SECRET, text)
    return _HASH.sub(SECRET, text)


class Masker:
    """One request's masking. The same value gets the same placeholder in every piece of text."""

    def __init__(self, hosts: bool = False, names=()):
        self.hosts = hosts
        self.names = sorted({n.strip() for n in names if n and len(n.strip()) >= 3
                             and n.strip().lower() not in _KEEP_NAMES}, key=len, reverse=True)
        self._by_value: dict[str, str] = {}
        self._by_placeholder: dict[str, str] = {}

    def mask(self, text: str) -> str:
        text = mask_secrets(text)
        if not self.hosts:
            return text
        text = _EMAIL.sub(lambda m: self._hide("email", m[0]), text)
        for name in self.names:
            rx = r"(?i)(?<![\w.-])" + re.escape(name) + r"(?![\w-]|\.\w)"
            text = re.sub(rx, lambda m: self._hide("ip" if _is_ip(m[0]) else "host", m[0]), text)
        text = _INTERNAL_HOST.sub(lambda m: self._hide("host", m[0]), text)
        text = _IPV4.sub(self._ip, text)
        return _IPV6.sub(self._ip, text)

    def restore(self, text: str) -> str:
        return _PLACEHOLDER.sub(lambda m: self._by_placeholder.get(m[0], m[0]), text)

    @property
    def hidden(self) -> int:
        return len(self._by_value)

    def _ip(self, m) -> str:
        value = m[0]
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            return value
        # loopback, "any" and netmasks say nothing about the network and help the answer
        if ip.is_loopback or ip.is_unspecified or value.startswith("255."):
            return value
        return self._hide("ip", value)

    def _hide(self, kind: str, value: str) -> str:
        found = self._by_value.get(value)
        if not found:
            number = sum(1 for p in self._by_value.values() if p.startswith(f"[{kind}-")) + 1
            found = self._by_value[value] = f"[{kind}-{number}]"
            self._by_placeholder[found] = value
        return found


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


class StreamRestorer:
    """`Masker.restore` for an answer that arrives in pieces: a placeholder cut in two is held
    back until the rest of it is here."""

    def __init__(self, masker: Masker):
        self.masker = masker
        self._held = ""

    def feed(self, piece: str) -> str:
        text = self._held + piece
        cut = text.rfind("[")
        if cut >= 0 and "]" not in text[cut:] and len(text) - cut < 16:
            self._held, text = text[cut:], text[:cut]
        else:
            self._held = ""
        return self.masker.restore(text)

    def flush(self) -> str:
        text, self._held = self._held, ""
        return self.masker.restore(text)
