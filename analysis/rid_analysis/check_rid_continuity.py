# /// script
# requires-python = ">=3.10"
# ///
"""Check if RIDs are completely continuous from 2026-09-02 to 2026-11-27."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
json_path = HERE / "rid_history_full.json"

data = json.loads(json_path.read_text(encoding="utf-8"))

# Build mapping: rid -> date
rid_to_date = {}
for entry in data:
    dt = entry["date"]
    for shop in entry.get("shops", []):
        for btn in shop.get("buttons", []):
            rid = int(btn["rid"])
            rid_to_date[rid] = dt

all_rids = sorted(rid_to_date.keys())

print(f"總 RID 數量：{len(all_rids)}")
print(f"最小 RID: {all_rids[0]} ({rid_to_date[all_rids[0]]})")
print(f"最大 RID: {all_rids[-1]} ({rid_to_date[all_rids[-1]]})")
print(f"理論應有 RID 數：{all_rids[-1] - all_rids[0] + 1}")
print()

# Check for gaps - show ALL gaps, not just large ones
gaps = []
for i in range(1, len(all_rids)):
    if all_rids[i] - all_rids[i-1] > 1:
        gaps.append({
            "from_rid": all_rids[i-1],
            "to_rid": all_rids[i],
            "from_date": rid_to_date[all_rids[i-1]],
            "to_date": rid_to_date[all_rids[i]],
            "missing_count": all_rids[i] - all_rids[i-1] - 1
        })

if gaps:
    print(f"發現 {len(gaps)} 處不連續：")
    print()
    print(f"{'序號':<5} {'RID 範圍':<22} {'日期範圍':<22} {'缺失數'}")
    print("-" * 75)
    for idx, g in enumerate(gaps, 1):
        print(f"{idx:<5} {g['from_rid']:,} → {g['to_rid']:,}   "
              f"{g['from_date']} → {g['to_date']}   {g['missing_count']:,}")
    print()
    total_missing = sum(g["missing_count"] for g in gaps)
    print(f"總缺失 RID 數：{total_missing:,}")
    print(f"連續性：{len(all_rids) / (all_rids[-1] - all_rids[0] + 1) * 100:.2f}%")
    
    # Additional analysis
    print()
    print("=== 缺口大小分佈 ===")
    small = [g for g in gaps if g['missing_count'] < 200]
    medium = [g for g in gaps if 200 <= g['missing_count'] < 400]
    large = [g for g in gaps if g['missing_count'] >= 400]
    print(f"  小缺口 (<200): {len(small)} 處")
    print(f"  中缺口 (200-399): {len(medium)} 處")
    print(f"  大缺口 (≥400): {len(large)} 處")
else:
    print("✅ RID 完全連續！")
    print(f"從 {all_rids[0]} 到 {all_rids[-1]} 無間斷")
