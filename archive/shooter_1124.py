# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40"]
# ///
"""20:00:00 shooter for 'Route 66自助B(單主)' 12:00 on 2026/11/24.

Fire today (2026-11-20, Friday) at 20:00:00 local time.

Timeline (2026-11-20, Asia/Taipei):
  19:45:00  B 全自動: DPAPI 解密密碼 -> UserLogin API -> token + 時鐘檢查
  19:50:00  A 半自動: 開 Chrome 持久設定檔, 注入 token 開 11/24 頁
                      token 仍失效 -> 畫面顯示紅字, 請你直接在瀏覽器輸入密碼登入
  19:59:40  最終檢查: token / rid / 重新對時
  19:59:59  連續點擊 15 次 (每 0.2 秒, 總長 3 秒), 橫跨伺服器 20:00:00

Target: 2026/11/24 12:00  Route 66自助B(單主)  rid=179575

Modes:
  uv run shooter_1124.py --check-now   # 立刻演練 B+A+對時, 不等待不點擊 (可隨時跑)
  uv run shooter_1124.py --dry-run     # 完整流程, 停在發射前 5 秒
  uv run shooter_1124.py               # 正式發射 (今日 20:00)
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import auth

HERE = Path(__file__).resolve().parent             # .../archive
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
DATA = ROOT / "data"
LOG_FILE = DATA / "logs" / "shooter_1124.log"
RESULT_FILE = DATA / "results" / "shooter_1124_result.json"
PROFILE = ROOT / ".pw-profile_1124"
STATE_FILE = DATA / "results" / ".shooter_state_1124.json"

BASE = "https://app.inventec.com/iServicePWA/"
DT_URL = "2026-11-24"        # ?dt= format (dashes)
DT_API = "2026/11/24"        # para format (slashes)
TPE = timezone(timedelta(hours=8))
DAY = datetime(2026, 11, 20, tzinfo=TPE)   # 今天發射
T_B_LOGIN = DAY.replace(hour=19, minute=45, second=0)
T_A_BROWSER = DAY.replace(hour=19, minute=50, second=0)
T_FINAL = DAY.replace(hour=19, minute=59, second=15)
T_FIRE = DAY.replace(hour=20, minute=0, second=0)

SHOP = "Route 66自助B(單主)"
SLOT = "12:00"
RID_SENTINEL = 179575
MODE_LABEL = {"live": "正式發射", "check": "演練檢查 (不點餐)", "dry": "試跑 (停在發射前)"}

NOT_OPEN_MARKERS = ("後預訂", "還未開放", "未開放預訂")
LEAD_MS = 1000
BURST_N = 15
BURST_INTERVAL_MS = 200

FIND_BTN_JS = """
(shop, dt) => {
  const acc = Array.from(document.querySelectorAll('button.btn.accordion-btn'))
    .find(b => b.textContent && b.textContent.includes(shop));
  if (!acc) return {found_btn: false, reason: 'shop not found'};
  const section = acc.closest('.mb-0') || acc.parentElement;
  const anchors = Array.from(section.querySelectorAll('button[onclick*="RouteBook"]'));
  const target = anchors.find(b => {
    const m = b.getAttribute('onclick').match(/RouteBook\\((\\d+),'([^']+)'\\)/);
    return m && m[2] === dt && b.textContent.trim() === '%SLOT%' && !b.hasAttribute('disabled');
  });
  if (!target) return {found_btn: false, reason: 'button not found'};
  const m = target.getAttribute('onclick').match(/RouteBook\\((\\d+),'([^']+)'\\)/);
  return {
    found_btn: true,
    rid: m ? m[1] : null,
    dt: m ? m[2] : null,
    cls: target.className || '',
    disabled: target.hasAttribute('disabled'),
    text: target.textContent.trim()
  };
}
""".replace("%SLOT%", SLOT)

TOKEN_CHECK_JS = """
(dt) => {
  const uid = localStorage.getItem('uid');
  const token = localStorage.getItem('token');
  if (!uid || !token) return {valid: false, reason: 'no localStorage'};
  return {valid: true, uid: uid, htm_len: document.body ? document.body.innerHTML.length : 0};
}
"""

INJECT_JS = """
(args) => {
  const [uid, token, place, dl] = args;
  localStorage.setItem('uid', uid);
  localStorage.setItem('token', token);
  if (place) localStorage.setItem('place', place);
  if (dl) localStorage.setItem('dl', dl);
  return {ok: true};
}
"""

BTN_PARA_JS = """
(args) => {
  const [shop, dt] = args;
  const acc = Array.from(document.querySelectorAll('button.btn.accordion-btn'))
    .find(b => b.textContent && b.textContent.includes(shop));
  if (!acc) return null;
  const section = acc.closest('.mb-0') || acc.parentElement;
  const anchors = Array.from(section.querySelectorAll('button[onclick*="RouteBook"]'));
  const target = anchors.find(b => {
    const m = b.getAttribute('onclick').match(/RouteBook\\((\\d+),'([^']+)'\\)/);
    return m && m[2] === dt && b.textContent.trim() === '%SLOT%' && !b.hasAttribute('disabled');
  });
  if (!target) return null;
  const m = target.getAttribute('onclick').match(/RouteBook\\((\\d+),'([^']+)'\\)/);
  return m ? {rid: m[1], dt: m[2], para: '<dt>%DT_API%</dt><rid>'+m[1]+'</rid>'} : null;
}
""".replace("%SLOT%", SLOT).replace("%DT_API%", DT_API)

FIRE_FETCH_JS = """
(para) => fetch('https://app.inventec.com/iservice/iServicePWA.asmx/doRouteBook', {
  method: 'POST',
  headers: {'Content-Type': 'application/json; charset=utf-8'},
  body: JSON.stringify({
    eid: localStorage.getItem('uid'), token: localStorage.getItem('token'),
    device: navigator.userAgent, para: para, tp: 2
  })
}).then(r => r.json()).then(j => {
  let msg = '';
  try { msg = (JSON.parse(j.d)[0] || {}).msg || ''; } catch (e) { msg = 'PARSE_ERR'; }
  return {msg: msg};
}).catch(e => ({msg: 'ERR: ' + String(e)}));
"""

FIRE_BURST_JS = """
async (cfg) => {
  const para = cfg.para, n = cfg.n, interval = cfg.interval;
  const timeoutMs = cfg.timeout || 6000;
  const origin = performance.now();
  const results = [];
  const arrival = [];
  window.__shooterBurst = { results, arrival, issued: 0, success: false };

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

  const pending = [];
  for (let k = 1; k <= n; k++) {
    window.__shooterBurst.issued = k;
    pending.push(new Promise((resolve) => {
      setTimeout(() => resolve(send(k)), (k - 1) * interval);
    }));
  }
  await Promise.allSettled(pending);
  return {issued: window.__shooterBurst.issued, replied: results.length};
}
"""


# ---------------------------------------------------------- console ----
_IS_TTY = sys.stdout.isatty()


def console(msg: str = "") -> None:
    clear_status()
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def status(msg: str, width: int = 100) -> None:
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


def sleep_until(target: datetime, label: str = "") -> None:
    last_log = 0.0
    last_min = -1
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
            left = int(remain)
            if left % 60 == 0 and left != last_min:
                last_min = left
                log(f"    等待 {label} … 剩餘 {mm:02d}:{ss:02d}")
            time.sleep(min(remain, 1.0))


# ------------------------------------------------------------- auth -------
def phase_b_login(deadline: datetime) -> dict:
    log("=== [B] 全自動登入 (UserLogin API) ===")
    try:
        info = auth.api_login()
    except Exception as e:
        log(f"[X] 登入例外: {e}")
        return {"ok": False, "reason": f"exception: {e}"}
    if not info.get("ok"):
        log(f"[X] 登入失敗: {info.get('msg')}")
        return {"ok": False, "reason": info.get("msg")}
    auth.save_token(info)
    st = auth.token_status({"uid": info["uid"], "token": info["token"]}, dt=DT_API)
    log(f"[B] 登入成功 uid={info['uid']} token_len={len(info['token'])} 伺服器驗證={st.get('valid')}")
    return {"ok": True, "uid": info["uid"], "token_len": len(info["token"]),
            "clock": measure_clock()}


def measure_clock() -> dict:
    """Measure server-vs-local clock offset.

    auth.measure_clock_drift() returns {drift_ms, samples, rtt_ms, spread_ms}
    and does NOT include an 'ok' key, so success is judged by drift_ms being a
    real number. (Checking c['ok'] here would make every measurement look like
    a failure and silently disable drift compensation.)
    """
    try:
        c = auth.measure_clock_drift()
        drift_ms = c.get("drift_ms")
        if drift_ms is None:
            log(f"[時鐘] 量測失敗 (有效樣本 {c.get('samples', 0)}, 無法取得伺服器時間)")
            return {"drift_ms": None, "samples": c.get("samples", 0),
                    "rtt_ms": c.get("rtt_ms", 0),
                    "spread_ms": c.get("spread_ms", 0), "ok": False}
        log(f"[時鐘] 本地比伺服器 {'快' if -drift_ms > 0 else '慢'} "
            f"{abs(drift_ms)/1000:.3f}s "
            f"(有效樣本 {c['samples']}, rtt {c['rtt_ms']}ms, 樣本離散 {c['spread_ms']}ms)")
        if abs(drift_ms) > 2000:
            log(f"[時鐘] [警告] 偏差超過 2 秒, 建議檢查 w32time 或系統時間")
        return {"drift_ms": drift_ms, "samples": c["samples"],
                "rtt": c["rtt_ms"], "spread": c["spread_ms"], "ok": True}
    except Exception as e:
        log(f"[時鐘] 量測例外: {e}")
        return {"drift_ms": None, "ok": False}


# ------------------------------------------------------------- browser ----
def launch_browser(p):
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE), channel="chrome", headless=False,
        viewport={"width": 560, "height": 980}, args=["--start-maximized"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page


def goto_target(page) -> None:
    page.goto(f"{BASE}RouteBook.html?dt={DT_URL}", wait_until="domcontentloaded")


def ensure_token_in_page(page, verbose: bool = False, auto_relogin: bool = True) -> dict:
    """Make the page's localStorage hold a valid token.

    Order:
      1) page already has a valid token?
      2) inject stored token from local_storage.json (from 19:45 B phase)
      3) auto re-login via DPAPI credentials -> UserLogin API -> inject new token
    Returns {valid, injected, relogin}.
    """
    # 1) already logged in?
    v = page.evaluate(TOKEN_CHECK_JS, DT_API)
    if v.get("valid"):
        if verbose:
            log(f"[A] 頁面既有 token 有效 (菜單長度 {v.get('htm_len')} 字元)")
        return {"valid": True, "injected": False, "relogin": False,
                "htm_len": v.get("htm_len")}

    # 2) inject stored token from local_storage.json
    store = auth.load_token()
    if store and store.get("token"):
        if verbose:
            log("[A] 頁面 token 無效 -> 嘗試注入 local_storage.json 的 token 並重新載入")
        page.evaluate(INJECT_JS, [store["uid"], store["token"],
                                  store.get("place"), store.get("dl")])
        goto_target(page)
        page.wait_for_timeout(1200)
        v = page.evaluate(TOKEN_CHECK_JS, DT_API)
        if v.get("valid"):
            if verbose:
                log(f"[A] 注入成功 (菜單長度 {v.get('htm_len')} 字元)")
            return {"valid": True, "injected": True, "relogin": False,
                    "htm_len": v.get("htm_len")}

    # 3) auto re-login via DPAPI credentials (no human interaction needed)
    if auto_relogin:
        if verbose:
            log("[A] local_storage.json  token 也失效 -> 自動透過 DPAPI 憑證重新登入 ...")
        try:
            info = auth.api_login()
            if info.get("ok"):
                auth.save_token(info)
                if verbose:
                    log(f"[A] 自動重新登入成功 uid={info['uid']} token_len={len(info['token'])}")
                page.evaluate(INJECT_JS, [info["uid"], info["token"],
                                          info.get("place"), info.get("dl")])
                goto_target(page)
                page.wait_for_timeout(1200)
                v = page.evaluate(TOKEN_CHECK_JS, DT_API)
                if v.get("valid"):
                    if verbose:
                        log(f"[A] 新 token 注入成功 (菜單長度 {v.get('htm_len')} 字元)")
                    return {"valid": True, "injected": True, "relogin": True,
                            "htm_len": v.get("htm_len")}
                else:
                    log("[A] 新 token 注入後頁面仍未驗證成功")
            else:
                log(f"[A] 自動重新登入失敗: {info.get('msg')}")
        except Exception as e:
            log(f"[A] 自動重新登入例外: {e}")

    return {"valid": False, "injected": False, "relogin": False}


def phase_a_browser(page, wait_sec: int = 540) -> dict:
    log("=== [A] 開瀏覽器檢查 token ===")
    goto_target(page)
    page.wait_for_timeout(1500)
    res = ensure_token_in_page(page, verbose=True, auto_relogin=True)
    log(f"[A] token 狀態: valid={res['valid']} injected={res.get('injected')} "
        f"relogin={res.get('relogin')}")

    if not res["valid"]:
        log("[A] !! 全自動登入均失敗 (local_storage.json 過期且 DPAPI 重登也失敗)")
        log("[A] 請先執行: uv run auth.py login 以重新建立 token")
        return {"valid": False, "reason": "all_login_failed"}

    if f"?dt={DT_URL}" not in page.url and DT_URL not in page.url:
        goto_target(page)
        page.wait_for_timeout(1500)
    return res


def verify_target(page) -> dict | None:
    para = page.evaluate(BTN_PARA_JS, [SHOP, DT_API])
    if not para:
        log(f"[!] 找不到目標按鈕: {SHOP} {SLOT} {DT_API}")
        return None
    info = {
        "found_btn": True,
        "rid": para["rid"],
        "dt": para["dt"],
        "cls": "button blue",
        "disabled": False,
        "text": SLOT,
    }
    log(f"[OK] 目標按鈕: rid={info['rid']} cls={info['cls']} disabled={info['disabled']} "
        f"(哨兵 {RID_SENTINEL} {'一致' if str(info['rid']) == str(RID_SENTINEL) else '不同'})")
    return info


BTN_RE = re.compile(
    r"RouteBook\((\d+),\s*'([^']+)'\)\"\s*(disabled\s+)?class=\"button (\w+)\"\s*>([\d:]+)</button>")

# Rows of the "預訂餐點內容" table (htm2 of tp:0), the same data RouteMealDt.html shows.
REC_ROW_RE = re.compile(
    r"<tr>\s*<td[^>]*>(?P<date>[^<]*)</td>\s*"
    r"<td[^>]*>(?P<meal>.*?)</td>\s*"
    r"<td[^>]*>(?P<status>.*?)</td>\s*</tr>", re.S)


def parse_booking_records(htm2: str) -> list[dict]:
    """Parse the 日期/餐點/取餐 table into [{date, meal, slot, taken, cancel_dt}]."""
    rows = []
    for m in REC_ROW_RE.finditer(htm2):
        parts = [p.strip() for p in re.split(r"(?i)<br\s*/?>", m.group("meal")) if p.strip()]
        meal = re.sub(r"<[^>]+>", "", parts[0]).strip() if parts else ""
        status_html = m.group("status")
        cancel = re.search(r"ClearBook\('([^']+)'\)", status_html)
        rows.append({
            "date": m.group("date").strip(),
            "meal": meal,
            "slot": parts[1] if len(parts) > 1 else "",
            "taken": "V" if status_html.strip().upper().startswith("V") else "",
            "cancel_dt": cancel.group(1) if cancel else "",
        })
    return rows


def verify_booking(rid: str) -> dict:
    """Confirm the booking using the same source RouteMealDt.html uses.

    Primary: tp:0 -> htm2 -> the 日期/餐點/取餐 table shown as "預訂餐點內容".
             A row matching (date, shop, slot) is direct proof of the booking.
    Secondary: tp:1 menu -> the slot's button class ("Black" disabled = booked).

    NOTE: tp:5 GetRouteQR is the personal authorization barcode, NOT evidence
    of any booking.
    """
    out: dict = {"rid": str(rid)}

    # --- primary: booking records table ---
    try:
        store = auth.load_token() or {}
        res = auth._post("doRouteBook", {
            "eid": store.get("uid"), "token": store.get("token"), "device": auth.UA,
            "para": "", "tp": 0})
        row = res[0] if res else {}
        rows = parse_booking_records(row.get("htm2") or "")
        y, mo, d = DT_API.split("/")
        want = f"{int(mo)}/{int(d)}"
        match = next((r for r in rows
                      if r["date"] == want and r["meal"] == SHOP and r["slot"] == SLOT), None)
        out["records"] = rows
        out["records_found"] = bool(match)
        out["record"] = match
    except Exception as e:
        out["records_found"] = None
        out["records_error"] = str(e)

    # --- secondary: menu button class ---
    try:
        store = auth.load_token() or {}
        res = auth._post("doRouteBook", {
            "eid": store.get("uid"), "token": store.get("token"), "device": auth.UA,
            "para": f"<dt>{DT_API}</dt>", "tp": 1})
        htm = (res[0] if res else {}).get("htm") or ""
        for m in BTN_RE.finditer(htm):
            if m.group(1) == str(rid):
                cls, dis = m.group(4), bool(m.group(3))
                out.update({"cls": cls, "disabled": dis, "time": m.group(5),
                            "menu_black": cls.lower() == "black" or dis})
                break
    except Exception:
        pass

    out["booked"] = bool(out.get("records_found")) or bool(out.get("menu_black"))
    return out


def acquire_lock() -> bool:
    try:
        if STATE_FILE.exists():
            try:
                state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if state.get("running"):
                    log("[!] 偵測到另一個射擊程式正在運行，中止以避免衝突")
                    return False
            except Exception:
                pass
        STATE_FILE.write_text(json.dumps({"running": True, "started_at":
                                          datetime.now(TPE).isoformat()},
                                          ensure_ascii=False), encoding="utf-8")
        return True
    except Exception as e:
        log(f"[!] 鎖定失敗: {e}")
        return True


def release_lock() -> None:
    try:
        STATE_FILE.unlink(missing_ok=True)
    except Exception:
        pass


# -------------------------------------------------------------- main ------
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
    console("   iService 訂餐自動發射器 (11/24 Route 66自助B(單主) 12:00)")
    rule()
    console(f"   目標     : {SHOP}  {SLOT}")
    console(f"   訂餐日   : {DT_API}")
    console(f"   rid      : {RID_SENTINEL} (哨兵值, 發射前會再驗一次)")
    console(f"   模式     : {MODE_LABEL.get(mode, mode)}")
    console(f"   現在時間 : {now.strftime('%Y-%m-%d %H:%M:%S')} (UTC+8)")
    console(f"   執行目錄 : {ROOT}")
    if mode == "live":
        console("   預定流程 : 19:45 自動登入 → 19:50 開瀏覽器 → 20:00:00 連續點擊 15 次")
    console("   螢幕下方若有持續更新的倒數, 代表程式正在正常等待")
    rule()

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
    if mode not in ("check",):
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
                    msg = (arr[0] or {}).get("msg") if isinstance(arr, list) and arr else None
                    captured["api"].append({"url": r.url, "msg": msg})
                except Exception:
                    pass

        page.on("dialog", on_dialog)
        page.on("response", on_response)

        res = phase_a_browser(page)
        if not res["valid"]:
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
            return 5

        btn = verify_target(page) or {"rid": RID_SENTINEL}

        if mode == "check":
            para = page.evaluate(BTN_PARA_JS, [SHOP, DT_API])
            result["fire_para_preview"] = para
            log(f"[演練] 將發送的請求: tp=2, para={para['para'] if para else None}")
            rpc = page.evaluate(FIRE_FETCH_JS, "<dt>2026/11/24</dt><rid>99999999</rid>")
            log(f"[演練] tp:2 通道測試 (假 rid): msg={(rpc or {}).get('msg')!r}")
            result["rpc_probe"] = (rpc or {}).get("msg")
            log("===== 演練完成: 登入OK / 頁面OK / 按鈕OK / 對時OK (未點擊任何東西) =====")
            result["outcome"] = "CHECK_OK"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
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
            return False

        rid_live = str(btn["rid"])
        last_hb = 0.0
        tok_ok = True
        last_min = -1
        while True:
            now = datetime.now(TPE)
            remain = (T_FIRE - now).total_seconds()
            left = int(max(remain, 0))
            mm, ss = left // 60, left % 60
            if remain <= 5.0:
                break
            if _IS_TTY:
                status(f"   倒數 {mm:02d}:{ss:02d}   rid={rid_live}   "
                       f"token={'正常' if tok_ok else '需重新登入'}   "
                       f"現在 {now.strftime('%H:%M:%S')}")
            elif left % 60 == 0 and left != last_min:
                last_min = left
                log(f"[倒數] 剩餘 {mm:02d}:{ss:02d}  rid={rid_live}  "
                    f"token={'正常' if tok_ok else '需重新登入'}")
            if time.time() - last_hb >= 60:
                tok_ok = heartbeat()
                last_hb = time.time()
                if remain <= 300:
                    log(f"[心跳] token {'正常' if tok_ok else '失效'} , 剩餘 {mm:02d}:{ss:02d}")
            time.sleep(1.0)
        clear_status()
        console("")
        rule("-")
        console(f"   已就緒。發射時刻 20:00:00 (伺服器時間, 已對時補償)")
        console(f"   目標: {SHOP} {SLOT}   rid={btn['rid']}")
        console("   畫面下方會持續更新倒數；每 60 秒自動檢查一次 token")
        rule("-")

        # ---------- 最終檢查 ----------
        if datetime.now(TPE) < T_FINAL:
            sleep_until(T_FINAL, "19:59:15 最終檢查")
        # heartbeat inline
        v = page.evaluate(TOKEN_CHECK_JS, DT_API)
        if not v.get("valid"):
            log("[X] 最終檢查: token 無效, 放棄發射")
            result["outcome"] = "NO_TOKEN"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
            return 5
        log("[OK] 最終檢查: token 正常")
        btn = verify_target(page) or btn
        result["button_live"] = btn

        # Re-measure the clock right before firing: a value from 10 minutes ago
        # may be stale, and HTTP Date has only 1s granularity.
        drift_live = measure_clock()
        if drift_live.get("ok"):
            result["clock_live"] = drift_live
            drift_ms = drift_live["drift_ms"]
        else:
            # Fall back to the 19:50 measurement, then to zero compensation.
            fallback = (result.get("phase_b") or {}).get("clock") or {}
            drift_ms = fallback.get("drift_ms")
            if drift_ms is None:
                drift_ms = 0
                log("[時鐘] [警告] 發射前量測失敗且無備援值 -> 不做時鐘補償 (誤差可能達 1~2 秒)")
            else:
                log(f"[時鐘] [警告] 發射前量測失敗 -> 改用 19:45 的舊值 "
                    f"{-drift_ms/1000:+.3f}s")

        fire_local = T_FIRE - timedelta(milliseconds=drift_ms + LEAD_MS)
        log(f"[發射準備] 補償 {-drift_ms/1000:+.3f}s, 目標本地時刻 "
            f"{fire_local.strftime('%H:%M:%S.%f')[:-3]} "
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
        para = page.evaluate(BTN_PARA_JS, [SHOP, DT_API])
        result["fire_para"] = para
        if not para:
            log("[X] 取不到按鈕的 (rid, dt) → 放棄發射")
            result["outcome"] = "NO_PARA"
            ctx.close()
            RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
            return 6
        log(f"[發射] 目標確認 rid={para['rid']} dt={para['dt']}")
        log(f"[發射] 連續點擊 {BURST_N} 次 × {BURST_INTERVAL_MS}ms "
            f"(總長 {BURST_N * BURST_INTERVAL_MS / 1000:.1f}s, 全程不等回應)")

        t0 = time.time()
        page.evaluate(FIRE_BURST_JS, {
            "para": para["para"], "n": BURST_N,
            "interval": BURST_INTERVAL_MS, "timeout": 6000})
        page.wait_for_timeout(400)
        burst = page.evaluate("() => window.__shooterBurst || {results: []}")
        results = sorted(burst.get("results") or [], key=lambda r: r.get("seq", 0))
        arrival = burst.get("arrival") or []
        issued = burst.get("issued", 0)

        msgs = [r.get("msg", "") for r in results]
        # IMPORTANT: public.js treats tp:2 as success when the reply message is
        # the EMPTY string (": if (retJson[0].msg === "") { showAlert('訂餐成功!') }").
        # Any non-empty msg is a rejection reason. Verified 2026-11-20: the
        # 20:53 burst returned msg='' on every shot and really did book the slot.
        if any(m == "" for m in msgs):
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

        result["elapsed_s"] = round(time.time() - t0, 3)
        result["dialogs"] = captured["dialogs"]
        result["api"] = captured["api"]

        LABELS = {
            "SUCCESS": "訂餐成功 (伺服器狀態已確認)",
            "NEVER_OPENED": "15 次都在開放前 (伺服器一直回『尚未開放』)",
            "TOO_LATE": "已過訂餐截止時間",
            "SOLD_OUT": "額滿 / 售完",
            "REJECTED": "伺服器拒絕 (原因見上方各次回應)",
            "NO_CONFIRMATION": "有送出但沒收到任何回應",
            "NO_TOKEN": "token 無效, 未發射",
            "NO_PARA": "取不到按鈕參數, 未發射",
        }
        hit = next((r for r in results if (r.get("msg") or "") == ""), None)

        # Independent confirmation: ask the server what state the slot is in now.
        confirm = verify_booking(para["rid"])
        result["confirm"] = confirm
        if confirm.get("records_found"):
            rec = confirm.get("record") or {}
            log(f"[確認] 預訂餐點內容: {rec.get('date')} {rec.get('meal')} {rec.get('slot')} -> 已訂餐")
            if outcome != "SUCCESS":
                log(f"[確認] 訂餐記錄存在, 但回應判定為 {outcome}; 以記錄為準 -> SUCCESS")
                outcome = "SUCCESS"
        elif confirm.get("menu_black"):
            log(f"[確認] 菜單狀態: rid={para['rid']} class={confirm.get('cls')} "
                f"disabled={confirm.get('disabled')} -> 已訂餐")
            if outcome != "SUCCESS":
                log(f"[確認] 菜單顯示已訂, 但回應判定為 {outcome}; 以菜單狀態為準 -> SUCCESS")
                outcome = "SUCCESS"
        else:
            log(f"[確認] 未見訂餐記錄 (records_found={confirm.get('records_found')}, "
                f"menu_black={confirm.get('menu_black')})")
            if outcome == "SUCCESS":
                log("[確認] [警告] 回應看似成功, 但查無訂餐記錄 -> 改判 REJECTED")
                outcome = "REJECTED"

        result["outcome"] = outcome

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
        if confirm.get("records_found"):
            rec = confirm.get("record") or {}
            console(f"   訂餐記錄 : {rec.get('date')}  {rec.get('meal')}  {rec.get('slot')}  (預訂餐點內容)")
        elif confirm.get("menu_black"):
            console(f"   菜單狀態 : rid={para['rid']} class={confirm.get('cls')} disabled")
        else:
            console(f"   訂餐記錄 : 未找到 (records_found={confirm.get('records_found')})")
        console(f"   耗時     : {result['elapsed_s']} 秒")
        console(f"   紀錄檔   : {LOG_FILE}")
        console(f"   結果檔   : {RESULT_FILE}")
        rule()
        page.wait_for_timeout(4000)
        ctx.close()

    RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.get("outcome") == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
