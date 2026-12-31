# Changelog

_Generated automatically from the commit history between release tags. Don't edit by hand._

## [1.20.0](https://github.com/blamixology/blamixshell/releases/tag/v1.20.0) - 2026-12-31

### Improvements
- AI: copy and paste into any chat, for use without an API key or local model (4f381fa)

## [1.19.0](https://github.com/blamixology/blamixshell/releases/tag/v1.19.0) - 2026-12-31

### Fixes
- Ask Ollama for a context large enough for what is sent (3af6e26)

### Improvements
- AI features (off by default) and an MCP server (a1def9a)

## [1.18.8](https://github.com/blamixology/blamixshell/releases/tag/v1.18.8) - 2026-10-21

### Improvements
- Files, editor, dashboard and health strip follow ssh typed in a terminal, through the first server's own ssh (chains too); a filled-in jump-host form when it needs a password (5439735)

## [1.18.7](https://github.com/blamixology/blamixshell/releases/tag/v1.18.7) - 2026-10-20

### Fixes
- The Files panel says which machine its files are on, notices when the terminal went on to another machine with ssh, and offers to open that machine through the first one (ba86fb3)

## [1.18.6](https://github.com/blamixology/blamixshell/releases/tag/v1.18.6) - 2026-10-09

### Improvements
- Editor: Markdown files can be shown as text, side by side, or as the formatted page (77e85b0)
- README: features by section, screenshot gallery (dashboard, Docker, Compose, logs, security, updates, firewall, editor, terminal dashboard) and a script to make them; Compose tab gives services more room (dee9860)

## [1.18.5](https://github.com/blamixology/blamixshell/releases/tag/v1.18.5) - 2026-10-09

### Improvements
- Built-in editor from BlamixFiles (highlighting, find/replace, safe save, sudo for root's files); Docker tab: double-click for logs, right-click menus, total CPU and RAM (1727150)

## [1.18.4](https://github.com/blamixology/blamixshell/releases/tag/v1.18.4) - 2026-10-09

### Improvements
- Terminal dashboard: Compose and Images tabs, container details, processes, disk use, events and clean-up; unlock with the Windows account (DPAPI, opt-in) (1c2e0cc)

## [1.18.3](https://github.com/blamixology/blamixshell/releases/tag/v1.18.3) - 2026-10-08

### Improvements
- Docker tab: Compose projects (up, stop, restart, update, down, logs, status, check config, per-service actions) and checked editing of compose files with backups (7242c76)

## [1.18.2](https://github.com/blamixology/blamixshell/releases/tag/v1.18.2) - 2026-10-08

### Improvements
- Docker tab: images, volumes and networks; container details (why it stopped, OOM, health, limits, mounts, secrets hidden), processes, shell, layers, pull, disk use, events, engine info and clean-up (e0094d5)

## [1.18.1](https://github.com/blamixology/blamixshell/releases/tag/v1.18.1) - 2026-10-08

### Fixes
- Tests: one Qt application for the whole run, kept alive and cleaned up at the end (fixes the crash at exit with PySide6 6.12) (3ea5959)
- The open window's local server and its connections are owned and cleaned up by Qt (no crash at exit); socket test runs both sides in their own processes (376ac03)

## [1.18.0](https://github.com/blamixology/blamixshell/releases/tag/v1.18.0) - 2026-10-08

### Improvements
- System tab: time zone picker with the server's own zones and their offsets (button, double-click, Actions); file browser: one highlight per row instead of one per column (7c0a2e1)

## [1.17.1](https://github.com/blamixology/blamixshell/releases/tag/v1.17.1) - 2026-10-08

### Fixes
- One-file Linux CLI uses manylinux2014 wheels so it runs on CentOS 7 (glibc 2.17) (51eba66)

## [1.17.0](https://github.com/blamixology/blamixshell/releases/tag/v1.17.0) - 2026-10-08

### New
- Add gui --connect (hands off to the open window), package search/install/remove, alerts history, log highlighting with context and errors-only, report --json (e9f06c2)

### Fixes
- Gui --connect hand-off on Linux (don't treat an already-flushed write as a failure; read the reply until a full line) (53d5fa5)
- A shutdown no longer reports 'gave up' on the first tick (zero patience); silence a swap-script escape warning (8175424)

### Improvements
- Apt installs can't hang anymore (skip when installed, timeouts, fallback mirror); time limits on every job (59a6fdb)
- Dashboard: reconnect after dropped connections or reboots, firewall actions for iptables/nftables, richer security checks with details windows, one-file CLI binaries with self-update (7e7b6af)
- Dashboard: open centered at a sensible size inside the screen, remember the size; pages scroll instead of forcing the window wider (55dfec7)

## [1.16.0](https://github.com/blamixology/blamixshell/releases/tag/v1.16.0) - 2026-10-07

### Improvements
- Dashboard: System (time, reboot, swap), Mounts (fstab) and Network tabs in the desktop and terminal dashboards (0137420)

## [1.15.0](https://github.com/blamixology/blamixshell/releases/tag/v1.15.0) - 2026-10-07

### Improvements
- Terminal dashboard (blamixshell dash / i in the TUI), show and report commands with --json and --check, one-file CLI build option (25d040f)

## [1.14.3](https://github.com/blamixology/blamixshell/releases/tag/v1.14.3) - 2026-10-05

### Improvements
- Dashboard: click-to-sort tables (services, processes, ports, updates, storage), state and user filters, filters for ports and updates (dc1906a)

## [1.14.2](https://github.com/blamixology/blamixshell/releases/tag/v1.14.2) - 2026-10-05

### Improvements
- Settings: terminal font, size, cursor and colors preview live in open terminals; Cancel reverts (c93bffa)

## [1.14.1](https://github.com/blamixology/blamixshell/releases/tag/v1.14.1) - 2026-10-05

### Improvements
- Appearance: themes, fonts and sizes preview live as you select them; Save keeps, Cancel reverts (8adcd83)

## [1.14.0](https://github.com/blamixology/blamixshell/releases/tag/v1.14.0) - 2026-10-05

### Fixes
- Tests: theme font-size test uses the platform font scale; fix escape warning in cron test (c8ad686)

### Improvements
- Appearance settings: interface themes (Midnight, Graphite, Nord, Solarized, Light, High contrast), interface and tab font/size (b253f3b)
- Roadmap: open a server from the command line / from BlamixFiles (90891d1)

## [1.13.0](https://github.com/blamixology/blamixshell/releases/tag/v1.13.0) - 2026-10-05

### Improvements
- Focus mode: only tabs and terminal; leave via Ctrl+Shift+H, tab/terminal right-click menu, corner button or palette (410ca74)

## [1.12.1](https://github.com/blamixology/blamixshell/releases/tag/v1.12.1) - 2026-10-05

### Improvements
- Dashboard: keep five main tabs visible, group the rest in a More dropdown (no more scroll arrows) (78d1180)

## [1.12.0](https://github.com/blamixology/blamixshell/releases/tag/v1.12.0) - 2026-10-05

### Improvements
- Dashboard: cron login-shell fallbacks + diagnostics, Docker/Podman tab, SSH keys editor, systemd timers tab, security checks (57335d1)

## [1.11.0](https://github.com/blamixology/blamixshell/releases/tag/v1.11.0) - 2026-10-05

### Improvements
- Dashboard: Storage tab, new systemd service form + unit viewer, low-resource warnings (opt-in), Markdown server report (2833133)

## [1.10.1](https://github.com/blamixology/blamixshell/releases/tag/v1.10.1) - 2026-10-05

### Improvements
- Build only on tags and manual runs, readable run names; users: also read /etc/passwd and /etc/group directly (c1a34ce)
- README: add build, release, downloads, license, python and platform badges (ec055ad)

## [1.10.0](https://github.com/blamixology/blamixshell/releases/tag/v1.10.0) - 2026-10-04

### Improvements
- Dashboard: Firewall tab (firewalld/ufw edit, iptables/nft read-only), cron run now + backups/restore, logs filter and saved views (12fb3fb)

## [1.9.4](https://github.com/blamixology/blamixshell/releases/tag/v1.9.4) - 2026-10-02

### Improvements
- Cron tab: read the spool file when crontab -l prints nothing, show exit code and source in the diagnostic (b811c3f)
- Roadmap: note CI duplicate builds and run names (53f530b)

## [1.9.3](https://github.com/blamixology/blamixshell/releases/tag/v1.9.3) - 2026-10-02

### Improvements
- Cron tab: hint about system/root jobs when a user's crontab is empty, list periodic scripts (cron.daily etc.) in the system view (2dd4245)

## [1.9.2](https://github.com/blamixology/blamixshell/releases/tag/v1.9.2) - 2026-10-02

### Improvements
- Dashboard users: find directory (LDAP/SSSD) accounts by name, show system accounts toggle, note when the account list is empty (bc3190e)

## [1.9.1](https://github.com/blamixology/blamixshell/releases/tag/v1.9.1) - 2026-10-02

### Improvements
- Cron form: browse server for script/folder, script exists/executable check, output to log or discard, run-in folder, login shell, % escaping (e1bd8c3)

## [1.9.0](https://github.com/blamixology/blamixshell/releases/tag/v1.9.0) - 2026-10-02

### Improvements
- Dashboard: Cron tab with a simple job form, next-run preview, enable/disable, edit as text (44d0ccb)

## [1.8.1](https://github.com/blamixology/blamixshell/releases/tag/v1.8.1) - 2026-10-02

### Improvements
- Dashboard users: list accounts below UID 1000 and logged-in users, custom home folder when adding a user (8cc5611)

## [1.8.0](https://github.com/blamixology/blamixshell/releases/tag/v1.8.0) - 2026-10-02

### Improvements
- Dashboard: refresh interval selector; add, delete, lock users and edit groups (0289457)

## [1.7.0](https://github.com/blamixology/blamixshell/releases/tag/v1.7.0) - 2026-10-02

### Improvements
- Install updates from the dashboard and autocomplete from command history (both opt-in, off by default) (2e388f9)

## [1.6.2](https://github.com/blamixology/blamixshell/releases/tag/v1.6.2) - 2026-10-01

### Improvements
- Health strip: CPU shows immediately, swap, detailed tooltip, stale marker, refresh interval setting (d49b6f5)

## [1.6.1](https://github.com/blamixology/blamixshell/releases/tag/v1.6.1) - 2026-10-01

### Fixes
- Fix misaligned split-button dropdown arrows in the toolbar (3eaac4a)

## [1.6.0](https://github.com/blamixology/blamixshell/releases/tag/v1.6.0) - 2026-10-01

### Improvements
- Command log, session recordings, status-bar health strip; offline/managed installs (UPDATECHECK, install update from file) (379291c)

## [1.5.3](https://github.com/blamixology/blamixshell/releases/tag/v1.5.3) - 2026-10-01

### Fixes
- Splits: fix nested splits closing terminals; rotate split; split with another server (8ef80b6)

## [1.5.2](https://github.com/blamixology/blamixshell/releases/tag/v1.5.2) - 2026-10-01

### Fixes
- Local terminal: keep the output of programs that exit at once (macOS); fixes the macOS build (28244e0)

## [1.5.1](https://github.com/blamixology/blamixshell/releases/tag/v1.5.1) - 2026-10-01

### Improvements
- About: made by Blamixology (logo + link); source runs show the release version (b316dbb)

## [1.5.0](https://github.com/blamixology/blamixshell/releases/tag/v1.5.0) - 2026-10-01

### Improvements
- AWS SSM: SSH over SSM, SSM shells, EC2 Instance Connect, SSO sign-in, instance import (e346dff)

## [1.4.1](https://github.com/blamixology/blamixshell/releases/tag/v1.4.1) - 2026-10-01

### Improvements
- Dashboard: services on CentOS 7 and non-systemd servers (SysV, OpenRC, supervisord) (08a0c50)

## [1.4.0](https://github.com/blamixology/blamixshell/releases/tag/v1.4.0) - 2026-09-30

### New
- Add server dashboard: overview, services, processes, logs, ports, updates, users; blamixshell status (b9caffc)

## [1.3.0](https://github.com/blamixology/blamixshell/releases/tag/v1.3.0) - 2026-09-30

### New
- Add agent forwarding (ssh -A), vault backups and sync between computers, server and group colors (c85e872)

### Fixes
- Fix macOS CI: short socket path for the agent-forwarding test (db94ebe)

## [1.2.1](https://github.com/blamixology/blamixshell/releases/tag/v1.2.1) - 2026-09-30

### Improvements
- Improve release script: tests, confirmation, version checks; skip CI for CHANGELOG-only pushes (c76b3ac)
- Updater: never wait forever for the old app, no console window, restart the renamed app, log to %TEMP% (9797d05)

## [1.2.0](https://github.com/blamixology/blamixshell/releases/tag/v1.2.0) - 2026-09-30

### Improvements
- Rename ShellDeck to BlamixShell (data and MSI installs carry over); roadmap gaps; AI disclosure (da8c0a5)

## [1.1.0](https://github.com/blamixology/blamixshell/releases/tag/v1.1.0) - 2026-09-30

### New
- Add port forwarding (L/R/D), 2FA keyboard-interactive login, session restore; roadmap; realistic MSI upgrade tests (47bffb4)

### Fixes
- Help menu + About dialog with optional 'buy me a coffee' link; FUNDING.yml; fix MSI test variable clash (5fe875c)

### Improvements
- Command palette drops down from the search bar, fits its results, shows a no-match hint (a16d6a6)

## [1.0.4](https://github.com/blamixology/blamixshell/releases/tag/v1.0.4) - 2026-09-30

### Improvements
- MSI: block installing over a copy of the other scope (all users vs just me) with a clear message (de767b8)

## [1.0.3](https://github.com/blamixology/blamixshell/releases/tag/v1.0.3) - 2026-09-29

### Fixes
- Fix MSI upgrades: close running app, remove old version after init, keep install scope on update (426a8c9)

### Improvements
- Auto-generate CHANGELOG.md and release notes from commits between tags (320b543)

## [1.0.2](https://github.com/blamixology/blamixshell/releases/tag/v1.0.2) - 2026-09-29

### Improvements
- MSI: single embedded cabinet (a346cf8)

## [1.0.1](https://github.com/blamixology/blamixshell/releases/tag/v1.0.1) - 2026-09-29

### Fixes
- Server list: full-row selection, toggle sidebar (Ctrl+Shift+L); fix toolbar toggle state at startup (8b51765)
- SFTP: tolerate login-script output before handshake, inline errors; fix tab close button spacing (526a722)

### Improvements
- Update checker (GitHub Releases, SHA-256 verified); settings UI: dropdown arrows, checkmarks, gear icon (fa13c04)

## [1.0.0](https://github.com/blamixology/blamixshell/releases/tag/v1.0.0) - 2026-09-29

### New
- Add Windows MSI installer (per-user or all-users), test it in CI; run tests on all OSes + live SSH before builds (f8b6d5a)

### Fixes
- Fix MSI file paths; pin cryptography<49 on Intel macOS (44796df)
- Fix MSI file paths; pin cryptography<49 on Intel macOS (no wheels, broken OpenSSL bundling) (ca43acd)
- Fix test imports in CI: add repo root to pytest pythonpath (4fb7170)

### Improvements
- MSI: install to 64-bit Program Files / LocalAppData\Programs (b0935f1)
- Macos-13 runners are retired, build Intel macOS on macos-15-intel (bcac78a)
- Enable CI workflow, mark shell scripts executable, drop unused splash image (5d86190)
- Initial release: ShellDeck v1.0.0 (371e2eb)
