# /// script
# requires-python = ">=3.10"
# ///
"""Offline self-test for book_week.py logic (no network, no booking).

Covers: working-day gate arithmetic, weekday/weekend edges, slot parsing,
button-state classification, and the record-table parser.
"""
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent             # .../tests
sys.path.insert(0, str(HERE.parent / "src"))       # book_week/auth 在 src/

import book_week as B
import auth

fails = []


def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got={got!r} want={want!r}")
    if not ok:
        fails.append(name)


print("=== 1. 閘門 = 前二個工作日 20:00 ===")
cases = [
    ("2026/11/24", "2026-11-20 20:00"),   # Mon -> Fri (skip weekend)
    ("2026/11/25", "2026-11-23 20:00"),   # Wed -> Mon (skip Sat/Sun)
    ("2026/11/26", "2026-11-24 20:00"),   # Thu -> Tue
    ("2026/11/27", "2026-11-25 20:00"),   # Fri -> Wed
    ("2026/11/23", "2026-11-19 20:00"),   # Mon -> Thu
    ("2026/11/30", "2026-11-26 20:00"),   # next Mon -> Thu
]
for dt_api, want in cases:
    g = B.gate_time(dt_api)
    check(f"gate({dt_api})", g.strftime("%Y-%m-%d %H:%M"), want)
    check(f"  weekday is Mon-Fri({dt_api})", g.weekday() < 5, True)

print("\n=== 2. working_days_before 不落在週末 ===")
for n in (1, 2, 3, 5):
    d = B.working_days_before(date(2026, 11, 24), n)
    check(f"wdb(11/24, {n}) weekday", d.weekday() < 5, True)

print("\n=== 3. 時段解析 find_slot ===")
HTM = (
    '<button class="btn accordion-btn"> <i class="fa fa-heart"></i>Route 66自助B(單主)'
    '<i class="fa fa-chevron-down"></i></button>'
    '<button onclick="RouteBook(179574,\'2026/11/24\')"  class="button blue" >11:40</button>'
    '<button onclick="RouteBook(179575,\'2026/11/24\')"  class="button blue" >12:00</button>'
    '<button class="btn accordion-btn"> <i class="fa fa-star"></i>Route 66素食'
    '<i class="fa fa-chevron-down"></i></button>'
    '<button onclick="RouteBook(179579,\'2026/11/24\')" disabled class="button Gray">12:00</button>'
)
check("find 12:00 of B(單主)", B.find_slot(HTM, "Route 66自助B(單主)", "12:00")["rid"], "179575")
check("find 11:40 of B(單主)", B.find_slot(HTM, "Route 66自助B(單主)", "11:40")["rid"], "179574")
check("wrong shop not confused", B.find_slot(HTM, "Route 66素食", "12:00")["rid"], "179579")
check("missing shop -> None", B.find_slot(HTM, "不存在的店", "12:00"), None)
check("missing slot -> None", B.find_slot(HTM, "Route 66自助B(單主)", "11:00"), None)

print("\n=== 4. 按鈕狀態分類 classify ===")
check("blue -> open", B.classify({"rid": "1", "cls": "blue", "disabled": False}), "open")
check("Black -> booked_by_me", B.classify({"rid": "1", "cls": "Black", "disabled": True}), "booked_by_me")
check("Gray -> unavailable", B.classify({"rid": "1", "cls": "Gray", "disabled": True}), "unavailable")
check("None -> missing", B.classify(None), "missing")

print("\n=== 5. 訂餐記錄表解析 ===")
HTM2 = (
    '<tr><td>11/24</td><td>Route 66自助B(單主)<br>12:00</td>'
    '<td><a onclick="ClearBook(\'2026/11/24\')">x</a></td></tr>'
    '<tr><td>11/19</td><td>D1F 特餐<br>12:00</td><td>V</td></tr>'
)
recs = auth.parse_booking_records(HTM2)
check("row count", len(recs), 2)
check("row0 date", recs[0]["date"], "11/24")
check("row0 meal", recs[0]["meal"], "Route 66自助B(單主)")
check("row0 slot", recs[0]["slot"], "12:00")
check("row0 cancellable", bool(recs[0]["cancel_dt"]), True)
check("row1 taken", recs[1]["taken"], "V")
check("row1 not cancellable", recs[1]["cancel_dt"], "")

print("\n=== 6. short_date 對照 ===")
check("short_date(2026/11/05)", B.short_date("2026/11/05"), "11/5")

print("\n=== 7. TARGETS 與需求一致 ===")
want = [("2026/11/24", "Route 66自助B(單主)", "12:00"),
        ("2026/11/25", "Route 66麵食", "12:00"),
        ("2026/11/26", "D1F 特餐", "12:00"),
        ("2026/11/27", "Route 66自助B(單主)", "12:00")]
check("TARGETS", B.TARGETS, want)

print()
if fails:
    print(f"[FAIL] {len(fails)} 項未通過: {fails}")
    sys.exit(1)
print("[OK] 全部離線測試通過 (未連線伺服器, 未訂餐)")