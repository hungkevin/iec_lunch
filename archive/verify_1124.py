# /// script
# requires-python = ">=3.10"
# ///
"""Read-only verification of a booking via the SAME source RouteMealDt.html uses.

RouteMealDt.html on load:
    doRouteBook { eid, token, device, para:"", tp:0 }
  -> retJson[0].htm2  -> #logs  "預訂餐點內容"  (日期 / 餐點 / 取餐)

Each booked row looks like:
    <tr><td>11/24</td><td>Route 66自助B(單主)<br>12:00</td>
        <td><a onclick="ClearBook('2026/11/24')">...</a></td></tr>
    ... or <td>V</td> when the meal was already taken.

tp:5 GetRouteQR is the PERSONAL authorization barcode and is NOT booking evidence.
"""
import json
import re
import sys
from html import unescape
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../archive
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
RESULTS = ROOT / "data" / "results"
sys.path.insert(0, str(HERE.parent / "src"))       # auth.py 在 src/
import auth

TARGET_DATE = "11/24"          # as rendered in the table
TARGET_MEAL = "Route 66自助B(單主)"
TARGET_SLOT = "12:00"

ROW_RE = re.compile(
    r"<tr>\s*<td[^>]*>(?P<date>[^<]*)</td>\s*"
    r"<td[^>]*>(?P<meal>.*?)</td>\s*"
    r"<td[^>]*>(?P<status>.*?)</td>\s*</tr>", re.S)


def parse_records(htm2: str) -> list[dict]:
    rows = []
    for m in ROW_RE.finditer(htm2):
        date = m.group("date").strip()
        meal_html = m.group("meal")
        parts = [p.strip() for p in re.split(r"(?i)<br\s*/?>", meal_html) if p.strip()]
        name = unescape(re.sub(r"<[^>]+>", "", parts[0])).strip() if parts else ""
        slot = parts[1] if len(parts) > 1 else ""
        status_html = m.group("status")
        cancel = re.search(r"ClearBook\('([^']+)'\)", status_html)
        rows.append({
            "date": date,
            "meal": name,
            "slot": slot,
            "taken": "V" if status_html.strip().upper().startswith("V") else "",
            "cancel_dt": cancel.group(1) if cancel else "",
        })
    return rows


def main() -> int:
    store = auth.load_token()
    st = auth.token_status(store)
    if not st.get("valid"):
        info = auth.api_login()
        if not info.get("ok"):
            print("[X] relogin failed:", info.get("msg"))
            return 1
        auth.save_token(info)
        store = {"uid": info["uid"], "token": info["token"]}
        print("[OK] relogged in")

    res = auth._post("doRouteBook", {
        "eid": store["uid"], "token": store["token"], "device": auth.UA,
        "para": "", "tp": 0})
    row = res[0] if res else {}
    if (row.get("msg") or "") != "":
        print(f"[X] 查詢失敗 msg={row.get('msg')!r}")
        return 2
    htm2 = row.get("htm2") or ""
    Path(RESULTS / "booked_records.htm2").write_text(htm2, encoding="utf-8")

    recs = parse_records(htm2)
    print(f"=== 預訂餐點內容 ({len(recs)} 筆) ===")
    print(f"  {'日期':<8}{'餐點':<26}{'取餐':<8}{'狀態'}")
    print("  " + "-" * 58)
    hit = None
    for r in recs:
        state = "已取餐" if r["taken"] else ("可取消" if r["cancel_dt"] else "")
        flag = ""
        if r["date"] == TARGET_DATE and r["meal"] == TARGET_MEAL and r["slot"] == TARGET_SLOT:
            hit = r
            flag = "  <== 目標"
        print(f"  {r['date']:<8}{r['meal']:<26}{r['slot']:<8}{state}{flag}")

    print()
    if hit:
        print(f"[OK] 找到預訂記錄: {hit['date']}  {hit['meal']}  {hit['slot']}")
        if hit["cancel_dt"]:
            print(f"     可取消日期參數: ClearBook('{hit['cancel_dt']}')")
        print("     -> 訂餐成功（以此表為準）")
    else:
        print(f"[X] 未找到 {TARGET_DATE} {TARGET_MEAL} {TARGET_SLOT}")

    Path(RESULTS / "verify_1124.json").write_text(json.dumps(
        {"records": recs, "found": bool(hit), "target": {
            "date": TARGET_DATE, "meal": TARGET_MEAL, "slot": TARGET_SLOT}},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n(唯讀查詢, 未訂餐也未取消)")
    return 0 if hit else 3


if __name__ == "__main__":
    sys.exit(main())