"""The AI core: one `ask()` for every kind of provider, streaming, over the standard library.

Off until a provider is chosen in Settings, and an administrator can lock it off (`AI=0`).
Everything sent goes through redact.py first. Qt-free, so the desktop app, TUI and CLI share it.

No vendor SDK on purpose: the one-file CLI has to stay small and run on CentOS 7."""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import updater
from .redact import Masker, StreamRestorer

ANTHROPIC_VERSION = "2026-10-21"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_INPUT_CHARS = 200_000      # one request never sends more than this
MAX_OUTPUT_TOKENS = 16_000
MAX_LINE = 1_000_000           # a single line of a streamed answer


@dataclass(frozen=True)
class Provider:
    label: str
    endpoint: str
    model: str            # default model, "" = the user has to name one
    needs_key: bool


PROVIDERS: dict[str, Provider] = {
    "anthropic": Provider("Claude (Anthropic)", "https://api.anthropic.com", "claude-opus-5-6", True),
    "openai": Provider("OpenAI-compatible (OpenAI, LM Studio, vLLM…)", "https://api.openai.com/v1", "", False),
    "ollama": Provider("Ollama (local)", "http://localhost:11434", "", False),
    "manual": Provider("Copy and paste (any AI chat, no key)", "", "", False),
}

# For "manual": shows the prompt and returns the reply the user pasted (None = gave up). Set by the desktop
# app; blocks, and is called from the worker thread like any request.
manual_bridge = None

# Claude models that take an effort setting and can hand a declined request to another model
_CURRENT_CLAUDE = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-6", "claude-opus-5-5",
                   "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5")


class AIError(Exception):
    """A problem in words the user can act on."""


class Cancelled(AIError):
    def __init__(self):
        super().__init__("Cancelled.")


class Cancel:
    """Stops a running `ask()` from another thread."""

    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._sock = None

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)      # wakes a blocked read
                except OSError:
                    pass

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def _attach(self, response) -> None:
        with self._lock:
            raw = getattr(getattr(response, "fp", None), "raw", None)
            self._sock = getattr(raw, "_sock", None)


@dataclass
class Config:
    provider: str
    model: str = ""
    endpoint: str = ""
    api_key: str = ""
    mask_hosts: bool = False

    def __post_init__(self):
        p = PROVIDERS.get(self.provider)
        if p:
            self.model = self.model.strip() or p.model
            self.endpoint = (self.endpoint.strip() or p.endpoint).rstrip("/")
        self.api_key = self.api_key.strip()

    def __repr__(self) -> str:      # never put the key in a log or a traceback
        return f"Config(provider={self.provider!r}, model={self.model!r}, endpoint={self.endpoint!r})"


@dataclass
class Prepared:
    """What will be sent, already masked. `ask()` sends exactly these two texts."""
    system: str
    user: str
    masker: Masker


@dataclass
class Answer:
    text: str
    model: str = ""
    truncated: bool = False      # the model hit its length limit


# ---------------------------------------------------------------- on / off
def policy() -> bool | None:
    """An administrator's lock. False = no AI features at all, None/True = the user decides.
    Unlike the update check, any source saying "off" wins, so a user's environment variable
    can't undo Group Policy."""
    values = (os.environ.get("BLAMIXSHELL_AI"), updater._registry_policy("AI"), updater._ini_policy("ai"))
    words = [str(v).strip().lower() for v in values if v is not None]
    if any(w in ("0", "false", "no", "off") for w in words):
        return False
    return True if any(w in ("1", "true", "yes", "on") for w in words) else None


def allowed() -> bool:
    return policy() is not False


def enabled(settings: dict) -> bool:
    return allowed() and settings.get("ai_provider", "") in PROVIDERS


# ---------------------------------------------------------------- configuration and key
def origin(endpoint: str) -> str:
    u = urlsplit(endpoint)
    return f"{u.scheme}://{u.netloc}".lower()


def key_id(provider: str, endpoint: str = "") -> str:
    """Keys are stored per provider *and* server, so changing the endpoint (settings.json is a
    plain file) never sends a saved key somewhere else."""
    return f"{provider}|{origin(Config(provider, endpoint=endpoint).endpoint)}"


def config_from(settings: dict, keys: dict) -> Config:
    provider = settings.get("ai_provider", "")
    if provider not in PROVIDERS:
        raise AIError("AI is off. Choose a provider in Settings → AI.")
    endpoint = settings.get("ai_endpoint", "")
    return Config(provider, settings.get("ai_model", ""), endpoint,
                  keys.get(key_id(provider, endpoint), ""), bool(settings.get("ai_mask_hosts", False)))


def seen_key(kind: str, cfg: Config) -> str:
    """Remembers, per feature and destination, that "what will be sent" was accepted."""
    return f"{kind}|{cfg.provider}|{origin(cfg.endpoint)}"


def check(cfg: Config) -> None:
    if not allowed():
        raise AIError("AI features are turned off by your administrator.")
    p = PROVIDERS.get(cfg.provider)
    if not p:
        raise AIError("AI is off. Choose a provider in Settings → AI.")
    if cfg.provider == "manual":
        if manual_bridge is None:
            raise AIError("Copy and paste works in the desktop app only, for now. Choose another provider in "
                          "Settings → AI.")
        return
    if not cfg.model:
        raise AIError("Enter a model name in Settings → AI.")
    u = urlsplit(cfg.endpoint)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise AIError(f"The endpoint must be an http(s) address, not “{cfg.endpoint}”.")
    if p.needs_key and not cfg.api_key:
        raise AIError("No API key. Enter one in Settings → AI.")
    if cfg.api_key and u.scheme == "http" and not _is_loopback(u.hostname):
        raise AIError("The API key would travel unencrypted. Use an https:// endpoint.")


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# ---------------------------------------------------------------- asking
def prepare(cfg: Config, system: str, user: str, names=()) -> Prepared:
    """Mask a request. `names` are host names to hide when the option is on."""
    masker = Masker(cfg.mask_hosts, names)
    out = Prepared(masker.mask(system), masker.mask(user), masker)
    size = len(out.system) + len(out.user)
    if size > MAX_INPUT_CHARS:
        raise AIError(f"That is too much text to send ({size:,} characters, at most {MAX_INPUT_CHARS:,}). "
                      "Select a smaller part.")
    return out


def ask(cfg: Config, request: Prepared, on_text=None, cancel: Cancel | None = None,
        timeout: float = 120.0, max_tokens: int = MAX_OUTPUT_TOKENS, effort: str = "medium") -> Answer:
    """Send `request` and return the answer; `on_text(piece)` gets it as it arrives. Blocks, so
    call it from a worker thread. `timeout` is the longest silence, not the total time."""
    check(cfg)
    cancel = cancel or Cancel()
    if cancel.cancelled:
        raise Cancelled()
    if cfg.provider == "manual":
        return _ask_by_hand(request, on_text, cancel)
    url, headers, body = _request(cfg, request, max_tokens, effort)
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": updater.USER_AGENT, **headers})
    restorer = StreamRestorer(request.masker)
    parts: list[str] = []
    state = {"model": cfg.model, "stop": "", "done": False}

    def emit(piece: str) -> None:
        if piece:
            parts.append(piece)
            if on_text:
                on_text(piece)

    try:
        with _opener(url).open(req, timeout=timeout) as response:
            cancel._attach(response)
            for line in _lines(response, cancel):
                emit(restorer.feed(_PARSERS[cfg.provider](line, state)))
                if state["done"]:
                    break
    except urllib.error.HTTPError as e:
        raise AIError(_http_message(e, cfg)) from None
    except (OSError, http.client.HTTPException) as e:       # URLError and timeouts are OSErrors
        if cancel.cancelled:
            raise Cancelled() from None
        raise AIError(_network_message(e, cfg)) from None
    finally:
        cancel._attach(None)
    if cancel.cancelled:
        raise Cancelled()
    emit(restorer.flush())
    if state["stop"] == "refusal":
        raise AIError("The model declined to answer this request.")
    if not state["done"]:
        raise AIError("The connection ended before the answer was complete.")
    text = "".join(parts)
    if not text:
        raise AIError("The model sent an empty answer.")
    return Answer(text, state["model"], state["stop"] in ("max_tokens", "length"))


def _ask_by_hand(request: Prepared, on_text, cancel: Cancel) -> Answer:
    reply = manual_bridge(f"{request.system}\n\n{request.user}", cancel)
    if reply is None or cancel.cancelled:
        raise Cancelled()
    restorer = StreamRestorer(request.masker)          # hidden host names go back in
    text = restorer.feed(reply.strip()) + restorer.flush()
    if not text:
        raise AIError("The pasted reply is empty.")
    if on_text:
        on_text(text)
    return Answer(text, "the chat you pasted from")


def test(cfg: Config, cancel: Cancel | None = None) -> str:
    """One short fixed question, to check the address, key and model. Nothing from any server."""
    request = prepare(cfg, "You are checking a connection.", "Reply with the single word: OK")
    answer = ask(cfg, request, cancel=cancel, timeout=60, max_tokens=2048, effort="low")
    return f"{answer.model} answered."


# ---------------------------------------------------------------- the three request shapes
def _request(cfg: Config, r: Prepared, max_tokens: int, effort: str):
    chat = [{"role": "system", "content": r.system}, {"role": "user", "content": r.user}]
    if cfg.provider == "anthropic":
        headers = {"x-api-key": cfg.api_key, "anthropic-version": ANTHROPIC_VERSION}
        body = {"model": cfg.model, "max_tokens": max_tokens, "stream": True, "system": r.system,
                "messages": chat[1:]}
        if cfg.model in _CURRENT_CLAUDE:
            body["output_config"] = {"effort": effort}
            if origin(cfg.endpoint) == PROVIDERS["anthropic"].endpoint:     # gateways may reject it
                headers["anthropic-beta"] = FALLBACK_BETA
                body["fallbacks"] = "default"
        return cfg.endpoint + "/v1/messages", headers, body
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    body = {"model": cfg.model, "messages": chat, "stream": True}
    if cfg.provider == "openai":
        return cfg.endpoint + "/chat/completions", headers, body
    body["options"] = {"num_ctx": _ollama_context(len(r.system) + len(r.user))}
    return cfg.endpoint + "/api/chat", headers, body


def _ollama_context(chars: int) -> int:
    """Ollama cuts off, without saying so, what doesn't fit its own (often small) context. Ask for enough: about
    three characters a token plus room for the answer, in few sizes because a new size reloads the model."""
    needed = chars // 3 + 4096
    return next((size for size in (8192, 16384) if needed <= size), 32768)


def _json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        raise AIError("The server's answer isn't in the expected format. Check the endpoint.") from None
    if not isinstance(data, dict):
        raise AIError("The server's answer isn't in the expected format. Check the endpoint.")
    if data.get("error"):
        err = data["error"]
        raise AIError("The provider reported an error: "
                      + str(err.get("message", err) if isinstance(err, dict) else err))
    return data


def _parse_anthropic(line: str, state: dict) -> str:
    if not line.startswith("data:"):
        return ""
    data = _json(line[5:])
    kind = data.get("type")
    if kind == "message_start":
        state["model"] = (data.get("message") or {}).get("model") or state["model"]
    elif kind == "content_block_start":
        block = data.get("content_block") or {}
        if block.get("type") == "fallback":
            state["model"] = (block.get("to") or {}).get("model") or state["model"]
    elif kind == "content_block_delta":
        delta = data.get("delta") or {}
        if delta.get("type") == "text_delta":
            return delta.get("text", "")
    elif kind == "message_delta":
        state["stop"] = (data.get("delta") or {}).get("stop_reason") or state["stop"]
    elif kind == "message_stop":
        state["done"] = True
    return ""


def _parse_openai(line: str, state: dict) -> str:
    if not line.startswith("data:"):
        if line.startswith("{"):
            _json(line)                     # some servers send an error as plain JSON
        return ""
    if line[5:].strip() == "[DONE]":
        state["done"] = True
        return ""
    data = _json(line[5:])
    state["model"] = data.get("model") or state["model"]
    choice = (data.get("choices") or [{}])[0]
    if choice.get("finish_reason"):
        state["stop"], state["done"] = choice["finish_reason"], True
    return (choice.get("delta") or {}).get("content") or ""


def _parse_ollama(line: str, state: dict) -> str:
    data = _json(line)
    state["model"] = data.get("model") or state["model"]
    if data.get("done"):
        state["stop"], state["done"] = data.get("done_reason", ""), True
    return (data.get("message") or {}).get("content") or ""


_PARSERS = {"anthropic": _parse_anthropic, "openai": _parse_openai, "ollama": _parse_ollama}


# ---------------------------------------------------------------- transport
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the API key to whatever address the answer names."""

    def redirect_request(self, *args, **kwargs):
        return None


def _opener(url: str) -> urllib.request.OpenerDirector:
    handlers = [_NoRedirect()]
    if _is_loopback(urlsplit(url).hostname or ""):
        handlers.append(urllib.request.ProxyHandler({}))      # a local model never goes via a proxy
    return urllib.request.build_opener(*handlers)


def _lines(response, cancel: Cancel):
    while not cancel.cancelled:
        raw = response.readline(MAX_LINE)
        if not raw:
            return
        line = raw.decode("utf-8", "replace").strip()
        if line:
            yield line


def _http_message(e: urllib.error.HTTPError, cfg: Config) -> str:
    detail = ""
    try:
        err = json.loads(e.read(65536).decode("utf-8", "replace")).get("error")
        detail = str(err.get("message", "") if isinstance(err, dict) else err or "")
    except (ValueError, AttributeError, OSError, http.client.HTTPException):
        pass
    if cfg.api_key:
        detail = detail.replace(cfg.api_key, "[key]")
    what = {401: "The API key was rejected.",
            403: "This key isn't allowed to do that.",
            404: f"Not found: check the model name “{cfg.model}” and the endpoint.",
            413: "The request is too large for the provider.",
            429: "Rate or spending limit reached. Try again later.",
            529: "The provider is overloaded. Try again later."}.get(e.code)
    if 300 <= e.code < 400:
        what = "The endpoint answered with a redirect. Enter the final address."
    elif not what:
        what = ("The provider has a problem. Try again later." if e.code >= 500
                else "The provider refused the request.")
    return f"{what} (HTTP {e.code}{': ' + detail[:300] if detail else ''})"


def _network_message(e: Exception, cfg: Config) -> str:
    reason = getattr(e, "reason", e)
    if isinstance(reason, TimeoutError):
        return f"No answer from {origin(cfg.endpoint)} in time."
    hint = " Is Ollama running?" if cfg.provider == "ollama" else ""
    return f"Can't reach {origin(cfg.endpoint)}: {reason}.{hint}"
