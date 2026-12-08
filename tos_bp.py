#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神魔之塔 · 戰鬥通行證模組（給 cli.py 用）

用法（cli.py 內）:
    import tos_bp
    tos_bp.run(mode="list")        # 列任務
    tos_bp.run(mode="goal")        # 刷到達標
    tos_bp.run(mode="done")        # 一鍵完成
    tos_bp.run(mode="auto")        # 自動循環
"""
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "bp_complete.json")

CONSUME = "1#4,0,1000000"
FLOOR = "12960"
GOOD300 = {21}
COST = 1000000

# 模板 -> (檔位描述, 補充備註)
# 備註是從 consolidatedParameterValues 的 type 參數 + maxProgress 反推的
TPL = {
    21: ("300EXP", "5進度", "5combo"),
    22: ("300EXP", "?進度", ""),
    12: ("300EXP", "250進度", ""),
    17: ("100EXP", "10進度", ""),
    18: ("100EXP", "80進度", ""),
    4:  ("100EXP", "200進度", ""),
    6:  ("50EXP", "40進度", ""),
    5:  ("50EXP", "85進度", ""),
}


def _core(uid=None):
    """載入 tos_core 命名空間並綁定帳號。"""
    import cli
    accs = cli.load_accounts()
    acc = cli.pick_account(accs, uid)
    if not acc:
        raise RuntimeError("帳號庫是空的，先開箱或匯入 HAR")
    c = cli.import_core()
    c["switch_account"]({
        "uid": acc.get("uid", ""), "session": acc.get("session", ""),
        "jwt": acc.get("jwt", ""), "cookie": acc.get("cookie", ""),
        "deviceKey": acc.get("deviceKey", ""), "uniqueKey": acc.get("uniqueKey", ""),
    })
    if acc.get("deviceKey"):
        c["DEVICE_KEY"] = acc["deviceKey"]
    return c


def _body():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def exp_of(m):
    return int(m.get("rewardQuantity") or 0)


def tpl_of(m):
    return int(m.get("missionTemplateId") or 0)


def qualified(m):
    e = exp_of(m)
    if e >= 300:
        return tpl_of(m) in GOOD300
    return e == 100


def desc(m):
    """一行描述：tpl編號 + 檔位 + 進度 + 備註 + 當前進度"""
    t = tpl_of(m)
    lvl, prog, note = TPL.get(t, ("?EXP", "?進度", ""))
    base = "tpl%-3s %s/%-8s %s/%s" % (
        t, lvl, prog, m.get("progress"), m.get("maxProgress"))
    if note:
        return base + "  [" + note + "]"
    return base


def desc_long(m):
    """完整版（給 list 用）：帶上 missionId 前 8 碼"""
    return "%-8s %s" % (m.get("missionId", "")[:8], desc(m))


def info(c):
    """回傳 (battlePassInfo, missions)"""
    r = c["api"]("/v2/battlePass/info", None, "v2/user/login")
    j = json.loads(r.text) if r.text.startswith("{") else {}
    bp = j.get("battlePassInfo") or {}
    return bp, ((bp.get("missionDetails") or {}).get("missions")) or []


def refresh(c, mid):
    """刷一個任務，回傳 (成功, 錯誤, 新任務)"""
    r = c["api"]("/v2/battlePass/missionRefresh",
                 {"missionId": mid, "consumeOption": CONSUME}, "v2/battlePass/info")
    if '"respond":1' not in r.text:
        m = re.search(r'"errorMessage"\s*:\s*"([^"]*)"', r.text)
        return False, (m.group(1) if m else r.text[:80]), None
    _bp, ms = info(c)
    return True, "", next((x for x in ms if x["missionId"] == mid), None)


def complete(c, verbose=True):
    """enter 12960 拿 floorHash，回傳真實 10 波數據。回傳 (成功, 訊息, 完成數)"""
    _bp, ms0 = info(c)
    n0 = len(ms0)
    if n0 == 0:
        if verbose:
            print("沒有任務（冷卻中）", flush=True)
        return False, "no missions", 0
    p = dict(c["TPL_ENTER"])
    p["floorId"] = FLOOR
    r = c["api"]("/floor/enter", p, "v2/user/login")
    j = r.json() if r.text.startswith("{") else {}
    if j.get("respond") != 1:
        msg = "enter: %s" % j.get("errorMessage", "")
        if verbose:
            print(msg, flush=True)
        return False, msg, 0
    hm = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
    if not hm:
        if verbose:
            print("enter 沒回 floorHash", flush=True)
        return False, "no floorHash", 0
    bf = dict(_body())
    bf["floorId"] = FLOOR
    bf["floorHash"] = hm.group(1)
    bf["clientTime"] = str(int(time.time()))
    r2 = c["api"]("/v2/floor/complete", bf, "floor/enter")
    j2 = json.loads(r2.text) if r2.text.startswith("{") else {}
    if j2.get("respond") != 1:
        msg = "complete: %s" % j2.get("errorMessage", "")
        if verbose:
            print(msg, flush=True)
        return False, msg, 0
    _bp2, ms2 = info(c)
    done = n0 - len(ms2)
    cn = re.search(r'"coinGain"\s*:\s*"?(-?\d+)"?', r2.text)
    msg = "coinGain=%s" % (cn.group(1) if cn else "?")
    if verbose:
        print("完成 %d 個  %s" % (done, msg), flush=True)
        print("level=%s  exp=%s" % (_bp2.get("level"), _bp2.get("exp")), flush=True)
    return True, msg, done


def _pick(ms, need21, need100):
    """挑下一個要刷的槽。檔位是鎖死的，不會跨檔。

    實測規則：
        50 槽  → 刷新只會出 50 / 100
        100 槽 → 刷新只會出 50 / 100
        300 槽 → 刷新只會出 300（tpl12 / tpl21 / tpl22）

    所以：
      · 要 tpl21 → 只能刷 300 槽，沒有 300 槽就是做不到
      · 要 100EXP → 只能刷 50 槽（刷 100 槽只會變回 50，白花錢）

    優先序（省金幣）：
      ① 非 tpl21 的 300EXP 槽 → 換成 tpl21
      ② 50EXP 槽               → 換成 100EXP
    """
    def ok(m):
        """可以拿去刷的槽：未完成、且不是已達標的模板。"""
        if m.get("isCompleted"):
            return False
        if exp_of(m) >= 300:
            return tpl_of(m) != 21          # tpl21 鎖死，絕不刷
        if exp_of(m) == 100:
            return False                    # 已合格，鎖死
        return True                         # 50 檔可以刷

    # ① 要 tpl21：只挑「非 tpl21 的 300 槽」
    if need21 > 0:
        x = [m for m in ms if exp_of(m) >= 300 and tpl_of(m) != 21 and ok(m)]
        if x:
            return x[0]

    # ② 要 100EXP：只挑「50 槽」（100 槽刷了只會變回 50，鎖死不碰）
    if need100 > 0:
        x = [m for m in ms if exp_of(m) == 50 and ok(m)]
        if x:
            return x[0]

    # 沒有可刷的就收手，不會拿已合格的東西去冒險
    return None


def goal(c, want100=7, want21=1, budget=0, max_spend=50):
    """一直刷到「want100 個 100EXP + want21 個 tpl21」。

    budget     : 最多刷幾次，0 = 用 max_spend 當上限
    max_spend  : 預算上限（次數），每次刷新 100 萬金幣，預設 50 次 = 5000 萬

    重點：任務槽不一定滿 8 個。若 want100 + want21 超過實際槽數，
    自動按實際槽數封頂，避免為了湊不存在的數量而把已經合格的 100EXP 刷掉。
    """
    if budget <= 0:
        budget = max_spend
    print("預算上限：%d 次（每次 100 萬，最多花 %d 萬金幣）" % (budget, budget * 100), flush=True)

    used = 0
    stall = 0          # 連續幾輪沒有任何進展
    r300 = 0           # 300 槽被刷了幾次（防止一直刷不到 tpl21）
    MAX_STALL = 6      # 連續 6 輪沒進展就停
    MAX_300 = 30       # 300 槽最多刷 30 次（約 3000 萬），還沒出 tpl21 就停
    while used < budget:
        _bp, ms = info(c)
        if not ms:
            print("沒有任務（冷卻中）", flush=True)
            return False
        if stall >= MAX_STALL:
            print("連續 %d 輪沒有任何進展 -> 停手（避免空轉燒金幣）" % stall, flush=True)
            return False
        if r300 >= MAX_300:
            print("300 槽已刷 %d 次仍未出 tpl21 -> 停手" % r300, flush=True)
            return False
        total = len(ms)
        # 300 檔只要 tpl21：場上有幾個 300 槽，就要幾個 tpl21。
        # 使用者明確要求「300 槽只要 21，其他兩個(tpl12/tpl22)都要刷掉」，
        # 所以 w21 至少等於場上 300 槽的數量，tpl12/tpl22 全部換成 tpl21。
        n300 = sum(1 for m in ms if exp_of(m) >= 300)
        # tpl21 在場上只能有一個（同一個模板不會同時出現兩次）。
        # 所以就算場上有 2、3 個 300 槽，目標也只能是 1 個 tpl21。
        # 若不封頂，會永遠缺一個而無限刷、燒光金幣。
        w21 = max(want21, n300 if n300 > 0 else 0)
        w21 = min(w21, 1, total)
        # 關鍵：實測確認 50/100 槽刷新不會跳出 300EXP。
        # 場上連一個 300EXP 槽都沒有時，tpl21 目標就不可能達成，
        # 自動放棄它，專心把 50 刷成 100，別拿金幣去賭死路。
        has300 = any(exp_of(m) >= 300 for m in ms)
        if w21 > 0 and not has300:
            print("本批任務沒有 300EXP 槽 -> 刷不出 tpl21，改為只把 100EXP 刷滿",
                  flush=True)
            w21 = 0
        w100 = min(want100, max(0, total - w21))
        n100 = sum(1 for m in ms if exp_of(m) == 100)
        n21 = sum(1 for m in ms if exp_of(m) >= 300 and tpl_of(m) == 21)
        if n100 >= w100 and n21 >= w21:
            print("達標：共 %d 槽，100EXP %d/%d，tpl21 %d/%d（用了 %d 次）"
                  % (total, n100, w100, n21, w21, used), flush=True)
            return True
        before = (n100, n21)
        tgt = _pick(ms, max(0, w21 - n21), max(0, w100 - n100))
        if tgt is None:
            if n21 < w21:
                print("缺 tpl21，但場上沒有可刷的槽（沒有 300 檔或已刷完）", flush=True)
            else:
                print("沒有可刷的槽（100EXP %d/%d，tpl21 %d/%d）"
                      % (n100, w100, n21, w21), flush=True)
            return False
        b4 = desc(tgt)
        okk, err, new = refresh(c, tgt["missionId"])
        used += 1
        if not okk:
            print("[%d] X %s" % (used, err), flush=True)
            if "Insufficient coin" in err:
                return False
            time.sleep(2)
            continue
        if exp_of(tgt) >= 300:
            r300 += 1
        hit = ""
        if new and exp_of(new) >= 300 and tpl_of(new) == 21:
            hit = "  **tpl21!"
        elif new and exp_of(new) == 100:
            hit = "  OK"
        # 有沒有進展：不合格的變合格，才算
        if hit:
            stall = 0
        else:
            stall += 1
        print("[%d] %s  %s -> %s%s%s" % (
            used, tgt["missionId"][:8], b4,
            desc(new) if new else "?",
            hit, "" if hit else "  (無進展 %d/%d)" % (stall, MAX_STALL)), flush=True)
        time.sleep(0.7)

    print("已達預算上限 %d 次（花費約 %d 萬金幣），停手" % (budget, budget), flush=True)
    return False


def next_cd(c):
    try:
        r = c["api"]("/v2/battlePass/info", None, "v2/user/login")
        m = re.search(r'"nextMissionCountDown"\s*:\s*(\d{9,})', r.text)
        if m and int(m.group(1)) > 1000000000:
            return int(m.group(1))
    except Exception:
        pass
    return None


def fmt_wait(ts):
    left = max(0, ts - int(time.time()))
    h, r = divmod(left, 3600)
    mi, s = divmod(r, 60)
    if h:
        return "%d小時%02d分" % (h, mi)
    if mi:
        return "%d分%02d秒" % (mi, s)
    return "%d秒" % s


def _save(bp, ms):
    try:
        st = {
            "updatedAt": int(time.time()), "seasonId": bp.get("seasonId"),
            "level": bp.get("level"), "exp": bp.get("exp"),
            "missions": [{
                "id": m["missionId"], "tpl": tpl_of(m), "exp": exp_of(m),
                "progress": m.get("progress"), "max": m.get("maxProgress"),
                "desc": TPL.get(tpl_of(m), "?"), "ok": qualified(m),
            } for m in ms],
        }
        with open(os.path.join(HERE, "data", "bp_state.json"), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def run(uid=None, want100=7, want21=1, cycles=0, mode="auto", max_spend=50):
    c = _core(uid)

    if mode == "list":
        bp, ms = info(c)
        n100 = sum(1 for m in ms if exp_of(m) == 100)
        n21 = sum(1 for m in ms if exp_of(m) >= 300 and tpl_of(m) == 21)
        print("season=%s level=%s exp=%s" % (
            bp.get("seasonId"), bp.get("level"), bp.get("exp")), flush=True)
        print("100EXP x%d  tpl21 x%d  共%d槽" % (n100, n21, len(ms)), flush=True)
        print("（[5combo] = tpl21，300EXP 只要這一種）", flush=True)
        for m in ms:
            print("  %-10s %-30s %s" % (
                m["missionId"][:10], desc(m), "OK" if qualified(m) else "刷"), flush=True)
        _save(bp, ms)
        return 0

    if mode == "goal":
        ok = goal(c, want100, want21, 0, max_spend)
        bp, ms = info(c)
        _save(bp, ms)
        return 0 if ok else 1

    if mode == "done":
        ok, _msg, _done = complete(c)
        bp, ms = info(c)
        _save(bp, ms)
        return 0 if ok else 1

    n = 0
    total = 0
    while cycles == 0 or n < cycles:
        n += 1
        print("── 第 %d 輪 ──" % n, flush=True)
        _bp, ms = info(c)
        if not ms:
            ts = next_cd(c)
            if ts and ts > int(time.time()):
                print("任務已空，新任務倒數 %s" % fmt_wait(ts), flush=True)
                while ts > int(time.time()):
                    time.sleep(min(12, ts - int(time.time())))
            else:
                print("任務已空，等 60 秒", flush=True)
                time.sleep(60)
            continue
        goal(c, want100, want21, 0)
        ok, msg, done = complete(c, False)
        total += done
        print("完成 %d 個  %s" % (done, msg), flush=True)
        bp, ms = info(c)
        _save(bp, ms)
        if not ok or done <= 0:
            print("無進展，停止", flush=True)
            break
        ts = next_cd(c)
        if ts and ts > int(time.time()):
            print("等新任務：%s" % fmt_wait(ts), flush=True)
            while ts > int(time.time()):
                time.sleep(min(12, ts - int(time.time())))
        else:
            time.sleep(8)
    print("總計完成 %d 個任務" % total, flush=True)
    return 0