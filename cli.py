#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""神魔之塔 雲端工具 v9.9 — 命令列入口（GitHub Actions 用）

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
  python3 cli.py logs [farm|fail]                         顯示日誌
  python3 cli.py delete <uid>                             刪除指定帳號
  python3 cli.py delete fail                              清除失敗帳號
  python3 cli.py status                                   列出帳號
  python3 cli.py import <HAR 路徑或 base64>               匯入帳號
  python3 cli.py probe [uid]                              探測帳號狀態

環境變數:
  GUILD_ID        目標公會 ID（也接受 tos_config.json 的 values.GUILD_ID）
  DONATE_TIER     預設捐獻金額（黃金數 × 1000）
"""
import sys, os, json, glob, time, shutil, subprocess, re

SERVER_VERSION = "v9.9"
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
    """刷關。floor_id 為 None 時走固定模式（reset → 7640 → 7707）。"""
    accs = load_accounts()
    acc = pick_account(accs, uid)
    if not acc:
        msg = "帳號庫是空的：先按「▶ 開始開箱」開一個號，或按「解析並加入帳號」匯入你自己的 HAR"
        st = load_state()
        st["lastError"] = msg
        st["updatedAt"] = int(time.time())
        save_state(st)
        git_commit("刷關失敗：帳號庫為空")
        print(msg, flush=True)
        return 1
    core = import_core()
    apply_account = core["apply_account"]
    api = core["api"]
    get_aa = core["get_aa"]
    get_team = core["get_team"]
    relogin = core["relogin"]
    find_helper = core["find_helper"]
    apply_account(acc)
    # HAR 可能是幾天前抓的，JWT 早就過期 → 進來先續一次
    try:
        if relogin():
            print("　已自動續期 JWT", flush=True)
    except Exception as _e:
        print("　續期失敗：%s（繼續嘗試）" % str(_e)[:50], flush=True)
    guid = acc.get("cardGuid", "")

    st = load_state()
    st["uid"] = acc.get("uid")
    st.setdefault("rounds", 0)
    st.setdefault("coin", 0)
    st.setdefault("exp", 0)
    st.setdefault("startedAt", int(time.time()))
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
    st["lastLog"] = ["[啟動] UID %s，目標 %d 輪" % (acc.get("uid"), rounds)]
    save_state(st)

    print("刷關：UID %s　模式 %s　本次 %d 輪" % (
        acc.get("uid"), floor_id or "固定(7640+7707)", rounds), flush=True)

    _helper_cache = {}

    def _rec(msg):
        """把關鍵訊息寫進 state，讓網頁看得到。"""
        st["lastLog"] = (st.get("lastLog") or [])[-4:] + [msg]
        st["updatedAt"] = int(time.time())

    ok = 0
    t0 = time.time()
    for i in range(1, rounds + 1):
        if i % 120 == 1 and i > 1:
            relogin()
        try:
            if floor_id is None:
                api("/v2/summoner/card/reset",
                    {"cardGuid": guid, "clientTime": str(int(time.time()))}, "v2/floor/complete")
                fid, wv = "7640", 10
            else:
                fid, wv = str(floor_id), waves
            # 戰友每 20 輪更新一次即可，省下每輪一次查詢（約 0.4 秒）
            if fid not in _helper_cache or i % 20 == 1:
                _helper_cache[fid] = find_helper(fid, "v2/floor/complete")
            hu, hc = _helper_cache[fid]
            # 空的卡資料（結尾 |||）伺服器不認，退回預設戰友
            if not hc or hc.count("|") < 5 or hc.rstrip().endswith("|"):
                hu, hc = hu or "0", core["DEFAULT_HELPER_CARD"]
            if i == 1:
                _rec("helper uid=%s card=%s" % (hu, hc[:26]))
            p = dict(core["TPL_ENTER"])
            p.update({"floorId": fid, "team": get_team()[0], "teamId": get_team()[1],
                      "aa": get_aa(fid), "helperUid": hu, "clientHelperCard": hc})
            r = api("/floor/enter", p, "v2/summoner/card/reset")
            m = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
            if not m:
                em = str(r.json().get("errorMessage", ""))
                print("[%d] 進關失敗：%s" % (i, em[:50]), flush=True)
                _rec("[%d] 進關失敗：%s（floorId=%s team=%s/%s）" % (
                    i, em[:60], fid, p.get("team"), p.get("teamId")))
                if "Not enough stamina" in em:
                    if recover == "none":
                        print("　體力不足，回體已關閉 → 停止", flush=True)
                        _rec("體力不足且未開啟回體，停止")
                        break
                    # 體力罐（100001 完全恢復）或魔法石
                    try:
                        if recover in ("item", "100001", "100005", "100006"):
                            rr = api("/user/items/consume",
                                     {"itemId": recover if recover.startswith("1000") else "100001"},
                                     "floor/enter")
                        else:
                            rr = api("/v2/user/diamond/restore/stamina", None, "floor/enter")
                        jj = rr.json()
                        if jj.get("respond") == 1:
                            print("　體力不足 → 已吃魔法石回體，繼續", flush=True)
                            time.sleep(1.0)
                            continue
                        print("　回體失敗：%s" % str(jj.get("errorMessage", ""))[:50], flush=True)
                        _rec("回體失敗：%s" % str(jj.get("errorMessage", ""))[:60])
                    except Exception as e2:
                        print("　回體異常：%s" % str(e2)[:50], flush=True)
                    print("　體力不足且回體失敗，結束", flush=True)
                    _rec("體力不足且回體失敗，結束")
                    break
                time.sleep(1.0)
                continue
            bf = dict(core["TPL_COMPLETE"])
            bf["aa"] = get_aa(fid); bf["fg"] = bf["aa"]
            bf["team"] = get_team()[0]; bf["floorId"] = fid
            bf["waves"] = str(wv); bf["f"] = str(wv)
            bf["floorHash"] = m.group(1); bf["clientTime"] = str(int(time.time()))
            for kk in ("bl", "bm", "bn", "bo", "bp", "bq", "br"):
                cur = bf.get(kk, "") or ""
                ps = [x for x in cur.split(",") if x]
                bf[kk] = ",".join([ps[0] if ps else "0|0|0|0|0|0"] * wv)
            r2 = api("/v2/floor/complete", bf, "floor/enter")
            t = r2.text
            j2 = r2.json()
            if j2.get("respond") != 1:
                print("[%d] 完成失敗：%s" % (i, str(j2.get("errorMessage", ""))[:50]), flush=True)
                _rec("[%d] 完成失敗：%s" % (i, str(j2.get("errorMessage", ""))[:60]))
                time.sleep(1.0)
                continue
            mc = re.search(r'"coinGain":(\d+)', t)
            me = re.search(r'"expGain":(\d+)', t)
            if mc:
                st["coin"] += int(mc.group(1))
                st["thisCoin"] = st.get("thisCoin", 0) + int(mc.group(1))
            if me:
                st["exp"] += int(me.group(1))
                st["thisExp"] = st.get("thisExp", 0) + int(me.group(1))
            _lv = (j2.get("user") or {}).get("level")
            if _lv:
                st["level"] = str(_lv)
            _dia = re.search(r'"diamond":"?(\d+)', t)
            if _dia:
                st["diamond"] = int(_dia.group(1))
            _coin_now = re.search(r'"coin":"?(\d+)', t)
            if _coin_now:
                st["coinNow"] = int(_coin_now.group(1))
            ok += 1
            st["rounds"] += 1
            if floor_id is None:
                r3 = api("/v2/floor/story/enter", {"floorId": "7707"}, "v2/floor/complete")
                m3 = re.search(r'"floorHash":"([a-f0-9]{32})"', r3.text)
                if m3:
                    sc = dict(core["TPL_STORY_COMPLETE"])
                    sc["floorHash"] = m3.group(1)
                    sc["clientTime"] = str(int(time.time()))
                    if core["NEW_CARD_GUID"]:
                        sc["summonerCardGuid"] = core["NEW_CARD_GUID"]
                    api("/v2/floor/story/complete", sc, "v2/floor/story/enter")
            if i % 3 == 0 or i == rounds:
                _spd = (time.time() - t0) / i
                st["speed"] = round(_spd, 2)
                st["updatedAt"] = int(time.time())
                st["thisRun"] = i
                st["thisRunTarget"] = rounds
                st["thisCoin"] = st.get("thisCoin", 0)
                save_state(st)
                # 把最新等級／魔法石同步回帳號庫，網頁清單才會更新
                try:
                    accs = load_accounts()
                    for a in accs:
                        if str(a.get("uid")) == str(acc.get("uid")):
                            if st.get("level"):
                                a["level"] = st["level"]
                            if st.get("diamond") is not None:
                                a["diamond"] = st["diamond"]
                            break
                    save_accounts(accs)
                except Exception:
                    pass
                git_commit("刷關 %d/%d（累計 %d）" % (i, rounds, st["rounds"]))
                print("[%d/%d] 金幣 %s　經驗 %s　%.1f 秒/輪" % (
                    i, rounds, st["coin"], st["exp"], _spd), flush=True)
            time.sleep(0.3)
        except Exception as ex:
            print("[%d] 例外：%s" % (i, str(ex)[:70]), flush=True)
            _rec("[%d] 例外：%s" % (i, str(ex)[:70]))
            time.sleep(1.0)

    st["updatedAt"] = int(time.time())
    st["thisRun"] = 0
    st["thisRunTarget"] = 0
    st["finishedAt"] = int(time.time())
    st["lastLog"] = (st.get("lastLog") or [])[-4:] + [
        "[結束] 成功 %d / %d 輪，累計 %d 輪" % (ok, rounds, st["rounds"])]
    save_state(st)
    save_state(st)
    try:
        accs = load_accounts()
        for a in accs:
            if str(a.get("uid")) == str(acc.get("uid")):
                if st.get("level"):
                    a["level"] = st["level"]
                if st.get("diamond") is not None:
                    a["diamond"] = st["diamond"]
                break
        save_accounts(accs)
    except Exception:
        pass
    git_commit("刷關完成 本次 %d 輪（累計 %d 輪）" % (ok, st["rounds"]))
    print("\n完成：本次成功 %d 輪　累計 %d 輪　金幣 %s　經驗 %s" % (
        ok, st["rounds"], st["coin"], st["exp"]), flush=True)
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
        "deviceKey": info.get("deviceKey", ""), "uniqueKey": "",
        "loginToken": "", "sysInfo": info.get("sysInfo", ""),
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
                               until_no_diamond=(recover == "none"))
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
    if cmd == "status":
        return cmd_status()
    if cmd == "import":
        return cmd_import(sys.argv[2] if len(sys.argv) > 2 else "")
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