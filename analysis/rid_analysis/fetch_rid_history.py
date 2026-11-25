# /// script
# requires-python = ">=3.10"
# ///
"""批量查詢 2026-09-02 至 2026-11-27 的菜單 rid 資訊，生成表格文件。

輸出：rid_history_table.md (Markdown 表格)
     rid_history.json (結構化資料)
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))
import auth

START_DATE = date(2026, 9, 2)
END_DATE = date(2026, 11, 27)

BTN_RE = re.compile(
    r'RouteBook\((\d+),\s*\'([^\']+)\'\)"\s*(disabled\s+)?class="button (\w+)"\s*>([\d:]+)</button>'
)
SECTION_SPLIT = '<button class="btn accordion-btn"'
SHOP_RE = re.compile(r'</i>([^<]+)<i class=')

def extract_shops(htm: str) -> list[dict]:
    """Extract shops and their buttons from menu HTML."""
    shops = []
    parts = htm.split(SECTION_SPLIT)
    for part in parts[1:]:
        m = SHOP_RE.search(part)
        if not m:
            continue
        shop = m.group(1).strip()
        buttons = []
        for bm in BTN_RE.finditer(part):
            buttons.append({
                "rid": bm.group(1),
                "time": bm.group(5),
                "cls": bm.group(4),
                "disabled": bool(bm.group(3)),
            })
        shops.append({"shop": shop, "buttons": buttons})
    return shops

def main() -> int:
    # Load token and re-login if needed
    store = auth.load_token()
    st = auth.token_status(store)
    if not st.get("valid"):
        print("[!] Token 已過期，嘗試重新登入...")
        info = auth.api_login()
        if not info.get("ok"):
            print(f"[X] 重新登入失敗：{info.get('msg')}")
            print("請確保 config\\credentials.dpapi.json 已正確設定")
            return 1
        auth.save_token(info)
        store = {"uid": info["uid"], "token": info["token"]}
        print("[OK] 重新登入成功")

    api_base = {"eid": store["uid"], "token": store["token"], "device": auth.UA}

    print(f"開始查詢：{START_DATE} 至 {END_DATE}")
    print(f"總天數：{ (END_DATE - START_DATE).days + 1 } 天")
    print()

    all_results = []
    current = START_DATE
    total = (END_DATE - START_DATE).days + 1

    for i in range(total):
        dt = current + timedelta(days=i)
        dt_api = dt.strftime("%Y/%m/%d")
        dt_url = dt.strftime("%Y-%m-%d")
        progress = i + 1
        print(f"[{progress}/{total}] {dt_api} ...", end=" ", flush=True)

        try:
            res = auth._post("doRouteBook", {
                **api_base,
                "para": f"<dt>{dt_api}</dt>",
                "tp": 1,
            })
        except Exception as e:
            print(f"錯誤：{e}")
            all_results.append({
                "date": dt_api,
                "url": dt_url,
                "error": str(e),
                "shops": []
            })
            continue

        row = res[0] if res else {}
        htm = row.get("htm") or ""
        valid = str(row.get("Valid")).upper() != "N"

        if not valid or not htm:
            print(f"無菜單 (Valid={row.get('Valid')})")
            all_results.append({
                "date": dt_api,
                "url": dt_url,
                "valid": valid,
                "shops": []
            })
            continue

        shops = extract_shops(htm)
        total_btns = sum(len(s["buttons"]) for s in shops)
        print(f" shops={len(shops)} buttons={total_btns}")

        all_results.append({
            "date": dt_api,
            "url": dt_url,
            "valid": valid,
            "shops": shops
        })

    # Generate Markdown table
    md_lines = [
        "# iService 菜單 RID 記錄",
        f"查詢期間：{START_DATE} 至 {END_DATE}",
        "",
        "| 日期 | 店家 | 時段 | RID | 狀態 |",
        "|------|------|------|-----|------|"
    ]

    for entry in all_results:
        if entry.get("error"):
            md_lines.append(f"| {entry['date']} | - | - | - | 錯誤：{entry['error'][:30]} |")
            continue

        if not entry.get("shops"):
            md_lines.append(f"| {entry['date']} | - | - | - | {'無菜單' if entry.get('valid') else '伺服器拒絕'} |")
            continue

        for shop in entry["shops"]:
            shop_name = shop["shop"]
            for btn in shop["buttons"]:
                status = "可訂" if btn["cls"] == "blue" and not btn["disabled"] else (
                    "已訂" if btn["cls"] == "Black" else "不可訂"
                )
                md_lines.append(
                    f"| {entry['date']} | {shop_name} | {btn['time']} | {btn['rid']} | {status} |"
                )

    md_content = "\n".join(md_lines)
    md_path = HERE / "rid_history_table.md"
    md_path.write_text(md_content, encoding="utf-8")
    print(f"\n[OK] Markdown 表格已儲存：{md_path}")

    # Save JSON
    json_path = HERE / "rid_history_full.json"
    json_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 結構化資料已儲存：{json_path}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
