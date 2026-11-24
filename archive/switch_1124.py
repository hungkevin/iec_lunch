# /// script
# requires-python = ">=3.10"
# ///
"""Switch 2026/11/24 booking to Route 66自助B(單主) 12:00 (rid 179575).

Order matters: cancellation (tp:3) is keyed by DATE, not by rid, so the old
booking MUST be cancelled before booking the new one. Doing it the other way
round would cancel the meal we just booked.

Steps: inspect -> confirm target available -> cancel -> book -> verify.
"""
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../archive
sys.path.insert(0, str(HERE.parent / "src"))       # auth.py 在 src/
import auth

DT_API = "2026/11/24"
TARGET_SHOP = "Route 66自助B(單主)"
TARGET_SLOT = "12:00"
TARGET_RID = "179575"

SEC_RE = re.compile(r"</i>([^<]+)<i class=")
BTN_RE = re.compile(
    r"RouteBook\((\d+),\s*'([^']+)'\)\"\s*(disabled\s+)?class=\"button (\w+)\"\s*>([\d:]+)</button>")

store = auth.load_token()
if not (auth.token_status(store) or {}).get("valid"):
    info = auth.api_login()
    if not info.get("ok"):
        print("[X] relogin failed:", info.get("msg"))
        sys.exit(1)
    auth.save_token(info)
    store = {"uid": info["uid"], "token": info["token"]}
    print("[OK] token refreshed")

BASE = {"eid": store["uid"], "token": store["token"], "device": auth.UA}


def records():
    return auth.get_booking_records(store)


def find_today(recs):
    return next((r for r in recs if r["date"] == "11/24"), None)


def call(para, tp, label):
    res = auth._post("doRouteBook", {**BASE, "para": para, "tp": tp})
    row = res[0] if res else {}
    msg = row.get("msg")
    ok = (msg or "") == ""
    print(f"  {label}: msg={msg!r} -> {'OK' if ok else 'REJECTED'}")
    return ok, row


print("=== 1. 目前狀態 ===")
recs = records()
cur = find_today(recs)
for r in recs:
    tag = "  <== 11/24" if r["date"] == "11/24" else ""
    print(f"  {r['date']:<7}{r['meal']:<26}{r['slot']}{tag}")

if cur and cur["meal"] == TARGET_SHOP and cur["slot"] == TARGET_SLOT:
    print(f"\n[=] 已經是目標餐點 {TARGET_SHOP} {TARGET_SLOT}, 無需變更")
    sys.exit(0)

print(f"\n目前 11/24: {cur['meal'] if cur else '(無)'} {cur['slot'] if cur else ''}")

print("\n=== 2. 確認目標時段可訂 ===")
res = auth._post("doRouteBook", {**BASE, "para": f"<dt>{DT_API}</dt>", "tp": 1})
htm = (res[0] if res else {}).get("htm") or ""
found = None
for p in htm.split('<button class="btn accordion-btn"')[1:]:
    m = SEC_RE.search(p)
    if m and m.group(1).strip() == TARGET_SHOP:
        for rid, dt, dis, cls, tm in BTN_RE.findall(p):
            if tm == TARGET_SLOT:
                found = {"rid": rid, "cls": cls, "disabled": bool(dis)}
        break
print(f"  目標: rid={found['rid'] if found else None} cls={found['cls'] if found else None} "
      f"disabled={found['disabled'] if found else None}")
if not found or found["rid"] != TARGET_RID or found["disabled"]:
    print("[X] 目標時段不可訂 (非 blue 或 rid 不符), 中止, 未做任何變更")
    sys.exit(2)

print("\n=== 3. 取消 11/24 現有訂餐 (tp:3) ===")
ok, _ = call(f"<dt>{DT_API}</dt>", 3, "cancel")
if not ok:
    print("[X] 取消失敗, 中止 (原訂餐未變動)")
    sys.exit(3)

time.sleep(0.8)
after_cancel = records()
print(f"  取消後 11/24: {find_today(after_cancel) or '(無)'}")

print("\n=== 4. 預訂 Route 66自助B(單主) 12:00 (tp:2) ===")
ok, row = call(f"<dt>{DT_API}</dt><rid>{TARGET_RID}</rid>", 2, "book")
if not ok:
    print(f"[X] 預訂失敗 msg={row.get('msg')!r}")
    print("    注意: 原訂餐已取消, 目前 11/24 可能為空, 請手動處理")
    sys.exit(4)

time.sleep(0.8)
print("\n=== 5. 驗證 (tp:0 預訂餐點內容) ===")
final = records()
hit = next((r for r in final
            if r["date"] == "11/24" and r["meal"] == TARGET_SHOP and r["slot"] == TARGET_SLOT), None)
for r in final:
    tag = "  <== 11/24" if r["date"] == "11/24" else ""
    print(f"  {r['date']:<7}{r['meal']:<26}{r['slot']}{tag}")

print()
if hit:
    print(f"[OK] 11/24 已改為 {hit['meal']} {hit['slot']}")
    if hit["cancel_dt"]:
        print(f"     ClearBook('{hit['cancel_dt']}') -> 訂餐有效")
    sys.exit(0)
print("[X] 驗證失敗: 記錄表未出現目標餐點")
sys.exit(5)