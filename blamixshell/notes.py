"""The sessions that can be summarized: recordings, and the command log by server and day. Qt-free.

Only what was done goes on: not the local user, the login or the prompt that the log files also hold."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import ai_prompts
from .session_log import TextCleaner

MAX_ITEMS = 200            # of each kind, newest first
MAX_BYTES = 400_000        # of a recording (its end)
_HEADER = re.compile(r"^# BlamixShell recording · (.*) \(([^()]*)\) · by ")


@dataclass
class Session:
    kind: str                  # "recording" | "commands"
    server: str                # its name in BlamixShell at the time
    host: str
    when: datetime
    path: Path
    commands: list = field(default_factory=list)      # (time, command), for kind "commands"

    @property
    def label(self) -> str:
        if self.kind == "recording":
            return f"{self.when:%Y-%m-%d %H:%M}  ·  {self.server}  ·  recording"
        n = len(self.commands)
        return f"{self.when:%Y-%m-%d}  ·  {self.server}  ·  {n} command{'s' if n != 1 else ''}"


def _host(login: str) -> str:
    return login.rpartition("@")[2]


def _recordings(root: Path) -> list[Session]:
    files = []
    for p in (root / "sessions").glob("*/*.log"):
        try:
            files.append((p.stat().st_mtime, p))
        except OSError:
            pass
    out = []
    for mtime, p in sorted(files, reverse=True)[:MAX_ITEMS]:
        try:
            with open(p, "rb") as f:
                first = f.readline(2000).decode("utf-8", "replace")
        except OSError:
            continue
        m = _HEADER.match(first)
        name, login = (m[1], m[2]) if m else (p.parent.name, "")
        out.append(Session("recording", name, _host(login), datetime.fromtimestamp(mtime), p))
    return out


def _commands(root: Path) -> list[Session]:
    out: list[Session] = []
    for p in sorted((root / "commands").glob("*.log"), reverse=True):
        by_server: dict[tuple, Session] = {}
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.split("\n"):
            parts = line.split("\t")
            if line.startswith("#") or len(parts) < 7:
                continue
            stamp, _who, login, server, source, _prompt, command = parts[:7]
            if source == "mcp":            # what an assistant looked at, not work someone did
                continue
            try:
                when = datetime.fromisoformat(stamp)
            except ValueError:
                continue
            session = by_server.setdefault((server, login), Session("commands", server, _host(login), when, p))
            session.commands.append((f"{when:%H:%M:%S}", command))
            session.when = when
        out += sorted(by_server.values(), key=lambda s: s.when, reverse=True)
        if len(out) >= MAX_ITEMS:
            break
    return out[:MAX_ITEMS]


def sessions(root) -> list[Session]:
    """Newest first."""
    root = Path(root)
    return sorted(_recordings(root) + _commands(root), key=lambda s: s.when.replace(tzinfo=None), reverse=True)


def read(session: Session) -> str:
    if session.kind == "commands":
        return "\n".join(f"{t}  {c}" for t, c in session.commands)
    with open(session.path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - MAX_BYTES))
        data = f.read()
    cleaner = TextCleaner()
    lines = cleaner.feed(data) + cleaner.flush()
    if size > MAX_BYTES:
        lines = lines[1:]          # cut in the middle
    return "\n".join(x for x in lines if not x.startswith(("# BlamixShell recording", "# recording ended"))).strip()


def block_reason(store, session: Session, text: str) -> str:
    """Why this session may not be sent, or "": its server opted out, or it went on (ssh) to one that did."""
    for server in store.servers.values():
        opted_out = not store.ai_allowed(server)
        if not opted_out:
            continue
        if session.server == server.label or (session.host and session.host.lower() == server.host.lower()):
            return ai_prompts.block_reason(store, server)
        for name in (server.host, server.name):
            if name and re.search(r"(?i)\bssh\b[^\n]*(?<![\w.-])" + re.escape(name) + r"(?![\w-]|\.\w)", text):
                return (f"This session went on to “{server.label}”, which is set to never send anything to an "
                        "AI model.")
    return ""
