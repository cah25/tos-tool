#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神魔之塔 雲端工具 v10.6 — 命令列入口（GitHub Actions 用）

用法:
  python3 cli.py open <數量>                              開箱 N 個帳號（自動申請公會，若設了 GUILD_ID）
  python3 cli.py farm <輪數> [uid] [floor] [recover] [waves]
                                                          刷關
                                                            floor   自訂關卡 ID，省略則固定模式（reset→7640→7707）
                                                            recover diamond / item / none   回體方式
                                                            waves   關卡波數，0 = 自動偵測
  python3 cli.py donate [uid] [金額] [once|all] [leave|keep]
                                                          捐獻金幣
                                                            金額預設 50000000（5000 萬）
                                                            once = 只捐一次　all = 捐到不能捐（預設）
                                                            leave = 捐完退出公會
  python3 cli.py leave [uid]                              退公會
  python3 cli.py join [uid]                               申請加入公會
  python3 cli.py guild [uid]                              查詢目前是否在目標公會
  python3 cli.py floors [章節stage]                       列出所有關卡 ID（含體力與波數）
  python3 cli.py chapters                                 列出所有章節（含關卡數與體力）
  python3 cli.py fch <輪數> <章節1,章節2> [uid] [recover]   章節模式刷關（每輪打所有勾選關卡）
  python3 cli.py stamina [uid]                            查體力與體力藥水
  python3 cli.py diamond [uid]                            查魔法石（留空=全部帳號）
  python3 cli.py reapply [公會ID]                         對未加入的帳號重新申請
  python3 cli.py logs [farm|fail]                         顯示日誌
  python3 cli.py delete <uid>                             刪除指定帳號
  python3 cli.py delete fail                              清除失敗帳號
  python3 cli.py status                                   列出帳號
  python3 cli.py import <HAR 路徑或 base64>               匯入帳號
  python3 cli.py probe [uid]                              探測帳號狀態
  python3 cli.py bp list [uid]                            戰鬥通行證：列出當前 8 個任務
  python3 cli.py bp goal [uid] [want100] [want21]         戰鬥通行證：刷到「N個100EXP + M個tpl21」達標
  python3 cli.py bp done [uid]                            戰鬥通行證：一鍵完成（回傳 10 波戰鬥資料）
  python3 cli.py bp auto [uid] [want100] [want21] [cycles]  戰鬥通行證：刷→完成→等冷卻 全自動
  python3 cli.py daily [uid] [rounds] [interval] [checkin] [gift]
                                                          每日簽到 + 召喚師基地好友禮物
                                                            rounds   跑幾輪（預設 1）
                                                            interval 每輪間隔分鐘（預設 0）
                                                            checkin  yes/no（預設 yes）
                                                            gift     yes/no（預設 yes）

環境變數:
  GUILD_ID        目標公會 ID（也接受 tos_config.json 的 values.GUILD_ID）
  DONATE_TIER     預設捐獻金額（黃金數 × 1000）
"""
import sys, os, json, glob, time, shutil, subprocess, re

SERVER_VERSION = "v10.6"
HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "tos_core.py")
DATA = os.path.join(HERE, "data", "accounts.json")
OUT = os.path.join(HERE, "out")
WORKERS = int(os.environ.get("TOS_WORKERS", "10"))


def load_accounts():
    try:
        with open(DATA, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except Exception:
        return []


def save_accounts(lst):
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(lst, f, ensure_ascii=False, indent=2)


def cmd_open(n):
    """並發開箱 n 個帳號"""
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    print("開始開箱 %d 個（每批 %d 個並發）…" % (n, WORKERS), flush=True)

    existing = load_accounts()
    have = {str(a.get("uid")) for a in existing}
    added = 0
    done = 0
    results = []

    def launch(i):
        out = os.path.join(OUT, "%03d.json" % i)
        p = subprocess.Popen([sys.executable, CORE, "--worker", str(i), out],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=HERE)
        return {"seq": i, "p": p, "out": out}

    remaining = list(range(1, n + 1))
    running = []
    while remaining or running:
        while remaining and len(running) < WORKERS:
            i = remaining.pop(0)
            running.append(launch(i))
            time.sleep(0.2)
        for item in list(running):
            if item["p"].poll() is None:
                continue
            running.remove(item)
            done += 1
            res = None
            try:
                with open(item["out"], encoding="utf-8") as f:
                    res = json.load(f)
            except Exception:
                pass
            if res and res.get("ok") and str(res.get("uid")) not in have:
                have.add(str(res["uid"]))
                added += 1
                results.append({
                    "uid": res.get("uid", ""), "session": res.get("session", ""),
                    "jwt": res.get("jwt", ""), "deviceKey": res.get("device", ""),
                    "uniqueKey": res.get("uniqueKey", ""),
                    "sysInfo": res.get("sysInfo", ""),
                    "cardGuid": res.get("cardGuid", ""),
                    "level": res.get("level", ""), "diamond": res.get("diamond"),
                    "aaMode": "new",
                    "createdAt": int(time.time()),
                })
                print("[%d/%d] ✅ uid=%s 魔法石=%s Lv%s" % (
                    done, n, res.get("uid"), res.get("diamond"), res.get("level")), flush=True)
            else:
                print("[%d/%d] ❌ %s" % (done, n, (res or {}).get("err", "無輸出")), flush=True)
        time.sleep(0.5)

    if results:
        save_accounts(existing + results)
    print("\n完成：成功新增 %d / %d 個，帳號庫共 %d 筆" % (
        added, n, len(load_accounts())), flush=True)
    return 0 if added else 1


STATE = os.path.join(HERE, "data", "farm_state.json")


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def git_commit(msg):
    """把 data/ 推回倉庫，讓下一輪接力。"""
    if not os.path.isdir(os.path.join(HERE, ".git")):
        return                     # 本機測試沒有 .git，直接跳過
    try:
        subprocess.run(["git", "add", "data"], cwd=HERE, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        r = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=HERE,
                           capture_output=True, text=True)
        if not (r.stdout or "").strip():
            return
        subprocess.run(["git", "commit", "-m", msg], cwd=HERE, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "push"], cwd=HERE, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("　已回寫進度到倉庫", flush=True)
    except Exception:
        pass


def load_cfg():
    """讀設定：公會 ID 等。優先環境變數，其次 tos_config.json。"""
    try:
        from types import SimpleNamespace
    except Exception:
        SimpleNamespace = None
    gid = (os.environ.get("GUILD_ID") or "").strip()
    tier = (os.environ.get("DONATE_TIER") or "").strip()
    if not gid or not tier:
        try:
            j = json.load(open(os.path.join(HERE, "tos_config.json"), encoding="utf-8"))
            v = j.get("values") or {}
            gid = gid or str(v.get("GUILD_ID") or "").strip()
            tier = tier or str(v.get("DONATE_TIER") or "").strip()
        except Exception:
            pass
    return SimpleNamespace(guild_id=gid, donate_tier=int(tier) if tier.isdigit() else 50000000)


def import_core():
    """載入 tos_core（含 tkinter 容錯），回傳命名空間。"""
    import re as _re
    src = open(CORE, encoding="utf-8").read()
    cut = src.find("class TOSBot")
    code = _re.sub(r"^import tkinter.*$|^from tkinter.*$", "", src[:cut], flags=_re.M)
    ns = {"__file__": CORE, "APP_DIR": HERE}
    exec(compile(code, "core", "exec"), ns)
    return ns


def pick_account(accs, uid=None):
    if uid:
        for a in accs:
            if str(a.get("uid")) == str(uid):
                return a
        return None
    # 預設挑最近建的那個
    return accs[-1] if accs else None


def cmd_farm(rounds, uid=None, floor_id=None, waves=4, recover="diamond"):
    """刷關（統一走 tos_core.farm_account，跟 fch 同一套邏輯）。
    floor_id=None → 固定模式（reset → 7640 → 7707）
    floor_id 有值 → 自訂關卡
    """
    core = import_core()
    accs = load_accounts()
    acc = pick_account(accs, uid)
    if not acc:
        msg = "帳號庫是空的：先按「▶ 開始開箱」或「解析並加入帳號」匯入 HAR"
        st = load_state()
        st["lastError"] = msg
        st["updatedAt"] = int(time.time())
        save_state(st)
        print(msg, flush=True)
        return 1

    st = load_state()
    st["uid"] = acc.get("uid")
    st.setdefault("rounds", 0)
    st.setdefault("coin", 0)
    st.setdefault("exp", 0)
    st["floorId"] = floor_id or "7640"
    st["lastRun"] = int(time.time())
    st["startedRun"] = int(time.time())
    st["thisRun"] = 0
    st["thisRunTarget"] = rounds
    st["updatedAt"] = int(time.time())
    st.pop("finishedAt", None)
    st.pop("lastError", None)
    st["thisCoin"] = 0
    st["thisExp"] = 0
    st["level"] = acc.get("level") or ""
    st["lastLog"] = ["[啟動] UID %s，目標 %d 輪，回體=%s" % (acc.get("uid"), rounds, recover)]
    save_state(st)

    def _on_round(done, target, coin, exp, level, extra):
        """farm_account 每 3 輪回呼一次：(已完成, 目標, 累計金幣, 累計經驗, 等級, {speed,stamina,coinNow})"""
        try:
            cur = load_state()
            cur["thisRun"] = done
            cur["thisRunTarget"] = target
            cur["thisCoin"] = coin
            cur["thisExp"] = exp
            if level:
                cur["level"] = str(level)
            ex = extra or {}
            for k in ("speed", "stamina", "coinNow"):
                if ex.get(k) is not None:
                    cur[k] = ex[k]
            cur["updatedAt"] = int(time.time())
            save_state(cur)
        except Exception:
            pass

    res = core["farm_account"](
        acc.get("uid"), rounds, floor_id,
        int(waves) if waves else 0,
        on_round=_on_round,
        until_no_diamond=(recover == "none"),
        recover=recover,
    )

    cur = load_state()
    cur["rounds"] = cur.get("rounds", 0) + int(res.get("rounds") or 0)
    cur["coin"] = cur.get("coin", 0) + int(res.get("coin") or 0)
    cur["exp"] = cur.get("exp", 0) + int(res.get("exp") or 0)
    cur["thisRun"] = int(res.get("rounds") or 0)
    cur["thisCoin"] = int(res.get("coin") or 0)
    cur["thisExp"] = int(res.get("exp") or 0)
    if res.get("level"):
        cur["level"] = str(res["level"])
    cur["updatedAt"] = int(time.time())
    cur["finishedAt"] = int(time.time())
    if not res.get("ok"):
        cur["lastError"] = str(res.get("error") or "未知錯誤")[:200]
    save_state(cur)

    print("=== 完成：%s 輪　金幣 +%s　經驗 +%s　Lv%s ===" % (
        res.get("rounds"), format(int(res.get("coin") or 0), ","),
        format(int(res.get("exp") or 0), ","), res.get("level")), flush=True)
    if not res.get("ok"):
        print("錯誤：%s" % res.get("error"), flush=True)
        return 1
    return 0

def cmd_import(b64_or_path):
    """匯入前端解析好的帳號（base64 或檔案路徑）。"""
    import base64 as _b64
    raw = None
    if os.path.isfile(b64_or_path):
        txt = open(b64_or_path, encoding="utf-8").read().strip()
    else:
        txt = (b64_or_path or "").strip()
    try:
        raw = _b64.b64decode(txt + "=" * (-len(txt) % 4)).decode("utf-8")
    except Exception:
        try:
            raw = txt
        except Exception:
            pass
    if not raw:
        print("無法解碼輸入", flush=True)
        return 1
    try:
        info = json.loads(raw)
    except Exception as ex:
        print("JSON 解析失敗：%s" % str(ex)[:80], flush=True)
        return 1
    if not info.get("uid") or not info.get("session"):
        print("缺少 uid 或 session", flush=True)
        return 1

    acc = {
        "uid": str(info.get("uid")), "session": info.get("session", ""),
        "jwt": info.get("jwt", ""), "cookie": info.get("cookie", ""),
        "deviceKey": info.get("deviceKey", ""),
        "uniqueKey": info.get("uniqueKey", ""),
        "loginToken": info.get("loginToken", ""),
        "sysInfo": info.get("sysInfo", ""),
        "cardUpdated": info.get("cardUpdated", ""),
        # 版本隨 HAR 自動更新（不用再手改常數）
        "version": info.get("version", ""),
        "versionKey": info.get("versionKey", ""),
        "revision": info.get("revision", ""),
        "cardGuid": info.get("cardGuid", ""),
        "aaMode": "template",                 # 用 HAR 裡的隊伍
        "templates": info.get("templates") or {},
        "level": "", "name": "",
        "createdAt": int(time.time()),
    }
    accs = load_accounts()
    for i, a in enumerate(accs):
        if str(a.get("uid")) == acc["uid"]:
            acc["createdAt"] = a.get("createdAt") or acc["createdAt"]
            accs[i] = acc
            break
    else:
        accs.append(acc)
    save_accounts(accs)
    print("已匯入 UID %s（模板：%s），帳號庫共 %d 筆" % (
        acc["uid"], ",".join(k for k in acc["templates"] if acc["templates"][k]) or "無",
        len(accs)), flush=True)
    return 0


def cmd_probe(uid=None):
    """環境探測：用同一帳號試多個關卡，判斷是不是 IP／環境問題。"""
    accs = load_accounts()
    acc = pick_account(accs, uid)
    if not acc:
        st = load_state()
        st["lastError"] = "帳號庫是空的"
        st["updatedAt"] = int(time.time())
        save_state(st)
        print("沒有帳號", flush=True)
        return 1
    core = import_core()
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    apply_account = core["apply_account"]
    api = core["api"]
    get_aa = core["get_aa"]
    get_team = core["get_team"]
    find_helper = core["find_helper"]
    apply_account(acc)

    lines = []
    # 基本連通
    try:
        t = api("/v2/user/login", {"type": "device", "deviceKey": core["DEVICE_KEY"],
                                   "uniqueKey": acc.get("uniqueKey", "")}, "floor/complete").text
        m = re.search(r'"diamond":"?(\\d+)', t)
        lines.append("LOGIN_OK diamond=%s" % (m.group(1) if m else "?"))
    except Exception as e:
        lines.append("LOGIN_FAIL %s" % str(e)[:60])

    for fid in ("7640", "13033", "7297", "12960"):
        try:
            hu, hc = find_helper(fid, "v2/floor/complete")
            if not hc or hc.rstrip().endswith("|"):
                hu, hc = hu or "0", core["DEFAULT_HELPER_CARD"]
            p = dict(core["TPL_ENTER"])
            p.update({"floorId": fid, "team": get_team()[0], "teamId": get_team()[1],
                      "aa": get_aa(fid), "helperUid": hu, "clientHelperCard": hc})
            r = api("/floor/enter", p, "v2/floor/complete")
            j = r.json()
            has = bool(re.search(r'"floorHash":"([a-f0-9]{32})"', r.text))
            lines.append("%s respond=%s hash=%s %s" % (
                fid, j.get("respond"), "Y" if has else "N",
                str(j.get("errorMessage", ""))[:50]))
        except Exception as e:
            lines.append("%s EXC %s" % (fid, str(e)[:50]))
        time.sleep(0.5)

    st = load_state()
    st["lastLog"] = lines
    st["updatedAt"] = int(time.time())
    save_state(st)
    git_commit("環境探測")
    for ln in lines:
        print(ln, flush=True)
    return 0


def cmd_status():
    accs = load_accounts()
    print("帳號庫：%d 筆" % len(accs))
    for a in accs:
        print("  UID %-12s Lv%-4s 魔法石%-5s %s" % (
            a.get("uid"), a.get("level"), a.get("diamond"), a.get("createdAt")))
    return 0


def cmd_donate(cfg, uid=None, tier=50000000, all_mode=True, leave_after=False):
    """對帳號捐獻金幣（all_mode=True 捐到不能捐）。"""
    core = import_core()
    accs = load_accounts()
    acc = pick_account(accs, uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    got = core.get("donate_all") if all_mode else core.get("donate")
    if not got:
        print("tos_core 缺少捐獻函式", flush=True)
        return 1
    gid = str(cfg.guild_id or "").strip()
    if not gid:
        print("沒有設定公會 ID", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    if all_mode:
        times, total = core["donate_all"](gid, tier, acc.get("uniqueKey"),
                                          max_times=200,
                                          log=lambda m: print("   " + str(m), flush=True))
    else:
        ok, info = core["donate"](gid, tier, acc.get("uniqueKey"))
        times, total = (1, tier) if ok else (0, 0)
        print("   " + str(info), flush=True)
    print("UID %s 捐 %d 次，合計 %s" % (acc.get("uid"), times, format(total, ",")), flush=True)
    if leave_after and total > 0:
        ok, info = core["leave_guild"](gid, acc.get("uniqueKey"))
        print("   退公會：%s" % info, flush=True)
    return 0


def cmd_leave(cfg, uid=None):
    """退出公會。"""
    core = import_core()
    acc = pick_account(load_accounts(), uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    ok, info = core["leave_guild"](str(cfg.guild_id or "").strip(), acc.get("uniqueKey"))
    print("UID %s 退公會：%s" % (acc.get("uid"), info), flush=True)
    return 0


def cmd_join(cfg, uid=None):
    """申請加入公會。"""
    core = import_core()
    acc = pick_account(load_accounts(), uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    ok, info = core["join_guild"](str(cfg.guild_id or "").strip())
    print("UID %s 申請：%s" % (acc.get("uid"), info), flush=True)
    return 0


def cmd_guild(cfg, uid=None):
    """查詢帳號目前在不在目標公會。"""
    core = import_core()
    acc = pick_account(load_accounts(), uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    gid = str(cfg.guild_id or "").strip()
    cur = core["query_member_guild"](acc.get("uniqueKey"))
    print("UID %s 目前 guildId=%s（目標 %s）→ %s" % (
        acc.get("uid"), cur, gid, "已在公會" if cur == gid else "未加入"), flush=True)
    return 0


def cmd_delete(uid=None, only_failed=False):
    """刪除帳號（only_failed=True 只刪失敗紀錄）。"""
    accs = load_accounts()
    if not accs:
        print("帳號庫是空的", flush=True)
        return 1
    if only_failed:
        before = len(accs)
        keep = [a for a in accs if not a.get("failed")]
        save_accounts(keep)
        print("已清除 %d 筆失敗帳號，剩 %d 筆" % (before - len(keep), len(keep)), flush=True)
        return 0
    if not uid:
        print("請指定 UID", flush=True)
        return 1
    keep = [a for a in accs if str(a.get("uid")) != str(uid)]
    if len(keep) == len(accs):
        print("找不到 UID %s" % uid, flush=True)
        return 1
    save_accounts(keep)
    print("已刪除 UID %s，剩 %d 筆" % (uid, len(keep)), flush=True)
    return 0


def cmd_daily(uid=None, rounds=1, interval=0, checkin=True, gift=True):
    """每日簽到 + 召喚師基地好友禮物。"""
    import importlib
    import tos_daily as D

    # 選帳號：指定 uid 就裝它，否則用 accounts 裡最新一個
    accs = load_accounts()
    if uid:
        acc = next((a for a in accs if str(a.get("uid")) == str(uid)), None)
        if not acc:
            print("找不到帳號 %s" % uid)
            return 1
    else:
        if not accs:
            print("沒有任何帳號")
            return 1
        acc = accs[-1]

    ns = import_core()
    # 必須先續期，否則伺服器回 "You have signed in another device."
    ns["switch_account"]({
        "uid": acc["uid"], "session": acc.get("session", ""),
        "jwt": acc.get("jwt", acc.get("token", "")),
        "cookie": acc.get("cookie", ""), "deviceKey": acc.get("deviceKey", ""),
        "uniqueKey": acc.get("uniqueKey", ""),
        "loginToken": acc.get("loginToken", ""),
    }, persist=False)

    if interval and rounds > 1:
        D.loop(int(interval), rounds=int(rounds),
               do_checkin_flag=checkin, do_gift_flag=gift)
        return 0

    total_fail = 0
    for i in range(max(1, int(rounds))):
        if rounds > 1:
            print("\n── 第 %d/%d 轮 ──" % (i + 1, rounds))
        out = D.run_once(ns=ns, acc=acc,
                         do_checkin_flag=checkin, do_gift_flag=gift)
        if out.get("error"):
            total_fail += 1
        for st in out.get("steps", []):
            if not st.get("ok"):
                total_fail += 1
        if i + 1 < rounds and interval:
            time.sleep(int(interval) * 60)
    return 1 if total_fail else 0


def cmd_logs(which="farm"):
    """顯示日誌（farm = 刷關進度 / fail = 失敗紀錄）。"""
    if which == "fail":
        accs = load_accounts()
        bad = [a for a in accs if a.get("failed")]
        print("失敗帳號：%d 筆" % len(bad), flush=True)
        for a in bad:
            print("  UID %-12s %s" % (a.get("uid"), str(a.get("failReason") or "")[:70]), flush=True)
        return 0
    st = load_state()
    print("UID %s　輪數 %s　金幣 %s　經驗 %s" % (
        st.get("uid"), st.get("rounds"), st.get("coin"), st.get("exp")), flush=True)
    print("本次：%s / %s 輪　金幣 %s　經驗 %s" % (
        st.get("thisRun"), st.get("thisRunTarget"), st.get("thisCoin"), st.get("thisExp")), flush=True)
    print("最後更新：%s" % st.get("updatedAt"), flush=True)
    for line in (st.get("lastLog") or [])[-25:]:
        print("  " + str(line)[:100], flush=True)
    return 0


def cmd_stamina(uid=None):
    """查體力（含藥水庫存）。"""
    core = import_core()
    acc = pick_account(load_accounts(), uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    core["load_floor_table"]()
    t = core["api"]("/v2/user/login", {"type": "device", "deviceKey": core["DEVICE_KEY"],
                                       "uniqueKey": acc.get("uniqueKey", "")},
                    "v2/floor/complete", fresh=True).text
    m1 = re.search(r'"stamina":(\d+)', t)
    m2 = re.search(r'"maxStamina":(\d+)', t)
    p1, p2, p3 = core["stamina_potions"]()
    print("UID %s" % acc.get("uid"), flush=True)
    if m1:
        print("  體力 %s / %s" % (m1.group(1), m2.group(1) if m2 else "?"), flush=True)
    print("  體力藥水：全滿 %d / 100點 %d / 50點 %d" % (p1, p2, p3), flush=True)
    m3 = re.search(r'"diamond":"?(\d+)', t)
    if m3:
        print("  魔法石 %s" % m3.group(1), flush=True)
    return 0


def cmd_diamond(uid=None):
    """查魔法石（不指定 uid 時對全部帳號查）。"""
    core = import_core()
    accs = load_accounts()
    if not accs:
        print("帳號庫是空的", flush=True)
        return 1
    targets = [a for a in accs if not uid or str(a.get("uid")) == str(uid)]
    if not targets:
        print("找不到 UID %s" % uid, flush=True)
        return 1
    total = 0
    for a in targets:
        try:
            core["apply_account"](a)
            core["relogin"]()
            d = core["query_diamond"]()
            total += (d or 0)
            print("  UID %-12s 魔法石 %s" % (a.get("uid"), d), flush=True)
        except Exception as ex:
            print("  UID %-12s 查詢失敗 %s" % (a.get("uid"), str(ex)[:40]), flush=True)
    print("合計 %d 顆（%d 個帳號）" % (total, len(targets)), flush=True)
    return 0


def cmd_reapply(guild_id=None):
    """對所有「不在目標公會」的帳號重新送出申請。"""
    core = import_core()
    accs = load_accounts()
    if not accs:
        print("帳號庫是空的", flush=True)
        return 1
    cfg = load_cfg()
    gid = str(guild_id or cfg.guild_id or "").strip()
    if not gid:
        print("請指定公會 ID（或設 GUILD_ID）", flush=True)
        return 1
    inside = sent = failed = 0
    for a in accs:
        try:
            core["apply_account"](a)
            core["relogin"]()
            cur = core["query_member_guild"](a.get("uniqueKey"))
            if cur == gid:
                inside += 1
                continue
            ok, info = core["join_guild"](gid)
            if ok:
                sent += 1
                print("  %s → %s" % (a.get("uid"), info), flush=True)
            else:
                failed += 1
                print("  %s ⚠ %s" % (a.get("uid"), info), flush=True)
        except Exception as ex:
            failed += 1
            print("  %s 異常 %s" % (a.get("uid"), str(ex)[:40]), flush=True)
            time.sleep(0.3)
    print("=== 已加入 %d　補送 %d　失敗 %d ===" % (inside, sent, failed), flush=True)
    return 0


def cmd_floors(stage_filter=None):
    """列出所有關卡（floorId / 名稱 / 章節 / 體力 / 波數）。"""
    core = import_core()
    accs = load_accounts()
    if not accs:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](accs[-1])
    try:
        core["relogin"]()
    except Exception:
        pass
    if not core["load_floor_table"]():
        print("載入關卡表失敗", flush=True)
        return 1
    ft = core["FLOOR_TABLE"]
    rows = []
    for fid, v in ft.items():
        st = str(v.get("stage", "") or "")
        if stage_filter and st != str(stage_filter):
            continue
        rows.append((int(fid), st, str(v.get("name", "") or ""),
                     int(v.get("stamina") or 0), int(v.get("waves") or 0)))
    rows.sort(key=lambda x: (x[1], x[0]))
    _pot = core.get("stamina_potions")
    if _pot:
        _p1, _p2, _p3 = _pot()
        print("體力藥水：全滿 %d / 100點 %d / 50點 %d" % (_p1, _p2, _p3), flush=True)
    print("關卡總數：%d" % len(rows), flush=True)
    print("%-8s %-12s %-26s %4s %4s" % ("floorId", "章節", "名稱", "體力", "波數"), flush=True)
    for fid, st, nm, sta, wv in rows:
        print("%-8d %-12s %-26s %4d %4d" % (fid, st, nm[:24], sta, wv), flush=True)
    return 0


def cmd_chapters():
    """列出所有章節（供選擇要刷的章節）。"""
    core = import_core()
    accs = load_accounts()
    if not accs:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](accs[-1])
    try:
        core["relogin"]()
    except Exception:
        pass
    if not core.get("load_floor_table", lambda: False)():
        print("載入關卡表失敗", flush=True)
        return 1
    chs = core["build_chapters"]()
    print("章節總數：%d" % len(chs), flush=True)
    for c in chs:
        print("  %-6s %-24s %2d 關  體力 %3d  %s" % (
            c["stage"], c["name"][:22], len(c["floors"]), c["stamina"],
            " ".join(str(f[0]) for f in c["floors"][:6]) + ("…" if len(c["floors"]) > 6 else "")))
    return 0


def cmd_farm_chapters(rounds, stages, uid=None, recover="diamond"):
    """章節模式：每輪把勾選章節的所有關卡各打一次。"""
    core = import_core()
    acc = pick_account(load_accounts(), uid)
    if not acc:
        print("帳號庫是空的", flush=True)
        return 1
    core["apply_account"](acc)
    try:
        core["relogin"]()
    except Exception:
        pass
    if not core["load_floor_table"]():
        print("載入關卡表失敗", flush=True)
        return 1
    fl = core["floors_of_chapters"](list(stages))
    if not fl:
        print("找不到章節 %s 的關卡" % ",".join(list(stages)), flush=True)
        return 1
    print("章節模式：%d 關 × %d 輪（回體 %s）" % (len(fl), rounds, recover), flush=True)
    res = core["farm_account"](acc.get("uid"), rounds, None, 0,
                               floors_list=[x["fid"] for x in fl],
                               until_no_diamond=(recover == "none"),
                               recover=recover)
    print("結果：%s" % json.dumps(res, ensure_ascii=False)[:200], flush=True)
    return 0 if res.get("ok") else 1


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    cmd = sys.argv[1]
    if cmd == "open":
        return cmd_open(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    if cmd == "probe":
        return cmd_probe(sys.argv[2] if len(sys.argv) > 2 else None)
    if cmd == "bp":
        mode = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else "list"
        uid = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3].strip() not in ("", "-") else None
        w100 = int(sys.argv[4]) if len(sys.argv) > 4 and str(sys.argv[4]).strip().isdigit() else 7
        w21 = int(sys.argv[5]) if len(sys.argv) > 5 and str(sys.argv[5]).strip().isdigit() else 1
        cyc = int(sys.argv[6]) if len(sys.argv) > 6 and str(sys.argv[6]).strip().isdigit() else 0
        bud = int(sys.argv[7]) if len(sys.argv) > 7 and str(sys.argv[7]).strip().isdigit() else 50
        try:
            import tos_bp
            return tos_bp.run(uid=uid, want100=w100, want21=w21, cycles=cyc,
                              mode=mode, max_spend=bud)
        except Exception as e:
            print("通行證錯誤：%s" % e, flush=True)
            return 1
    if cmd == "status":
        return cmd_status()
    if cmd == "import":
        return cmd_import(sys.argv[2] if len(sys.argv) > 2 else "")
    if cmd == "daily":
        uid = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() not in ("", "-") else None
        rounds = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].strip().isdigit() else 1
        interval = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4].strip().isdigit() else 0
        checkin = (sys.argv[5].strip().lower() in ("yes", "1", "true")) if len(sys.argv) > 5 else True
        gift = (sys.argv[6].strip().lower() in ("yes", "1", "true")) if len(sys.argv) > 6 else True
        return cmd_daily(uid, rounds, interval, checkin, gift)
    if cmd == "farm":
        rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 100
        uid = sys.argv[3] if len(sys.argv) > 3 else None
        floor_id = sys.argv[4] if len(sys.argv) > 4 else None
        recover = sys.argv[5] if len(sys.argv) > 5 else "diamond"
        waves = int(sys.argv[6]) if len(sys.argv) > 6 else 0
        # Actions 傳進來的空字串要當成「沒指定」
        if not floor_id or not str(floor_id).strip():
            floor_id = None
        uid = uid if (uid and str(uid).strip()) else None
        if not recover or not str(recover).strip():
            recover = "diamond"
        return cmd_farm(rounds, uid, floor_id, waves, recover)
    if cmd == "delete":
        if len(sys.argv) > 2 and sys.argv[2] in ("fail", "failed"):
            return cmd_delete(only_failed=True)
        return cmd_delete(sys.argv[2] if len(sys.argv) > 2 else None)
    if cmd == "logs":
        return cmd_logs(sys.argv[2] if len(sys.argv) > 2 else "farm")
    if cmd == "stamina":
        return cmd_stamina(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else None)
    if cmd == "diamond":
        return cmd_diamond(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else None)
    if cmd == "reapply":
        return cmd_reapply(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else None)
    if cmd == "floors":
        return cmd_floors(sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else None)
    if cmd == "chapters":
        return cmd_chapters()
    if cmd == "fch":
        rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 10
        stages = (sys.argv[3] if len(sys.argv) > 3 else "").split(",")
        stages = [x.strip() for x in stages if x.strip()]
        uid = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4].strip() else None
        recover = sys.argv[5] if len(sys.argv) > 5 else "diamond"
        return cmd_farm_chapters(rounds, stages, uid, recover)
    if cmd in ("donate", "leave", "join", "guild"):
        cfg = load_cfg()
        uid = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() not in ("", "-") else None
        if cmd == "donate":
            tier = int(sys.argv[3]) if len(sys.argv) > 3 else 50000000
            once = len(sys.argv) > 4 and str(sys.argv[4]).strip() in ("once", "1")
            leave_after = len(sys.argv) > 5 and str(sys.argv[5]).strip() in ("leave", "1")
            return cmd_donate(cfg, uid, tier, all_mode=not once, leave_after=leave_after)
        if cmd == "leave":
            return cmd_leave(cfg, uid)
        if cmd == "join":
            return cmd_join(cfg, uid)
        return cmd_guild(cfg, uid)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())