# /// script
# requires-python = ">=3.10"
# ///
"""iService auth helper: DPAPI-decrypt stored password -> UserLogin API -> token.

Uses the SAME endpoint/params as public.js doLogin():
    POST https://app.inventec.com/iservice/iServicePWA.asmx/UserLogin
    {eid, pass, device, co, IsOnce, version}  ->  [{Tp:"Y", Eid, Ret:<token>, Place, dl}]

Secrets policy:
  * password lives only in credentials.dpapi.json (DPAPI, CurrentUser scope)
  * token is written to local_storage.json but NEVER printed by this module

CLI:
    uv run auth.py login      # login now, print summary (no secrets), save token
    uv run auth.py status     # validate current stored token via tp:1
    uv run auth.py where      # show which files are used
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../src
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
CRED_FILE = ROOT / "config" / "credentials.dpapi.json"
STORE_FILE = ROOT / "config" / "local_storage.json"

API = "https://app.inventec.com/iservice/iServicePWA.asmx/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
VENDOR = "Google Inc."
VERSION = "1.0.0"
TPE = timezone(timedelta(hours=8))

# ---------------------------------------------------------------- DPAPI ----
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_crypt32.CryptUnprotectData.restype = wt.BOOL
_crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wt.LPWSTR), ctypes.POINTER(_DATA_BLOB),
    ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_DATA_BLOB)]

CRYPTPROTECT_UI_FORBIDDEN = 0x1


def dpapi_unprotect(blob: bytes) -> bytes:
    buf = ctypes.create_string_buffer(blob, len(blob))
    data_in = _DATA_BLOB(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    data_out = _DATA_BLOB()
    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(data_in), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed (wrong Windows user or corrupted file?)")
    try:
        return ctypes.string_at(data_out.pbData, data_out.cbData)
    finally:
        _kernel32.LocalFree(ctypes.cast(data_out.pbData, ctypes.c_void_p))


def load_credentials() -> tuple[str, str]:
    """Return (uid, password). Raises with a clear message if not configured."""
    if not CRED_FILE.exists():
        raise FileNotFoundError(
            f"找不到 {CRED_FILE.name}。請先執行: pwsh -File .\\set_credentials.ps1")
    doc = json.loads(CRED_FILE.read_text(encoding="utf-8-sig"))
    uid = (doc.get("uid") or "").strip().upper()
    b64 = doc.get("pwd_dpapi_b64") or ""
    import base64
    cipher = base64.b64decode(b64)
    try:
        plain = dpapi_unprotect(cipher)
    except OSError as e:
        raise RuntimeError(
            f"無法解密密碼 ({e})。憑證檔只能在建立它的 Windows 使用者/機器上使用。") from e
    pwd = plain.decode("utf-8")
    if not uid or not pwd:
        raise RuntimeError("憑證檔內容不完整。")
    return uid, pwd


# ------------------------------------------------------------------ API ----
def _post(action: str, payload: dict, timeout: float = 15.0,
          retries: int = 3, backoff: float = 0.6) -> list:
    """POST to iService. Retries transient 5xx / network errors.

    The server occasionally answers HTTP 500 under rapid repeated calls; a short
    backoff usually clears it. HTTP 4xx is NOT retried (it means a bad request).
    """
    body = json.dumps(payload).encode("utf-8")
    ctx = ssl.create_default_context()
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            API + action, data=body, method="POST",
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                raw = r.read().decode("utf-8")
            doc = json.loads(raw)
            d = doc.get("d")
            return json.loads(d) if isinstance(d, str) else d
        except urllib.error.HTTPError as e:
            last_exc = e
            if e.code < 500 or attempt == retries:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_exc = e
            if attempt == retries:
                raise
        time.sleep(backoff * attempt)
    raise last_exc  # pragma: no cover


def api_login(uid: str | None = None, pwd: str | None = None) -> dict:
    """Log in and return {ok, uid, token, place, dl, msg}. Never logs the token."""
    if uid is None or pwd is None:
        uid, pwd = load_credentials()
    res = _post("UserLogin", {
        "eid": uid, "pass": pwd, "device": UA,
        "co": VENDOR, "IsOnce": "", "version": VERSION,
    })
    if not res:
        return {"ok": False, "msg": "empty response", "uid": uid}
    row = res[0]
    if str(row.get("Tp", "")).upper() != "Y":
        return {"ok": False, "uid": uid, "msg": f"Tp={row.get('Tp')!r} (帳號或密碼錯誤?)",
                "raw_keys": sorted(row.keys())}
    token = (row.get("Ret") or "").strip()
    if not token:
        return {"ok": False, "uid": uid, "msg": "Tp=Y 但沒有 token"}
    return {"ok": True, "uid": (row.get("Eid") or uid).strip(), "token": token,
            "place": row.get("Place"), "dl": row.get("dl")}


def save_token(info: dict) -> dict:
    doc = {
        "uid": info["uid"],
        "token": info["token"],
        "place": info.get("place"),
        "dl": info.get("dl"),
        "saved_at": datetime.now(TPE).isoformat(),
        "source": "api-login",
    }
    STORE_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return doc


def load_token() -> dict | None:
    if not STORE_FILE.exists():
        return None
    try:
        return json.loads(STORE_FILE.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def token_status(store: dict | None = None, dt: str = "2026/11/20") -> dict:
    """Read-only tp:1 probe: is the token still accepted by the server?"""
    store = store or load_token()
    if not store or not store.get("token"):
        return {"valid": False, "reason": "no token"}
    try:
        res = _post("doRouteBook", {
            "eid": store["uid"], "token": store["token"], "device": UA,
            "para": f"<dt>{dt}</dt>", "tp": 1})
    except Exception as e:
        return {"valid": False, "reason": f"network: {e}"}
    if not res:
        return {"valid": False, "reason": "empty"}
    row = res[0]
    if str(row.get("Valid", "")).upper() == "N":
        return {"valid": False, "reason": "server says Valid=N"}
    htm = row.get("htm") or ""
    return {"valid": True, "htm_len": len(htm), "has_shops": "accordion-btn" in htm}


# ------------------------------------------------- booking records (tp:0) ----
# The "預訂餐點內容" table that RouteMealDt.html renders from htm2.
_REC_ROW_RE = re.compile(
    r"<tr>\s*<td[^>]*>(?P<date>[^<]*)</td>\s*"
    r"<td[^>]*>(?P<meal>.*?)</td>\s*"
    r"<td[^>]*>(?P<status>.*?)</td>\s*</tr>", re.S)


def parse_booking_records(htm2: str) -> list[dict]:
    """Parse 日期/餐點/取餐 rows into [{date, meal, slot, taken, cancel_dt}]."""
    rows = []
    for m in _REC_ROW_RE.finditer(htm2):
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


def get_booking_records(store: dict | None = None) -> list[dict]:
    """Read-only: current bookings via tp:0 (same call RouteMealDt.html makes)."""
    store = store or load_token() or {}
    res = _post("doRouteBook", {
        "eid": store.get("uid"), "token": store.get("token"), "device": UA,
        "para": "", "tp": 0})
    row = res[0] if res else {}
    if (row.get("msg") or "") != "":
        raise RuntimeError(f"tp:0 rejected: {row.get('msg')!r}")
    return parse_booking_records(row.get("htm2") or "")


def measure_clock_drift(samples: int = 12, url: str = None) -> dict:
    """Estimate server-vs-local clock offset from HTTP Date headers.

    Date has 1-second granularity (floor), so each estimate is biased EARLY by
    0..1s; taking the maximum across samples recovers the true offset. Samples
    with unusually large RTT are discarded first: a response that is stamped by
    the server and then delayed in transit looks *earlier* than it is.

    Positive drift_ms  = server is ahead of local.
    Returns {drift_ms, samples, rtt_ms, spread_ms}; drift_ms is None on failure.
    """
    import email.utils
    url = url or "https://app.inventec.com/iServicePWA/RouteBook.html"
    recs: list[tuple[float, float]] = []          # (rtt_ms, off_est_ms)
    for _ in range(samples):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10,
                                        context=ssl.create_default_context()) as r:
                date_hdr = r.headers.get("Date")
        except Exception:
            time.sleep(0.08)
            continue
        t1 = time.time()
        if date_hdr:
            try:
                server = email.utils.parsedate_to_datetime(date_hdr).timestamp()
            except Exception:
                continue
            recs.append(((t1 - t0) * 1000.0, (server + (t1 - t0) / 2.0 - t1) * 1000.0))
        time.sleep(0.08)

    if not recs:
        return {"drift_ms": None, "samples": 0, "rtt_ms": 0.0, "spread_ms": 0.0}

    rtt_min = min(r[0] for r in recs)
    limit = max(rtt_min * 1.5, rtt_min + 40.0)
    good = [r for r in recs if r[0] <= limit]
    offs = [g[1] for g in good]
    return {
        "drift_ms": round(max(offs)),
        "samples": len(good),
        "rtt_ms": round(min(g[0] for g in good), 1),
        "spread_ms": round(max(offs) - min(offs)),
    }


def main() -> int:
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "login").lower()
    if cmd == "clock":
        d = measure_clock_drift()
        if d["drift_ms"] is None:
            print("[X] 無法取得伺服器時間")
            return 1
        ahead = -d["drift_ms"]
        print(f"本地比伺服器 {'快' if ahead > 0 else '慢'} {abs(ahead)/1000:.3f}s "
              f"(樣本 {d['samples']}, rtt {d['rtt_ms']}ms)")
        return 0
    if cmd == "where":
        print(f"credentials: {CRED_FILE}  (exists={CRED_FILE.exists()})")
        print(f"token store: {STORE_FILE}  (exists={STORE_FILE.exists()})")
        return 0
    if cmd == "status":
        st = token_status()
        print(json.dumps(st, ensure_ascii=False))
        return 0 if st.get("valid") else 1
    if cmd == "login":
        t0 = time.time()
        try:
            info = api_login()
        except Exception as e:
            print(f"[X] 登入失敗: {e}")
            return 2
        if not info.get("ok"):
            print(f"[X] 登入失敗: {info.get('msg')}")
            return 1
        save_token(info)
        st = token_status({"uid": info["uid"], "token": info["token"]})
        print(f"[OK] 登入成功 uid={info['uid']} token_len={len(info['token'])} "
              f"耗時={time.time()-t0:.2f}s token有效={st.get('valid')}")
        return 0 if st.get("valid") else 3
    print("usage: auth.py [login|status|where]")
    return 64


if __name__ == "__main__":
    sys.exit(main())

