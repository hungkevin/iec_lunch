"""Read-only check of next week's booking pages (2026-11-23 ~ 2026-11-27).

Uses tp:1 (menu query only — no booking). If the stored token expired,
auto-re-login via the DPAPI-encrypted credentials (credentials.dpapi.json).
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../src
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
RESULTS = ROOT / "data" / "results"
sys.path.insert(0, str(HERE))

import auth

BTN_RE = re.compile(
    r'RouteBook\((\d+),\s*\'([^\']+)\'\)"\s*(disabled\s+)?class="button (\w+)"\s*>([\d:]+)</button>'
)
SECTION_SPLIT = '<button class="btn accordion-btn"'


def extract_shops(htm: str):
    """Return list of {shop: str, buttons: [{rid, time, cls, disabled}]}."""
    shops = []
    parts = htm.split(SECTION_SPLIT)
    for part in parts[1:]:  # first part is before the first shop header
        m = re.search(r"</i>([^<]+)<i class=", part)
        if not m:
            continue
        shop = m.group(1).strip()
        buttons = []
        for bm in BTN_RE.finditer(part):
            buttons.append({
                "rid": bm.group(1),
                "dt": bm.group(2),
                "disabled": bm.group(3) is not None,
                "cls": bm.group(4),
                "time": bm.group(5),
            })
        shops.append({"shop": shop, "buttons": buttons})
    return shops


def _next_week_days() -> list[date]:
    """回傳下週一到下週五的 5 個日期。"""
    today = date.today()
    # 找到下週一（today 之後的第一個週一）
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead <= 0:  # 今天就是週一或已過週一，取下一個週一
        days_ahead = 7
    next_monday = today + timedelta(days=days_ahead)
    return [next_monday + timedelta(days=i) for i in range(5)]


def main() -> int:
    store = auth.load_token()
    st = auth.token_status(store)
    print(f"目前 token 有效: {st.get('valid')}  ({st.get('reason')})")
    if not st.get("valid"):
        print("Token 已過期 -> 透過 DPAPI 憑證自動重新登入 ...")
        info = auth.api_login()
        if not info.get("ok"):
            print(f"[X] 重新登入失敗: {info.get('msg')}")
            return 1
        auth.save_token(info)
        store = {"uid": info["uid"], "token": info["token"]}
        st = auth.token_status(store)
        print(f"新 token 有效: {st.get('valid')}")

    days = _next_week_days()
    first = days[0].strftime("%Y/%m/%d")
    last = days[-1].strftime("%Y/%m/%d")
    print()
    print(f"下週 ({first} ~ {last}) tp:1 唯讀探測")
    print("-" * 72)

    all_results = {}
    for d in days:
        dt_api = d.strftime("%Y/%m/%d")
        dt_url = d.strftime("%Y-%m-%d")
        try:
            res = auth._post("doRouteBook", {
                "eid": store["uid"], "token": store["token"], "device": auth.UA,
                "para": f"<dt>{dt_api}</dt>", "tp": 1,
            })
        except Exception as e:
            print(f"{dt_api} [{dt_url}]  錯誤: {e}")
            all_results[dt_api] = {"error": str(e)}
            continue
        row = res[0] if res else {}
        htm = row.get("htm") or ""
        valid = str(row.get("Valid")).upper() != "N"
        shops = extract_shops(htm)
        total_btns = sum(len(s["buttons"]) for s in shops)
        print(
            f"{dt_api} [{dt_url}]  Valid={row.get('Valid')} "
            f"htm_len={len(htm)} shops={len(shops)} buttons={total_btns}"
        )
        for s in shops:
            times = ", ".join(f"{b['time']}({b['rid']})[{b['cls']}]" for b in s["buttons"])
            print(f"     - {s['shop']}: {times}")
        all_results[dt_api] = {"valid": valid, "htm_len": len(htm), "shops": shops}

    out = RESULTS / "next_week_check.json"
    out.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print()
    print("完成。結果已寫入", out)
    print("（僅 tp:1 唯讀查詢，未嘗試任何訂餐）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
