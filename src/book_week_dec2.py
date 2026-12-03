"""Book December week 2 meals: one row per (date, shop, slot).

Targets:
    2026/12/07  Route 66限量隱藏版餐盒  12:00  (gate 12/03 20:00 - 已開)
    2026/12/08  D1F 特餐                 12:00  (gate 12/04 20:00 - 已開)
    2026/12/09  Route 66自助B(單主)      12:00  (gate 12/07 20:00 - 未開)
    2026/12/10  D1F 特餐                 12:00  (gate 12/08 20:00 - 未開)
    2026/12/11  D1F 特餐                 12:00  (gate 12/09 20:00 - 未開)

Booking gate: the server opens a meal 2 WORKING DAYS before at 20:00.
Before the gate the menu may still show a blue button, but tp:2 answers
"...的餐點還未開放預訂。謝謝 !" — that row is simply not bookable yet.

Modes:
    uv run book_week_dec2.py --gates      # show each target's gate time and state
    uv run book_week_dec2.py --dry-run    # plan only, sends nothing
    uv run book_week_dec2.py --due        # only targets whose gate has opened
    uv run book_week_dec2.py --watch      # wait for the next gate(s) and book at 20:00
    uv run book_week_dec2.py              # attempt every target now

--watch starts attempts 1s before the gate and keeps retrying for ~20s, which
is harmless: an early attempt is rejected with "尚未開放" and books nothing.

Order matters: tp:3 cancels by DATE only (no rid), so when switching a day the
old booking is cancelled BEFORE the replacement is booked, never after.
"""
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import auth

TARGETS = [
    ("2026/12/07", "Route 66限量隱藏版餐盒", "12:00"),
    ("2026/12/08", "D1F 特餐", "12:00"),
    ("2026/12/09", "Route 66自助B(單主)", "12:00"),
    ("2026/12/10", "D1F 特餐", "12:00"),
    ("2026/12/11", "D1F 特餐", "12:00"),
]

TPE = timezone(timedelta(hours=8))
SEC_RE = re.compile(r"</i>([^<]+)<i class=")
BTN_RE = re.compile(
    r"RouteBook\((\d+),\s*'([^']+)'\)\"\s*(disabled\s+)?class=\"button (\w+)\"\s*>([\d:]+)</button>")

GATES_ONLY = "--gates" in sys.argv
DRY = "--dry-run" in sys.argv
DUE_ONLY = "--due" in sys.argv
WATCH = "--watch" in sys.argv
LEAD_MS = 1000
WATCH_WINDOW_S = 20.0
NOT_OPEN_MARKERS = ("還未開放", "未開放預訂", "後預訂")


# --------------------------------------------------------------- gates ----
def working_days_before(d: date, n: int) -> date:
    cur, seen = d, 0
    while seen < n:
        cur -= timedelta(days=1)
        if cur.weekday() < 5:          # Mon..Fri
            seen += 1
    return cur


def gate_time(dt_api: str) -> datetime:
    y, m, d = (int(x) for x in dt_api.split("/"))
    open_day = working_days_before(date(y, m, d), 2)
    return datetime(open_day.year, open_day.month, open_day.day, 20, 0, tzinfo=TPE)


# ----------------------------------------------------------------- api ----
class Api:
    def __init__(self) -> None:
        store = auth.load_token()
        if not (auth.token_status(store) or {}).get("valid"):
            info = auth.api_login()
            if not info.get("ok"):
                raise SystemExit(f"[X] relogin failed: {info.get('msg')}")
            auth.save_token(info)
            store = {"uid": info["uid"], "token": info["token"]}
            print("[OK] token refreshed")
        self.store = {"uid": store["uid"], "token": store["token"]}
        # NOTE: the API parameter is "eid" (not "uid"); local_storage.json calls it uid.
        self.base = {"eid": self.store["uid"], "token": self.store["token"],
                     "device": auth.UA}

    def call(self, para: str, tp: int) -> tuple[bool, dict]:
        res = auth._post("doRouteBook", {**self.base, "para": para, "tp": tp})
        row = res[0] if res else {}
        return (row.get("msg") or "") == "", row

    def menu(self, dt_api: str) -> str:
        return self.call(f"<dt>{dt_api}</dt>", 1)[1].get("htm") or ""

    def records(self) -> list[dict]:
        return auth.get_booking_records(self.store)


def find_slot(htm: str, shop: str, slot: str) -> dict | None:
    for part in htm.split('<button class="btn accordion-btn"')[1:]:
        m = SEC_RE.search(part)
        if not m or m.group(1).strip() != shop:
            continue
        for rid, dt, dis, cls, tm in BTN_RE.findall(part):
            if tm == slot:
                return {"rid": rid, "cls": cls, "disabled": bool(dis)}
    return None


def short_date(dt_api: str) -> str:
    """把 YYYY/MM/DD 轉成 MM/DD，保留前導零（如 12/07，不變成 12/7）。

    伺服器「預訂餐點內容」表格的日期欄位格式為 MM/DD（兩位數），
    若直接 f"{int(m)}/{int(d)}" 會把 12/07 寫成 12/7，導致與記錄表
    不匹配，造成對帳失敗（明明已訂到卻顯示 MISS）。
    """
    _, m, d = dt_api.split("/")
    return f"{int(m):02d}/{int(d):02d}"


def classify(slot: dict | None) -> str:
    if slot is None:
        return "missing"
    if slot["cls"].lower() == "black":
        return "booked_by_me"
    if slot["disabled"] or slot["cls"].lower() != "blue":
        return "unavailable"
    return "open"


def sleep_until(target: datetime, label: str = "") -> None:
    """Sleep until target, printing a countdown that tightens near the gate."""
    last = None
    while True:
        remain = (target - datetime.now(TPE)).total_seconds()
        if remain <= 0:
            return
        step = 300 if remain > 60 else (10 if remain > 10 else 1)
        bucket = int(remain // step)
        if bucket != last:
            last = bucket
            print(f"    [{datetime.now(TPE).strftime('%H:%M:%S')}] 等待 {label} "
                  f"剩 {int(remain)//60:02d}:{int(remain)%60:02d}")
        time.sleep(min(remain, 1.0))


def run_watch(api: "Api", plan: list[dict], max_wait_s: float) -> None:
    """Wait for each pending gate and book at 20:00 (retrying for ~20s)."""
    pending = [p for p in plan if p["action"] in ("book", "switch", "wait")]
    pending.sort(key=lambda p: p["gate"])
    if not pending:
        print("  沒有待處理項目 (全部已符合)")
        return

    for p in pending:
        g = p["gate"]
        tag = f"{p['dt']} {p['shop']} {p['slot']}"
        wait_s = (g - datetime.now(TPE)).total_seconds()
        if wait_s > max_wait_s:
            limit = (f"{max_wait_s/60:.0f} 分鐘" if max_wait_s < 3600
                     else f"{max_wait_s/3600:.1f} 小時")
            print(f"  [LATER] {tag} 閘門 {g.strftime('%m/%d %H:%M')} "
                  f"超出本次等待上限 {limit}, 請屆時再執行")
            continue

        # re-check availability just before arming
        found = find_slot(api.menu(p["dt"]), p["shop"], p["slot"])
        kind = classify(found)
        if kind in ("missing", "unavailable"):
            print(f"  [FAIL] {tag} 時段不可訂 (kind={kind})")
            continue
        p["rid"] = found["rid"]

        # free the slot first when switching meals on the same date
        if p["action"] == "switch":
            ok, row = api.call(f"<dt>{p['dt']}</dt>", 3)
            print(f"  [CANCEL] {p['dt']} 舊訂餐: msg={row.get('msg')!r}")
            if not ok:
                print(f"  [FAIL] {tag} 取消失敗, 跳過")
                continue

        print(f"  [ARM] {tag} rid={p['rid']} -> "
              f"{g.strftime('%m/%d %H:%M:%S')} 開放 (另加 {LEAD_MS}ms 提前)")
        sleep_until(g - timedelta(milliseconds=LEAD_MS), f"{tag} 開放")

        deadline = g + timedelta(seconds=WATCH_WINDOW_S)
        attempts, ok, msg = 0, False, ""
        while datetime.now(TPE) < deadline:
            attempts += 1
            ok, row = api.call(f"<dt>{p['dt']}</dt><rid>{p['rid']}</rid>", 2)
            msg = row.get("msg") or ""
            if ok:
                break
            time.sleep(0.3)
        print(f"  [{'OK' if ok else 'FAIL'}] {tag} 嘗試 {attempts} 次 msg={msg!r}")


# ---------------------------------------------------------------- main ----
def main() -> int:
    now = datetime.now(TPE)
    print(f"現在時間: {now.strftime('%Y-%m-%d %H:%M:%S')} (UTC+8)")

    if GATES_ONLY:
        print(f"\n{'日期':<12}{'店家':<24}{'時段':<6}{'開放時刻':<20}{'狀態'}")
        print("-" * 78)
        for dt_api, shop, slot in TARGETS:
            g = gate_time(dt_api)
            state = "已開放" if now >= g else f"還有 {g - now}"
            print(f"{dt_api:<12}{shop:<24}{slot:<6}"
                  f"{g.strftime('%m/%d %H:%M'):<20}{state}")
        print("\n(提示: 可於各開放時刻後執行 `uv run src\\book_week_dec2.py --due`)")
        return 0

    api = Api()
    print(f"\n{'DRY-RUN (不送出變更)' if DRY else ('僅處理已開放項目' if DUE_ONLY else ('等待閘門自動發射' if WATCH else '執行模式'))}")

    # ---------- 1. availability ----------
    print("\n=== 1. 菜單狀態 ===")
    plan = []
    for dt_api, shop, slot in TARGETS:
        htm = api.menu(dt_api)
        found = find_slot(htm, shop, slot)
        kind = classify(found)
        g = gate_time(dt_api)
        gate_open = now >= g
        print(f"  {dt_api}  {shop} {slot}: rid={(found or {}).get('rid', '-'):<8} "
              f"cls={(found or {}).get('cls', '-'):<6} {kind:<12} "
              f"閘門={'已開' if gate_open else g.strftime('%m/%d %H:%M') + ' 開'}")
        plan.append({"dt": dt_api, "shop": shop, "slot": slot,
                     "rid": (found or {}).get("rid"), "kind": kind,
                     "gate": g, "gate_open": gate_open})

    # ---------- 2. diff ----------
    print("\n=== 2. 目前訂餐 vs 需求 ===")
    recs = api.records()
    by_date = {r["date"]: r for r in recs}
    for p in plan:
        cur = by_date.get(short_date(p["dt"]))
        if cur and cur["meal"] == p["shop"] and cur["slot"] == p["slot"]:
            p["action"], note = "skip", "已符合"
        elif cur:
            p["action"], note = "switch", f"目前為 {cur['meal']} {cur['slot']}"
        else:
            p["action"], note = "book", "目前無訂餐"
        gated = (not p["gate_open"]) and p["action"] != "skip"
        if gated:
            p["action"] = "wait"
            note += f" (閘門未開: {p['gate'].strftime('%m/%d %H:%M')})"
        if DUE_ONLY and p["action"] == "wait":
            note += " [--due 略過]"
        print(f"  {p['dt']}  {note:<46} -> {p['action']}")

    if DRY or GATES_ONLY:
        print("\n(乾跑結束, 未送出任何變更)")
        return 0

    # ---------- 3. execute ----------
    print("\n=== 3. 執行 ===")
    if WATCH:
        mw = 6 * 3600.0
        for i, a in enumerate(sys.argv):
            if a == "--max-wait-min" and i + 1 < len(sys.argv):
                mw = float(sys.argv[i + 1]) * 60
        run_watch(api, plan, mw)
        print("\n=== 4. 最終「預訂餐點內容」 ===")
        final = api.records()
        print(f"  {'日期':<8}{'餐點':<28}{'取餐':<8}{'狀態'}")
        print("  " + "-" * 60)
        for r in final:
            state = "已取餐" if r["taken"] else ("可取消" if r["cancel_dt"] else "")
            print(f"  {r['date']:<8}{r['meal']:<28}{r['slot']:<8}{state}")
        by_date = {r["date"]: r for r in final}
        print("\n=== 5. 需求對帳 ===")
        pending = 0
        now2 = datetime.now(TPE)
        for dt_api, shop, slot in TARGETS:
            r = by_date.get(short_date(dt_api))
            ok = bool(r and r["meal"] == shop and r["slot"] == slot)
            if ok:
                print(f"  [OK]    {dt_api}  {shop} {slot}")
            else:
                g = gate_time(dt_api)
                if now2 < g:
                    pending += 1
                    print(f"  [WAIT]  {dt_api}  {shop} {slot}   "
                          f"(閘門 {g.strftime('%m/%d %H:%M')})")
                else:
                    print(f"  [MISS]  {dt_api}  {shop} {slot}   "
                          f"(實際: {r['meal'] + ' ' + r['slot'] if r else '無'})")
        print()
        if pending:
            print(f"[!] 尚有 {pending} 筆等待閘門開放")
            return 2
        return 0

    for p in plan:
        tag = f"{p['dt']} {p['shop']} {p['slot']}"
        if p["action"] == "skip":
            print(f"  [SKIP] {tag} (已符合)")
            continue
        if p["action"] == "wait":
            print(f"  [WAIT] {tag} (閘門 {p['gate'].strftime('%m/%d %H:%M')} 才開)")
            continue
        if p["kind"] == "missing":
            print(f"  [FAIL] {tag} (菜單找不到此時段)")
            continue
        if p["kind"] == "unavailable":
            print(f"  [FAIL] {tag} (時段不可訂, 未變更)")
            continue

        if p["action"] == "switch":
            ok, row = api.call(f"<dt>{p['dt']}</dt>", 3)
            print(f"  [CANCEL] {p['dt']} 舊訂餐: msg={row.get('msg')!r}")
            if not ok:
                print(f"  [FAIL] {tag} 取消失敗, 跳過以免兩頭落空")
                continue
            time.sleep(0.8)

        ok, row = api.call(f"<dt>{p['dt']}</dt><rid>{p['rid']}</rid>", 2)
        msg = row.get("msg") or ""
        print(f"  [BOOK] {tag} rid={p['rid']}: msg={msg!r}")
        if not ok:
            if any(k in msg for k in NOT_OPEN_MARKERS):
                print(f"  [WAIT] {tag} 閘門實際未開 (伺服器回報尚未開放)")
            continue
        time.sleep(0.8)

        hit = next((r for r in api.records()
                    if r["date"] == short_date(p["dt"]) and r["meal"] == p["shop"]
                    and r["slot"] == p["slot"]), None)
        print(f"  [{'OK' if hit else '!'}] {tag} "
              f"{'已確認' if hit else '已送出但記錄表未出現'}")

    # ---------- 4. final ----------
    print("\n=== 4. 最終「預訂餐點內容」 ===")
    final = api.records()
    print(f"  {'日期':<8}{'餐點':<28}{'取餐':<8}{'狀態'}")
    print("  " + "-" * 60)
    for r in final:
        state = "已取餐" if r["taken"] else ("可取消" if r["cancel_dt"] else "")
        print(f"  {r['date']:<8}{r['meal']:<28}{r['slot']:<8}{state}")

    print("\n=== 5. 需求對帳 ===")
    by_date = {r["date"]: r for r in final}
    pending = 0
    for dt_api, shop, slot in TARGETS:
        r = by_date.get(short_date(dt_api))
        ok = bool(r and r["meal"] == shop and r["slot"] == slot)
        if ok:
            print(f"  [OK]    {dt_api}  {shop} {slot}")
        else:
            g = gate_time(dt_api)
            if now < g:
                pending += 1
                print(f"  [WAIT]  {dt_api}  {shop} {slot}   "
                      f"(閘門 {g.strftime('%m/%d %H:%M')})")
            else:
                print(f"  [MISS]  {dt_api}  {shop} {slot}   "
                      f"(實際: {r['meal'] + ' ' + r['slot'] if r else '無'})")
    print()
    if pending:
        print(f"[!] 尚有 {pending} 筆等待閘門開放, 請於各開放時刻後再執行 --due")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
