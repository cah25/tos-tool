#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模板池探測 —— 刷同一個槽 N 次，統計到底有多少種模板

用途：確認「100/50 檔實際有幾種」，以及「300 檔刷到 tpl21 的真實機率」。
代價：每刷一次 100 萬金幣，N 次就是 N × 100 萬。

用法：
    python probe_templates.py [uid] [times=20]

輸出：每種模板出現幾次、占比、分檔統計、跨檔驗證、tpl21 機率。
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tos_bp as B

COST = 1000000

TPL = {
    4:  ("100", "200進度"), 17: ("100", "10進度"), 18: ("100", "80進度"),
    5:  ("50", "85進度"),   6:  ("50", "40進度"),
    12: ("300", "250進度"), 21: ("300", "5進度"),  22: ("300", "?進度"),
}


def label(tpl):
    lvl, extra = TPL.get(tpl, ("?", "?"))
    return "tpl%-3s %3sEXP / %s" % (tpl, lvl, extra)


def main():
    uid = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].strip() else None
    times = int(sys.argv[2]) if len(sys.argv) > 2 else 20

    c = B._core(uid)
    bp, ms = B.info(c)
    if not ms:
        print("沒有任務（冷卻中），等新任務出來再跑")
        return 1

    print("season=%s level=%s exp=%s" % (bp.get("seasonId"), bp.get("level"), bp.get("exp")))
    print("當前 %d 個槽：" % len(ms))
    for m in ms:
        print("  %-10s %s" % (m["missionId"][:10], B.desc(m)))
    print()

    # 固定刷一個槽
    target = None
    for m in ms:
        if B.exp_of(m) < 300:
            target = m
            break
    if target is None:
        target = ms[0]

    print("固定刷這個槽：%s  %s" % (target["missionId"][:10], B.desc(target)))
    print("次數 %d，預估花費 %d 萬金幣" % (times, times * COST // 10000))
    print("=" * 62)

    seen = {}
    for i in range(1, times + 1):
        ok, err, new = B.refresh(c, target["missionId"])
        if not ok:
            print("[%2d] X %s" % (i, err))
            if "Insufficient coin" in err:
                print("金幣不足，停")
                break
            time.sleep(2)
            continue
        if not new:
            print("[%2d] 回應裡找不到該槽" % i)
            time.sleep(1)
            continue
        tpl = B.tpl_of(new)
        seen[tpl] = seen.get(tpl, 0) + 1
        print("[%2d] -> %s" % (i, label(tpl)))
        time.sleep(0.7)

    print("=" * 62)
    total = sum(seen.values())
    if not total:
        print("沒有樣本")
        return 1

    print("共刷 %d 次，出現 %d 種模板" % (total, len(seen)))
    print()
    print("| 模板 | 檔位 | 次數 | 占比 |")
    print("|---|---|---|---|")
    for tpl, n in sorted(seen.items(), key=lambda x: (-x[1], x[0])):
        lvl = TPL.get(tpl, ("?", ""))[0]
        print("| tpl%s | %sEXP | %d | %.1f%% |" % (tpl, lvl, n, n * 100.0 / total))

    by_lvl = {}
    for tpl, n in seen.items():
        lvl = TPL.get(tpl, ("?", ""))[0]
        by_lvl[lvl] = by_lvl.get(lvl, 0) + n

    print()
    print("### 分檔")
    for lvl in ("50", "100", "300"):
        if lvl in by_lvl:
            print("- %sEXP：%d 次（%.1f%%）" % (lvl, by_lvl[lvl], by_lvl[lvl] * 100.0 / total))

    print()
    print("### 跨檔驗證")
    if len(by_lvl) == 1:
        only = list(by_lvl)[0]
        print("只出現 %sEXP 檔 → 該槽刷新只在 %s 檔內變動" % (only, only))
    else:
        print("出現多個檔位：%s" % ", ".join(sorted(by_lvl)))
        print("→ 有跨檔現象")

    if 21 in seen and by_lvl.get("300"):
        p = seen[21] * 1.0 / by_lvl["300"]
        print()
        print("### tpl21")
        print("300 檔樣本 %d 次，tpl21 出現 %d 次 → 約 %.1f%%（1/%.1f）"
              % (by_lvl["300"], seen[21], p * 100, 1 / p if p else 0))
        print("→ 從 300 檔湊一個 tpl21，平均要刷約 %.0f 次 = %.0f 萬金幣"
              % (1 / p if p else 0, (1 / p if p else 0) * COST // 10000))

    with open(os.path.join(HERE, "data", "bp_templates.json"), "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in seen.items()}, f, ensure_ascii=False, indent=1)
    print()
    print("結果已存 data/bp_templates.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())