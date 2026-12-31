# Roadmap 2: AI Development

A plan for AI features in BlamixShell. Phase A0 (the foundation), A1 (explain), A2 (command from words), A3 (diagnose), A4 (forms), A5 (session notes) and A6 (MCP server) are built; only the "later / maybe" ideas are not. [ROADMAP.md](ROADMAP.md) stays
the list of what is released and planned outside AI.

Legend: ✅ done · 🗓 planned · 💡 later / maybe

## 1. Where the project stands

What is already in place that AI features can stand on:

- **Structured server data.** `collect.py` gives every dashboard tab as a table, and
  `report --json` gives the whole server as one document. A model can read these as they are.
- **Qt-free cores.** Dashboard, security, cron, firewall and the rest are shared by the desktop
  app, the TUI and the CLI. An AI core written the same way works in all three.
- **Confirmed actions.** `collect.Action` already carries a command, a confirmation text and
  sudo handling. AI proposals can go through the same path instead of a new one.
- **Forms with their own checks.** Cron, systemd timers, new services and firewall rules have
  forms with previews and validation. AI can fill a form; the form stays the gate.
- **Records.** The command log and session recordings exist, so AI-proposed commands can be
  marked in them, and recordings can be summarized.
- **Vault and policy.** Secrets live in the vault, never in `settings.json`; `policy.ini` and
  Group Policy can already switch a feature off and lock it (the update check).

What limits the design:

- The project promises **no account, no telemetry, and working air-gapped**. AI has to be off
  by default, usable with a local model, and lockable by policy.
- Terminal output and logs contain **passwords, tokens, internal host names and IPs**.
- The one-file CLI must keep running on CentOS 7, so **no new heavy dependency**.
- Servers are often production. A wrong command is worse than no command.

## 2. Rules for every AI feature

1. **Off by default.** Nothing is sent anywhere until a provider is set up in Settings → AI.
2. **Your own provider.** Claude (Anthropic API key), any OpenAI-compatible endpoint, or a local
   model (Ollama, LM Studio). No BlamixShell account, no relay server of ours.
3. **AI proposes, you run.** A proposed command is put at the prompt or into a form, never
   executed. Dashboard actions keep their confirmation.
4. **You see what is sent.** A "what will be sent" view before the first request of each kind,
   and always on demand.
5. **Secrets are removed first.** Passwords, keys, tokens and `Authorization` headers are masked
   before sending; host names and IPs can be masked as an option.
6. **Per-server opt-out.** "Never send anything from this server", also settable on a group.
7. **Lockable.** `AI=0` in `policy.ini` / Group Policy / MSI hides the features and locks them.
8. **Marked in the records.** Commands that came from an AI proposal are marked in the command log.

## 3. Features

### Phase A0: foundation

| | Feature | What it means |
|---|---|---|
| ✅ | **AI core (`ai.py`)** | Qt-free. One `ask()` with streaming and cancel, over the standard library only (`urllib`, like the updater). Providers: Anthropic, OpenAI-compatible, Ollama, and copy and paste into any chat (desktop only). Errors in plain words (no key, no network, limit reached). |
| ✅ | **Redaction (`redact.py`)** | Masks secrets in text before it leaves the computer: `password=`, private key blocks, bearer tokens, AWS keys, URLs with credentials. Optional masking of host names and IPs, put back in the answer. |
| ✅ | **Settings → AI** | Provider, model, endpoint, a *Test* button, the masking options, and what each feature sends. The API key is stored in the vault. |
| ✅ | **Policy and per-server opt-out** | `AI=0` in `policy.ini`; a checkbox on servers and groups. |
| ✅ | **Server context** | A short description built from the dashboard overview (distro, version, package manager, init system, firewall manager, container engine), so answers fit the server instead of guessing Ubuntu. |

### Phase A1: explain

Read-only, so the safest place to start.

| | Feature | What it means |
|---|---|---|
| ✅ | **Explain the selection** | Select output or an error in a terminal → right-click → *Explain*. The answer opens in a side panel next to the terminal, with likely cause and what to check next. |
| ✅ | **Explain log errors** | In the Logs tab: *Explain these errors* for the lines on screen (it uses the errors-only filter and the context lines that already exist). |
| ✅ | **Explain a security finding** | In the finding's detail window: what the risk is on this server and the exact steps to fix it. |
| ✅ | **What does this command do?** | For a snippet, a pasted multi-line command, or a line in the command log: each part explained, and a warning when it deletes, overwrites or restarts something. |

### Phase A2: command from words

| | Feature | What it means |
|---|---|---|
| ✅ | **Ask for a command** | A shortcut and a palette entry: type "show the 10 biggest files under /var" → the command, a one-line explanation, and a risk label (reads / changes / destroys). *Insert* puts it at the prompt without running it. |
| ✅ | **Save as snippet** | One click from a proposed command to a snippet. |
| ✅ | **`blamixshell ask <server> "…"`** | The same from the CLI: prints the command; `--run` asks before running it. |

### Phase A3: diagnose

| | Feature | What it means |
|---|---|---|
| ✅ | **What's wrong with this server?** | A button in the dashboard: sends the JSON report (already built by `collect.build_report`) and gets back findings in order of importance, each pointing at the tab and row it came from. |
| ✅ | **Explain an alert** | From the alerts history: what was happening on the server at that time, from the processes and logs around it. |
| ✅ | **`report --explain`** | The Markdown report with a short written summary at the top, for tickets. |

### Phase A4: fill the forms

AI fills the form; the form's own preview and checks decide whether it is valid.

| | Feature | What it means |
|---|---|---|
| ✅ | **Cron job / timer from words** | "Every weekday at 6:30 run the backup script" fills the existing form; the next-runs preview shows whether it understood. |
| ✅ | **Service from words** | Fills the new-service form (command, user, folder, restart policy). |
| ✅ | **Firewall rule from words** | Fills the open / close port form; the SSH-port protection stays as it is. |
| ✅ | **Review a compose file** | In the compose editor: problems and suggestions as a list, before the existing config check. |

### Phase A5: session notes

| | Feature | What it means |
|---|---|---|
| ✅ | **Summarize a session** | From a recording or the command log: what was done, in order, as a ticket note or a runbook. |
| ✅ | **Snippets from a session** | Propose reusable snippets from the commands of a session. |

### Phase A6: BlamixShell as a tool for AI assistants

| | Feature | What it means |
|---|---|---|
| ✅ | **`blamixshell mcp`** | An MCP server over stdio, so Claude Code, Claude Desktop and other assistants can use your servers through BlamixShell: list servers, `show <server> <tab>`, `report`, read a log. Read-only by default. Running commands only when switched on, and each one confirmed in a BlamixShell window, not by the assistant. Respects the per-server opt-out and the policy lock. Every call goes to the command log. Dashboard actions as tools are not built (a command covers them). |

### Later / maybe

| | Feature |
|---|---|
| 💡 | **Investigate mode**: the model runs a chain of read-only checks by itself (from an allow-list: `df`, `ss`, `journalctl`, `systemctl status`…) and reports; every changing step stops and asks. |
| 💡 | Smarter autocomplete: the grey suggestion from a local model instead of history only. |
| 💡 | AI in the TUI (`e` for explain in `dash`). |
| 💡 | Fleet questions: "which servers have a pending kernel update?" over many reports. |

## 4. Order

1. **A0** foundation. Everything else needs it. Done when: a test request works with all three
   provider kinds against a fake HTTP server in the tests, the key is in the vault, `AI=0` hides it.
2. **A1** explain. Read-only, shows the value quickly, tests the redaction on real text.
3. **A2** command from words. The most used feature in other tools; needs the server context.
4. **A6** MCP server. Small (the CLI already has `show --json`, `report --json`, `exec`) and the
   one feature other SSH clients don't have. Can move before A2 if wanted.
5. **A3** diagnose.
6. **A4** fill the forms.
7. **A5** session notes.

Each phase is one release and is usable alone.

## 5. Where the code goes

| File | Role |
|---|---|
| `blamixshell/ai.py` (new) | Providers, streaming, cancel, errors. Qt-free. |
| `blamixshell/redact.py` (new) | Masking and un-masking. Qt-free. |
| `blamixshell/ai_prompts.py` (new) | One function per feature: builds the request from tables / text, parses the answer (command, risk, findings). Qt-free. |
| `blamixshell/ai_ui.py` (new) | Side panel for answers, the ask box, the "what will be sent" view. |
| `blamixshell/mcp_server.py` (new) | Phase A6. |
| `dialogs.py` | Settings → AI tab; server and group opt-out checkbox. |
| `models.py` | Per-server opt-out field; provider key in the store. |
| `terminal.py`, `dashboard_ui.py`, `app.py` | Menu entries, buttons, palette entries, shortcut. |
| `cli.py` | `ask`, `report --explain`, `mcp`. |
| `updater.py` (policy part) | Read `AI=0` beside the update-check policy. |
| `tests/test_ai.py`, `test_redact.py`, `test_mcp.py` (new) | Fake provider server; redaction cases; no test calls a real provider. |

## 6. Out of scope

- A BlamixShell account, a hosted model, or a proxy of ours.
- Telemetry of prompts or answers.
- AI running commands without a confirmation.
- Sending vault content (passwords, keys, the server list as a whole) to a model.
- A bundled local model in the installer (size); Ollama or LM Studio is installed separately.

## 7. Risks

| Risk | What we do |
|---|---|
| A wrong or destructive command | Never auto-run; risk label; explain before insert; forms keep their checks. |
| A secret leaves the computer | Redaction on by default, "what will be sent" view, per-server opt-out, local model option. Redaction can miss things: the view says so. |
| Text on the server tells the model what to do (a log line saying "run this") | Server text is sent as data, answers can only become a proposal or a form, never an action. The MCP server confirms changes in BlamixShell's own window. |
| Cost surprises | Size limit per request, shown before sending for large selections; no background requests. |
| Provider APIs change | Three small providers behind one interface; model name is a setting, not a constant. |
| Managed networks | `AI=0` policy; everything works with a local endpoint and no internet. |
