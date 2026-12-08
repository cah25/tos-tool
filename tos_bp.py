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

TPL = {
    21: "300EXP/5進度", 22: "300EXP/?進度", 12: "300EXP/250進度",
    17: "100EXP/10進度", 18: "100EXP/80進度", 4: "100EXP/200進度",
    6: "50EXP/40進度", 5: "50EXP/85進度",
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
    t = tpl_of(m)
    return "tpl%-3s %-14s %s/%s" % (
        t, TPL.get(t, "?"), m.get("progress"), m.get("maxProgress"))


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
    if need21 > 0:
        x = [m for m in ms if exp_of(m) >= 300 and tpl_of(m) != 21]
        if x:
            return x[0]
    if need100 > 0:
        x = [m for m in ms if exp_of(m) == 50]
        if x:
            return x[0]
    if need21 > 0:
        x = [m for m in ms if exp_of(m) == 100]
        if x:
            return x[0]
    return None


def goal(c, want100=7, want21=1, budget=0):
    """一直刷到「want100 個 100EXP + want21 個 tpl21」。budget=0 不限。"""
    used = 0
    while budget == 0 or used < budget:
        _bp, ms = info(c)
        n100 = sum(1 for m in ms if exp_of(m) == 100)
        n21 = sum(1 for m in ms if exp_of(m) >= 300 and tpl_of(m) == 21)
        if n100 >= want100 and n21 >= want21:
            print("達標：100EXP %d，tpl21 %d（用了 %d 次）" % (n100, n21, used), flush=True)
            return True
        tgt = _pick(ms, max(0, want21 - n21), max(0, want100 - n100))
        if tgt is None:
            print("沒有可刷的槽", flush=True)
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
        hit = ""
        if new and exp_of(new) >= 300 and tpl_of(new) == 21:
            hit = "  **tpl21!"
        elif new and exp_of(new) == 100:
            hit = "  OK"
        print("[%d] %s  %s -> %s%s" % (
            used, tgt["missionId"][:8], b4, desc(new) if new else "?", hit), flush=True)
        time.sleep(0.7)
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


def run(uid=None, want100=7, want21=1, cycles=0, mode="auto"):
    c = _core(uid)

    if mode == "list":
        bp, ms = info(c)
        n100 = sum(1 for m in ms if exp_of(m) == 100)
        n21 = sum(1 for m in ms if exp_of(m) >= 300 and tpl_of(m) == 21)
        print("season=%s level=%s exp=%s" % (
            bp.get("seasonId"), bp.get("level"), bp.get("exp")), flush=True)
        print("100EXP x%d  tpl21 x%d  共%d槽" % (n100, n21, len(ms)), flush=True)
        for m in ms:
            print("  %-10s %-30s %s" % (
                m["missionId"][:10], desc(m), "OK" if qualified(m) else "刷"), flush=True)
        _save(bp, ms)
        return 0

    if mode == "goal":
        ok = goal(c, want100, want21, 0)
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