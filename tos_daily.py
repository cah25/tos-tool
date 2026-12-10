#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
神魔之塔 · 每日自动领取（服务端常驻）
=====================================
包含：
  1. 每日签到奖励      POST /api/user/dailyCheckin
  2. 召唤师基地好友礼物 POST /api/v2/secretBase/lounge/friend/collectGift

用法：
  python3 tos_daily.py once              # 跑一次
  python3 tos_daily.py loop              # 常驻（默认 15 分钟一轮）
  python3 tos_daily.py loop 5            # 常驻，5 分钟一轮
  python3 tos_daily.py status            # 看上次结果
"""
import os, sys, json, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

STATE = os.path.join(HERE, "data", "daily_state.json")
DEFAULT_INTERVAL = 15      # 分钟


# ────────────────────────────────────────────────
# 载入 tos_core（沿用 cli.py 的 exec 方式）
# ────────────────────────────────────────────────
def load_core():
    import re
    src = open(os.path.join(HERE, "tos_core.py"), encoding="utf-8").read()
    i = src.find("class TOSBot")
    if i < 0:
        raise RuntimeError("tos_core.py 里找不到 class TOSBot")
    code = src[:i]
    code = re.sub(r"^\s*import\s+tkinter.*$", "", code, flags=re.M)
    code = re.sub(r"^\s*from\s+tkinter.*$", "", code, flags=re.M)
    ns = {"__file__": os.path.join(HERE, "tos_core.py"),
          "__name__": "tos_core"}
    exec(compile(code, "tos_core", "exec"), ns)
    return ns


def bind_account(ns):
    """把 data/accounts.json 第一个可用账号绑进 ns"""
    p = os.path.join(HERE, "data", "accounts.json")
    if not os.path.exists(p):
        raise RuntimeError("找不到 data/accounts.json")
    with open(p, encoding="utf-8") as _f:
        accs = json.load(_f)
    if isinstance(accs, dict):
        accs = list(accs.values())
    if not accs:
        raise RuntimeError("accounts.json 是空的")
    a = accs[0]
    # 必需字段（cookie 可缺，部分账号没存）
    need = ("uid", "session", "jwt", "deviceKey", "uniqueKey")
    miss = [k for k in need if not a.get(k)]
    if miss:
        raise RuntimeError("账号缺字段: %s" % miss)
    payload = {
        "uid": a["uid"], "session": a["session"], "jwt": a["jwt"],
        "cookie": a.get("cookie", ""), "deviceKey": a["deviceKey"],
        "uniqueKey": a["uniqueKey"],
        "loginToken": a.get("loginToken", ""),
    }
    # 有就一起绑，能让 SYS_INFO / CARD_UPDATED 跟账号一致
    for k_src, k_dst in (("sysInfo", "sysInfo"), ("cardGuid", "cardGuid"),
                         ("level", "level")):
        if a.get(k_src):
            payload[k_dst] = a[k_src]
    ns["switch_account"](payload)
    return a




def _as_dict(r):
    """api() 可能返回 Response 或 dict，统一成 dict"""
    if isinstance(r, dict):
        return r
    try:
        return r.json()
    except Exception:
        try:
            import json as _j
            return _j.loads(r.text)
        except Exception:
            return {"respond": 0, "error": "unparsable response: %r" % (str(r)[:120],)}


# ────────────────────────────────────────────────
# 三个动作
# ────────────────────────────────────────────────
def do_checkin(ns):
    """每日签到"""
    r = _as_dict(ns["api"]("/user/dailyCheckin", {},
                  lp="v2/secretBase/lounge/friend/collectGift", lt="330"))
    ok = r.get("respond") == 1
    info = {}
    if ok:
        u = r.get("user") or {}
        info = {
            "diamond": u.get("diamond"),
            "coin": u.get("coin"),
            "stamina": u.get("stamina"),
            "lastCheckin": u.get("lastCheckin") or u.get("lastCheckIn"),
        }
    return ok, r, info


def do_base_list(ns):
    """基地列表（领取前必须先拉，服务器要求 lastRequestPath 链）"""
    r = _as_dict(ns["api"]("/v2/secretBase/list", {}, lp="v2/user/login", lt="1320"))
    ok = r.get("respond") == 1
    info = {}
    if ok:
        sb = r.get("secretBaseRecord") or {}
        lg = sb.get("lounge") or {}
        gift = r.get("secretBaseFriendGiftRecord") or {}
        info = {
            "loungeLevel": lg.get("level"),
            "giftPending": gift.get("giftList") if isinstance(gift, dict) else None,
            "updated": r.get("updatedKeyList"),
        }
    return ok, r, info


def do_collect(ns):
    """召唤师基地 · 好友礼物领取"""
    r = _as_dict(ns["api"]("/v2/secretBase/lounge/friend/collectGift", {},
                  lp="v2/secretBase/list", lt="290"))
    ok = r.get("respond") == 1
    info = {}
    if ok:
        ud = r.get("userData") or {}
        nl = ud.get("isNewList") or {}
        info = {
            "secretBaseFriendGift": nl.get("secretBaseFriendGift"),
            "newNormalReward": nl.get("newNormalReward"),
            "updated": r.get("updatedKeyList"),
        }
    return ok, r, info


# ────────────────────────────────────────────────
# 一轮
# ────────────────────────────────────────────────
def run_once(verbose=True, ns=None, acc=None, uid=None,
             do_checkin_flag=True, do_gift_flag=True):
    t0 = time.time()
    out = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": []}
    try:
        if ns is None:
            ns = load_core()
        if acc is None:
            acc = bind_account(ns)
        out["uid"] = acc.get("uid")
        if verbose:
            print("账号 %s" % acc.get("uid"))

        # 必须先续期，否则服务器回 "You have signed in another device."
        if "relogin" in ns:
            try:
                ok, msg = ns["relogin"]()
                out["relogin"] = {"ok": bool(ok), "msg": msg}
                if verbose:
                    print("  续期     %s %s" % ("OK" if ok else "FAIL", msg or ""))
            except Exception as e:
                out["relogin"] = {"ok": False, "msg": str(e)}
                if verbose:
                    print("  续期     异常 %s" % e)

        tasks = []
        if do_checkin_flag:
            tasks.append(("签到", do_checkin))
        if do_gift_flag:
            tasks.append(("基地列表", do_base_list))
            tasks.append(("基地领取", do_collect))
        for name, fn in tasks:
            try:
                ok, raw, info = fn(ns)
                out["steps"].append({"name": name, "ok": ok,
                                     "respond": (raw or {}).get("respond") if isinstance(raw, dict) else None,
                                     "info": info})
                if verbose:
                    print("  %-6s %s  %s" % (name, "OK" if ok else "FAIL", info))
            except Exception as e:
                out["steps"].append({"name": name, "ok": False, "error": str(e)})
                if verbose:
                    print("  %-6s 异常 %s" % (name, e))
    except Exception as e:
        out["error"] = str(e)
        if verbose:
            print("整体失败: %s" % e)
            traceback.print_exc()

    out["cost"] = round(time.time() - t0, 2)
    save_state(out)
    if verbose:
        print("耗时 %.2fs" % out["cost"])
    return out


def save_state(out):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    hist = []
    if os.path.exists(STATE):
        try:
            with open(STATE, encoding="utf-8") as _f:
                hist = json.load(_f).get("history", [])
        except Exception:
            hist = []
    hist.append(out)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as _f:
        json.dump({"last": out, "history": hist[-200:]},
                  _f, ensure_ascii=False, indent=2)


def show_status():
    if not os.path.exists(STATE):
        print("还没有运行记录")
        return
    with open(STATE, encoding="utf-8") as _f:
        d = json.load(_f)
    last = d.get("last") or {}
    print("最后一次: %s  耗时 %ss" % (last.get("ts"), last.get("cost")))
    for s in last.get("steps", []):
        print("  %-6s %s  %s" % (s["name"], "OK" if s.get("ok") else "FAIL",
                                 s.get("info") or s.get("error") or ""))
    print("历史 %d 轮" % len(d.get("history", [])))


def loop(minutes=DEFAULT_INTERVAL, rounds=0, do_checkin_flag=True, do_gift_flag=True):
    print("常驻启动：每 %d 分钟一轮   Ctrl+C 停止" % minutes)
    n = 0
    while True:
        n += 1
        print("\n── 第 %d 轮 %s ──" % (n, time.strftime("%Y-%m-%d %H:%M:%S")))
        try:
            run_once(do_checkin_flag=do_checkin_flag, do_gift_flag=do_gift_flag)
        except Exception:
            traceback.print_exc()
        if rounds and n > rounds:
            print("已跑完 %d 轮" % rounds)
            return
        nxt = time.strftime("%H:%M:%S", time.localtime(time.time() + minutes*60))
        print("下一轮 %s" % nxt)
        try:
            time.sleep(minutes * 60)
        except KeyboardInterrupt:
            print("\n已停止")
            return


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "once"
    if cmd == "once":
        r = run_once()
        sys.exit(0 if not r.get("error") else 1)
    elif cmd == "loop":
        m = int(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_INTERVAL
        loop(m)
    elif cmd == "status":
        show_status()
    else:
        print(__doc__)
