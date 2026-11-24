---
name: iservice-lunch-shooter-1124
description: Automated iService lunch booking shooter for 'Route 66自助B(單主)' 12:00 on 2026/11/24, fired at 20:00:00 on 2026/11/20.
allowed-tools: Bash(archive/run_shooter_1124.cmd:*)
---

# iService Lunch Shooter — Hermes Agent Skill

Purpose: Let Hermes Agent execute the scheduled lunch booking for
**Route 66自助B(單主) 12:00 on 2026/11/24**, fired at **20:00:00 on 2026/11/20** (local Taipei time).

This skill wraps `C:\work\iec_lunch\archive\run_shooter_1124.cmd` and the underlying
`C:\work\iec_lunch\archive\shooter_1124.py`. The shooter performs:
1. 19:45 — Full auto login via DPAPI credentials → UserLogin API → token + clock drift check
2. 19:50 — Launch persistent Chrome, auto-check token; if expired, auto re-login via DPAPI → UserLogin API → inject new token (no human interaction). Open 11/24 menu page.
3. 19:59:15 — Pre-fire re-measure clock + final token/rid check
4. 20:00:00 — Concurrent burst of 15 POSTs (tp:2), each tagged with a sequence number, responses matched back by sequence

---

## When to use

- Human asks to book "Route 66自助B(單主)" 12:00 for 2026/11/24 at 20:00 today.
- Before the live run, prefer `--check-now` (rehearse, no booking) or `--dry-run` (stop before firing).

> **STATUS 2026-11-20 20:53 — ALREADY BOOKED.** This slot (rid 179575) was booked
> successfully on 2026-11-20 at 20:53. Re-running the live shooter is **not needed**
> and would only produce "already booked" replies. Verify with `uv run archive\verify_1124.py`
> before considering any further action.
>
> **ARCHIVED 2026-11-24**: the launcher and the 11/24 scripts now live in
> `archive\` (run_shooter_1124.cmd, shooter_1124.py, switch_1124.py, verify_1124.py).
> Daily booking uses `src\book_week.py` via `run_book_week.cmd`.

---

## Prerequisites (must be satisfied before executing)

| # | Item | Details |
|---|------|---------|
| 1 | Working directory | `C:\work\iec_lunch` |
| 2 | Credentials file | `config\credentials.dpapi.json` must exist (DPAPI-encrypted, owner-only). Created once by `set_credentials.ps1`. **Never read, print, copy, or share this file.** |
| 3 | Token store | `config\local_storage.json` may already hold a valid token (~50–90 min validity). The shooter auto-refreshes if expired. **Never print token value.** |
| 4 | Chrome profile | `.pw-profile_1124/` will be created/used by Playwright. **Do not delete or share.** |
| 5 | Target rid | **179575** for `Route 66自助B(單主)` 12:00 on 2026/11/24 (verified blue/enabled via tp:1 probe). |
| 6 | Time | Local clock should be roughly synced with server (tolerance ±1s handled by shooter). |
| 7 | Locked runtime | playwright==1.65.2 pinned via `pyproject.toml` + `uv.lock`; `uv run` auto-syncs `.venv\` (gitignored). IDE: Pylance resolves imports via `.venv\Scripts\python.exe` (see `.vscode\settings.json`). |

---

## How to execute (Hermes Agent)

Run from `C:\work\iec_lunch`:

```powershell
# Option A — Live fire (recommended for the actual booking)
.\archive\run_shooter_1124.cmd

# Option B — Rehearse immediately (no booking, validates credentials + page + rid)
.\archive\run_shooter_1124.cmd --check-now

# Option C — Dry run (full flow, stops 5 seconds before firing)
.\archive\run_shooter_1124.cmd --dry-run
```

The launcher:
- Sets `PLAYWRIGHT_BROWSERS_PATH` (auto-detected), `PYTHONUTF8=1`, `PYTHONIOENCODING=utf-8`, `PYTHONUNBUFFERED=1`; uses the **system uv** default cache (`%LOCALAPPDATA%\uv\cache`)
- Calls `uv run archive\shooter_1124.py %*`
- Prints exit code and pauses (window stays open until a key is pressed)

---

## Expected on-screen output (what Hermes should observe)

| Phase | Screen marker |
|-------|---------------|
| Startup banner | `iService 訂餐自動發射器 (11/24 Route 66自助B(單主) 12:00)` |
| Login OK | `[B] 登入成功 uid=IEC840864 token_len=30 伺服器驗證=True` |
| Clock check | `[時鐘] 本地比伺服器 快/慢 X.XXXs` |
| Token injected | `[A] token 狀態: valid=True ... relogin=True/False` (auto re-login if expired) |
| Target button | `[OK] 目標按鈕: rid=179575 cls=button blue disabled=False (哨兵 179575 一致)` |
| Countdown | `倒數 09:41 rid=179575 token=正確 現在 19:50:19` (updates in place) |
| Fire start | `>>> 發射 <<<` |
| Per-shot result | `[發射] #01 發送 t+  110ms 回應 t+  130ms ''` (`msg=""` = 訂餐成功) |
| Summary | Result box with outcome, issued/replied counts, hit shot, elapsed, file paths |

---

## Success / failure criteria

**Success**: `data\results\shooter_1124_result.json` contains `"outcome": "SUCCESS"` and
`"confirm": {"booked": true, ...}` (server now renders the slot as
`class="button Black"` disabled). Exit code `0`.

> **Critical**: a successful `doRouteBook tp:2` reply has an **EMPTY `msg`**.
> Per `public.js`: `if (retJson[0].msg === "") { showAlert("訂餐成功!") }`.
> Any NON-empty `msg` is a rejection reason. Do not look for the literal text
> 「訂餐成功」 in the reply — it never appears there.

**Partial / informational**:
- `NEVER_OPENED`: All 15 shots returned the gate message ("尚未開放") — gate had not opened.
- `TOO_LATE` / `SOLD_OUT` / `REJECTED`: Server rejected; inspect `fire_attempts` in result JSON.
- `NO_TOKEN`: Token invalid and could not be refreshed — credentials may need re-entry via `set_credentials.ps1`.
- `NO_PARA`: Could not locate the target button — page structure may have changed.

**Failure**: Exit code non-zero (1, 5, 6, 9) — see `data\logs\shooter_1124.log` for the failing phase.

---

## Post-booking verification (read-only, always safe)

**Authoritative source** — `RouteMealDt.html` calls `doRouteBook { para:"", tp:0 }`
and renders `htm2` as 「預訂餐點內容」:

| 日期 | 餐點 | 取餐 |
|------|------|------|
| 11/24 | Route 66自助B(單主)<br>12:00 | trash icon (= cancellable) or `V` (= taken) |

A row with `ClearBook('2026/11/24')` means that booking is still active.

> ⚠️ **`tp:5 GetRouteQR` is the personal authorization barcode — NOT booking
> evidence.** Never use its `data` length to judge success.

| Purpose | Command |
|---------|---------|
| Confirm the target slot | `uv run archive\verify_1124.py` |
| List all booked meals | `uv run src\scan_booked.py` |
| Web UI | `https://app.inventec.com/iServicePWA/RouteMealDt.html?rid=<employee-id>` |

Menu button classes (tp:1): `blue` = available, `Gray` disabled = not offered,
**`Black` disabled = already booked by this user**.

`verify_booking()` precedence: tp:0 records table (primary) → tp:1 Black button
(secondary) → not booked.

---

## Output files (Hermes should report these to the user)

| File | Meaning |
|------|---------|
| `data\logs\shooter_1124.log` | Full execution log with millisecond timestamps |
| `data\results\shooter_1124_result.json` | Structured result: outcome, burst stats, per-shot `seq`/`fired_ms`/`done_ms`/`msg`, arrival order |
| `data\results\next_week_check.json` | (optional) Prior tp:1 probe results for 11/23–11/27 |

---

## Safety & security rules (read-only for Hermes)

- **NEVER print the token value.** Logs only show `token_len` and validity flags.
- **NEVER read, copy, or share `config\credentials.dpapi.json`, `config\local_storage.json`, or `.pw-profile_1124/`.**
- **NEVER implement an unattended scheduler (Windows Task Scheduler) without explicit user approval.** Manual double-click trigger only.
- **NEVER attempt to book a different shop, date, or slot than specified.** This skill is locked to 11/24 Route 66自助B(單主) 12:00 rid=179575.
- The burst sends 15 fire-and-forget POSTs; rejected attempts before gate-open cost nothing and cannot book anything. Early-stop on `訂餐成功` was removed in concurrent mode — all 15 shots fire regardless.

---

## Troubleshooting

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| `[X] 登入失敗` | Wrong/expired DPAPI credentials | Re-run `set_credentials.ps1` to re-enter password |
| `[!] 找不到目標按鈕` | Page not loaded or shop/slot changed | Re-verify via `uv run src\check_next_week.py` or inspect page HTML |
| `PermissionError` launching node.exe | `uv run` creating isolated env | Use `archive\run_shooter_1124.cmd` (uses the system uv cache) instead of bare `uv run` |
| Clock offset > 2s | Local clock drifting | Run `uv run auth.py clock`; consider enabling `w32time` auto-sync |
| Token expires mid-countdown | ~50–90 min validity | Shooter auto-re-logins via `api_login()` and re-injects — no user action needed |

