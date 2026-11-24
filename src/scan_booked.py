# /// script
# requires-python = ">=3.10"
# ///
"""Read-only: list this user's booked meals (the "預訂餐點內容" table).

Source: doRouteBook { para:"", tp:0 } -> htm2, exactly what RouteMealDt.html
renders under 預訂餐點內容 (日期 / 餐點 / 取餐).

tp:5 GetRouteQR is the personal authorization barcode and is NOT used here.
No Playwright dependency: this talks to the API directly.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../src
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
RESULTS = ROOT / "data" / "results"
sys.path.insert(0, str(HERE))
import auth


def main() -> int:
    store = auth.load_token()
    if not (auth.token_status(store) or {}).get("valid"):
        info = auth.api_login()
        if not info.get("ok"):
            print("[X] relogin failed:", info.get("msg"))
            return 1
        auth.save_token(info)
        store = {"uid": info["uid"], "token": info["token"]}
        print("[OK] relogged in")

    try:
        recs = auth.get_booking_records(store)
    except Exception as e:
        print(f"[X] 查詢失敗: {e}")
        return 2

    print(f"=== 預訂餐點內容 ({len(recs)} 筆) ===")
    print(f"  {'日期':<8}{'餐點':<28}{'取餐':<8}{'狀態'}")
    print("  " + "-" * 60)
    for r in recs:
        state = "已取餐" if r["taken"] else ("可取消" if r["cancel_dt"] else "")
        print(f"  {r['date']:<8}{r['meal']:<28}{r['slot']:<8}{state}")

    (RESULTS / "my_bookings.json").write_text(
        json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n(唯讀查詢, 未訂餐也未取消)")
    return 0


if __name__ == "__main__":
    sys.exit(main())