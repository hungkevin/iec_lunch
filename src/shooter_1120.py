# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""20:00:00 shooter for 'Route 66限量隱藏版餐盒' 12:00 on 2026/11/20.

Timeline (2026-11-18, Asia/Taipei):
  19:45:00  B 全自動: DPAPI 解密密碼 -> UserLogin API -> token + 時鐘檢查
  19:50:00  A 半自動: 開 Chrome 持久設定檔, 注入 token 開 11/20 頁
                     token 仍失效 -> 畫面顯示紅字, 請你直接在瀏覽器輸入密碼登入
  19:59:40  最終檢查: token / rid / 重新對時
  19:59:59  連續點擊 15 次 (每 0.2 秒, 總長 3 秒), 橫跨伺服器 20:00:00

Modes:
  uv run shooter_1120.py --check-now   # 立刻演練 B+A+對時, 不等待不點擊 (可隨時跑)
  uv run shooter_1120.py --dry-run     # 完整流程, 停在發射前 5 秒
  uv run shooter_1120.py               # 正式發射
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

import auth

HERE = Path(__file__).resolve().parent             # .../src
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
DATA = ROOT / "data"
LOG_FILE = DATA / "logs" / "shooter_1120.log"
RESULT_FILE = DATA / "results" / "shooter_result.json"
PROFILE = ROOT / ".pw-profile"
STATE_FILE = DATA / "results" / ".shooter_state.json"

BASE = "https://app.inventec.com/iServicePWA/"
DT_URL = "2026-11-20"        # ?dt= format (dashes)
DT_API = "2026/11/20"        # para format (slashes)
TPE = timezone(timedelta(hours=8))
DAY = datetime(2026, 11, 18, tzinfo=TPE)
T_B_LOGIN = DAY.replace(hour=19, minute=45, second=0)
T_A_BROWSER = DAY.replace(hour=19, minute=50, second=0)
T_FINAL = DAY.replace(hour=19, minute=59, second=15)
T_FIRE = DAY.replace(hour=20, minute=0, second=0)

SHOP = "Route 66限量隱藏版餐盒"
SLOT = "12:00"
RID_SENTINEL = 179074
MODE_LABEL = {"live": "正式發射", "check": "演練檢查 (不點餐)", "dry": "試跑 (停在發射前)"}

# Server replies that mean "nothing was booked, safe to retry".
#   請於前二個工作日2026/11/18 20:00後預訂   <- date gate (verified 2026-11-18 00:54)
#   YYYY/MM/DD的餐點還未開放預訂。謝謝 !      <- menu not published
NOT_OPEN_MARKERS = ("後預訂", "還未開放", "未開放預訂")
# Start the burst BEFORE the gate: HTTP Date has 1s granularity, so our clock estimate
# can be off by up to 1s. A 1s lead makes the 3s burst straddle the opening instant;
# rejected attempts cost nothing and cannot book anything.
LEAD_MS = 1000
BURST_N = 15               # 連續點擊 15 次
BURST_INTERVAL_MS = 200    # 每 0.2 秒一次 -> 總長 3 秒

# ------------------------------------------------------------------ js ----
FIND_BTN_JS = """
(shop) => {
  const secs = [...document.querySelectorAll('#divBook .mb-0')];
  const sec = secs.find(s => {
    const h = s.querySelector('button.accordion-btn');
    return h && h.innerText.replace(/\\s+/g,' ').trim() === shop;
  });
  if (!sec) return { found_shop: false, shops: secs.length, url: location.href.split('/').pop() };
  const btn = [...sec.querySelectorAll('button[onclick^="RouteBook"]')]
    .find(b => b.innerText.trim() === '12:00');
  if (!btn) return { found_shop: true, found_btn: false };
  return {
    found_shop: true, found_btn: true,
    rid: (btn.getAttribute('onclick').match(/\\((\\d+)/) || [])[1],
    cls: btn.className, disabled: !!btn.disabled,
  };
}
"""

CLICK_JS = """
(shop) => {
  const secs = [...document.querySelectorAll('#divBook .mb-0')];
  const sec = secs.find(s => {
    const h = s.querySelector('button.accordion-btn');
    return h && h.innerText.replace(/\\s+/g,' ').trim() === shop;
  });
  if (!sec) return 'no_shop';
  const b = [...sec.querySelectorAll('button[onclick^="RouteBook"]')]
    .find(x => x.innerText.trim() === '12:00');
  if (!b) return 'no_btn';
  if (b.disabled) b.disabled = false;
  b.click();
  return 'clicked';
}
"""

TOKEN_CHECK_JS = """
async (dt) => {
  try {
    const r = await fetch('https://app.inventec.com/iservice/iServicePWA.asmx/doRouteBook', {
      method: 'POST',
      headers: {'Content-Type': 'application/json; charset=utf-8'},
      body: JSON.stringify({
        eid: localStorage.getItem('uid'), token: localStorage.getItem('token'),
        device: navigator.userAgent, para: '<dt>' + dt + '</dt>', tp: 1
      })
    });
    const j = await r.json();
    const arr = JSON.parse(j.d);
    const row = arr[0] || {};
    return { valid: String(row.Valid).toUpperCase() !== 'N', htm_len: (row.htm||'').length };
  } catch (e) { return { valid: false, error: String(e) }; }
}
"""

INJECT_JS = """
([u, t, pl, dl]) => {
  localStorage.setItem('uid', u);
  localStorage.setItem('token', t);
  if (pl) localStorage.setItem('place', pl);
  if (dl) localStorage.setItem('dl', dl);
  return true;
}
"""

HUD_JS = """
(opts) => {
  let el = document.getElementById('shooter-hud');
  if (!el) {
    el = document.createElement('div');
    el.id = 'shooter-hud';
    el.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;' +
      'background:#0b3d91;color:#fff;font:600 15px/1.5 system-ui,sans-serif;' +
      'padding:8px 12px;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.4)';
    document.body.appendChild(el);
  }
  el.style.background = opts.bg || '#0b3d91';
  el.innerHTML = opts.html;
  return true;
}
"""

DRIFT_JS = """
async () => {
  // HTTP Date has 1-second granularity (floor), so sample repeatedly and keep the
  // maximum offset: truncation only ever makes a sample look *earlier*.
  let best = -Infinity, bestRtt = 0, n = 0;
  for (let i = 0; i < 7; i++) {
    const t0 = Date.now();
    let res, t1;
    try { res = await fetch('RouteBook.html?dt=__DTU__', { method: 'HEAD', cache: 'no-store' }); }
    catch (e) { await new Promise(r => setTimeout(r, 100)); continue; }
    t1 = Date.now();
    const d = res.headers.get('date');
    if (d) {
      const rtt = t1 - t0;
      const off = new Date(d).getTime() + rtt / 2 - t1;   // server - local
      if (off > best) { best = off; bestRtt = rtt; }
      n++;
    }
    await new Promise(r => setTimeout(r, 90));
  }
  return { drift_ms: n ? best : 0, rtt: bestRtt, samples: n };
}
""".replace("__DTU__", DT_URL)

FIRE_FETCH_JS = """
async (para) => {
  const r = await fetch('https://app.inventec.com/iservice/iServicePWA.asmx/doRouteBook', {
    method: 'POST',
    headers: {'Content-Type': 'application/json; charset=utf-8'},
    body: JSON.stringify({
      eid: localStorage.getItem('uid'), token: localStorage.getItem('token'),
      device: navigator.userAgent, para: para, tp: 2
    })
  });
  const j = await r.json();
  const arr = JSON.parse(j.d);
  return arr[0] || {};
}
"""

FIRE_BURST_JS = """
async (cfg) => {
  const para = cfg.para, n = cfg.n, interval = cfg.interval;
  const timeoutMs = cfg.timeout || 6000;
  const origin = performance.now();
  const results = [];
  const arrival = [];          // order in which replies came back
  const shots = [];            // {seq, fired_ms, done_ms, msg}
  window.__shooterBurst = { results, arrival, shots, issued: 0, success: false };

  // One request, tagged with its sequence number. Resolves exactly once
  // (reply, network error, or timeout) so Promise.allSettled always finishes.
  const send = (seq) => new Promise((resolve) => {
    let settled = false;
    const finish = (msg) => {
      if (settled) return;
      settled = true;
      const rec = {seq: seq, fired_ms: firedMs, done_ms: Math.round(performance.now() - origin), msg: msg};
      results.push(rec);
      arrival.push(seq);
      if (msg.indexOf('訂餐成功') >= 0) window.__shooterBurst.success = true;
      resolve(rec);
    };
    const firedMs = Math.round(performance.now() - origin);
    const to = setTimeout(() => finish('TIMEOUT'), timeoutMs);
    fetch('https://app.inventec.com/iservice/iServicePWA.asmx/doRouteBook', {
      method: 'POST',
      headers: {'Content-Type': 'application/json; charset=utf-8'},
      body: JSON.stringify({
        eid: localStorage.getItem('uid'), token: localStorage.getItem('token'),
        device: navigator.userAgent, para: para, tp: 2
      })
    }).then(r => r.json()).then(j => {
      let msg = '';
      try { msg = (JSON.parse(j.d)[0] || {}).msg || ''; } catch (e) { msg = 'PARSE_ERR'; }
      clearTimeout(to);
      finish(msg);
    }).catch(() => { clearTimeout(to); finish('ERR'); });
  });

  // Absolute schedule on ONE time base: shot k fires at (k-1)*interval ms.
  // No cumulative drift, and all shots are queued before the first reply arrives.
  const pending = [];
  for (let k = 1; k <= n; k++) {
    window.__shooterBurst.issued = k;
    pending.push(new Promise((resolve) => {
      setTimeout(() => resolve(send(k)), (k - 1) * interval);
    }));
  }
  await Promise.allSettled(pending);
  window.__shooterBurst.shots = results.slice().sort((a, b) => a.seq - b.seq);
  return {issued: window.__shooterBurst.issued, replied: results.length};
}
"""

BTN_PARA_JS = """
(shop) => {
  const secs = [...document.querySelectorAll('#divBook .mb-0')];
  const sec = secs.find(s => {
    const h = s.querySelector('button.accordion-btn');
    return h && h.innerText.replace(/\\s+/g,' ').trim() === shop;
  });
  if (!sec) return null;
  const b = [...sec.querySelectorAll('button[onclick^="RouteBook"]')]
    .find(x => x.innerText.trim() === '12:00');
  if (!b) return null;
  const m = b.getAttribute('onclick').match(/RouteBook\\((\\d+),'([^']+)'\\)/);
  return m ? { rid: m[1], dt: m[2], para: `<dt>${m[2]}</dt><rid>${m[1]}</rid>` } : null;
}
"""


def acquire_lock() -> bool:
    """Single-instance guard: two shooters clicking at once would be a disaster."""
    if STATE_FILE.exists():
        pass
    lock = HERE / ".shooter.lock"
    if lock.exists():
        try:
            age = time.time() - lock.stat().st_mtime
            if age < 1800:  # fresh lock -> another shooter is alive
                log(f"[X] 已有另一個 shooter 在執行 (lock age {age:.0f}s), 本次退出。")
                return False
        except Exception:
            pass
    lock.write_text(json.dumps({"pid": None, "at": datetime.now(TPE).isoformat()}), encoding="utf-8")
    return True


def release_lock() -> None:
    try:
        (HERE / ".shooter.lock").unlink(missing_ok=True)
    except Exception:
        pass


# ---------------------------------------------------------- console ----
_IS_TTY = sys.stdout.isatty()


def console(msg: str = "") -> None:
    """Permanent console line."""
    clear_status()
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def status(msg: str, width: int = 100) -> None:
    """Live single-line status that overwrites itself (TTY only)."""
    if not _IS_TTY:
        return
    sys.stdout.write("\r" + msg[:width].ljust(width))
    sys.stdout.flush()


def clear_status(width: int = 100) -> None:
    if _IS_TTY:
        sys.stdout.write("\r" + " " * width + "\r")
        sys.stdout.flush()


def rule(ch: str = "=", n: int = 62) -> None:
    console(ch * n)


def log(msg: str) -> None:
    clear_status()
    line = f"[{datetime.now(TPE).strftime('%H:%M:%S.%f')[:-3]}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(**kw) -> None:
    st = load_state()
    st.update(kw)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def sleep_until(target: datetime, label: str = "") -> None:
    """Sleep until target, showing a live countdown on screen."""
    last_log = 0.0
    while True:
        remain = (target - datetime.now(TPE)).total_seconds()
        if remain <= 0:
            clear_status()
            return
        mm, ss = int(remain) // 60, int(remain) % 60
        if _IS_TTY:
            status(f"    等待 {label} … 剩餘 {mm:02d}:{ss:02d}   現在 "
                   f"{datetime.now(TPE).strftime('%H:%M:%S')}")
            time.sleep(min(remain, 1.0))
        else:
            if last_log == 0 or time.time() - last_log >= 30:
                log(f"    等待 {label} … 剩餘 {mm:02d}:{ss:02d}")
                last_log = time.time()
            time.sleep(min(remain, 1.0))


# ------------------------------------------------------- phase B: login ----
def phase_b_login(deadline: datetime | None = None) -> dict:
    """Fully automated login via API. Retries until deadline."""
    log("=== [B] 全自動登入 (UserLogin API) ===")
    attempt = 0
    while True:
        attempt += 1
        try:
            info = auth.api_login()
        except FileNotFoundError as e:
            log(f"[B] {e}")
            return {"ok": False, "reason": "no_credentials"}
        except Exception as e:
            log(f"[B] attempt {attempt} 失敗: {e}")
            info = {"ok": False}
        if info.get("ok"):
            auth.save_token(info)
            st = auth.token_status({"uid": info["uid"], "token": info["token"]}, dt=DT_API)
            log(f"[B] 登入成功 uid={info['uid']} token_len={len(info['token'])} "
                f"伺服器驗證={st.get('valid')}")

            # Clock check belongs here: if the PC clock is badly off you still have
            # ~15 minutes to fix it before the gate opens.
            clk = auth.measure_clock_drift()
            if clk["drift_ms"] is None:
                log("[B] [!] 無法量測時鐘偏差 (19:50 開頁後會再量一次)")
            else:
                ahead_ms = -clk["drift_ms"]
                log(f"[B] 時鐘檢查: 本地比伺服器 {'快' if ahead_ms > 0 else '慢'} "
                    f"{abs(ahead_ms)/1000:.3f}s (樣本 {clk['samples']}, rtt {clk['rtt_ms']}ms)")
                if abs(ahead_ms) > 2000:
                    log("[B] [警告] 偏差超過 2 秒 — 請開啟 Windows「自動設定時間」並按「立即同步」，"
                        "或確認時區為 (UTC+08:00) 台北")
                else:
                    log("[B] [OK] 時鐘偏差在容許範圍，發射時會自動補償")

            save_state(token_ok=True, token_at=datetime.now(TPE).isoformat(),
                       uid=info["uid"], clock=clk)
            return {"ok": True, "uid": info["uid"], "clock": clk}
        log(f"[B] 登入未成功: {info.get('msg')} -> 30 秒後重試")
        if deadline and datetime.now(TPE) >= deadline:
            return {"ok": False, "reason": "login_failed"}
        time.sleep(30)


# ----------------------------------------------------- phase A: browser ----
def launch_browser(p):
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE), channel="chrome", headless=False,
        viewport={"width": 560, "height": 980}, args=["--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page


def goto_target(page) -> None:
    page.goto(f"{BASE}RouteBook.html?dt={DT_URL}", wait_until="domcontentloaded")


def ensure_token_in_page(page, verbose: bool = False) -> dict:
    """Make the page's localStorage hold a valid token. Returns {valid, injected}."""
    # 1) already logged in?
    v = page.evaluate(TOKEN_CHECK_JS, DT_API)
    if v.get("valid"):
        if verbose:
            log(f"[A] 頁面既有 token 有效 (菜單長度 {v.get('htm_len')} 字元)")
        return {"valid": True, "injected": False, "htm_len": v.get("htm_len")}
    # 2) inject stored token from API login
    store = auth.load_token()
    if store and store.get("token"):
        if verbose:
            log("[A] 頁面 token 無效 → 注入 19:45 取得的新 token 並重新載入")
        page.evaluate(INJECT_JS, [store["uid"], store["token"],
                                  store.get("place"), store.get("dl")])
        goto_target(page)
        page.wait_for_timeout(1200)
        v = page.evaluate(TOKEN_CHECK_JS, DT_API)
        if v.get("valid"):
            if verbose:
                log(f"[A] 注入成功 (菜單長度 {v.get('htm_len')} 字元)")
            return {"valid": True, "injected": True, "htm_len": v.get("htm_len")}
    return {"valid": False, "injected": False}


def phase_a_browser(page, wait_sec: int = 540) -> dict:
    log("=== [A] 開瀏覽器檢查 token ===")
    goto_target(page)
    page.wait_for_timeout(1500)
    res = ensure_token_in_page(page, verbose=True)
    log(f"[A] token 狀態: valid={res['valid']} injected={res.get('injected')}")

    if not res["valid"]:
        log(f"[A] !! token 失效 -> 請在剛開啟的 Chrome 視窗登入 (等待最多 {wait_sec}s) ...")
        console("")
        console("  " + "-" * 56)
        console("   需要你操作: 請在剛開啟的 Chrome 視窗輸入 iService 帳號密碼")
        console("   登入後程式會自動接手, 不需要關閉視窗或重開本程式")
        console("  " + "-" * 56)
        hud(page, "#b00020", "需要登入 iService — 請在這個視窗輸入帳號密碼登入 (腳本會自動接手)")
        deadline = time.time() + wait_sec
        while time.time() < deadline:
            page.wait_for_timeout(2000)
            left = int(deadline - time.time())
            if _IS_TTY:
                status(f"    等待登入 … 剩餘 {left//60:02d}:{left%60:02d}")
            if "login.html" in page.url:
                continue
            v = page.evaluate(TOKEN_CHECK_JS, DT_API)
            if v.get("valid"):
                res = {"valid": True, "injected": False}
                clear_status()
                log("[A] 偵測到登入成功!")
                break
            if "RouteBook" not in page.url:
                goto_target(page)
        else:
            clear_status()
            log("[A] 等待登入逾時")
            hud(page, "#7a0000", "仍未登入 — 20:00 前請手動登入, 否則無法發射")
            return {"valid": False, "reason": "login_timeout"}
        clear_status()

    if "RouteBook" not in page.url:
        goto_target(page)
        page.wait_for_timeout(1500)
    return res


def hud(page, bg: str, text: str) -> None:
    try:
        page.evaluate(HUD_JS, {"bg": bg, "html": text})
    except Exception:
        pass


def measure_clock() -> dict:
    """Authoritative clock offset, measured in the Python process (the one that
    schedules the burst). Chrome and Python share the same system clock (verified
    within 2ms), and the Python estimator filters out slow/queued samples."""
    c = auth.measure_clock_drift()
    if c.get("drift_ms") is None:
        return {"drift_ms": 0, "samples": 0, "rtt": 0, "ok": False}
    ahead = -c["drift_ms"] / 1000.0
    log(f"[時鐘] 本地比伺服器 {'快' if ahead > 0 else '慢'} {abs(ahead):.3f}s "
        f"(有效樣本 {c['samples']}, rtt {c['rtt_ms']}ms, 樣本離散 {c['spread_ms']}ms)")
    return {"drift_ms": c["drift_ms"], "samples": c["samples"],
            "rtt": c["rtt_ms"], "spread": c["spread_ms"], "ok": True}


def verify_target(page) -> dict | None:
    info = page.evaluate(FIND_BTN_JS, SHOP)
    if not info.get("found_btn"):
        log(f"[!] 找不到目標按鈕: {info}")
        return None
    log(f"[OK] 目標按鈕: rid={info['rid']} cls={info['cls']} disabled={info['disabled']} "
        f"(哨兵 {RID_SENTINEL} {'一致' if str(info['rid']) == str(RID_SENTINEL) else '不同'})")
    return info


def main() -> int:
    mode = "live"
    if "--check-now" in sys.argv:
        mode = "check"
    elif "--dry-run" in sys.argv:
        mode = "dry"

    result = {"mode": mode, "started_at": datetime.now(TPE).isoformat(),
              "target": f"{SHOP} {SLOT} @ {DT_API}", "shop": SHOP, "slot": SLOT}
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now(TPE)
    rule()
    console("   iService 訂餐自動發射器")
    rule()
    console(f"   目標     : {SHOP}  {SLOT}")
    console(f"   訂餐日   : {DT_API}")
    console(f"   rid      : {RID_SENTINEL} (哨兵值, 發射前會再驗一次)")
    console(f"   模式     : {MODE_LABEL.get(mode, mode)}")
    console(f"   現在時間 : {now.strftime('%Y-%m-%d %H:%M:%S')} (UTC+8)")
    console(f"   執行目錄 : {HERE}")
    if mode == "live":
        console("   預定流程 : 19:45 自動登入 → 19:50 開瀏覽器 → 19:59:59 連續點擊 15 次")
    console("   螢幕下方若有持續更新的倒數, 代表程式正在正常等待")
    rule()

    if mode == "live" and now < DAY.replace(hour=19, minute=35):
        console("")
        console("   [注意] 現在離 19:45 還很久, 程式會掛著等待 (這是正常的)。")
        console("          若只想確認設定是否正常, 請關掉本視窗並執行:")
        console("              run_shooter.cmd --check-now")
        console("          8 秒後自動繼續 (或按 Ctrl+C 中止) ...")
        try:
            time.sleep(8)
        except KeyboardInterrupt:
            console("")
            console("   已取消。")
            return 0
        console("")

    log(f"##### 啟動 mode={mode} #####")
    if not acquire_lock():
        return 9
    try:
        return _run(mode, result)
    finally:
        release_lock()


def _run(mode: str, result: dict) -> int:

    # ---------- B ----------
    if mode == "check":
        b = phase_b_login(deadline=datetime.now(TPE) + timedelta(seconds=1))
    else:
        sleep_until(T_B_LOGIN, "19:45 全自動登入")
        b = phase_b_login(deadline=T_A_BROWSER)
    result["phase_b"] = b

    # ---------- A ----------
    if mode not in ("check",) :
        sleep_until(T_A_BROWSER, "19:50 開瀏覽器")
    with sync_playwright() as p:
        ctx, page = launch_browser(p)
        captured = {"dialogs": [], "api": []}

        def on_dialog(d):
            captured["dialogs"].append(d.message)
            log(f"    [dialog] {d.message!r}")
            try:
                d.dismiss()
            except Exception:
                pass

        def on_response(r):
            if "doRouteBook" in r.url and r.request.method == "POST":
                try:
                    body = r.json()
                    arr = json.loads(body["d"]) if isinstance(body.get("d"), str) else body.get("d")
                    if isinstance(arr, list) and arr:
                        captured["api"].append(arr[0].get("msg"))
                except Exception:
                    pass

        page.on("dialog", on_dialog)
        page.on("response", on_response)

        a = phase_a_browser(page, wait_sec=180 if mode == "check" else 540)
        result["phase_a"] = a
        if not a.get("valid"):
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 3

        btn = verify_target(page)
        result["button_pre"] = btn
        if not btn:
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 4

        drift = measure_clock()
        result["clock"] = drift
        if not drift.get("ok"):
            log("[時鐘] [!] 量測失敗 → 以 0 偏差處理（提前 1 秒的設計可吸收此誤差）")
        try:
            js_d = page.evaluate(DRIFT_JS)
            log(f"[時鐘] 瀏覽器內對照: 本地比伺服器 {-js_d['drift_ms']/1000:+.3f}s"
                f" (僅參考; 排程以 Python 量測為準)")
        except Exception:
            pass
        b_clk = (result.get("phase_b") or {}).get("clock") or {}
        if b_clk.get("drift_ms") is not None:
            delta = abs(b_clk["drift_ms"] - drift["drift_ms"]) / 1000
            log(f"[時鐘] 19:45 量測 {-b_clk['drift_ms']/1000:+.3f}s → 現在 {-drift['drift_ms']/1000:+.3f}s "
                + ("(一致)" if delta < 1.0 else f"(差 {delta:.2f}s, 以現在為準)"))

        if mode == "check":
            para = page.evaluate(BTN_PARA_JS, SHOP)
            result["fire_para_preview"] = para
            log(f"[演練] 將發送的請求: tp=2, para={para['para'] if para else None}")
            # prove the same-origin tp:2 channel works, using a bogus rid (cannot book anything)
            rpc = page.evaluate(FIRE_FETCH_JS, "<dt>2026/11/20</dt><rid>99999999</rid>")
            log(f"[演練] tp:2 通道測試 (假 rid): msg={(rpc or {}).get('msg')!r}")
            result["rpc_probe"] = (rpc or {}).get("msg")
            hud(page, "#1b5e20", f"就緒 — rid={btn['rid']} | 這是演練, 不會點擊")
            console("")
            rule()
            console("   演練結果 (未點擊任何東西)")
            rule()
            console(f"   登入        : {'成功' if (result.get('phase_b') or {}).get('ok') else '未成功 (見上方)'}")
            clk = result.get("clock") or {}
            if clk.get("drift_ms") is not None:
                console(f"   時鐘偏差    : 本地比伺服器 {-clk['drift_ms']/1000:+.3f}s")
            console(f"   頁面        : 已載入 {DT_API}")
            console(f"   目標按鈕    : {SHOP} {SLOT}  rid={btn['rid']}")
            console(f"   將送出的請求: tp=2 para={para['para'] if para else '(取不到)'}")
            console(f"   tp:2 通道   : {(rpc or {}).get('msg')!r} (用假 rid 測試, 不可能訂到東西)")
            rule()
            console("   若要正式發射, 請在 19:40 雙擊 run_shooter.cmd (不帶參數)")
            rule()
            result["outcome"] = "CHECK_OK"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        # ---------- 倒數 / 心跳 ----------
        def heartbeat() -> bool:
            v = page.evaluate(TOKEN_CHECK_JS, DT_API)
            if v.get("valid"):
                return True
            log("[!] token 失效 -> 嘗試自動重新登入+注入")
            try:
                info = auth.api_login()
                if info.get("ok"):
                    auth.save_token(info)
                    page.evaluate(INJECT_JS, [info["uid"], info["token"],
                                              info.get("place"), info.get("dl")])
                    goto_target(page)
                    page.wait_for_timeout(1200)
                    if page.evaluate(TOKEN_CHECK_JS, DT_API).get("valid"):
                        log("[!] 已自動恢復")
                        return True
            except Exception as e:
                log(f"[!] 自動重登失敗: {e}")
            hud(page, "#b00020", "🔴 Token 失效 — 請立刻在這個視窗重新登入!")
            return False

        console("")
        rule("-")
        console(f"   已就緒。發射時刻 20:00:00 (伺服器時間, 已對時補償)")
        console(f"   目標: {SHOP} {SLOT}   rid={btn['rid']}")
        console("   畫面下方會持續更新倒數；每 60 秒自動檢查一次 token")
        rule("-")

        rid_live = str(btn["rid"])
        last_hb = 0.0
        tok_ok = True
        last_min = -1
        while True:
            now = datetime.now(TPE)
            remain = (T_FIRE - now).total_seconds()
            left = int(max(remain, 0))
            mm, ss = left // 60, left % 60
            if remain <= (5 if mode == "dry" else 20.0):
                break
            if _IS_TTY:
                status(f"   倒數 {mm:02d}:{ss:02d}   rid={rid_live}   "
                       f"token={'正常' if tok_ok else '需重新登入'}   "
                       f"現在 {now.strftime('%H:%M:%S')}")
            elif left % 60 == 0 and left != last_min:
                last_min = left
                log(f"[倒數] 剩餘 {mm:02d}:{ss:02d}  rid={rid_live}  "
                    f"token={'正常' if tok_ok else '需重新登入'}")
            hud(page, "#0b3d91",
                f"Route 66限量隱藏版餐盒 12:00 | rid={rid_live} | 倒數 {mm:02d}:{ss:02d}")
            if time.time() - last_hb >= 60:
                tok_ok = heartbeat()
                last_hb = time.time()
                if remain <= 300:
                    log(f"[心跳] token {'正常' if tok_ok else '失效'} , 剩餘 {mm:02d}:{ss:02d}")
            time.sleep(1.0)
        clear_status()
        console("")

        if mode == "dry":
            hud(page, "#1b5e20", "DRY-RUN: 停在發射前, 未點擊")
            log("===== DRY-RUN 結束 (未點擊) =====")
            console("")
            rule()
            console("   試跑完成: 全程走到發射前, 未送出任何點擊")
            console(f"   目標 {SHOP} {SLOT} rid={btn['rid']}")
            rule()
            result["outcome"] = "DRY_RUN"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 0

        # ---------- 最終檢查 ----------
        if datetime.now(TPE) < T_FINAL:
            sleep_until(T_FINAL, "19:59:15 最終檢查")
        if not heartbeat():
            log("[X] 最終檢查: token 無效, 放棄發射 (若強行點擊只會失敗)")
            hud(page, "#7a0000", "🔴 Token 無效, 未發射")
            result["outcome"] = "NO_TOKEN"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 5
        btn = verify_target(page) or btn
        result["button_live"] = btn

        # Re-measure the clock right before firing: network conditions and Date
        # granularity make a measurement from 10 minutes ago unsafe.
        try:
            drift_fresh = measure_clock()
        except Exception:
            drift_fresh = {}
        if drift_fresh.get("ok"):
            f_ahead = -drift_fresh["drift_ms"]
            log(f"[時鐘] 發射前重測: 本地比伺服器 {'快' if f_ahead > 0 else '慢'} "
                f"{abs(f_ahead)/1000:.3f}s")
            result["clock_live"] = drift_fresh
            drift = drift_fresh

        # local fire time, corrected for server drift
        fire_local = T_FIRE - timedelta(milliseconds=drift["drift_ms"] + LEAD_MS)
        log(f"[發射準備] 目標本地時刻 {fire_local.strftime('%H:%M:%S.%f')[:-3]} "
            f"(提前 {LEAD_MS}ms 起跑, 連擊 {BURST_N} 次 × {BURST_INTERVAL_MS}ms)")
        while (fire_local - datetime.now(TPE)).total_seconds() > 1.0:
            time.sleep(0.05)
        while (fire_local - datetime.now(TPE)).total_seconds() > 0.02:
            time.sleep(0.002)

        # ---------- FIRE ----------
        console("")
        rule()
        console("   >>> 發射 <<<")
        rule()
        para = page.evaluate(BTN_PARA_JS, SHOP)
        result["fire_para"] = para
        if not para:
            log("[X] 取不到按鈕的 (rid, dt) → 放棄發射")
            result["outcome"] = "NO_PARA"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return 6
        log(f"[發射] 目標確認 rid={para['rid']} dt={para['dt']}")
        log(f"[發射] 連續點擊 {BURST_N} 次 × {BURST_INTERVAL_MS}ms "
            f"(總長 {BURST_N * BURST_INTERVAL_MS / 1000:.1f}s, 全程不等回應)")
        hud(page, "#ff6f00", f"🔫 連續點擊中… rid={para['rid']}")

        # All 15 shots are queued on one absolute time base inside the page and
        # run concurrently; each carries a sequence number so every reply can be
        # matched back to its shot regardless of the order replies arrive in.
        t0 = time.time()
        page.evaluate(FIRE_BURST_JS, {
            "para": para["para"], "n": BURST_N,
            "interval": BURST_INTERVAL_MS, "timeout": 6000})
        page.wait_for_timeout(400)          # let the very last replies land
        burst = page.evaluate("() => window.__shooterBurst || {results: []}")
        results = sorted(burst.get("results") or [], key=lambda r: r.get("seq", 0))
        arrival = burst.get("arrival") or []
        issued = burst.get("issued", 0)

        msgs = [r.get("msg", "") for r in results]
        if any("訂餐成功" in m for m in msgs):
            outcome = "SUCCESS"
        elif msgs and all(any(k in m for k in NOT_OPEN_MARKERS) for m in msgs):
            outcome = "NEVER_OPENED"
        elif any("已過" in m for m in msgs):
            outcome = "TOO_LATE"
        elif any(k in m for m in msgs for k in ("額滿", "售完", "已滿")):
            outcome = "SOLD_OUT"
        elif not msgs:
            outcome = "NO_CONFIRMATION"
        else:
            outcome = "REJECTED"

        result["burst"] = {
            "issued": issued, "replied": len(results),
            "interval_ms": BURST_INTERVAL_MS,
            "span_ms": results[-1]["done_ms"] if results else None,
            "arrival_order": arrival,
        }
        result["fire_attempts"] = [
            {"seq": r["seq"], "fired_ms": r["fired_ms"],
             "done_ms": r["done_ms"], "msg": r["msg"]} for r in results]
        for r in results:
            log(f"[發射] #{r['seq']:02d}  發送 t+{r['fired_ms']:>5}ms  "
                f"回應 t+{r['done_ms']:>5}ms  {r['msg']!r}")
        if len(results) > 1:
            log(f"[發射] 回應到達順序 (依編號): {arrival}")

        result["outcome"] = outcome
        result["elapsed_s"] = round(time.time() - t0, 3)
        result["dialogs"] = captured["dialogs"]
        result["api"] = captured["api"]
        hud(page, "#1b5e20" if outcome == "SUCCESS" else "#b00020",
            f"{'訂餐成功!' if outcome == 'SUCCESS' else outcome} — {SHOP} {SLOT} {DT_API}")

        # ---------- summary ----------
        LABELS = {
            "SUCCESS": "訂餐成功 (伺服器已確認)",
            "NEVER_OPENED": "15 次都在開放前 (伺服器一直回『尚未開放』)",
            "TOO_LATE": "已過訂餐截止時間",
            "SOLD_OUT": "額滿 / 售完",
            "REJECTED": "伺服器拒絕 (原因見上方各次回應)",
            "NO_CONFIRMATION": "有送出但沒收到任何回應",
            "NO_TOKEN": "token 無效, 未發射",
            "NO_PARA": "取不到按鈕參數, 未發射",
        }
        hit = next((r for r in results if "訂餐成功" in (r.get("msg") or "")), None)

        console("")
        rule()
        console(f"   結果     : {LABELS.get(outcome, outcome)}")
        console(f"   目標     : {SHOP}  {SLOT}   {DT_API}")
        console(f"   送出次數 : {issued} / {BURST_N}   回應次數: {len(results)}")
        if results:
            console(f"   首發     : #{results[0]['seq']:02d} 發送 t+{results[0]['fired_ms']}ms   "
                    f"末發: #{results[-1]['seq']:02d} 發送 t+{results[-1]['fired_ms']}ms")
            console(f"   回應順序 : {arrival[:8]}{' …' if len(arrival) > 8 else ''} (依編號對應)")
        if hit:
            console(f"   命中     : 第 {hit['seq']} 發  "
                    f"(發送 t+{hit['fired_ms']}ms, 回應 t+{hit['done_ms']}ms)")
        console(f"   耗時     : {result['elapsed_s']} 秒")
        console(f"   紀錄檔   : {LOG_FILE}")
        console(f"   結果檔   : {RESULT_FILE}")
        rule()
        console("   Chrome 視窗會保留 4 秒後自動關閉; 本視窗按任意鍵結束。" if outcome
                else "")
        rule()
        page.wait_for_timeout(4000)
        ctx.close()

    RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.get("outcome") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())

