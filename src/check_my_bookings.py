# /// script
# requires-python = ">=3.10"
# ///
"""Read-only booking records query (what RouteMealDt.html shows).

RouteMealDt.html on load calls:
    doRouteBook { eid, token, device, para:"", tp:0 }
  -> retJson[0].htm  -> #BookDt
  -> retJson[0].htm2 -> #logs  (標題「預訂餐點內容」)

tp:5 GetRouteQR is the personal authorization barcode, NOT booking evidence.
"""
import json
import re
import sys
from html import unescape
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../src
ROOT = HERE.parent                                 # 專案根目錄 (相對定位)
RESULTS = ROOT / "data" / "results"
sys.path.insert(0, str(HERE))
import auth

store = auth.load_token()
if not (auth.token_status(store) or {}).get("valid"):
    info = auth.api_login()
    if info.get("ok"):
        auth.save_token(info)
        store = {"uid": info["uid"], "token": info["token"]}
        print("[OK] relogged in")

base = {"eid": store["uid"], "token": store["token"], "device": auth.UA}

res = auth._post("doRouteBook", {**base, "para": "", "tp": 0})
row = res[0] if res else {}
htm = row.get("htm") or ""
htm2 = row.get("htm2") or ""
print(f"=== tp:0 (預訂餐點內容) ===")
print(f"keys={sorted(row.keys())}")
print(f"msg={row.get('msg')!r}")
print(f"htm_len={len(htm)}  htm2_len={len(htm2)}")

Path(RESULTS / "booked_records.htm").write_text(htm, encoding="utf-8")
Path(RESULTS / "booked_records.htm2").write_text(htm2, encoding="utf-8")


def to_text(h: str) -> str:
    """Crude HTML -> readable rows."""
    h = re.sub(r"(?i)<br\s*/?>", " | ", h)
    h = re.sub(r"(?i)</t[dh]>", " | ", h)
    h = re.sub(r"(?i)</tr>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = unescape(h)
    lines = []
    for ln in h.splitlines():
        ln = re.sub(r"[ \t\u00a0]+", " ", ln).strip()
        ln = re.sub(r"(\|\s*)+", " | ", ln).strip(" |")
        if ln:
            lines.append(ln)
    return "\n".join(lines)


for name, payload in (("htm (#BookDt)", htm), ("htm2 (#logs 預訂餐點內容)", htm2)):
    print(f"\n----- {name} -----")
    txt = to_text(payload)
    if not txt:
        print("(empty)")
    else:
        for ln in txt.splitlines():
            print("  " + ln)

Path(RESULTS / "booked_records.json").write_text(json.dumps(
    {"msg": row.get("msg"), "htm_text": to_text(htm), "htm2_text": to_text(htm2)},
    ensure_ascii=False, indent=2), encoding="utf-8")
print("\n(唯讀查詢)")