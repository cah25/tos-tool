#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
神魔之塔註冊分享版 v3.2 — GUI 版
=====================================
【安装】pip install requests pycryptodome
【執行】python tos_offline_gui.py  或 双击 啟動.bat

固定模式：reset → 7640 进关 → 完成 → 7707 剧情 → 循环（净耗2體力）
"""
import hashlib, hmac, base64, json, time, random, urllib.parse, os, sys, re, threading, shutil, subprocess

# ══════════════════════════════════════════════════════════
# 客戶端版本（遊戲更新後若報 checkExist: New Version，改這兩行）
# 取值方式：跑 tos_read_version.js，讀 MVersion.DisplayVersion / VersionKey
# ══════════════════════════════════════════════════════════
APP_VERSION = "2026.700"
APP_VERSION_KEY = "Njg2YmRmMjZjMGRl"
APP_REVISION = "27833"

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from Crypto.PublicKey import RSA
# tkinter 只在 GUI 模式下需要；worker 子進程不需要，缺了也能跑
try:
    import tkinter as tk
    import queue
    from tkinter import ttk, scrolledtext, messagebox, filedialog
except ImportError:
    tk = None
    queue = None
    ttk = scrolledtext = messagebox = filedialog = None

# ============ 帳號資料 ============
REGISTRATION_VERSION = True
REGISTRATION_SHARE = True
BUILD_TAG = "2026-12-03 · share-fix11 · 批量並發開箱"
UID = ""
SESSION = ""
DEVICE_KEY = ""
JWT = ""
COOKIE = ""
CARD_UPDATED = "2026-11-26T13:01:24+00:00"
SYS_INFO = APP_VERSION + "|iPhone16,2|Handheld|7EBC2C05-090F-4C08-A857-B6296B5C86BA|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517"
CARD_GUID = ""
NEW_CARD_GUID = ""   # 新帳號開箱後的召喚師 guid；非空時刷關改用動態 aa

# 註冊必填但 HAR 才有的欄位（缺這幾個伺服器會回 uid not found）
DEVICE_NAME = "iPhone"
_LAST_MAIN_LEVEL = ""   # 開箱時主線刷到的最後等級
SYSINFO = "iOS 17.5.1|arm64e|6|7620|2048|Apple A17 Pro GPU|FALSE|Metal|Full|FALSE|16384|2,026.61|17.5.1|iPhone16,2|||"


def ensure_device_key():
    """沒有 deviceKey 時自動生成一個，並同步產生匹配的 systemInfo。
    伺服器會用 deviceKey 對應 systemInfo 裡的 UUID，兩者不一致就會回 uid not found。"""
    global DEVICE_KEY, SYS_INFO
    if DEVICE_KEY and len(str(DEVICE_KEY)) == 32:
        return DEVICE_KEY
    DEVICE_KEY = "".join(random.choices("0123456789abcdef", k=32))
    u = DEVICE_KEY
    uuid_upper = "-".join([u[0:8], u[8:12], u[12:16], u[16:20], u[20:32]]).upper()
    SYS_INFO = ("%s|%s|Handheld|%s|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|"
                "Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|"
                "16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517"
                % (VERSION, DEVICE_MODEL, uuid_upper))
    return DEVICE_KEY


def find_helper(floor_id="7640", lp="v2/user/tutorialSkip"):
    """從 floor/helpers 真的找出 2771 戰友，回傳 (uid, card)。
    找不到才退回預設值。"""
    for _try in range(3):
        try:
            r = _api_auth("/floor/helpers", {"floorId": str(floor_id)}, lp)
            for u in r.json().get("data", {}).get("alluserList", []):
                p = u.split("|")
                if len(p) > 7 and "#" in p[7]:
                    seg = p[7].split("#")
                    if len(seg) > 1 and seg[1] == HELPER_CARD:
                        return p[0], "|".join(seg[:8])
        except Exception:
            pass
        time.sleep(1.0)
    # 找不到 2771 戰友時，用固定值（分享版實測可用）
    return HELPER_UID_FALLBACK, DEFAULT_HELPER_CARD


def sysinfo_for(device_key):
    """由 deviceKey 產生對應的 systemInfo（UUID 必須與 deviceKey 一致）。"""
    u = str(device_key or "")
    if len(u) != 32:
        return SYS_INFO
    uuid_upper = "-".join([u[0:8], u[8:12], u[12:16], u[16:20], u[20:32]]).upper()
    return ("%s|%s|Handheld|%s|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|"
            "Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|"
            "16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517"
            % (VERSION, DEVICE_MODEL, uuid_upper))


def register_extra(ukey, dev):
    """組出與 HAR 完全一致的註冊請求欄位。"""
    return {"uniqueKey": ukey, "type": "device", "deviceKey": dev,
            "session": None, "loginToken": None,
            "name": "", "notificationData": "", "lastFloorHash": "",
            "deviceName": DEVICE_NAME, "sysInfo": SYSINFO, "tosLocaleCode": "zh_hant"}
HELPER_CARD = "2771"
# 固定戰友：卡片 2771（Terry），實例 ID 與 UID 對齊分享版
HELPER_UID_FALLBACK = "1016738187"
# HAR 原版戰友卡：實例ID|卡片ID|總屬性|等級|技能|... 數值填 0 會讓收益變差
DEFAULT_HELPER_CARD = "1900333|2771|7000000|99|15|1718294770|0|0"

# ============ 模板 ============
TPL_ENTER = {"floorId": "7640", "team": "6", "teamId": "7", "aa": "664999b3170a930b14153ca1|20001|0|0|0|32|3101@1||-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,729|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,1747|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840", "helperUid": "1016738187", "clientHelperCard": "1900333|2771|7000000|99|15|1718294770|0|0", "chrononCards": "", "geo_longitude": "0", "geo_latitude": "0", "deviceType": "high", "platform": "ios", "version": APP_VERSION, "versionKey": APP_VERSION_KEY, "deviceModel": "iPhone16,2", "cardUpdatedAt": "2026-11-26T12:30:09+00:00", "uid": "1016738187", "session": "c72fe9fd95e4d738a8340b165760b1b6", "level": "2000", "mac": "020000000000", "language": "zh_TW", "timezone": "8", "deviceKey": "7ebc2c05090f4c08a857b6296b5c86ba", "revision": "27833", "tutorialVersion": "0", "tosLang": "zh", "tosLocale": "ZH_HANT", "systemInfo": APP_VERSION + "|iPhone16,2|Handheld|7EBC2C05-090F-4C08-A857-B6296B5C86BA|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517", "appSignature": "Madhead", "timestamp": "1795698082603", "signRandomNum": "567065436", "lastRequestPath": "floor/helpers", "lastRequestTime": "929"}
TPL_COMPLETE = {"floorId": "7640", "team": "6", "floorHash": "f660f4eb0ba14c83c8d4c5e05b37a5a1", "waves": "4", "maxAttack": "0", "maxCombo": "0", "bootTime": "0.03515625", "helper_uid": "1016738187", "a": "0", "b": "0", "c": "0,0,0,0,0,0", "d": "0", "e": "3.609467", "f": "4", "g": "6", "h": "0", "i": "0", "j": "0", "k": "499950", "l": "499950", "n": "", "o": "0", "p": "0", "r": "0", "s": "0", "t": "1", "u": "0", "v": "0", "w": "0", "x": "16", "y": "0,0,0,0", "z": "0,0,0,0", "aa": "664999b3170a930b14153ca1|20001|0|0|0|32|3101@1||-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,729|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,1747|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840", "ab": "0,0,0,0", "ac": "1,1,1,1", "ad": "499950,499950,499950,499950,", "ae": "0,0,0,0,", "af": "-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,0|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,0|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840", "ag": "", "ah": "", "ai": "", "aj": "", "ak": "0", "al": "0", "am": "0", "an": "0", "ao": "0,0,0,0", "ap": "0,0,0,0", "aq": "0,0,0,0", "ar": "0,0,0,0", "as": "0,0,0,0", "at": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,", "au": "0,0,0,0", "av": "0,0,0,0", "aw": "0,0,0,0", "ax": "0,0,0,0", "ay": "", "az": "0", "ba": "0", "bb": "", "bc": "", "bd": "", "bl": "0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0", "bm": "0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0", "bn": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0", "bo": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0", "bp": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0", "bq": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0", "br": "0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0", "bs": "0,0,0,0", "bt": "0,0,0,0", "bv": "", "bw": "0|0,0|0|0,0|0|0,0|0|0,", "bx": "", "by": "0,0,0,0", "bz": "0,0,0,0", "ca": "0,0,0,0", "cb": "0", "cc": "0,0,0,0", "cd": "20001,10827,2978,11303,11023,2771", "ce": "7.277128", "cf": "", "cg": "", "ch": "", "ci": "", "cj": "0,0|0,0,0|0,0,0|0,0,0", "ck": "0,0|0,0|0,0|0,0|0,0|0,0", "cl": "False", "cm": None, "cn": "", "co": "", "cp": "||", "cq": "", "cr": None, "fg": "664999b3170a930b14153ca1|20001|0|0|0|32|3101@1||-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,729|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,1747|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840", "cs": "", "cu": "07", "acs": "{\"a\":0,\"b\":0,\"c\":\"0,0,0,0,0,0\",\"d\":0,\"e\":3.60946655,\"f\":4,\"g\":6,\"h\":0,\"i\":0,\"j\":\"0\",\"k\":499950,\"l\":499950,\"n\":\"\",\"o\":0,\"p\":0,\"r\":0,\"s\":0,\"t\":1,\"u\":0,\"v\":0,\"w\":0,\"x\":16,\"y\":\"0,0,0,0\",\"z\":\"0,0,0,0\",\"aa\":\"664999b3170a930b14153ca1|20001|0|0|0|32|3101@1||-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,729|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,1747|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840\",\"ab\":\"0,0,0,0\",\"ac\":\"1,1,1,1\",\"ad\":\"499950,499950,499950,499950,\",\"ae\":\"0,0,0,0,\",\"af\":\"-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,0|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,0|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840\",\"ag\":\"\",\"ah\":\"\",\"ai\":\"\",\"aj\":\"\",\"ak\":0,\"al\":0,\"am\":\"0\",\"an\":0,\"ao\":\"0,0,0,0\",\"ap\":\"0,0,0,0\",\"aq\":\"0,0,0,0\",\"ar\":\"0,0,0,0\",\"as\":\"0,0,0,0\",\"at\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,\",\"au\":\"0,0,0,0\",\"av\":\"0,0,0,0\",\"aw\":\"0,0,0,0\",\"ax\":\"0,0,0,0\",\"ay\":\"\",\"az\":0.0,\"ba\":0,\"bb\":\"\",\"bc\":\"\",\"bd\":\"\",\"bl\":\"0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0\",\"bm\":\"0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0,0|0|0|0|0|0|0\",\"bn\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0\",\"bo\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0\",\"bp\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0\",\"bq\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0\",\"br\":\"0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0,0|0|0|0|0|0\",\"bs\":\"0,0,0,0\",\"bt\":\"0,0,0,0\",\"bv\":\"\",\"bw\":\"0|0,0|0|0,0|0|0,0|0|0,\",\"bx\":\"\",\"by\":\"0,0,0,0\",\"bz\":\"0,0,0,0\",\"ca\":\"0,0,0,0\",\"cb\":0,\"cc\":\"0,0,0,0\",\"cd\":\"20001,10827,2978,11303,11023,2771\",\"ce\":7.277128,\"cf\":\"\",\"cg\":\"\",\"ch\":\"\",\"ci\":\"\",\"cj\":\"0,0|0,0,0|0,0,0|0,0,0\",\"ck\":\"0,0|0,0|0,0|0,0|0,0|0,0\",\"cl\":\"False\",\"cm\":null,\"cn\":\"\",\"co\":\"\",\"cp\":\"||\",\"cq\":\"\",\"cr\":null,\"fg\":\"664999b3170a930b14153ca1|20001|0|0|0|32|3101@1||-1|-1|-1|-1|-1|1200|350|2000,1672|10827|1162|1196|3058|9|99|2402|4873|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1162|1196|3058,729|2978|1476|551|3261|9|99|1863|5601|0|9|0|0|0|0|6244|-1|-1|-1|-1|-1|1476|551|3261,1747|11303|2089|638|4374|11|99|2813|5585|0|11|0|0|0|0|12158|-1|-1|-1|-1|-1|2089|638|4374,354|11023|2012|451|3452|8|99|2399|5154|0|8|0|0|0|0|4534|-1|-1|-1|-1|-1|2012|451|3452,1900333|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|20|23260|1|7298|-1|-1|-1|1903|707|3840\",\"cs\":\"\",\"cu\":\"07\"}", "acsh": "068547255a0f63d19b8dc8f2b5312c98", "gamePlayData": "{\"floor\":{\"staminaCost\":12},\"stage\":{\"stageID\":2428,\"stageType\":\"NORMAL\",\"stageZone\":\"SEAL11_L1\"},\"team\":{\"endHP\":499950,\"helperUid\":1016738187,\"maxAttackPerRoundDuringBossWave\":0.0,\"maxDamageByEnemy\":0,\"maxDamageToEnemy\":0.0,\"maxHP\":499950,\"maxRecover\":0,\"minDamageByEnemy\":0,\"minDamageToEnemy\":100000016.0,\"teamList\":[{\"attackCount\":0,\"monsterId\":20001,\"monsterLevel\":3},{\"attackCount\":0,\"monsterId\":10827,\"monsterLevel\":99},{\"attackCount\":0,\"monsterId\":2978,\"monsterLevel\":99},{\"attackCount\":0,\"monsterId\":11303,\"monsterLevel\":99},{\"attackCount\":0,\"monsterId\":11023,\"monsterLevel\":99},{\"attackCount\":0,\"monsterId\":2771,\"monsterLevel\":99}],\"teamSize\":204,\"totalDamageByEnemy\":0,\"totalDamageCountByEnemy\":0,\"totalDamageCountToEnemy\":0,\"totalDamageToEnemy\":0.0},\"user\":{\"staminaAfterBattle\":187,\"staminaBeforeBattle\":175}}", "clientTime": "1795698083", "platform": "ios", "version": APP_VERSION, "versionKey": APP_VERSION_KEY, "deviceModel": "iPhone16,2", "cardUpdatedAt": "2026-11-26T12:30:09+00:00", "uid": "1016738187", "session": "c72fe9fd95e4d738a8340b165760b1b6", "level": "2000", "mac": "020000000000", "language": "zh_TW", "timezone": "8", "deviceKey": "7ebc2c05090f4c08a857b6296b5c86ba", "revision": "27833", "tutorialVersion": "0", "tosLang": "zh", "tosLocale": "ZH_HANT", "systemInfo": APP_VERSION + "|iPhone16,2|Handheld|7EBC2C05-090F-4C08-A857-B6296B5C86BA|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517", "appSignature": "Madhead", "timestamp": "1795698084360", "signRandomNum": "702730397", "lastRequestPath": "floor/enter", "lastRequestTime": "448"}
TPL_STORY_COMPLETE = {"choice": "0", "floorId": "7707", "floorHash": "06b3b8b392edaf808afda0210c82f199", "summonerCardGuid": "664999b3170a930b14153ca1", "clientTime": "1795698085", "platform": "ios", "version": APP_VERSION, "versionKey": APP_VERSION_KEY, "deviceModel": "iPhone16,2", "cardUpdatedAt": "2026-11-26T13:01:24+00:00", "uid": "1016738187", "session": "c72fe9fd95e4d738a8340b165760b1b6", "level": "2000", "mac": "020000000000", "language": "zh_TW", "timezone": "8", "deviceKey": "7ebc2c05090f4c08a857b6296b5c86ba", "revision": "27833", "tutorialVersion": "0", "tosLang": "zh", "tosLocale": "ZH_HANT", "systemInfo": APP_VERSION + "|iPhone16,2|Handheld|7EBC2C05-090F-4C08-A857-B6296B5C86BA|iOS 17.5.1|17.5.1|arm64e|6|7620|2048|Apple A17 Pro GPU|Apple|Metal|FALSE|FALSE|Full|True|True|True|True|16384|1290|2796|460|||020000000000|WIFI|0,0|1290|2517", "appSignature": "Madhead", "timestamp": "1795698085700", "signRandomNum": "710498552", "lastRequestPath": "v2/floor/story/enter", "lastRequestTime": "173"}

# ============ 密钥 ============
AES_CRYPTO_KEY = base64.b64decode("NwIOmcl1LkMQ0c+yvgZ/Pm4auYFTKm1g+TvW0f35TIZ/Q1TPqjlaEkaGrdOKUDt/LC/Q92B9G1WJQ+aCp8o58w==")
AES_KEY = bytes(AES_CRYPTO_KEY[i] ^ AES_CRYPTO_KEY[32+i] for i in range(32))
HMAC_KEY = AES_KEY
CLIENT_SIGN_KEY_PEM = """-----BEGIN RSA PRIVATE KEY-----
MIIEpAIBAAKCAQEAtldA75tsf9Cs1z446ogKU7w4mKIJur63h7BhYEnphqH7830x
p0CokQXc2XlEDOJeJ86q61lgLDDSlUSzPRgMriE41RXdzKIbfcBs38psbN/gHhMr
nsNtdUOYVzU0ZM35y5qJKL+tD8Ird9CZs+IKeNQzKKDdM+vD/iccipwAhAXl0Pyb
2C37ymrMPs1Fr7AzhBNvXgGEiR1t7lQJj+eUBXxt63gURSsNa2C2EZ2LSlseDG6i
6Sfvydi2gH810Wp0btzgI7qQqfB8Eeqq+yl7g+rL2p7kkQHTAk7PYdYnc7EEnN8+
uitg1QRvPOJuCNNaW6uVQ3U4MmzM8pqnzqIYswIDAQABAoIBAFVXzWrYYhYIw30T
AGy1M7AxfoPiA4/GR/xYT5tTvNto4ZX7WMwhdUQ7bDzVh0ZIhS04i8MP1/WW/Fkl
CIdlxDmUDxec3m0yyo83Cz5LbigfOLSa4GW0rnyeIKVgn5820N28/Ml3vTaM+O9h
US9icuhO2YsAj8gHZ3qDL9aoYY1oskCh6EQpqWWxYxTzmt0SOCrvx2eL29SJWa3l
Hf+KaImg1DIrJVgUErflYHOlSyfixHZMDo7bHR60NeOG++g86d5DaO/wG2/tHgSD
p+hR6HJ5if4XP/vYhO3u3psVqxy7NCDprCujVaJF1FloLtmZTgC6vj8FKy5g/dMv
wr9yflECgYEA65Zq/OV11lRrq8zph/JBxoNitPomV6g4wSDiVuhzEP5RwoD++CwH
y4WItpDEB7FZ71wz8sG33VcVurYndttoYStHbTVONCb3sCd+IeSZcaU5E/BoNoVR
WWoooPIhjA+b6EQweCt0fvZWThez/+6VseTpWvhK7l5MmUHjP/2pj78CgYEAxiPE
RcfbEac/RC3McO+dOAfI5Q9AlRTLYqXUAzxoefsWUuzS4a8RLHdLSNI9hhdx0Jav
yibsTux3VP4pv5oMAYLNFsPzc8NHu1xUoShfyxKa+wB0BWaSPWrIa3pnDk9IMlyb
XvD/v1rSD7m7kpegl8We3dtvo/vq0f4V8pjtNA0CgYEA0bDwB6vB6AT6VU+tqXiC
/Uvips1lJW6xHY3EiLCcAssrQOIKkCC4y3lPB5jxMxuzvi6menPc0SF7UNZjaBLA
5IReLiFdO2RX4K42Qbq0rYfvtwSr7aNalii8gw0huQYHsoRHVB7xsTRX+2hzqeDV
0yK6ZmNMZsD+kwcnW8TPkQcCgYEAjYyRtBRB4Yusu+VID0pu889D6rgJuDdB0TiM
jL9EGBiTayx6vvXVfAHBS8W+ZCQtkAmGjhFeckemPJbSdmnzt8SdBW15Z7MTdLtS
TktMnAOvqi85s34CbVPy2C16oBNtjWTxLlNXMXoNZWSXpvMhrCtnAjG4wNrAd8Jg
JY6wrqUCgYB68GiWLByKU5a+r93DLftatUnTwt3n3cupI9A7PoJuWKlcAyQNneCA
AQzUbt1wBUu+jqJR7bhoLcJLt3UUP5CDIucLxToq9io1lTDMCPkIWVblqhw5tTn9
+Entu3BA6VxSPdNU0ZVAohANO7h5bAktZaHnP2pyoHKun5tiPOgBeA==
-----END RSA PRIVATE KEY-----"""
_rsa_key = RSA.import_key(CLIENT_SIGN_KEY_PEM)
# ===== RSA 签名加速（CRT 中国剩余定理，32ms → 10ms）=====
_RSA_N = _rsa_key.n; _RSA_D = _rsa_key.d
_RSA_P = getattr(_rsa_key, 'p', None); _RSA_Q = getattr(_rsa_key, 'q', None)
if _RSA_P and _RSA_Q:
    _RSA_DP = _RSA_D % (_RSA_P - 1)
    _RSA_DQ = _RSA_D % (_RSA_Q - 1)
    try:
        _RSA_QINV = pow(_RSA_Q, -1, _RSA_P)
    except Exception:
        _RSA_P = None
else:
    _RSA_P = None
VERSION = APP_VERSION; VERSION_KEY = APP_VERSION_KEY; REVISION = APP_REVISION
DEVICE_MODEL = "iPhone16,2"; APP_SIGNATURE = "Madhead"; REVISION = "27668"
BASE_URL = "https://d2aqre6g5hg8sz.cloudfront.net"
ALPHA = "ABCDEFGHJKLMNPRTUVWXY0123456789abcdefghijklmnopqrstuvwxyz"
# ===== 长期登入凭证（取得一次，可反覆續期，不必重新擷取封包）=====
LOGIN_TOKEN = ""
UNIQUE_KEY = ""
_LAST_COOKIE = ""


def md5(s): return hashlib.md5(s.encode()).hexdigest()
def uuid(): return ''.join(random.choices(ALPHA, k=24))
def srn(): return str(random.randint(100000000, 999999999))

def build_head(bb):
    iv = random.randbytes(16)
    ct = AES.new(AES_KEY, AES.MODE_CBC, iv).encrypt(pad(bb, 16))
    mac = hmac.new(HMAC_KEY, ct, hashlib.sha256).digest()
    packed = base64.b64encode(iv + mac + ct).decode()
    mo = md5(packed); h1 = md5(mo + "v191hash")
    apihash = md5(h1[3:15] + mo[14:30])
    dib = bytes.fromhex('3020300c06082a864886f70d020505000410') + hashlib.md5(apihash.encode()).digest()
    k = 256
    pdb = b'\x00\x01' + b'\xff' * (k - len(dib) - 3) + b'\x00' + dib
    _m = int.from_bytes(pdb, 'big')
    if _RSA_P:
        # CRT 加速（3.3 倍）
        _m1 = pow(_m, _RSA_DP, _RSA_P)
        _m2 = pow(_m, _RSA_DQ, _RSA_Q)
        _hh = (_RSA_QINV * (_m1 - _m2)) % _RSA_P
        sig = (_m2 + _hh * _RSA_Q).to_bytes(k, 'big')
    else:
        sig = pow(_m, _RSA_D, _RSA_N).to_bytes(k, 'big')
    return f"{packed}&mad={base64.b64encode(sig).decode()}&attempt=1"

_SESSION_HTTP = requests.Session()
try:
    _adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16, max_retries=0)
    _SESSION_HTTP.mount("https://", _adapter)
    _SESSION_HTTP.mount("http://", _adapter)
except Exception:
    pass

def relogin(timeout=30):
    """自動續期：有 loginToken 用 loginToken，沒有就用 session（不同帳號方式不同）"""
    global JWT, SESSION, _LAST_COOKIE
    ts = str(int(time.time()*1000)); sn = srn()
    url = (f"{BASE_URL}/api/v2/user/login?timestamp={ts}&timezone=8&language=zh_TW"
           f"&version={VERSION}&platform=ios&tosLang=zh&deviceModel={DEVICE_MODEL}"
           f"&versionKey={VERSION_KEY}&signRandomNum={sn}&deviceKey={DEVICE_KEY}"
           f"&hash={md5(uuid())}&retryCount=0")
    # 有 loginToken 用它續期；沒有则用 session 續期（部分帳號是 session 登入）
    _use_token = bool(LOGIN_TOKEN)
    body = {"type": "device", "loginToken": LOGIN_TOKEN if _use_token else "",
            "uniqueKey": UNIQUE_KEY, "deviceKey": DEVICE_KEY,
            "session": "" if _use_token else SESSION,
            "platform": "ios", "version": VERSION, "versionKey": VERSION_KEY,
            "deviceModel": DEVICE_MODEL, "mac": "020000000000", "deviceName": "iPhone",
            "language": "zh_TW", "timezone": "8", "revision": REVISION,
            "tutorialVersion": "0", "tosLang": "zh", "tosLocale": "Nil",
            "tosLocaleCode": "zh_hant", "systemInfo": SYS_INFO,
            "appSignature": APP_SIGNATURE, "timestamp": ts, "signRandomNum": sn,
            "notificationData": "", "lastFloorHash": ""}
    head = build_head(json.dumps(body).encode())
    r = _SESSION_HTTP.post(url, data=f"head={urllib.parse.quote(head, safe='&=')}",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "%E7%A5%9E%E9%AD%94%E4%B9%8B%E5%A1%94/27668 CFNetwork/1496.0.7 Darwin/23.5.0",
                 "X-Unity-Version": "6000.3.17f1"}, timeout=timeout, verify=True)
    j = r.json()
    if j.get("respond") != 1:
        return False, str(j.get("errorMessage", j))
    tok = j.get("token", "")
    m = re.search(r'"session":"([a-f0-9]{32})"', r.text)
    sess = m.group(1) if m else SESSION
    ck = r.headers.get("Set-Cookie", "").split(";")[0]
    if tok: JWT = tok
    if sess: SESSION = sess
    if ck: _LAST_COOKIE = ck
    return True, ""


# ===== 關卡表（从 login 動態載入）+ 道具数 =====
FLOOR_TABLE = {}    # floorId -> {stage, zone, waves, stamina, name}
ITEM_COUNT = {}     # itemId -> 數量
CARD_COUNT = 0      # 背包卡片數
CARD_CAPACITY = 0   # 背包容量上限
CHAPTERS = []       # [{"stage":.., "name":.., "floors":[(fid,waves,stamina)], "stamina":總和}]
LAST_LOAD_ERROR = ""  # 上次載入失敗原因
ITEM_NAMES = {"100001": "體力藥水", "100005": "體力藥水50點", "100006": "體力藥水100點"}
# 回体方式 → 道具ID（None = 魔法石）
RECOVER_ITEMS = {"魔法石回體": None,
                 "體力藥水（全滿）": "100001",
                 "體力藥水100點": "100006",
                 "體力藥水50點": "100005",
                 "不回體": "none"}
ZONE_NAMES = {0:"NONE",1:"WATER",2:"FIRE",3:"EARTH",4:"LIGHT",5:"DARK",6:"TOWER",
              7:"SPECIAL",8:"STORY",9:"GUILD",34:"BUDO_BATTLE",47:"SEAL11_L1",
              48:"SEAL11_L2",49:"SEAL11_L3",50:"SEAL11_CHALLENGE",51:"SEAL11_EXTRA",
              52:"SEAL11_FINAL",53:"NEWBIE"}

# 長時間執行時限制 GUI 文字元件與單輪時間清單的記憶體用量。
MAX_LOG_LINES = 20000
MAX_FAILURE_LINES = 10000
LOG_TRIM_LINES = 2000
MAX_DURATION_SAMPLES = 2000

def _grab_json_block(txt, key, open_ch, close_ch):
    """从 JSON 文本里配平提取陣列/物件"""
    i = txt.find('"' + key + '":' + open_ch)
    if i < 0:
        return None
    st = i + len(key) + 3
    dep = 0; p = st
    while p < len(txt):
        c = txt[p]
        if c == open_ch: dep += 1
        elif c == close_ch:
            dep -= 1
            if dep == 0: break
        elif c == '"':
            p += 1
            while p < len(txt) and txt[p] != '"':
                if txt[p] == '\\': p += 1
                p += 1
        p += 1
    try:
        return json.loads(txt[st:p+1])
    except Exception:
        return None

def _grab_raw(txt, st):
    """从 st（指向开括号）配平取出原始片段"""
    open_ch = txt[st]
    close_ch = "]" if open_ch == "[" else "}"
    dep = 0; p = st
    while p < len(txt):
        c = txt[p]
        if c == open_ch: dep += 1
        elif c == close_ch:
            dep -= 1
            if dep == 0: return txt[st:p+1]
        elif c == '"':
            p += 1
            while p < len(txt) and txt[p] != '"':
                if txt[p] == '\\': p += 1
                p += 1
        p += 1
    return ""

def load_floor_table(timeout=30):
    """从 login 載入所有關卡映射 + 道具數量（成功返回 True）"""
    global FLOOR_TABLE, ITEM_COUNT, JWT, SESSION, _LAST_COOKIE
    ts = str(int(time.time()*1000)); sn = srn()
    url = (f"{BASE_URL}/api/v2/user/login?timestamp={ts}&timezone=8&language=zh_TW"
           f"&version={VERSION}&platform=ios&tosLang=zh&deviceModel={DEVICE_MODEL}"
           f"&versionKey={VERSION_KEY}&signRandomNum={sn}&deviceKey={DEVICE_KEY}"
           f"&hash={md5(uuid())}&retryCount=0")
    _use_token = bool(LOGIN_TOKEN)
    body = {"type": "device", "loginToken": LOGIN_TOKEN if _use_token else "", "uniqueKey": UNIQUE_KEY,
            "deviceKey": DEVICE_KEY, "session": "" if _use_token else SESSION, "platform": "ios",
            "version": VERSION, "versionKey": VERSION_KEY, "deviceModel": DEVICE_MODEL,
            "mac": "020000000000", "deviceName": "iPhone", "language": "zh_TW",
            "timezone": "8", "revision": REVISION, "tutorialVersion": "0",
            "tosLang": "zh", "tosLocale": "Nil", "tosLocaleCode": "zh_hant",
            "systemInfo": SYS_INFO, "appSignature": APP_SIGNATURE,
            "timestamp": ts, "signRandomNum": sn,
            "notificationData": "", "lastFloorHash": ""}
    head = build_head(json.dumps(body).encode())
    r = _SESSION_HTTP.post(url, data=f"head={urllib.parse.quote(head, safe='&=')}",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "%E7%A5%9E%E9%AD%94%E4%B9%8B%E5%A1%94/27668 CFNetwork/1496.0.7 Darwin/23.5.0",
                 "X-Unity-Version": "6000.3.17f1"}, timeout=timeout, verify=True)
    j = r.json()
    if j.get("respond") != 1:
        # 诊断：把失敗原因放到全域，供 GUI 顯示
        global LAST_LOAD_ERROR
        LAST_LOAD_ERROR = str(j.get("errorMessage", j))[:120]
        return False
    LAST_LOAD_ERROR = ""
    tok = j.get("token", "")
    if tok: JWT = tok
    m = re.search(r'"session":"([a-f0-9]{32})"', r.text)
    if m: SESSION = m.group(1)
    ck = r.headers.get("Set-Cookie", "").split(";")[0]
    if ck: _LAST_COOKIE = ck
    txt = r.text
    fl = _grab_json_block(txt, "floorList", "[", "]")
    sl = _grab_json_block(txt, "stageList", "[", "]")
    # items 可能是 dict {"100001":226} 或 list ["100001|226"]（不同帳號格式不同）
    items = _grab_json_block(txt, "items", "{", "}")
    if not items:
        items_raw = _grab_json_block(txt, "items", "[", "]")
        if items_raw:
            items = {}
            for s in items_raw:
                if isinstance(s, str) and "|" in s:
                    parts = s.split("|")
                    if len(parts) >= 2:
                        try:
                            items[parts[0]] = int(parts[1])
                        except ValueError:
                            pass
    if fl and sl:
        # 建 stageId -> zone
        s2z = {}
        for row in sl:
            p = row.split("|")
            if len(p) > 3:
                s2z[p[0]] = p[3]
        # 建 floorId -> {stage, zone, waves, stamina, name}
        FLOOR_TABLE = {}
        for row in fl:
            p = row.split("|")
            if len(p) > 5:
                fid = p[0]
                try:
                    FLOOR_TABLE[fid] = {
                        "stage": p[1],
                        "stamina": int(p[4]) if p[4].isdigit() else 0,
                        "waves": int(p[5]) if p[5].isdigit() else 4,
                        "zone": s2z.get(p[1], "0"),
                        "name": p[7] if len(p) > 7 else "",
                    }
                except Exception:
                    pass
    if items:
        ITEM_COUNT = {k: v for k, v in items.items() if isinstance(v, (int, float))}
        # 診斷：把原始 items 記下來，方便核對藥水數量
        globals()["LAST_ITEMS_RAW"] = dict(items)
    else:
        globals()["LAST_ITEMS_RAW"] = {}
    # ★ 背包卡片数（找最大的 cards 陣列，teams 里的只有 5 個）
    global CARD_COUNT, CARD_CAPACITY
    best = 0
    for mm in re.finditer(r'"cards":\[', txt):
        st2 = mm.end() - 1
        blk = _grab_raw(txt, st2)
        if not blk: continue
        try:
            arr = json.loads(blk)
            if len(arr) > best:
                best = len(arr)
        except Exception:
            pass
    CARD_COUNT = best
    mc = re.search(r'"inventoryCapacity":"?(\d+)"?', txt)
    CARD_CAPACITY = int(mc.group(1)) if mc else 0
    # ★ 建立章節列表（按 stage 分組，含體力預估）
    global CHAPTERS
    CHAPTERS = []
    try:
        _grp = {}
        for _fid, _v in FLOOR_TABLE.items():
            _st = _v.get("stage", "")
            if not _st:
                continue
            _grp.setdefault(_st, []).append((int(_fid), _v))
        for _st, _items in _grp.items():
            _items.sort(key=lambda x: x[0])
            _nm = re.sub(r"\s*-\s*\d+$", "", _items[0][1].get("name", ""))
            _total = sum(int(_v.get("stamina") or 0) for _, _v in _items)
            CHAPTERS.append({
                "stage": _st, "name": _nm or ("章節" + _st),
                "floors": [(f, int(_v.get("waves") or 4), int(_v.get("stamina") or 0)) for f, _v in _items],
                "stamina": _total,
            })
        # 章節統整固定依 Stage 數字由小到大排列；每個章節內的關卡
        # 已在上方依 floorId 由小到大排序。
        CHAPTERS.sort(key=lambda c: (
            0, int(str(c.get("stage", "")).strip())
        ) if str(c.get("stage", "")).strip().isdigit() else (
            1, str(c.get("stage", ""))
        ))
    except Exception:
        CHAPTERS = []
    return bool(FLOOR_TABLE)

def get_floor_info(floor_id):
    """查關卡資訊（內建表）"""
    return FLOOR_TABLE.get(str(floor_id))

def get_item_count(item_id):
    """查道具數量"""
    return ITEM_COUNT.get(str(item_id), 0)


def stamina_potions():
    """回傳三種體力藥水庫存：(全滿, 100點, 50點)"""
    return (get_item_count("100001"), get_item_count("100006"), get_item_count("100005"))


def api(path, extra=None, lp="v2/user/login", lt="1489", timeout=30, fresh=False):
    """fresh=True 用於註冊/查重：不帶 uid、session、level、cardUpdatedAt（照 HAR 原樣）。"""
    ts = str(int(time.time()*1000)); sn = srn()
    q_uid = "" if fresh else f"uid={UID}&"
    url = (f"{BASE_URL}/api{path}?{q_uid}timestamp={ts}&level=2000&timezone=8&language=zh_TW"
           f"&version={VERSION}&platform=ios&tosLang=zh&deviceModel={DEVICE_MODEL}"
           f"&lastRequestPath={lp}&lastRequestTime={lt}"
           f"&versionKey={VERSION_KEY}&signRandomNum={sn}&deviceKey={DEVICE_KEY}"
           f"&hash={md5(uuid())}&retryCount=0")
    body = {"platform":"ios","version":VERSION,"versionKey":VERSION_KEY,"deviceModel":DEVICE_MODEL,
            "cardUpdatedAt":CARD_UPDATED,"uid":UID,"session":SESSION,"level":"2000",
            "mac":"020000000000","language":"zh_TW","timezone":"8","deviceKey":DEVICE_KEY,
            "revision":REVISION,"tutorialVersion":"0","tosLang":"zh","tosLocale":"ZH_HANT",
            "systemInfo":SYS_INFO,"appSignature":APP_SIGNATURE,"timestamp":ts,"signRandomNum":sn,
            "lastRequestPath":lp,"lastRequestTime":lt}
    if fresh:
        for k in ("uid", "session", "level", "cardUpdatedAt"):
            body.pop(k, None)
    if extra: body.update(extra)
    # 強制用目前值覆盖模板里的舊值（关键！TPL_COMPLETE 带着擷取封包时的舊 session，会覆盖）
    body["timestamp"] = ts
    body["signRandomNum"] = sn
    body["lastRequestPath"] = lp
    body["lastRequestTime"] = lt
    body["deviceKey"] = DEVICE_KEY
    body["systemInfo"] = SYS_INFO
    body["versionKey"] = VERSION_KEY
    if not fresh:
        body["session"] = SESSION
        body["uid"] = UID
        body["cardUpdatedAt"] = CARD_UPDATED
    head = build_head(json.dumps(body).encode())
    data = f"head={urllib.parse.quote(head, safe='&=')}&token={urllib.parse.quote(JWT, safe='')}"
    return _SESSION_HTTP.post(url, data=data,
        headers={"Content-Type":"application/x-www-form-urlencoded","Cookie":(_LAST_COOKIE or COOKIE),
                 "User-Agent":"%E7%A5%9E%E9%AD%94%E4%B9%8B%E5%A1%94/27668 CFNetwork/1496.0.7 Darwin/23.5.0",
                 "X-Unity-Version":"6000.3.17f1","Accept":"*/*",
                 "Accept-Language":"zh-TW,zh-Hant;q=0.9"}, timeout=timeout, verify=True)


def register_account(device_key=None, timeout=40):
    """以 fresh API + 統一重試註冊，完全不帶入舊帳號 UID、Session 或 JWT。"""
    dev = device_key or ensure_device_key()
    ukey = "".join(random.choices("0123456789abcdef", k=32))
    def reg_api(path, extra=None, lp="v2/user/login", lt="1489", timeout=30):
        payload = dict(extra or {})
        payload.setdefault("uniqueKey", ukey)
        payload.setdefault("type", "device")
        payload.setdefault("deviceKey", dev)
        return api(path, payload, lp, lt, timeout, fresh=True)
    def retry_reg(path, extra, lp):
        return request_with_retry(path, extra, lp, retries=3, timeout=timeout, api_func=reg_api)
    try:
        r1 = retry_reg("/v2/user/checkExist", {"uniqueKey": ukey, "type": "device", "deviceKey": dev}, "v2/user/login")
        j1 = r1.json()
        if j1.get("respond") != 1:
            return {"ok": False, "error": f"checkExist：{api_response_error(j1)}", "uniqueKey": ukey}
        r2 = retry_reg("/v2/user/register", register_extra(ukey, dev), "v2/user/checkExist")
        j2 = r2.json()
        if j2.get("respond") != 1:
            return {"ok": False,
                    "error": f"register：{api_response_error(j2)}"
                             f"［{BUILD_TAG}｜已送 {len(register_extra(ukey, dev))} 欄位］",
                    "uniqueKey": ukey}
        txt=r2.text
        def find_value(obj, names):
            """遞迴相容 uid/session/token 位於根層、data 或 user 內的回應格式。"""
            if isinstance(obj, dict):
                for name in names:
                    if name in obj and obj[name] not in (None, ""):
                        return str(obj[name])
                for value in obj.values():
                    found = find_value(value, names)
                    if found:
                        return found
            elif isinstance(obj, list):
                for value in obj:
                    found = find_value(value, names)
                    if found:
                        return found
            return ""
        uid = find_value(j2, ("uid", "userId", "user_id", "accountUid", "accountId"))
        session = find_value(j2, ("session", "sessionId", "session_id"))
        token = find_value(j2, ("token", "jwt", "accessToken"))
        # JSON 格式不固定時再以寬鬆正則作最後 fallback，支援空白及數字型態。
        if not uid:
            mu=re.search(r'"(?:uid|userId|user_id|accountUid|accountId)"\s*:\s*"?(\d+)',txt)
            uid=mu.group(1) if mu else ""
        if not session:
            ms=re.search(r'"(?:session|sessionId|session_id)"\s*:\s*"?([a-fA-F0-9]{16,})',txt)
            session=ms.group(1) if ms else ""
        if not token:
            mt=re.search(r'"(?:token|jwt|accessToken)"\s*:\s*"(eyJ[A-Za-z0-9\-_\.]+)"',txt)
            token=mt.group(1) if mt else ""
        ck=r2.headers.get("Set-Cookie","").split(";")[0]
        qbs=re.findall(r'"questBoardId":"([^"]+)"',txt)
        result={"ok":True,"uid":uid,"session":session,"token":token,"cookie":ck,"deviceKey":dev,"uniqueKey":ukey,"questBoards":qbs,"error":""}
        if not result["uid"] or not result["session"]:
            fields=", ".join(str(k) for k in j2.keys()) if isinstance(j2,dict) else type(j2).__name__
            result.update(ok=False,error=f"註冊回應缺少 UID 或 Session（回應欄位：{fields[:120]}）")
        return result
    except Exception as ex:
        return {"ok":False,"error":friendly_error(ex),"uniqueKey":ukey}


# 新帳號要依序首通的主線關卡（首通才有經驗，順序不能亂）
EMPTY_MEMBER = "-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1|-1"
MAIN_STORY_FLOORS = [7297, 7298, 7299, 7300, 7301, 7302, 7303, 7304, 7306,
                     7307, 7308, 7309, 7310, 7311, 7312, 7313, 7315, 7316, 7317]


def _initial_member(inst, card_id, skill, level):
    return "%d|%s|0|0|0|%d|%s|0|0|0|%d|0|0|0|0|0|-1|-1|-1|-1|-1|0|0|0" % (
        inst, card_id, skill, level, skill)


def build_new_account_aa(card_guid, floor_id="7640"):
    """新帳號的 aa。card_guid 為召喚師 guid，None 代表無召喚師（用一般隊長）。"""
    parts = []
    if card_guid:
        parts.append("%s|20001|0|0|0|2|3101@1||-1|-1|-1|-1|-1|1200|350|2000" % card_guid)
    # 隊員留空（-1）：完整 6 格「召喚師 + 4 空 + 戰友」才會觸發隊長技能經驗加成
    # 塞入卡片反而讓 exp 從 4950 掉到 4500
    parts += [EMPTY_MEMBER, EMPTY_MEMBER, EMPTY_MEMBER, EMPTY_MEMBER,
              "0|2771|0|0|0|15|99|0|0|0|15|0|0|0|0|20|0|1|%s|-1|-1|-1|0|0|0" % floor_id]
    return ",".join(parts)


def switch_account(acc, persist=True):
    """完整切換新帳號認證、裝置及帳號狀態。"""
    global UID, SESSION, JWT, COOKIE, DEVICE_KEY, UNIQUE_KEY, LOGIN_TOKEN, _LAST_COOKIE, CARD_GUID, NEW_CARD_GUID
    UID=str(acc.get("uid","")); SESSION=acc.get("session",""); JWT=acc.get("jwt",acc.get("token","")); COOKIE=acc.get("cookie","")
    DEVICE_KEY=acc.get("deviceKey",DEVICE_KEY); UNIQUE_KEY=acc.get("uniqueKey",UNIQUE_KEY); LOGIN_TOKEN=acc.get("loginToken","")
    _LAST_COOKIE=COOKIE
    if persist and not REGISTRATION_SHARE:
        try: save_external_config()
        except Exception: pass


def get_team():
    """回傳 (team, teamId)。新帳號只有第 5 隊，不能用模板的主帳號第 7 隊，
    否則 complete 會回 Summoner card not found。"""
    if NEW_CARD_GUID:
        return "0", "5"
    return TPL_ENTER.get("team", "6"), str(TPL_ENTER.get("teamId", "7"))


def get_aa(floor_id):
    """依目前帳號回傳正確的 aa。新帳號沒有原隊伍資料，必須動態組。"""
    if NEW_CARD_GUID:
        return build_new_account_aa(NEW_CARD_GUID, floor_id)
    return TPL_ENTER.get("aa", "")



# ── 帳號庫：可自由切換多個帳號 ────────────────────────────────────
def _account_db_path():
    # 統一放 data/accounts.json（跟 cli.py、網頁、workflow 一致）
    p1 = os.path.join(APP_DIR, "data", "accounts.json")
    p2 = os.path.join(APP_DIR, "accounts.json")
    # 若舊位置有檔案、新位置沒有 → 自動搬過去（避免舊資料消失）
    if os.path.exists(p2) and not os.path.exists(p1):
        try:
            os.makedirs(os.path.dirname(p1), exist_ok=True)
            import shutil as _sh
            _sh.copy(p2, p1)
        except Exception:
            pass
    return p1 if os.path.exists(p1) else p2


def load_accounts():
    try:
        with open(_account_db_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_accounts(lst):
    try:
        with open(_account_db_path(), "w", encoding="utf-8") as f:
            json.dump(lst, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def upsert_account(acc):
    lst = load_accounts()
    acc = dict(acc)
    acc.setdefault("aaMode", "template")
    for i, a in enumerate(lst):
        if str(a.get("uid")) == str(acc.get("uid")):
            lst[i].update(acc)
            break
    else:
        lst.insert(0, acc)
    save_accounts(lst)
    return lst


def info_from_jwt(jwt):
    """直接解 JWT payload 取 uid/name/level，不發請求。"""
    try:
        payload = jwt.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return {"uid": data.get("uid"), "name": data.get("name"),
                "level": str(data.get("level")) if data.get("level") not in (None, "") else None}
    except Exception:
        return {}


def query_account_level():
    info = info_from_jwt(JWT)
    if info.get("level") or info.get("name"):
        return info.get("level"), info.get("name")
    try:
        r = api("/v2/user/reward/rewardList", {"category": "3"}, "v2/user/login")
        u = r.json().get("user", {})
        return (str(u.get("level")) if u.get("level") else None), (u.get("name") or None)
    except Exception:
        return None, None


def account_level_from_jwt(jwt):
    info = info_from_jwt(jwt)
    return info.get("level"), info.get("name")


def _sync_version_to_templates():
    """把目前的 VERSION / VERSION_KEY / REVISION 套進三個請求模板。
    這樣導入 HAR 自動帶入新版本時，所有請求都會跟著換。"""
    global TPL_ENTER, TPL_COMPLETE, TPL_STORY_COMPLETE, SYS_INFO
    # SYS_INFO 第一段就是版本號
    if SYS_INFO:
        _p = SYS_INFO.split("|")
        _p[0] = VERSION
        SYS_INFO = "|".join(_p)
    for name in ("TPL_ENTER", "TPL_COMPLETE", "TPL_STORY_COMPLETE"):
        tpl = globals().get(name)
        if not isinstance(tpl, dict):
            continue
        tpl["version"] = VERSION
        tpl["versionKey"] = VERSION_KEY
        tpl["revision"] = REVISION
        si = tpl.get("systemInfo") or ""
        if si:
            parts = si.split("|")
            parts[0] = VERSION
            tpl["systemInfo"] = "|".join(parts)


def apply_account(acc):
    global NEW_CARD_GUID, CARD_GUID, DEVICE_KEY, SYS_INFO
    global TPL_ENTER, TPL_COMPLETE, TPL_STORY_COMPLETE
    global VERSION, VERSION_KEY, REVISION
    # 帳號自帶版本（HAR 解出來的）優先於硬編碼常數
    if acc.get("version"):
        VERSION = str(acc["version"])
    if acc.get("versionKey"):
        VERSION_KEY = str(acc["versionKey"])
    if acc.get("revision"):
        REVISION = str(acc["revision"])
    if acc.get("sysInfo"):
        SYS_INFO = str(acc["sysInfo"])
    # 匯入 HAR 的帳號會自帶模板，優先套用
    _tpl = acc.get("templates") or {}
    if isinstance(_tpl.get("enter"), dict) and _tpl["enter"]:
        TPL_ENTER = _tpl["enter"]
    if isinstance(_tpl.get("complete"), dict) and _tpl["complete"]:
        TPL_COMPLETE = _tpl["complete"]
    if isinstance(_tpl.get("story_complete"), dict) and _tpl["story_complete"]:
        TPL_STORY_COMPLETE = _tpl["story_complete"]
    _sync_version_to_templates()
    switch_account({"uid": acc.get("uid", ""), "session": acc.get("session", ""),
                    "jwt": acc.get("jwt", ""), "cookie": acc.get("cookie", ""),
                    "deviceKey": acc.get("deviceKey", ""),
                    "uniqueKey": acc.get("uniqueKey", ""),
                    "loginToken": acc.get("loginToken", "")})
    if acc.get("deviceKey"):
        DEVICE_KEY = acc["deviceKey"]
    # systemInfo 的 UUID 必須跟 deviceKey 一致，否則會被判成「在另一台裝置登入」
    SYS_INFO = acc.get("sysInfo") or sysinfo_for(DEVICE_KEY)
    if acc.get("aaMode") == "new" and acc.get("cardGuid"):
        NEW_CARD_GUID = acc["cardGuid"]
        CARD_GUID = acc["cardGuid"]
    else:
        NEW_CARD_GUID = ""
        if acc.get("cardGuid"):
            CARD_GUID = acc["cardGuid"]
    return True

def _fill_complete(tpl, floor_id, aa, waves):
    body = dict(tpl)
    body.update({"floorId": str(floor_id), "aa": aa,
                 "waves": str(waves), "f": str(waves),
                 "clientTime": str(int(time.time()))})
    for k in ("bl", "bm", "bn", "bo", "bp", "bq", "br"):
        cur = body.get(k, "") or ""
        parts = [x for x in cur.split(",") if x]
        body[k] = ",".join([parts[0] if parts else "0|0|0|0|0|0"] * waves)
    return body


def new_account_clear_main(log=None, stop=None):
    """依序通關主線；任一關鍵步驟失敗就停止。"""
    lp="v2/user/tutorialSkip"
    for fid in MAIN_STORY_FLOORS:
        if stop and stop(): return False,lp,"已中止"
        aa=build_new_account_aa(None,fid); payload=dict(TPL_ENTER)
        _hu, _hc = find_helper(fid, lp)
        payload.update({"floorId":str(fid),"team":"0","teamId":"5","aa":aa,"helperUid":_hu,"clientHelperCard":_hc})
        try:
            r=request_with_retry("/floor/enter",payload,lp,retries=3,timeout=30); j=r.json()
            if j.get("respond")!=1: return False,lp,f"{fid} 進入失敗：{api_response_error(j)}"
            fh=re.search(r'"floorHash":"([a-f0-9]{32})"',r.text)
            if not fh: return False,lp,f"{fid} 找不到 floorHash"
            body=_fill_complete(TPL_COMPLETE,fid,aa,10); body["floorHash"]=fh.group(1)
            r2=request_with_retry("/v2/floor/complete",body,"floor/enter",retries=3,timeout=30); j2=r2.json()
            if j2.get("respond")!=1: return False,"v2/floor/complete",f"{fid} 完成失敗：{api_response_error(j2)}"
            lp="v2/floor/complete"
            global _LAST_MAIN_LEVEL
            _LAST_MAIN_LEVEL = str(j2.get("user",{}).get("level") or _LAST_MAIN_LEVEL)
            if log: log("   %s 通關成功 → Lv%s"%(fid,j2.get("user",{}).get("level","?")))
            time.sleep(0.35)
        except Exception as ex: return False,lp,f"{fid}：{friendly_error(ex)}"
    return True,lp,""


def new_account_clear_7319(lp):
    aa="0|2771|1903|707|3840|15|99|2135|3782|0|15|0|0|0|0|23260|-1|-1|-1|-1|-1|1903|707|3840"; payload=dict(TPL_ENTER)
    _hu, _hc = find_helper(7319, lp)
    payload.update({"floorId":"7319","team":"0","teamId":"5","aa":aa,"helperUid":_hu,"clientHelperCard":_hc})
    try:
        r=request_with_retry("/floor/enter",payload,lp,retries=3,timeout=30); fh=re.search(r'"floorHash":"([a-f0-9]{32})"',r.text)
        if not fh: return False,"7319 找不到 floorHash"
        body=_fill_complete(TPL_COMPLETE,7319,aa,4); body["floorHash"]=fh.group(1)
        j=request_with_retry("/v2/floor/complete",body,"floor/enter",retries=3,timeout=30).json()
        return j.get("respond")==1,api_response_error(j) if j.get("respond")!=1 else "1"
    except Exception as ex: return False,friendly_error(ex)


# 取得召喚師後要打的 18 關（入門任務），全部用 teamId=1
EXTRA_FLOORS = [13001, 13002, 13003, 13004, 13005, 13007, 13006, 13008, 13009,
                9104, 9105, 9106, 9108, 9107, 9109, 9110, 9111, 9112]


def query_diamond(unique_key=None, lp="v2/floor/complete"):
    """查目前帳號魔法石數量；失敗回 -1。"""
    for body in ({"type": "device", "deviceKey": DEVICE_KEY, "uniqueKey": unique_key or UNIQUE_KEY}, {}):
        try:
            t = api("/v2/user/login", body, lp).text
            m = re.search(r'"diamond":"?(\d+)', t)
            if m:
                return int(m.group(1))
        except Exception:
            pass
    return -1


def _api_auth(path, extra, lp, timeout=30):
    """請求遇到認證失效時自動 relogin 再重試一次。"""
    r = api(path, extra, lp, timeout=timeout)
    try:
        j = r.json()
    except Exception:
        return r
    if j.get("respond") == 3 and "認證" in str(j.get("errorMessage", "")):
        try:
            if relogin():
                r = api(path, extra, lp, timeout=timeout)
        except Exception:
            pass
    return r


def new_account_clear_extra(log=None, stop=None):
    """通關 18 個入門關卡；回傳 (成功數, lastRequestPath)。"""
    lp = "v2/floor/complete"
    ok = 0
    aa = build_new_account_aa(NEW_CARD_GUID, "7640")
    # 主線跑完 JWT 可能已接近到期，進 18 關前先續一次
    try:
        relogin()
    except Exception:
        pass
    for _idx, fl in enumerate(EXTRA_FLOORS, 1):
        if _idx % 6 == 1 and _idx > 1:
            try:
                relogin()          # 每 6 關再續一次，避免長跑過期
            except Exception:
                pass
        if stop and stop():
            break
        hu, hc = find_helper(fl, lp)
        payload = dict(TPL_ENTER)
        payload.update({"floorId": str(fl), "team": "0", "teamId": "1", "aa": aa,
                        "helperUid": hu, "clientHelperCard": hc})
        try:
            r = _api_auth("/floor/enter", payload, lp)
            fh = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
            if not fh:
                if log:
                    log("   %s 進關失敗 %s" % (fl, str(r.json().get("errorMessage"))[:40]))
                continue
            body = _fill_complete(TPL_COMPLETE, fl, aa, 10)
            body["floorHash"] = fh.group(1)
            body["team"] = "0"
            r2 = _api_auth("/v2/floor/complete", body, "floor/enter")
            lp = "v2/floor/complete"
            if r2.json().get("respond") == 1:
                ok += 1
        except Exception as ex:
            if log:
                log("   %s 異常：%s" % (fl, str(ex)[:40]))
        time.sleep(0.25)
    if log:
        log("   入門關卡完成 %d/%d" % (ok, len(EXTRA_FLOORS)))
    return ok, lp


def new_account_claim_questboard(quest_boards, log=None, lp="v2/floor/complete"):
    """領取入門任務板獎勵（含魔法石）。回傳 (領到數, 最後 path)。"""
    got = 0
    for qid in (quest_boards or []):
        try:
            r = _api_auth("/v2/quest/questBoard/claim", {"questBoardIds": qid}, lp)
            lp = "v2/quest/questBoard/claim"
            j = r.json()
            if j.get("respond") == 1:
                got += 1
                rw = (j.get("data") or {}).get("rewards") or []
                if log and rw:
                    log("   %s 領到 %d 項獎勵" % (qid[:3], len(rw)))
        except Exception:
            pass
        time.sleep(0.3)
    if log:
        log("   任務板領取 %d/%d" % (got, len(quest_boards or [])))
    return got, lp


def new_account_claim_summoner():
    r=request_with_retry("/v2/user/reward/rewardList",{"category":"2"},"v2/floor/complete",retries=3,timeout=30)
    if "13449" not in r.text: return None,"獎勵清單沒有 13449（7319 未通關？）"
    r2=request_with_retry("/v2/user/reward/claimOne",{"category":"2","rewardId":"13449"},"v2/user/reward/rewardList",retries=3,timeout=30); j2=r2.json()
    for c in j2.get("userSummonerCards",[]):
        if str(c.get("summonerInfoId"))=="20001": return c,None
    return None,"claimOne respond=%s 未發放召喚師"%j2.get("respond")


def new_account_set_leader(guid):
    r=request_with_retry("/v2/user/teams/update",{"teamId":"5","name":"","cards":"%s,0,0,0,0"%guid,"crafts":"0,0,0,0,0","chrononCards":"0,0,0,0,0"},"v2/user/reward/claimOne",retries=3,timeout=30)
    return r.json().get("respond")==1


def new_account_full_flow(log=None, stop=None):
    def emit(msg):
        if log: log(msg)
    emit("① 正在註冊新帳號…"); r=register_account()
    if not r.get("ok"): return {"ok":False,"error":r.get("error","註冊失敗")}
    acc={"uid":r["uid"],"session":r["session"],"jwt":r.get("token",""),"cookie":r.get("cookie",""),"deviceKey":r.get("deviceKey",DEVICE_KEY),"uniqueKey":r.get("uniqueKey",""),"loginToken":""}
    switch_account(acc,persist=False); emit("   註冊成功 UID：%s"%acc["uid"])
    if stop and stop(): return {"ok":False,"account":acc,"error":"已中止"}
    try:
        emit("② 跳過新手教學…"); j=request_with_retry("/v2/user/tutorialSkip",{},"v2/user/register",retries=3).json()
        if j.get("respond")!=1: return {"ok":False,"account":acc,"error":"跳過教學失敗："+api_response_error(j)}
        emit("③ 通關主線 19 關…"); ok,lp,err=new_account_clear_main(emit,stop)
        if not ok: return {"ok":False,"account":acc,"error":"主線失敗："+err}
        emit("④ 7319 戰友單挑…"); ok,resp=new_account_clear_7319(lp)
        if not ok: return {"ok":False,"account":acc,"error":"7319 通關失敗：%s"%resp}
        emit("⑤ 領取召喚師（20001）…"); card,err=new_account_claim_summoner()
        if not card: return {"ok":False,"account":acc,"error":err}
        guid=card.get("cardGuid","")
        if not guid: return {"ok":False,"account":acc,"error":"領取成功但缺少召喚師 GUID"}
        emit("⑥ 設為隊長…")
        if not new_account_set_leader(guid): return {"ok":False,"account":acc,"error":"設定隊長失敗"}
        global NEW_CARD_GUID,CARD_GUID
        NEW_CARD_GUID=guid; CARD_GUID=guid; acc["cardGuid"]=guid

        emit("⑦ 通關 18 個入門關卡（13001-13009 / 9104-9112）…")
        _okc, _lp2 = new_account_clear_extra(emit, stop)
        _dia0 = query_diamond(r.get("uniqueKey"), _lp2)
        if log:
            emit("   目前魔法石：%s" % _dia0)
        emit("⑧ 領取入門任務獎勵（含魔法石）…")
        _got, _lp3 = new_account_claim_questboard(r.get("questBoards") or [], emit, _lp2)
        _dia1 = query_diamond(r.get("uniqueKey"), _lp3)
        if log:
            emit("   領取後魔法石：%s（%+d）" % (_dia1, (_dia1 - _dia0) if _dia1 >= 0 and _dia0 >= 0 else 0))
        try:
            global _LAST_DIAMOND
            _LAST_DIAMOND = _dia1
        except Exception:
            pass
        emit("✅ 開箱完成，可直接開始刷固定模式")
        return {"ok":True,"account":acc,"cardGuid":guid,"level":_LAST_MAIN_LEVEL,"error":""}
    except Exception as ex: return {"ok":False,"account":acc,"error":friendly_error(ex)}


class ApiRequestError(RuntimeError):
    """帶有可讀錯誤分類的 API 例外。"""

    def __init__(self, category, message):
        super().__init__(message)
        self.category = category


def request_with_retry(path, extra=None, lp="v2/user/login", lt="1489",
                       retries=3, timeout=30, on_retry=None, on_failure=None, api_func=None):
    """對暫時性網路／伺服器錯誤有限重試，不對認證與資料錯誤盲目重試。"""
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            response = (api_func or api)(path, extra, lp, lt, timeout)
            status = getattr(response, "status_code", 200)
            if status in (401, 403):
                raise ApiRequestError("認證失效", f"HTTP {status}：JWT、Session 或 Cookie 可能已過期")
            if status == 429 or status >= 500:
                raise ApiRequestError("伺服器暫時錯誤", f"HTTP {status}")
            if status >= 400:
                raise ApiRequestError("HTTP 錯誤", f"HTTP {status}")
            # 部分 API 會以 HTTP 200 回傳 Calling Too Fast，不能直接當成一般資料失敗。
            # reset 有自己的專用重試流程；其餘 complete／story API 在這裡退避重試。
            if "summoner/card/reset" not in path:
                try:
                    payload = response.json()
                except (ValueError, TypeError):
                    payload = {}
                message = str(payload.get("errorMessage", "")) if isinstance(payload, dict) else ""
                if "calling too fast" in message.lower() or "too fast" in message.lower():
                    limited = ApiRequestError("伺服器限速", f"Calling Too Fast：{message[:100]}")
                    last_error = limited
                    if on_failure:
                        on_failure(limited)
                    if attempt < retries:
                        wait = float(attempt * 1.5)
                        if on_retry:
                            on_retry(attempt, limited)
                        time.sleep(wait)
                        continue
                    # 最後一次保留原始 response，讓上層記錄 complete/story 的實際錯誤。
            return response
        except ApiRequestError as exc:
            last_error = exc
            if on_failure:
                on_failure(exc)
            if exc.category != "伺服器暫時錯誤" or attempt >= retries:
                raise
        except requests.exceptions.Timeout:
            last_error = ApiRequestError("連線逾時", f"等待伺服器超過 {timeout} 秒")
            if on_failure:
                on_failure(last_error)
        except requests.exceptions.ConnectionError:
            last_error = ApiRequestError("網路連線失敗", "請檢查網路或伺服器是否可連線")
            if on_failure:
                on_failure(last_error)
        except requests.exceptions.RequestException as exc:
            last_error = ApiRequestError("網路請求失敗", str(exc))
            if on_failure:
                on_failure(last_error)
        if attempt < retries:
            if on_retry:
                on_retry(attempt, last_error)
            wait = attempt * 2.0 if getattr(last_error, "category", "") == "連線逾時" else attempt
            time.sleep(wait)
    raise last_error or ApiRequestError("未知錯誤", "API 請求失敗")


def friendly_error(exc):
    if isinstance(exc, ApiRequestError):
        return f"{exc.category}：{exc}"
    if isinstance(exc, json.JSONDecodeError):
        return "回應格式錯誤：伺服器回傳的資料不是有效 JSON"
    return f"{type(exc).__name__}：{exc}"


def api_response_error(data):
    message = str(data.get("errorMessage", data))
    lowered = message.lower()
    if "calling too fast" in lowered or "too fast" in lowered:
        return f"伺服器限速：{message[:100]}"
    if "not enough stamina" in lowered:
        return "體力不足"
    if any(word in lowered for word in ("token", "jwt", "session", "unauthorized", "login")):
        return "認證失效"
    if "helper" in lowered:
        return "戰友資料錯誤"
    return message[:120]


def _decode_har_body(entry):
    """解密 HAR 中的 API request body；失敗時回傳 None。"""
    try:
        raw = urllib.parse.unquote(entry["request"]["postData"]["text"])
        match = re.search(r"head=([A-Za-z0-9+/=]+)", raw)
        if not match:
            return None
        hb = base64.b64decode(match.group(1) + "=" * ((4 - len(match.group(1)) % 4) % 4))
        plain = AES.new(AES_KEY, AES.MODE_CBC, hb[:16]).decrypt(hb[48:])
        from Crypto.Util.Padding import unpad
        return json.loads(unpad(plain, AES.block_size).decode("utf-8"))
    except Exception:
        return None


def extract_har_update(har_file):
    """從 HAR 擷取登入資訊與模板，不直接寫檔。"""
    with open(har_file, encoding="utf-8", errors="replace") as f:
        har = json.load(f)
    entries = har.get("log", {}).get("entries", [])
    if not entries:
        raise ValueError("HAR 沒有任何請求紀錄")

    token = session = uid = cookie = device_key = card_updated = system_info = ""
    login_token = unique_key = ""
    templates = {}
    card_guid = ""

    for entry in entries:
        url = entry.get("request", {}).get("url", "")
        response_text = entry.get("response", {}).get("content", {}).get("text", "") or ""
        if "v2/user/login" in url:
            m = re.search(r'"token":"(eyJ[A-Za-z0-9_.-]+)"', response_text)
            if m and not token:
                token = m.group(1)
            m = re.search(r'"session":"([a-f0-9]{32})"', response_text)
            if m and not session:
                session = m.group(1)
            m = re.search(r'"uid":"?(\d+)', response_text)
            if m and not uid:
                uid = m.group(1)

        if "cloudfront" in url and "/api/" in url:
            for header in entry.get("request", {}).get("headers", []):
                if header.get("name", "").lower() == "cookie":
                    cookie = header.get("value", "")
            body = _decode_har_body(entry)
            if body:
                device_key = body.get("deviceKey", device_key)
                card_updated = body.get("cardUpdatedAt", card_updated)
                system_info = body.get("systemInfo", system_info)
                card_guid = body.get("cardGuid", card_guid)
                # ★ loginToken / uniqueKey（自動續期的关键，换帳號必须更新）
                if "loginToken" in body:
                    login_token = body["loginToken"] or ""   # 空也要记录（覆盖舊值）
                if body.get("uniqueKey"):
                    unique_key = body["uniqueKey"]

        body = _decode_har_body(entry)
        if body:
            if "floor/complete" in url and "story" not in url:
                templates["complete"] = body
            elif "floor/enter" in url:
                templates["enter"] = body
            elif "story/complete" in url:
                templates["story_complete"] = body
            if body.get("cardGuid") and not card_guid:
                card_guid = body["cardGuid"]

    if not token:
        for entry in entries:
            raw = urllib.parse.unquote(entry.get("request", {}).get("postData", {}).get("text", "") or "")
            m = re.search(r'(?:[&?])token=(eyJ[A-Za-z0-9_.-]+)', raw)
            if m:
                token = m.group(1)
                break
    if not token:
        raise ValueError("找不到 JWT，請確認 HAR 包含登入流程")

    # 從解密後的模板抓版本資訊（HAR 是最可靠的動態來源）
    _v = _vk = _rev = ""
    for _key in ("enter", "complete", "story_complete"):
        _t = templates.get(_key) or {}
        if not _v and _t.get("version"):
            _v = str(_t["version"])
        if not _vk and _t.get("versionKey"):
            _vk = str(_t["versionKey"])
        if not _rev and _t.get("revision"):
            _rev = str(_t["revision"])

    return {
        "JWT": token, "SESSION": session, "UID": uid, "COOKIE": cookie,
        "DEVICE_KEY": device_key, "CARD_UPDATED": card_updated,
        "SYS_INFO": system_info, "CARD_GUID": card_guid, "templates": templates,
        "LOGIN_TOKEN": login_token, "UNIQUE_KEY": unique_key,
        "VERSION": _v, "VERSION_KEY": _vk, "REVISION": _rev,
        "entry_count": len(entries),
    }


APP_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
CONFIG_PATH = os.path.join(APP_DIR, "tos_config.json")


def save_external_config():
    if REGISTRATION_SHARE: return
    payload={"format_version":1,"updated_at":time.strftime("%Y-%m-%dT%H:%M:%S%z"),"values":{name:globals().get(name,"") for name in ("JWT","SESSION","UID","DEVICE_KEY","COOKIE","CARD_UPDATED","CARD_GUID","SYS_INFO","LOGIN_TOKEN","UNIQUE_KEY")},"templates":{"enter":TPL_ENTER,"complete":TPL_COMPLETE,"story_complete":TPL_STORY_COMPLETE}}
    tmp=CONFIG_PATH+".tmp"
    with open(tmp,"w",encoding="utf-8",newline="\n") as f: json.dump(payload,f,ensure_ascii=False,indent=2); f.write("\n")
    os.replace(tmp,CONFIG_PATH)


def load_external_config():
    """從 EXE／Python 同資料夾載入設定；不存在時沿用內建初始值。"""
    if not os.path.exists(CONFIG_PATH):
        return
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    for name, value in config.get("values", {}).items():
        if name in {"JWT", "SESSION", "UID", "DEVICE_KEY", "COOKIE",
                    "CARD_UPDATED", "CARD_GUID", "SYS_INFO",
                    "LOGIN_TOKEN", "UNIQUE_KEY"} and value:
            globals()[name] = value
    for key, variable in (("complete", "TPL_COMPLETE"),
                          ("enter", "TPL_ENTER"),
                          ("story_complete", "TPL_STORY_COMPLETE")):
        if key in config.get("templates", {}):
            globals()[variable] = config["templates"][key]


def create_initial_config():
    """第一次啟動時建立外部設定檔，讓 EXE 資料夾結構清楚可見。"""
    payload = {
        "format_version": 1,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "values": {name: globals().get(name, "") for name in (
            "JWT", "SESSION", "UID", "DEVICE_KEY", "COOKIE",
            "CARD_UPDATED", "CARD_GUID", "SYS_INFO",
            "LOGIN_TOKEN", "UNIQUE_KEY")},
        "templates": {
            "enter": TPL_ENTER,
            "complete": TPL_COMPLETE,
            "story_complete": TPL_STORY_COMPLETE,
        },
    }
    with open(CONFIG_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


# 啟動時先載入外部設定；設定檔損壞時保留程式內建資料，避免 GUI 無法開啟。
try:
    if not os.path.exists(CONFIG_PATH):
        create_initial_config()
    load_external_config()
except (OSError, ValueError, TypeError, json.JSONDecodeError):
    pass


def apply_har_update(har_file):
    """將 HAR 寫入 EXE 外部設定檔，不修改 EXE 或 Python 原始碼。"""
    update = extract_har_update(har_file)
    old_config = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            old_config = json.load(f)

    values = dict(old_config.get("values", {}))
    for name in ("JWT", "SESSION", "UID", "DEVICE_KEY", "COOKIE",
                 "CARD_UPDATED", "CARD_GUID", "SYS_INFO",
                 "UNIQUE_KEY"):
        if update.get(name):
            values[name] = update[name]
    # LOGIN_TOKEN 特殊：空值也要覆盖（不同帳號有的没 loginToken）
    if "LOGIN_TOKEN" in update:
        values["LOGIN_TOKEN"] = update["LOGIN_TOKEN"] or ""

    templates = dict(old_config.get("templates", {}))
    for key, value in update["templates"].items():
        templates[key] = value

    payload = {
        "format_version": 1,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "values": values,
        "templates": templates,
    }
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    # 先驗證 JSON，再使用暫存檔＋replace，避免寫到一半中斷造成損壞。
    json.loads(encoded)
    backup = CONFIG_PATH + ".bak"
    if os.path.exists(CONFIG_PATH):
        shutil.copy2(CONFIG_PATH, backup)
    temp_path = CONFIG_PATH + ".tmp"
    try:
        with open(temp_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(encoded)
        os.replace(temp_path, CONFIG_PATH)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

    for name, value in values.items():
        globals()[name] = value
    for key, variable in (("complete", "TPL_COMPLETE"),
                          ("enter", "TPL_ENTER"),
                          ("story_complete", "TPL_STORY_COMPLETE")):
        if key in templates:
            globals()[variable] = templates[key]
    return update, backup


# ===== 以下由分享版 v9.8 移植（公會／捐獻／刷關）=====
DONATE_CONCURRENCY = 20   # 同時捐獻的最大帳號數（其餘排隊）
DONATE_TIERS = [(100, 100000), (200, 200000), (500, 500000), (1000, 1000000),
                (10000, 10000000), (20000, 20000000), (50000, 50000000)]

def tier_amount(text):
    """從下拉文字「50000 黃金（5000 萬）」精確取出金幣數量。
    不能用子串比對：'500' 是 '50000' 的子串，會誤判成 50 萬。"""
    m2 = re.search(r"(\d+)\s*黃金", str(text or ""))
    if not m2:
        return 0
    gold = int(m2.group(1))
    for g, c in DONATE_TIERS:
        if g == gold:
            return c
    return 0


def query_coin(unique_key=None, lp="v2/floor/complete"):
    """查目前帳號金幣；失敗回 -1。"""
    for fresh in (True, False):
        try:
            t = api("/v2/user/login",
                    {"type": "device", "deviceKey": DEVICE_KEY,
                     "uniqueKey": unique_key or UNIQUE_KEY},
                    lp, fresh=fresh).text
            m = re.search(r'"coin":"?(\d+)', t)
            if m:
                return int(m.group(1))
        except Exception:
            pass
    return -1


def donate(guild_id, coin, unique_key=None, lp="v2/floor/complete"):
    """捐獻金幣。回傳 (ok, 說明)。
    注意：超過餘額時伺服器仍回 respond=1 但不扣錢，
    所以必須比對捐前捐後金幣才能確認真實結果。
    """
    gid = str(guild_id or "").strip()
    try:
        amt = int(coin)
    except Exception:
        return False, "金額無效"
    if not gid:
        return False, "未指定公會 ID"
    if amt <= 0:
        return False, "金額必須大於 0"
    before = query_coin(unique_key, lp)
    try:
        j = {}
        _last = ""
        # Calling Too Fast 時自動退避重試（2 / 4 / 6 秒）
        for _att in range(4):
            r = _api_auth("/v2/guild/donate", {"guildId": gid, "coin": str(amt)}, lp)
            j = r.json()
            if j.get("respond") == 1:
                break
            _last = str(j.get("errorMessage", ""))
            if "Too Fast" in _last or "TooFast" in _last or "too fast" in _last.lower():
                time.sleep(2 + _att * 2)
                continue
            return False, _last[:80] or ("respond=%s" % j.get("respond"))
        if j.get("respond") != 1:
            return False, "限速重試仍失敗：%s" % _last[:60]
    except Exception as ex:
        return False, "%s: %s" % (type(ex).__name__, str(ex)[:60])
    time.sleep(0.3)
    after = query_coin(unique_key, lp)
    if before < 0 or after < 0:
        return True, "已送出（無法核對餘額）"
    diff = before - after
    if diff == amt:
        return True, "已捐獻 %s（餘額 %s → %s）" % (
            format(amt, ","), format(before, ","), format(after, ","))
    if diff == 0:
        return False, "未扣款（餘額不足或公會已滿級）"
    return True, "部分扣除 %s（要求 %s）" % (format(diff, ","), format(amt, ","))


def guild_search(guild_id=None, lp="v2/quest/questBoard/claim"):
    """查公會資訊；回傳 dict（含 totalRequests / newRequest / totalMembers）或 None。"""
    gid = str(guild_id or DEFAULT_GUILD_ID).strip()
    if not gid:
        return None
    try:
        r = api("/v2/guild/search", {"guildId": gid}, lp)
        j = r.json()
        if j.get("respond") != 1:
            return None
        return (j.get("data") or {}).get("guild") or None
    except Exception:
        return None


def leave_guild(guild_id=None, unique_key=None, lp="v2/guild/search", verify=True):
    """退出公會。回傳 (ok, 說明)。"""
    gid = str(guild_id or "").strip()
    try:
        r = _api_auth("/v2/guild/member/leave", {"guildId": gid} if gid else {}, lp)
        j = r.json()
        if j.get("respond") != 1:
            em = str(j.get("errorMessage", ""))[:60]
            if "Invalid Guild" not in em:
                return False, em or ("respond=%s" % j.get("respond"))
            # Invalid Guild 有兩種可能：已退出 or 公會 ID 錯 → 一律查 guildId 確認
            pass
    except Exception as ex:
        return False, "%s: %s" % (type(ex).__name__, str(ex)[:60])
    if not verify:
        return True, "已退出"
    time.sleep(0.6)
    try:
        t = api("/v2/user/login", {"type": "device", "deviceKey": DEVICE_KEY,
                                   "uniqueKey": unique_key or UNIQUE_KEY},
                "v2/guild/member/leave", fresh=True).text
        m2 = re.search(r'"guildId":"?([^,\"]*)', t)
        if m2 and str(m2.group(1)) in ("0", ""):
            return True, "已退出公會"
        return True, "已送出退出（仍顯示公會 %s）" % (m2.group(1) if m2 else "?")
    except Exception:
        return True, "已送出退出"


def query_member_guild(unique_key=None, lp="v2/floor/complete"):
    """查目前帳號的 guildId；回傳字串（"0" = 不在公會）。"""
    try:
        t = api("/v2/user/login", {"type": "device", "deviceKey": DEVICE_KEY,
                                   "uniqueKey": unique_key or UNIQUE_KEY},
                lp, fresh=True).text
        m2 = re.search(r'"guildId":"?([^,\"]*)', t)
        return m2.group(1) if m2 else ""
    except Exception:
        return ""


def pick_max_tier(balance):
    """依餘額挑最大的可用檔位（一次捐最多，次數最少）。"""
    best = 0
    for gold, coin in DONATE_TIERS:
        if coin <= balance:
            best = coin
    return best


def donate_all(guild_id, coin, unique_key=None, max_times=200, log=None, stop=None,
               auto_tier=True):
    """持續捐到不能捐為止。
    優先用指定檔位；餘額不夠就降到餘額允許的最大檔。
    不再重複查餘額（donate 內部已經比對過捐前捐後），所以每輪只需 3 次請求。
    回傳 (次數, 總金額)。"""
    times = 0
    total = 0
    first = True
    while times < max_times:
        if stop and stop():
            break
        ok, info = donate(guild_id, coin, unique_key, "v2/floor/complete")
        if not ok:
            em = str(info or "")
            if auto_tier and ("餘額不足" in em or "未扣款" in em):
                # 檔位超過餘額 → 降到最大可用檔再試
                bal = query_coin(unique_key, "v2/floor/complete")
                tier = pick_max_tier(bal) if bal > 0 else 0
                if tier > 0 and tier < int(coin):
                    if log and first:
                        log("   餘額 %s 不足 %s，改用 %s 檔" % (
                            format(bal, ","), format(int(coin), ","), format(tier, ",")))
                    ok2, info2 = donate(guild_id, tier, unique_key, "v2/floor/complete")
                    if ok2:
                        times += 1
                        total += tier
                        coin = tier        # 之後都用這個較小檔
                        first = False
                        if log:
                            log("   第 %d 次捐 %s　%s" % (times, format(tier, ","), info2))
                        time.sleep(0.2)
                        continue
                if log:
                    log("   餘額不足最小檔，停止")
                break
            if log:
                log("   停止：%s" % em)
            break
        times += 1
        total += int(coin)
        first = False
        if log:
            log("   第 %d 次捐 %s　%s" % (times, format(int(coin), ","), info))
        time.sleep(0.2)
    return times, total


def join_guild(guild_id=None, lp="v2/quest/questBoard/claim", verify=True):
    """申請加入指定公會。先查再送（照 HAR 順序），可選回查待審數量。
    公會 ID 為空時直接跳過（不申請），回傳 (False, 說明)。"""
    gid = str(guild_id).strip() if guild_id else ""
    if not gid:
        return False, "未指定公會 ID（不申請）"
    try:
        before = guild_search(gid, lp)
        # 照 HAR 順序：先 search，再用 lastRequestPath=v2/guild/search 送出
        # 高並發時伺服器會限速／丟包，重試 3 次（每次退避）
        r = None
        j = {}
        _last = ""
        for _att in range(3):
            r = _api_auth("/v2/guild/request/send", {"guildId": gid}, "v2/guild/search")
            j = r.json()
            if j.get("respond") == 1:
                break
            _last = str(j.get("errorMessage", "")) or ("respond=%s" % j.get("respond"))
            time.sleep(1.2 + _att * 1.0)
        if j.get("respond") != 1:
            return False, _last[:80]
        if not verify:
            return True, gid
        time.sleep(1.5)
        after = guild_search(gid, "v2/guild/request/send")
        if before and after:
            b1 = int(before.get("totalRequests") or 0)
            a1 = int(after.get("totalRequests") or 0)
            b2 = int(before.get("newRequest") or 0)
            a2 = int(after.get("newRequest") or 0)
            if a1 > b1 or a2 > b2:
                return True, "已送出（待審 %s→%s）" % (b1, a1)
            return True, "已送出（待審數量未變 %s，可能已申請過或已滿）" % a1
        return True, "已送出（無法回查）"
    except Exception as ex:
        return False, "%s: %s" % (type(ex).__name__, str(ex)[:60])


def farm_account(uid, rounds, floor_id=None, waves=0, floors_list=None, stop=None, on_round=None,
                 until_no_diamond=False, unique_key=None, recover="diamond"):
    """刷單一帳號。
    floor_id=None 且有 floors_list → 章節模式（每輪把所有勾選關卡各打一次）
    floor_id=None 且無 floors_list   → 固定模式（reset→7640→7707）
    有 floor_id                      → 自訂關卡
    回傳 {"ok","rounds","coin","exp","level","error"}"""
    accs = load_accounts()
    acc = None
    for a in accs:
        if str(a.get("uid")) == str(uid):
            acc = a
            break
    if not acc:
        return {"ok": False, "rounds": 0, "coin": 0, "exp": 0, "error": "帳號不存在"}

    switch_account({"uid": acc.get("uid", ""), "session": acc.get("session", ""),
                    "jwt": acc.get("jwt", ""), "cookie": acc.get("cookie", ""),
                    "deviceKey": acc.get("deviceKey", ""),
                    "uniqueKey": acc.get("uniqueKey", ""),
                    "loginToken": acc.get("loginToken", "")})
    if acc.get("deviceKey"):
        DEVICE_KEY = acc["deviceKey"]
        globals()["DEVICE_KEY"] = acc["deviceKey"]
    globals()["SYS_INFO"] = acc.get("sysInfo") or sysinfo_for(globals()["DEVICE_KEY"])
    tpl = acc.get("templates") or {}
    for key, name in (("enter", "TPL_ENTER"), ("complete", "TPL_COMPLETE"),
                      ("story_complete", "TPL_STORY_COMPLETE")):
        if isinstance(tpl.get(key), dict) and tpl[key]:
            globals()[name] = tpl[key]
    if acc.get("aaMode") == "new" and acc.get("cardGuid"):
        globals()["NEW_CARD_GUID"] = acc["cardGuid"]
        globals()["CARD_GUID"] = acc["cardGuid"]
    else:
        globals()["NEW_CARD_GUID"] = ""
        if acc.get("cardGuid"):
            globals()["CARD_GUID"] = acc["cardGuid"]

    try:
        relogin()
    except Exception:
        pass

    guid = acc.get("cardGuid", "")
    coin_sum = exp_sum = 0
    ok = 0
    level = acc.get("level") or ""
    helper_cache = {}

    # 本輪要打的關卡清單
    if floors_list:
        base_targets = [(str(a), int(b) or 0) for a, b in floors_list]
    elif floor_id is None:
        base_targets = [("7640", 10)]
    else:
        _wv = waves
        if not _wv:
            _fi = get_floor_info(str(floor_id))
            if not _fi:
                # 內建表還沒載入（例如活動關卡），懶加載一次再查
                try:
                    load_floor_table()
                except Exception:
                    pass
                _fi = get_floor_info(str(floor_id))
            _wv = (_fi.get("waves") if _fi else 0) or 5
        base_targets = [(str(floor_id), int(_wv))]

    total_target = rounds * len(base_targets)

    costs = []
    _st0 = acc.get("stamina")
    if _st0 is None and acc.get("diamond") is not None:
        _st0 = None
    stamina_now = [int(_st0) if str(_st0 or "").isdigit() else 0]
    # 先取一次錢包餘額，之後才能用前後差反推每關收益
    coin_now = [0]
    try:
        coin_now[0] = query_coin(unique_key or acc.get("uniqueKey"), "v2/floor/complete")
    except Exception:
        coin_now[0] = 0

    def do_floor(fid, wv):
        """打一關，回傳 (ok, coin, exp)。"""
        if fid == "7640" and not floors_list:
            _api_auth("/v2/summoner/card/reset",
                      {"cardGuid": guid, "clientTime": str(int(time.time()))}, "v2/floor/complete")
        if fid not in helper_cache:
            helper_cache[fid] = find_helper(fid, "v2/floor/complete")
        hu, hc = helper_cache[fid]
        if not hc or hc.count("|") < 5 or hc.rstrip().endswith("|"):
            hu, hc = hu or "0", DEFAULT_HELPER_CARD
        p = dict(TPL_ENTER)
        p.update({"floorId": fid, "team": get_team()[0], "teamId": get_team()[1],
                  "aa": get_aa(fid), "helperUid": hu, "clientHelperCard": hc})
        # 黃金之日等活動關不需要 reset，lastRequestPath 要用上一個真實請求
        _lp_enter = "v2/summoner/card/reset" if (fid == "7640" and not floors_list) else "v2/floor/complete"
        m = None
        for _try in range(3):
            r = _api_auth("/floor/enter", p, _lp_enter)
            m = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
            if m:
                break
            em = str(r.json().get("errorMessage", ""))
            if "Not enough stamina" in em:
                if str(recover) == "none":
                    print("      [do_floor] %s 體力不足（回體已關閉）停止" % fid, flush=True)
                    return False, 0, 0
                try:
                    _rec = str(recover)
                    if _rec in ("item", "100001", "100005", "100006"):
                        _iid = _rec if _rec.startswith("1000") else "100001"
                        rr = _api_auth("/user/items/consume", {"itemId": _iid}, "floor/enter")
                        _tag = "體力罐 %s" % _iid
                    else:
                        rr = _api_auth("/v2/user/diamond/restore/stamina", None, "floor/enter")
                        _tag = "魔法石"
                    if rr.json().get("respond") == 1:
                        print("      [do_floor] %s 體力不足→用%s回體，重試本關" % (fid, _tag), flush=True)
                        time.sleep(0.8)
                        continue
                except Exception:
                    pass
            print("      [do_floor] %s enter失敗 respond=%s err=%s" % (
                fid, r.json().get("respond"), em[:50]), flush=True)
            break
        if not m:
            time.sleep(0.6)
            return False, 0, 0
        bf = dict(TPL_COMPLETE)
        bf["aa"] = get_aa(fid); bf["fg"] = bf["aa"]
        bf["team"] = get_team()[0]; bf["floorId"] = fid
        bf["waves"] = str(wv); bf["f"] = str(wv)
        bf["floorHash"] = m.group(1); bf["clientTime"] = str(int(time.time()))
        for kk in ("bl", "bm", "bn", "bo", "bp", "bq", "br"):
            cur = bf.get(kk, "") or ""
            ps = [x for x in cur.split(",") if x]
            bf[kk] = ",".join([ps[0] if ps else "0|0|0|0|0|0"] * wv)
        r2 = _api_auth("/v2/floor/complete", bf, "floor/enter")
        j2 = r2.json()
        if j2.get("respond") != 1:
            print("      [do_floor] %s complete失敗 respond=%s err=%s" % (
                fid, j2.get("respond"), str(j2.get("errorMessage", ""))[:50]), flush=True)
            time.sleep(0.6)
            return False, 0, 0
        t = r2.text
        c = int(re.search(r'"coinGain":(\d+)', t).group(1)) if re.search(r'"coinGain":(\d+)', t) else -1
        e = int(re.search(r'"expGain":(\d+)', t).group(1)) if re.search(r'"expGain":(\d+)', t) else 0
        lv = (j2.get("user") or {}).get("level")
        nonlocal level
        if lv:
            level = str(lv)
        # coin 欄位可能是 "coin":123 或 "coin":"123"，兩種都要吃
        _cn = re.search(r'"coin":"?(\d+)', t)
        if _cn:
            _cur = int(_cn.group(1))
            if c < 0:
                # 沒有 coinGain → 用錢包總額差反推本關收益
                if coin_now[0] > 0 and _cur > coin_now[0]:
                    c = _cur - coin_now[0]
                else:
                    c = 0
            coin_now[0] = _cur
        elif c < 0:
            c = 0
        for _pat in (r'"currentStamina":(\d+)', r'"stamina":"?(\d+)'):
            _mm = re.search(_pat, t)
            if _mm:
                stamina_now[0] = int(_mm.group(1))
                break
        if fid == "7640" and not floors_list:
            r3 = _api_auth("/v2/floor/story/enter", {"floorId": "7707"}, "v2/floor/complete")
            m3 = re.search(r'"floorHash":"([a-f0-9]{32})"', r3.text)
            if m3:
                sc = dict(TPL_STORY_COMPLETE)
                sc["floorHash"] = m3.group(1)
                sc["clientTime"] = str(int(time.time()))
                if globals().get("NEW_CARD_GUID"):
                    sc["summonerCardGuid"] = globals()["NEW_CARD_GUID"]
                _api_auth("/v2/floor/story/complete", sc, "v2/floor/story/enter")
        return True, c, e

    _dia_left = [None]
    for i in range(1, rounds + 1):
        if stop and stop():
            break
        # 勾「刷到魔法石歸零」時，每 5 輪查一次，歸零就停
        if until_no_diamond and i % 5 == 1:
            try:
                _d = query_diamond(unique_key, "v2/floor/complete")
                if _d is not None and _d >= 0:
                    _dia_left[0] = _d
                    if _d <= 0:
                        break
            except Exception:
                pass
        if i % 120 == 1 and i > 1:
            try:
                relogin()
            except Exception:
                pass
        for fid, wv in base_targets:
            if stop and stop():
                break
            _t_round = time.time()
            try:
                good, c, e = do_floor(fid, wv)
            except Exception:
                time.sleep(0.8)
                continue
            if good:
                ok += 1
                coin_sum += c
                exp_sum += e
                costs.append(time.time() - _t_round)
                if on_round and (ok % 3 == 0 or ok == total_target):
                    on_round(ok, total_target, coin_sum, exp_sum, level, {
                        "speed": round(sum(costs) / len(costs), 2) if costs else 0,
                        "fastest": round(min(costs), 1) if costs else 0,
                        "slowest": round(max(costs), 1) if costs else 0,
                        "last": round(costs[-1], 1) if costs else 0,
                        "stamina": stamina_now[0],
                        "coinNow": coin_now[0],
                    })
            time.sleep(0.2)

    _fast = min(costs) if costs else 0
    _slow = max(costs) if costs else 0
    return {"ok": True, "rounds": ok, "total": total_target,
            "coin": coin_sum, "exp": exp_sum, "level": level,
            "speed": round(sum(costs) / len(costs), 2) if costs else 0,
            "fastest": round(_fast, 1), "slowest": round(_slow, 1),
            "stamina": stamina_now[0], "diamond": _dia_left[0], "error": ""}


def build_chapters():
    """由 FLOOR_TABLE 建立章節清單（按 stage 分組，含體力與波數）。
    回傳 [{"stage","name","floors":[(fid,waves,stamina),...],"stamina"}]"""
    grp = {}
    for fid, v in FLOOR_TABLE.items():
        st = str(v.get("stage", "") or "").strip()
        if not st:
            continue
        grp.setdefault(st, []).append((int(fid), v))
    out = []
    for st, items in grp.items():
        items.sort(key=lambda x: x[0])
        nm = re.sub(r"\s*-\s*\d+$", "", str(items[0][1].get("name", "") or ""))
        total = sum(int(v.get("stamina") or 0) for _, v in items)
        out.append({
            "stage": st,
            "name": nm or ("章節" + st),
            "floors": [(f, int(v.get("waves") or 4), int(v.get("stamina") or 0)) for f, v in items],
            "stamina": total,
        })
    out.sort(key=lambda c: (0, int(c["stage"])) if c["stage"].isdigit() else (1, c["stage"]))
    return out


def floors_of_chapters(stages):
    """把勾選的章節展開成 floorId 清單（章節模式下每輪把這些關卡各打一次）。"""
    want = set(str(x) for x in stages)
    out = []
    for c in build_chapters():
        if c["stage"] in want:
            for fid, wv, sta in c["floors"]:
                out.append({"fid": str(fid), "waves": wv, "stamina": sta,
                            "chapter": c["name"]})
    return out


class TOSBot:
    """GUI 與工作執行緒控制器；網路請求流程維持原版。"""

    THEMES = {
        "dark": {
            "bg": "#171321", "surface": "#241b32", "surface2": "#302342",
            "border": "#4a355e", "text": "#fff4fb", "muted": "#c4abc9",
            "accent": "#ff8fbe", "accent2": "#c9a7ff", "success": "#78e5bd",
            "danger": "#ff7895", "blue": "#9dc4ff", "shadow": "#100c17",
        },
        "light": {
            "bg": "#fff5fa", "surface": "#ffffff", "surface2": "#f8e8f2",
            "border": "#efd0e1", "text": "#3b2740", "muted": "#8e6d88",
            "accent": "#e86c9d", "accent2": "#9a78d8", "success": "#42b98c",
            "danger": "#e65d7a", "blue": "#6c9ee8", "shadow": "#ead6e2",
        },
    }

    def __init__(self, root):
        self.root = root
        self.running = False
        self.account_running = False
        self.stop_flag = False
        self.stats = {"loop": 0, "attempted": 0, "success": 0, "coin": 0, "exp": 0,
                      "stamina": 0, "coin_gain": 0, "exp_gain": 0, "start": 0,
                      "durations": [], "duration_total": 0.0, "duration_count": 0,
                      "fastest": 0.0, "slowest": 0.0, "api_failures": 0, "retries": 0,
                      "auth_expired": False}
        self.ui_queue = queue.Queue()
        self.recover_mode = "diamond"
        self.floor_id = "7640"
        self._floor_label_map = {}
        self._all_floor_labels = []
        self.failure_entries = []
        self.chapter_picked = set()
        self.chapter_queue = []
        self.chapter_mode = False
        self.custom_waves = 4
        self.delay_seconds = 0.1
        self.theme_name = "dark"
        self.COLORS = self.THEMES[self.theme_name]
        self.closing = False
        self.account_info = {"stamina": "?", "max_stamina": "?", "diamond": "?", "level": "?"}
        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(80, self._drain_ui_queue)
        self.account_query_manual = False
        self._accounts = []
        self._refresh_account_list()
        self.root.after(350, self._auto_query_stamina)

    def build_ui(self):
        c = self.COLORS
        self.root.title("神魔之塔 · 註冊分享版 v4.2   [%s]" % BUILD_TAG)
        self.root.geometry("900x1000")
        self.root.minsize(760, 780)
        self.root.configure(bg=c["bg"])
        self.root.option_add("*Font", ("Microsoft JhengHei UI", 10))

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=c["bg"])
        style.configure("Surface.TFrame", background=c["surface"])
        style.configure("TLabel", background=c["surface"], foreground=c["text"])
        style.configure("Muted.TLabel", background=c["surface"], foreground=c["muted"])
        style.configure("Title.TLabel", background=c["bg"], foreground=c["accent"],
                        font=("Microsoft JhengHei UI", 21, "bold"))
        style.configure("Subtitle.TLabel", background=c["bg"], foreground=c["muted"])
        style.configure("CardTitle.TLabel", background=c["surface"], foreground=c["text"],
                        font=("Microsoft JhengHei UI", 11, "bold"))
        style.configure("TEntry", fieldbackground=c["surface2"], foreground=c["text"],
                        insertcolor=c["text"], bordercolor=c["border"], padding=7)
        style.configure("TCombobox", fieldbackground=c["surface2"], foreground=c["text"],
                        selectbackground=c["surface2"], selectforeground=c["text"], padding=6)
        style.map("TCombobox",
                  fieldbackground=[("readonly", c["surface2"])],
                  foreground=[("readonly", c["text"])],
                  selectbackground=[("readonly", c["surface2"])],
                  selectforeground=[("readonly", c["text"])])
        style.configure("Accent.TButton", background=c["accent"], foreground="#3b2036",
                        borderwidth=0, padding=(18, 10), font=("Microsoft JhengHei UI", 11, "bold"))
        style.map("Accent.TButton", background=[("active", c["accent2"]), ("disabled", c["border"])])
        style.configure("Secondary.TButton", background=c["surface2"], foreground=c["text"],
                        borderwidth=0, padding=(12, 10), font=("Microsoft JhengHei UI", 9, "bold"))
        style.configure("Danger.TButton", background=c["danger"], foreground="white",
                        borderwidth=0, padding=(18, 10), font=("Microsoft JhengHei UI", 11, "bold"))
        style.map("Danger.TButton", background=[("active", c["accent2"]), ("disabled", c["border"])])
        style.configure("Theme.TButton", background=c["surface2"], foreground=c["accent"],
                        borderwidth=0, padding=(12, 7), font=("Microsoft JhengHei UI", 9, "bold"))
        style.configure("Horizontal.TProgressbar", troughcolor=c["surface2"],
                        background=c["accent"], bordercolor=c["surface2"], thickness=9)
        style.configure("Chapter.Treeview", background=c["surface2"], fieldbackground=c["surface2"],
                        foreground=c["text"], rowheight=30, borderwidth=0, relief="flat",
                        font=("Microsoft JhengHei UI", 10))
        style.configure("Chapter.Treeview.Heading", background=c["surface"], foreground=c["text"],
                        font=("Microsoft JhengHei UI", 10, "bold"), relief="flat", padding=8)

        outer = ttk.Frame(self.root)
        outer.pack(fill="both", expand=True, padx=22, pady=18)
        header = ttk.Frame(outer)
        header.pack(fill="x")
        title_box = ttk.Frame(header)
        title_box.pack(side="left", fill="x", expand=True)
        ttk.Label(title_box, text="♡  神魔之塔 · 離線刷關", style="Title.TLabel").pack(anchor="w")
        ttk.Label(title_box, text="少女系控制台  ·  soft mode", style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))
        self.theme_btn = ttk.Button(header, text="☾ 深色模式", style="Theme.TButton", command=self.toggle_theme)
        self.theme_btn.pack(side="right", anchor="n", pady=(2, 0))
        ttk.Label(outer, text="固定流程：重置 → 7640 → 完成 → 7707 劇情 → 循環",
                  style="Subtitle.TLabel").pack(anchor="w", pady=(3, 10))

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True)
        main_tab = ttk.Frame(self.notebook, padding=(0, 4))
        log_tab = ttk.Frame(self.notebook, padding=(12, 12))
        failure_tab = ttk.Frame(self.notebook, padding=(12, 12))
        chapter_tab = ttk.Frame(self.notebook, padding=(12, 12))
        self.notebook.add(main_tab, text="控制台")
        self.notebook.add(chapter_tab, text="章節統整")
        self.notebook.add(log_tab, text="執行日誌")
        self.notebook.add(failure_tab, text="失敗日誌")

        # ===== 章節統整頁 =====
        ch_title = ttk.Frame(chapter_tab, style="Surface.TFrame", padding=(16, 12))
        ch_title.pack(fill="x", pady=(0, 10))
        ch_title_left = ttk.Frame(ch_title, style="Surface.TFrame")
        ch_title_left.pack(side="left", fill="x", expand=True)
        ttk.Label(ch_title_left, text="章節統整", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(ch_title_left, text="依 Stage 順序整理關卡；可搜尋、勾選後一次執行。",
                  style="Muted.TLabel").pack(anchor="w", pady=(3, 0))
        ttk.Label(ch_title, text="STAGE MODE", style="Subtitle.TLabel").pack(side="right", anchor="center")
        ch_top = ttk.Frame(chapter_tab)
        ch_top.pack(fill="x", pady=(0, 8))
        ttk.Label(ch_top, text="勾選要打的章節　·　點一下切換選取", style="Muted.TLabel").pack(side="left")
        self.lbl_ch_total = ttk.Label(ch_top, text="已選 0 章節 / 0 關 / 預估體力 0", style="Subtitle.TLabel")
        self.lbl_ch_total.pack(side="right")
        ch_search = ttk.Frame(chapter_tab)
        ch_search.pack(fill="x", pady=(0, 8))
        ttk.Label(ch_search, text="⌕ 搜尋章節", style="CardTitle.TLabel").pack(side="left", padx=(0, 8))
        self.var_chapter_search = tk.StringVar()
        self.ent_chapter_search = ttk.Entry(ch_search, textvariable=self.var_chapter_search)
        self.ent_chapter_search.pack(side="left", fill="x", expand=True)
        ttk.Button(ch_search, text="清除", style="Secondary.TButton",
                   command=lambda: self.var_chapter_search.set("")).pack(side="left", padx=(8, 0))
        ttk.Label(ch_search, text="可輸入名稱、Stage ID 或關卡 ID", style="Muted.TLabel").pack(
            side="left", padx=(8, 0))
        self.var_chapter_search.trace_add("write", self._filter_chapters)
        ch_body = ttk.Frame(chapter_tab)
        ch_body.pack(fill="both", expand=True)
        self.tv_chapters = ttk.Treeview(ch_body, columns=("pick", "name", "floors", "stam"),
                                        show="headings", height=10, style="Chapter.Treeview")
        self.tv_chapters.heading("pick", text="選")
        self.tv_chapters.heading("name", text="章節名稱")
        self.tv_chapters.heading("floors", text="關卡數")
        self.tv_chapters.heading("stam", text="預估體力")
        self.tv_chapters.column("pick", width=54, anchor="center", stretch=False)
        self.tv_chapters.column("name", width=360, anchor="w")
        self.tv_chapters.column("floors", width=90, anchor="center", stretch=False)
        self.tv_chapters.column("stam", width=110, anchor="center", stretch=False)
        self.tv_chapters.tag_configure("even", background=c["surface2"])
        self.tv_chapters.tag_configure("odd", background=c["surface"])
        self.tv_chapters.tag_configure("picked", background=c["accent2"], foreground=c["text"])
        ch_scroll = ttk.Scrollbar(ch_body, orient="vertical", command=self.tv_chapters.yview)
        self.tv_chapters.configure(yscrollcommand=ch_scroll.set)
        self.tv_chapters.pack(side="left", fill="both", expand=True)
        ch_scroll.pack(side="right", fill="y")
        self.tv_chapters.bind("<ButtonRelease-1>", self._on_chapter_click)
        self.chapter_picked = set()
        # 固定在章節頁底部，避免清單高度把操作按鈕推到視窗外。
        ch_btns = ttk.Frame(chapter_tab, style="Surface.TFrame", padding=(0, 8, 0, 0))
        ch_btns.pack(side="bottom", fill="x")
        ttk.Button(ch_btns, text="▶ 一鍵執行選取章節", style="Accent.TButton",
                   command=self.start_chapters).pack(side="left", fill="x", expand=True)
        ttk.Button(ch_btns, text="■ 停止", style="Danger.TButton",
                   command=self.stop).pack(side="left", padx=(8, 0))
        ttk.Button(ch_btns, text="全部清除", style="Secondary.TButton",
                   command=self._clear_chapters).pack(side="left", padx=(8, 0))

        cfg = ttk.Frame(main_tab, style="Surface.TFrame", padding=16)
        cfg.pack(fill="x")
        ttk.Label(cfg, text="執行設定", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=4,
                                                                      sticky="w", pady=(0, 12))
        ttk.Label(cfg, text="執行次數", style="Muted.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 10))
        self.ent_loops = ttk.Entry(cfg, width=12)
        self.ent_loops.insert(0, "100")
        self.ent_loops.grid(row=1, column=1, sticky="ew", padx=(0, 22))
        ttk.Label(cfg, text="間隔（秒）", style="Muted.TLabel").grid(row=1, column=2, sticky="w", padx=(0, 10))
        self.ent_delay = ttk.Entry(cfg, width=12)
        self.ent_delay.insert(0, "0.1")
        self.ent_delay.grid(row=1, column=3, sticky="ew")
        ttk.Label(cfg, text="體力策略", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(12, 0))
        self.var_recover = tk.StringVar(value="魔法石回體")
        self.recover_map = dict(RECOVER_ITEMS)
        self.cb_recover = ttk.Combobox(cfg, textvariable=self.var_recover, state="readonly",
                                       values=list(self.recover_map), width=16)
        self.cb_recover.grid(row=2, column=1, sticky="ew", pady=(12, 0), padx=(0, 22))
        ttk.Label(cfg, text="帳號", style="Muted.TLabel").grid(row=2, column=2, sticky="w", pady=(12, 0))
        masked_uid = UID[:3] + "****" + UID[-2:] if len(UID) > 5 else "已設定"
        self.lbl_account = ttk.Label(cfg, text="UID %s" % masked_uid, style="Muted.TLabel")
        self.lbl_account.grid(row=2, column=3, sticky="w", pady=(12, 0))
        ttk.Label(cfg, text="關卡 ID", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 0))
        self.ent_floor = ttk.Entry(cfg, width=12)
        self.ent_floor.insert(0, "7640")
        self.ent_floor.grid(row=3, column=1, sticky="ew", pady=(12, 0), padx=(0, 22))
        ttk.Label(cfg, text="波數（留空=自動）", style="Muted.TLabel").grid(row=3, column=2, sticky="w", pady=(12, 0))
        self.ent_waves = ttk.Entry(cfg, width=12)
        self.ent_waves.grid(row=3, column=3, sticky="ew", pady=(12, 0))
        # 關卡名稱下拉（选中自動填 ID + 波數）
        ttk.Label(cfg, text="關卡選擇", style="Muted.TLabel").grid(row=4, column=0, sticky="w", pady=(12, 0))
        self.var_floor_pick = tk.StringVar(value="")
        self.cb_floor = ttk.Combobox(cfg, textvariable=self.var_floor_pick, state="normal", width=30)
        self.cb_floor.grid(row=4, column=1, columnspan=2, sticky="ew", pady=(12, 0))
        self.cb_floor.bind("<<ComboboxSelected>>", self._on_floor_pick)
        self.cb_floor.bind("<KeyRelease>", self._filter_floor_list)
        self.btn_all_floors = ttk.Button(cfg, text="完整關卡清單", style="Secondary.TButton",
                                         command=self._open_floor_list)
        self.btn_all_floors.grid(row=4, column=3, sticky="ew", pady=(12, 0), padx=(8, 0))
        self.btn_register = ttk.Button(cfg, text="註冊新帳號", style="Secondary.TButton",
                                       command=self._on_register_account)
        self.btn_register.grid(row=4, column=4, sticky="ew", pady=(12, 0), padx=(8, 0))

        # ── 帳號切換 ──
        ttk.Label(cfg, text="帳號切換", style="Muted.TLabel").grid(
            row=5, column=0, sticky="w", pady=(10, 0))
        self.var_account = tk.StringVar()
        self.cb_account = ttk.Combobox(cfg, textvariable=self.var_account,
                                       state="readonly", values=[])
        self.cb_account.grid(row=5, column=1, columnspan=2, sticky="ew",
                             pady=(10, 0), padx=(8, 0))
        self.btn_switch = ttk.Button(cfg, text="切換", style="Secondary.TButton",
                                     command=self._on_switch_account)
        self.btn_switch.grid(row=5, column=3, sticky="ew", pady=(10, 0), padx=(8, 0))
        self.btn_del_account = ttk.Button(cfg, text="刪除", style="Secondary.TButton",
                                          command=self._on_delete_account)
        self.btn_del_account.grid(row=5, column=4, sticky="ew", pady=(10, 0), padx=(8, 0))
        self.lbl_account = ttk.Label(cfg, text="", style="Muted.TLabel")
        self.lbl_account.grid(row=6, column=0, columnspan=5, sticky="w", pady=(6, 0))

        # ── 批量開箱（並發，每號獨立進程）──
        ttk.Label(cfg, text="批量開箱", style="Muted.TLabel").grid(
            row=7, column=0, sticky="w", pady=(8, 0))
        self.var_batch = tk.StringVar(value="10")
        self.sp_batch = ttk.Spinbox(cfg, from_=1, to=50, width=6, textvariable=self.var_batch)
        self.sp_batch.grid(row=7, column=1, sticky="w", pady=(8, 0), padx=(8, 0))
        ttk.Label(cfg, text="個（同時跑，約 2 分鐘）", style="Muted.TLabel").grid(
            row=7, column=2, sticky="w", pady=(8, 0))
        self.btn_batch = ttk.Button(cfg, text="▶ 批量開箱", style="Accent.TButton",
                                    command=self._on_batch_register)
        self.btn_batch.grid(row=7, column=3, columnspan=2, sticky="ew", pady=(8, 0), padx=(8, 0))
        self.pb_batch = ttk.Progressbar(cfg, mode="determinate", style="Horizontal.TProgressbar")
        self.pb_batch.grid(row=8, column=0, columnspan=5, sticky="ew", pady=(6, 0))
        self.lbl_batch = ttk.Label(cfg, text="", style="Muted.TLabel")
        self.lbl_batch.grid(row=9, column=0, columnspan=5, sticky="w", pady=(4, 0))
        cfg.columnconfigure(1, weight=1); cfg.columnconfigure(3, weight=1); cfg.columnconfigure(4, weight=0)

        controls = ttk.Frame(main_tab)
        controls.pack(fill="x", pady=14)
        self.btn_start = ttk.Button(controls, text="▶  開始執行", style="Accent.TButton", command=self.start)
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_stop = ttk.Button(controls, text="■  停止", style="Danger.TButton", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_update = ttk.Button(controls, text="匯入 HAR 更新", style="Secondary.TButton", command=self.update_from_har)
        self.btn_update.pack(side="left", padx=(0, 8))
        self.btn_stamina = ttk.Button(controls, text="查詢體力", style="Secondary.TButton", command=self.query_stamina)
        self.btn_stamina.pack(side="left")
        self.btn_export = ttk.Button(controls, text="匯出日誌", style="Secondary.TButton", command=self.export_log)
        self.btn_export.pack(side="left", padx=(8, 0))

        status = ttk.Frame(main_tab, style="Surface.TFrame", padding=16)
        status.pack(fill="x")
        self.lbl_status = ttk.Label(status, text="●  待機中", style="CardTitle.TLabel")
        self.lbl_status.pack(anchor="w")
        self.progress = ttk.Progressbar(status, mode="determinate", style="Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(12, 8))
        self.lbl_progress = ttk.Label(status, text="0 / 0    耗時 0s    已完成 0 輪", style="Muted.TLabel")
        self.lbl_progress.pack(anchor="w")
        metrics = ttk.Frame(status, style="Surface.TFrame")
        metrics.pack(fill="x", pady=(12, 0))
        self.lbl_coin = ttk.Label(metrics, text="金幣 －", style="Muted.TLabel")
        self.lbl_coin.pack(side="left", expand=True, anchor="w")
        self.lbl_exp = ttk.Label(metrics, text="經驗 －", style="Muted.TLabel")
        self.lbl_exp.pack(side="left", expand=True, anchor="w")
        self.lbl_stam = ttk.Label(metrics, text="體力 －", style="Muted.TLabel")
        self.lbl_stam.pack(side="left", expand=True, anchor="w")
        self.lbl_diamond = ttk.Label(metrics, text="魔法石 －", style="Muted.TLabel")
        self.lbl_diamond.pack(side="left", expand=True, anchor="w")
        self.lbl_level = ttk.Label(metrics, text="等級 －", style="Muted.TLabel")
        self.lbl_level.pack(side="left", expand=True, anchor="w")
        # 藥水數量（实时）
        items_row = ttk.Frame(status, style="Surface.TFrame")
        items_row.pack(fill="x", pady=(8, 0))
        self.lbl_item1 = ttk.Label(items_row, text="體力藥水 －", style="Muted.TLabel")
        self.lbl_item1.pack(side="left", expand=True, anchor="w")
        self.lbl_item3 = ttk.Label(items_row, text="體力藥水100點 －", style="Muted.TLabel")
        self.lbl_item3.pack(side="left", expand=True, anchor="w")
        self.lbl_item2 = ttk.Label(items_row, text="體力藥水50點 －", style="Muted.TLabel")
        self.lbl_item2.pack(side="left", expand=True, anchor="w")
        self.lbl_bag = ttk.Label(items_row, text="背包 －/－", style="Muted.TLabel")
        self.lbl_bag.pack(side="left", expand=True, anchor="w")
        self.lbl_detail_stats = ttk.Label(
            status, text="成功 0｜失敗 0｜平均 －｜最快 －｜最慢 －\nAPI 失敗 0｜重試 0｜速度 0.0 輪/分｜預估剩餘 －",
            style="Muted.TLabel", justify="left")
        self.lbl_detail_stats.pack(anchor="w", pady=(12, 0))
        self.lbl_auth = ttk.Label(status, text="認證狀態：已載入", style="Muted.TLabel")
        self.lbl_auth.pack(anchor="w", pady=(5, 0))

        ttk.Label(log_tab, text="執行日誌", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 8))
        self.log_box = scrolledtext.ScrolledText(log_tab, height=24, wrap="word", undo=False,
                                                  bg=c["surface"], fg=c["muted"],
                                                  insertbackground=c["text"], relief="flat",
                                                  borderwidth=0, padx=12, pady=10,
                                                  font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

        failure_header = ttk.Frame(failure_tab)
        failure_header.pack(fill="x", pady=(0, 8))
        ttk.Label(failure_header, text="失敗與重試日誌", style="CardTitle.TLabel").pack(side="left")
        ttk.Button(failure_header, text="匯出失敗日誌", style="Secondary.TButton",
                   command=self.export_failure_log).pack(side="right")
        ttk.Label(failure_tab, text="這裡只記錄 API 失敗、重試、可略過的 Already Completed／Invalid floor，以及中斷原因。",
                  style="Muted.TLabel", wraplength=760).pack(anchor="w", pady=(0, 8))
        self.failure_box = scrolledtext.ScrolledText(
            failure_tab, height=24, wrap="word", undo=False,
            bg=c["surface"], fg=c["muted"], insertbackground=c["text"],
            relief="flat", borderwidth=0, padx=12, pady=10,
            font=("Consolas", 9))
        self.failure_box.pack(fill="both", expand=True)
        self.failure_box.configure(state="disabled")

    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.COLORS = self.THEMES[self.theme_name]
        c = self.COLORS
        style = ttk.Style(self.root)
        style.configure("TFrame", background=c["bg"])
        style.configure("Surface.TFrame", background=c["surface"])
        style.configure("TLabel", background=c["surface"], foreground=c["text"])
        style.configure("Muted.TLabel", background=c["surface"], foreground=c["muted"])
        style.configure("Title.TLabel", background=c["bg"], foreground=c["accent"])
        style.configure("Subtitle.TLabel", background=c["bg"], foreground=c["muted"])
        style.configure("CardTitle.TLabel", background=c["surface"], foreground=c["text"])
        style.configure("TEntry", fieldbackground=c["surface2"], foreground=c["text"],
                        insertcolor=c["text"], bordercolor=c["border"])
        style.configure("TCombobox", fieldbackground=c["surface2"], foreground=c["text"],
                        selectbackground=c["surface2"], selectforeground=c["text"])
        style.map("TCombobox",
                  fieldbackground=[("readonly", c["surface2"])],
                  foreground=[("readonly", c["text"])],
                  selectbackground=[("readonly", c["surface2"])],
                  selectforeground=[("readonly", c["text"])])
        style.configure("Accent.TButton", background=c["accent"], foreground="#3b2036")
        style.map("Accent.TButton", background=[("active", c["accent2"]), ("disabled", c["border"])])
        style.configure("Secondary.TButton", background=c["surface2"], foreground=c["text"])
        style.configure("Danger.TButton", background=c["danger"], foreground="white")
        style.map("Danger.TButton", background=[("active", c["accent2"]), ("disabled", c["border"])])
        style.configure("Theme.TButton", background=c["surface2"], foreground=c["accent"])
        style.configure("Horizontal.TProgressbar", troughcolor=c["surface2"],
                        background=c["accent"], bordercolor=c["surface2"])
        style.configure("Chapter.Treeview", background=c["surface2"], fieldbackground=c["surface2"],
                        foreground=c["text"])
        style.configure("Chapter.Treeview.Heading", background=c["surface"], foreground=c["text"])
        if hasattr(self, "tv_chapters"):
            self.tv_chapters.tag_configure("even", background=c["surface2"], foreground=c["text"])
            self.tv_chapters.tag_configure("odd", background=c["surface"], foreground=c["text"])
            self.tv_chapters.tag_configure("picked", background=c["accent2"], foreground=c["text"])
        self.root.configure(bg=c["bg"])
        self.log_box.configure(bg=c["surface"], fg=c["muted"], insertbackground=c["text"])
        self.failure_box.configure(bg=c["surface"], fg=c["muted"], insertbackground=c["text"])
        self.theme_btn.configure(text="☀ 柔霧亮色" if self.theme_name == "dark" else "☾ 深色模式")

    def _post(self, callback, *args):
        self.ui_queue.put((callback, args))

    def _drain_ui_queue(self):
        try:
            while True:
                callback, args = self.ui_queue.get_nowait()
                callback(*args)
        except queue.Empty:
            pass
        self.root.after(80, self._drain_ui_queue)

    def log(self, msg):
        self._post(self._log_now, msg)

    def _log_now(self, msg):
        ts = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{ts}] {msg}\n")
        line_count = int(self.log_box.index("end-1c").split(".")[0])
        if line_count > MAX_LOG_LINES:
            self.log_box.delete("1.0", f"{LOG_TRIM_LINES + 1}.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_failure_log(self):
        self.failure_box.configure(state="normal")
        self.failure_box.delete("1.0", "end")
        self.failure_box.configure(state="disabled")

    def _record_failure(self, msg, kind="失敗"):
        """將失敗、重試及可略過事件集中到獨立分頁；可由工作執行緒呼叫。"""
        self._post(self._failure_now, msg, kind)

    def _failure_now(self, msg, kind="失敗"):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] [{kind}] {msg}"
        self.failure_entries.append(line)
        if len(self.failure_entries) > MAX_FAILURE_LINES:
            del self.failure_entries[:-MAX_FAILURE_LINES]
        self.failure_box.configure(state="normal")
        self.failure_box.insert("end", line + "\n")
        line_count = int(self.failure_box.index("end-1c").split(".")[0])
        if line_count > MAX_FAILURE_LINES:
            self.failure_box.delete("1.0", f"{LOG_TRIM_LINES + 1}.0")
        self.failure_box.see("end")
        self.failure_box.configure(state="disabled")

    def _record_duration(self, duration):
        """保留累計統計，只保存最近少量樣本，避免執行數萬輪後無限成長。"""
        duration = float(duration)
        self.stats["duration_total"] += duration
        self.stats["duration_count"] += 1
        if not self.stats["fastest"] or duration < self.stats["fastest"]:
            self.stats["fastest"] = duration
        if duration > self.stats["slowest"]:
            self.stats["slowest"] = duration
        self.stats["durations"].append(duration)
        if len(self.stats["durations"]) > MAX_DURATION_SAMPLES:
            del self.stats["durations"][:-MAX_DURATION_SAMPLES]

    def export_log(self):
        filename = time.strftime("tos_log_%Y%m%d_%H%M%S.txt")
        path = filedialog.asksaveasfilename(
            title="匯出執行日誌", defaultextension=".txt", initialfile=filename,
            filetypes=[("Text files", "*.txt"), ("Log files", "*.log"), ("All files", "*.*")])
        if not path:
            return
        try:
            content = self.log_box.get("1.0", "end-1c")
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            self.log(f"✅ 日誌已匯出：{os.path.basename(path)}")
        except OSError as e:
            messagebox.showerror("匯出失敗", f"無法寫入檔案：{e}")

    def export_failure_log(self):
        filename = time.strftime("tos_failure_log_%Y%m%d_%H%M%S.txt")
        path = filedialog.asksaveasfilename(
            title="匯出失敗日誌", defaultextension=".txt", initialfile=filename,
            filetypes=[("Text files", "*.txt"), ("Log files", "*.log"), ("All files", "*.*")])
        if not path:
            return
        try:
            content = self.failure_box.get("1.0", "end-1c")
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            self.log(f"✅ 失敗日誌已匯出：{os.path.basename(path)}")
        except OSError as e:
            messagebox.showerror("匯出失敗", f"無法寫入檔案：{e}")

    def on_close(self):
        if self.closing:
            return
        if not self.running:
            self.root.destroy()
            return
        if not messagebox.askyesno("確認離開", "目前仍在執行中。\n要停止目前輪次並離開嗎？"):
            return
        self.closing = True
        self.stop_flag = True
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="disabled")
        self.lbl_status.configure(text="●  正在安全停止，請稍候…")
        self._wait_for_close()

    def _wait_for_close(self):
        if self.running:
            self.root.after(100, self._wait_for_close)
        else:
            self.root.destroy()

    def _sleep_interruptible(self, seconds):
        deadline = time.monotonic() + max(0, seconds)
        while not self.stop_flag and time.monotonic() < deadline:
            time.sleep(min(0.1, deadline - time.monotonic()))

    def request(self, path, extra=None, lp="v2/user/login", lt="1489"):
        """執行 API；認證失效時若有長期憑證，只嘗試自動續期一次。"""
        try:
            response = request_with_retry(path, extra, lp, lt,
                                          on_retry=self._on_retry,
                                          on_failure=self._on_api_failure)
            try:
                payload = response.json()
                if isinstance(payload, dict) and payload.get("respond") != 1:
                    message = str(payload.get("errorMessage", "")).lower()
                    if any(word in message for word in ("token", "jwt", "session", "unauthorized", "login", "signed in")):
                        raise ApiRequestError("認證失效", api_response_error(payload))
            except ValueError:
                pass
            return response
        except ApiRequestError as error:
            has_refresh = bool(LOGIN_TOKEN and UNIQUE_KEY)
            refreshing = getattr(self, "_refreshing_auth", False)
            if error.category != "認證失效" or not has_refresh or refreshing:
                self._on_api_failure(error)
                raise
            self._refreshing_auth = True
            try:
                self.log("⚠ 認證失效，嘗試使用長期憑證自動續期…")
                ok, err = relogin()
                if not ok:
                    self.log(f"❌ 自動續期失敗：{err[:100]}")
                    self._on_api_failure(error)
                    raise error
                self.stats["auth_expired"] = False
                self.stop_flag = False
                self.log("✅ 自動續期成功，重試目前 API")
                return request_with_retry(path, extra, lp, lt,
                                          on_retry=self._on_retry,
                                          on_failure=self._on_api_failure)
            finally:
                self._refreshing_auth = False

    def _on_retry(self, attempt, error):
        self.stats["retries"] += 1
        self._record_failure(f"第 {attempt + 1} 次請求前重試：{friendly_error(error)}", "重試")

    def _on_api_failure(self, error):
        self.stats["api_failures"] += 1
        self._record_failure(f"API 請求失敗：{friendly_error(error)}", "API失敗")
        if isinstance(error, ApiRequestError) and error.category == "認證失效":
            if LOGIN_TOKEN and UNIQUE_KEY and not getattr(self, "_refreshing_auth", False):
                self.log("⚠ 認證失效，準備嘗試長期憑證續期…")
            elif not self.stats["auth_expired"]:
                self.stats["auth_expired"] = True
                self.stop_flag = True
                self.log("❌ 認證可能已過期，已自動停止。請重新匯入 HAR 更新 JWT／Session。")
                self._post(self._set_auth_status, "認證失效：請重新匯入 HAR", True)

    def _set_auth_status(self, text, is_error=False):
        self.lbl_auth.configure(text=f"認證狀態：{text}")

    def _refresh_detail_stats(self, total):
        durations = self.stats["durations"]
        elapsed = max(0.001, time.time() - self.stats["start"])
        count = self.stats.get("duration_count", len(durations))
        average = self.stats.get("duration_total", sum(durations)) / count if count else 0
        fastest = self.stats.get("fastest", min(durations) if durations else 0)
        slowest = self.stats.get("slowest", max(durations) if durations else 0)
        speed = self.stats["success"] / elapsed * 60
        remaining = (total - self.stats["loop"]) * average if average else 0
        def fmt(value):
            return f"{value:.1f}s" if value else "－"
        if remaining:
            minutes, seconds = divmod(int(remaining), 60)
            eta = f"{minutes}分 {seconds:02d}秒" if minutes else f"{seconds}秒"
        else:
            eta = "－"
        self.lbl_detail_stats.configure(
            text=(f"成功 {self.stats['success']}｜失敗 {self.stats['attempted'] - self.stats['success']}｜"
                  f"平均 {fmt(average)}｜最快 {fmt(fastest)}｜最慢 {fmt(slowest)}\n"
                  f"API 失敗 {self.stats['api_failures']}｜重試 {self.stats['retries']}｜"
                  f"速度 {speed:.1f} 輪/分｜預估剩餘 {eta}"))

    def update_from_har(self):
        if self.running or self.account_running:
            messagebox.showwarning("無法更新", "目前正在執行，請先停止後再匯入 HAR。")
            return
        har_file = filedialog.askopenfilename(
            title="選擇 HAR 檔案", filetypes=[("HAR files", "*.har"), ("All files", "*.*")])
        if not har_file:
            return
        try:
            update = extract_har_update(har_file)
            self.show_har_preview(har_file, update)
        except Exception as e:
            error = friendly_error(e)
            self.log(f"❌ HAR 解析失敗：{error}")
            messagebox.showerror("HAR 解析失敗", error)

    @staticmethod
    def _mask(value, left=8, right=4):
        if not value:
            return "未找到"
        if len(value) <= left + right:
            return "已找到"
        return f"{value[:left]}...{value[-right:]}"

    def show_har_preview(self, har_file, update):
        preview = tk.Toplevel(self.root)
        preview.title("確認 HAR 更新")
        preview.geometry("520x520")
        preview.configure(bg=self.COLORS["bg"])
        preview.transient(self.root)
        preview.grab_set()
        c = self.COLORS
        frame = ttk.Frame(preview, style="Surface.TFrame", padding=20)
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        ttk.Label(frame, text="HAR 更新預覽", style="CardTitle.TLabel",
                  font=("Microsoft JhengHei UI", 15, "bold")).pack(anchor="w")
        ttk.Label(frame, text=os.path.basename(har_file), style="Muted.TLabel").pack(anchor="w", pady=(4, 14))
        rows = [
            ("HAR 請求數", str(update["entry_count"])),
            ("JWT", update["JWT"] or "未找到"),
            ("Session", update["SESSION"] or "未找到"),
            ("UID", self._mask(update["UID"], 3, 2)),
            ("Cookie", update["COOKIE"] or "未找到"),
            ("DeviceKey", update["DEVICE_KEY"] or "未找到"),
            ("7640 進關模板", "已找到" if "enter" in update["templates"] else "未找到"),
            ("7640 完成模板", "已找到" if "complete" in update["templates"] else "未找到"),
            ("7707 劇情模板", "已找到" if "story_complete" in update["templates"] else "未找到"),
        ]
        table = ttk.Frame(frame, style="Surface.TFrame")
        table.pack(fill="x")
        for index, (label, value) in enumerate(rows):
            ttk.Label(table, text=label, style="Muted.TLabel").grid(row=index, column=0, sticky="w", pady=5)
            value_label = ttk.Label(table, text=value, style="CardTitle.TLabel", wraplength=350, justify="left")
            value_label.grid(row=index, column=1, sticky="w", padx=(24, 0), pady=5)
        ttk.Label(frame, text="確認後會先備份外部設定檔，再驗證並寫入更新內容。",
                  style="Muted.TLabel", wraplength=450).pack(anchor="w", pady=(18, 12))
        buttons = ttk.Frame(frame, style="Surface.TFrame")
        buttons.pack(fill="x", side="bottom")
        ttk.Button(buttons, text="取消", style="Secondary.TButton",
                   command=preview.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="確認更新", style="Accent.TButton",
                   command=lambda: self.confirm_har_update(preview, har_file)).pack(side="right")

    def confirm_har_update(self, preview, har_file):
        preview.destroy()
        try:
            update, backup = apply_har_update(har_file)
            found = ", ".join(k for k in ("enter", "complete", "story_complete") if k in update["templates"])
            self.log(f"✅ HAR 更新完成：{update['entry_count']} 筆請求，模板：{found or '無'}")
            try:
                self._account_add_current()
            except Exception:
                pass
            self.log(f"✅ 原檔備份：{os.path.basename(backup)}")
            messagebox.showinfo("更新完成", "外部設定檔已更新，備份已建立。\n程式將自動重新啟動。")
            self.root.after(250, self.restart_application)
        except Exception as e:
            error = friendly_error(e)
            self.log(f"❌ HAR 更新失敗：{error}")
            messagebox.showerror("更新失敗", error)

    def restart_application(self):
        """以外部設定檔重新啟動 Python 或 PyInstaller EXE。"""
        try:
            if getattr(sys, "frozen", False):
                command = [sys.executable, *sys.argv[1:]]
            else:
                script = os.path.abspath(sys.argv[0] or __file__)
                command = [sys.executable, script, *sys.argv[1:]]
            self.root.destroy()
            os.execv(command[0], command)
        except Exception as e:
            # 若作業系統拒絕重新啟動，至少讓使用者知道可手動重開。
            try:
                messagebox.showerror("自動重啟失敗", f"請手動重新開啟程式。\n{e}")
            except Exception:
                pass

    def _auto_query_stamina(self):
        if not self.running:
            self.query_stamina(manual=False)

    def query_stamina(self, manual=True):
        if self.running:
            messagebox.showwarning("無法查詢", "目前正在執行，請先停止後再查詢。")
            return
        self.account_query_manual = manual
        self.btn_stamina.configure(state="disabled")
        self.lbl_status.configure(text="●  查詢帳號資料中…")
        threading.Thread(target=self._query_stamina_worker, daemon=True, name="stamina-worker").start()

    def _query_stamina_worker(self):
        try:
            resp = None
            # 自用版優先用長期憑證取得完整 userData；分享版則使用 HAR 認證走一般 API。
            if LOGIN_TOKEN and UNIQUE_KEY:
                ts = str(int(time.time()*1000)); sn = srn()
                url = (f"{BASE_URL}/api/v2/user/login?timestamp={ts}&timezone=8&language=zh_TW"
                       f"&version={VERSION}&platform=ios&tosLang=zh&deviceModel={DEVICE_MODEL}"
                       f"&versionKey={VERSION_KEY}&signRandomNum={sn}&deviceKey={DEVICE_KEY}"
                       f"&hash={md5(uuid())}&retryCount=0")
                body = {"type": "device", "loginToken": LOGIN_TOKEN, "uniqueKey": UNIQUE_KEY,
                        "deviceKey": DEVICE_KEY, "session": "", "platform": "ios",
                        "version": VERSION, "versionKey": VERSION_KEY, "deviceModel": DEVICE_MODEL,
                        "mac": "020000000000", "deviceName": "iPhone", "language": "zh_TW",
                        "timezone": "8", "revision": REVISION, "tutorialVersion": "0",
                        "tosLang": "zh", "tosLocale": "Nil", "tosLocaleCode": "zh_hant",
                        "systemInfo": SYS_INFO, "appSignature": APP_SIGNATURE,
                        "timestamp": ts, "signRandomNum": sn,
                        "notificationData": "", "lastFloorHash": ""}
                head = build_head(json.dumps(body).encode())
                resp = _SESSION_HTTP.post(url, data=f"head={urllib.parse.quote(head, safe='&=')}",
                    headers={"Content-Type": "application/x-www-form-urlencoded",
                             "User-Agent": "%E7%A5%9E%E9%AD%94%E4%B9%8B%E5%A1%94/27668 CFNetwork/1496.0.7 Darwin/23.5.0",
                             "X-Unity-Version": "6000.3.17f1"}, timeout=30, verify=True)
                data = resp.json()
                if data.get("respond") != 1:
                    raise RuntimeError(str(data.get("errorMessage", data))[:200])
                # login 會產生新 JWT/session/cookie，必須同步到全域。
                global JWT, SESSION, _LAST_COOKIE
                tok = data.get("token", "")
                if tok: JWT = tok
                m_s = re.search(r'"session":"([a-f0-9]{32})"', resp.text)
                if m_s: SESSION = m_s.group(1)
                ck = resp.headers.get("Set-Cookie", "").split(";")[0]
                if ck: _LAST_COOKIE = ck
            else:
                # 分享版沒有長期登入憑證，改用 HAR 匯入的 JWT／Session 查詢。
                resp = self.request("/v2/floor/story/enter", {"floorId": "7707"}, "v2/user/login")
                data = resp.json()
            txt = resp.text
            def grab(key):
                m = re.search(r'"' + key + r'":(-?\d+(?:\.\d+)?|"[^"]*")', txt)
                return m.group(1).strip('"') if m else "?"
            info = {"stamina": grab("currentStamina"), "max_stamina": grab("maxStamina"),
                    "diamond": grab("diamond"), "level": grab("level")}
            text = (f"體力：{info['stamina']} / {info['max_stamina']}\n"
                    f"金幣：{grab('coin')}\n經驗：{grab('exp')}\n"
                    f"鑽石：{info['diamond']}\n等級：{info['level']}")
            self._post(self._stamina_result, text, None, info)
        except Exception as e:
            self._post(self._stamina_result, "", f"{type(e).__name__}: {e}", None)

    def _stamina_result(self, text, error, info=None):
        self.btn_stamina.configure(state="normal")
        self.lbl_status.configure(text="●  待機中" if not error else "●  查詢失敗")
        if error:
            self.log(f"❌ 帳號資料查詢失敗：{error}")
            # 啟動自動查詢失敗時不彈窗打擾，手動按鈕查詢失敗才提示。
            if getattr(self, "account_query_manual", False):
                messagebox.showerror("查詢失敗", error)
        else:
            self.account_info.update(info or {})
            self.lbl_stam.configure(text=f"體力 {self.account_info.get('stamina', '?')} / {self.account_info.get('max_stamina', '?')}")
            self.lbl_diamond.configure(text=f"魔法石 {self.account_info.get('diamond', '?')}")
            self.lbl_level.configure(text=f"等級 {self.account_info.get('level', '?')}")
            self.log("✅ 帳號資料已更新（體力／魔法石／等級）")
            if getattr(self, "account_query_manual", False):
                messagebox.showinfo("帳號資料", text)
        self.account_query_manual = False

    def start(self, loops=None):
        if self.running:
            return
        try:
            fid = (self.ent_floor.get() or "").strip()
            if not fid.isdigit():
                raise ValueError("關卡 ID 必須是數字")
            self.floor_id = fid or "7640"
            w_raw = (self.ent_waves.get() or "").strip()
            if w_raw:
                waves = int(w_raw)
                if waves < 1 or waves > 99:
                    raise ValueError("波數必須介於 1～99")
                self.custom_waves = waves
            else:
                info = get_floor_info(self.floor_id)
                self.custom_waves = info["waves"] if info else 4
        except ValueError as e:
            messagebox.showerror("關卡設定錯誤", str(e))
            return
        # 關卡表與背包同步放到背景執行緒，避免網路延遲卡住 GUI。
        self.log("正在同步最新資料（關卡表 + 背包）...")
        is_custom = self.floor_id != "7640"
        self.log("模式：" + (f"自訂關卡 {self.floor_id}（波數 {self.custom_waves}，單線無重置）"
                           if is_custom else "固定模式 7640 → 7707（淨耗 2 體力）"))
        try:
            if loops is None:
                loops = int(self.ent_loops.get().strip())
            delay = float(self.ent_delay.get().strip())
        except ValueError:
            messagebox.showerror("輸入錯誤", "執行次數必須是整數，間隔必須是數字。")
            return
        if loops < 1 or loops > 100000:
            messagebox.showerror("輸入錯誤", "執行次數請輸入 1～100000。")
            return
        if delay < 0 or delay > 3600:
            messagebox.showerror("輸入錯誤", "間隔請輸入 0～3600 秒。")
            return
        self.recover_mode = self.recover_map[self.var_recover.get()]
        self.delay_seconds = delay
        self.running = True; self.stop_flag = False
        self.failure_entries.clear()
        self._post(self._clear_failure_log)
        self.stats = {"loop": 0, "attempted": 0, "success": 0, "coin": 0, "exp": 0,
                      "stamina": 0, "coin_gain": 0, "exp_gain": 0,
                      "start": time.time(), "durations": [], "duration_total": 0.0,
                      "duration_count": 0, "fastest": 0.0, "slowest": 0.0,
                      "api_failures": 0, "retries": 0,
                      "retries": 0, "auth_expired": False}
        self.lbl_auth.configure(text="認證狀態：已載入")
        self.progress.configure(value=0, maximum=loops)
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        threading.Thread(target=self._sync_and_farm, args=(loops,), daemon=True, name="tos-worker").start()

    def _sync_and_farm(self, loops):
        try:
            if load_floor_table():
                self.log(f"✅ 關卡表：{len(FLOOR_TABLE)} 個關卡（含最新）")
                self.log(f"✅ 背包：{len(ITEM_COUNT)} 種道具  卡片 {CARD_COUNT}/{CARD_CAPACITY}")
                self._post(self._update_items_ui)
                for iid, item_name in ITEM_NAMES.items():
                    self.log(f"   {item_name}: {get_item_count(iid)} 個")
                self._post(self._refresh_floor_list)
                self._post(self._refresh_chapters)
            else:
                self.log(f"⚠ 資料同步失敗：{LAST_LOAD_ERROR or '未知原因'}")
                self.log("   （若提示 JWT／Session 相關，請確認 HAR 是否包含登入請求）")
            self._post(self._update_items_ui)
            if not self.stop_flag:
                self.farm_loop(loops)
        except Exception as e:
            self.log(f"❌ 資料同步失敗：{friendly_error(e)}")
            self.finish()

    def stop(self):
        if self.account_running:
            self.stop_flag=True; self.btn_stop.configure(state="disabled"); self.log("⏹ 已要求停止新帳號開箱…"); return
        if self.running:
            self.stop_flag = True
            self.btn_stop.configure(state="disabled")
            self.log("⏹ 已要求停止，將在目前輪次結束後停止…")

    def ui_status(self, txt, color=None):
        self._post(self._ui_status_now, txt)

    def _ui_status_now(self, txt):
        self.lbl_status.configure(text=f"●  {txt}")

    def ui_stats(self, loop, total):
        self._post(self._ui_stats_now, loop, total)

    def _on_batch_register(self):
        """並發開箱：每個號各自一個子進程，全域狀態天然隔離。"""
        try:
            n = int(str(self.var_batch.get()).strip())
        except Exception:
            n = 0
        if n < 1 or n > 50:
            messagebox.showwarning("批量開箱", "數量請填 1 ~ 50。")
            return
        if self.running or getattr(self, "account_running", False):
            messagebox.showwarning("忙碌中", "請先停止目前執行，再開始批量開箱。")
            return
        if not messagebox.askyesno("批量開箱",
                                   "將同時開 %d 個帳號。\n\n"
                                   "每個約 100 秒，全部完成約 2~3 分鐘。\n"
                                   "每號使用獨立的裝置碼。\n\n繼續嗎？" % n):
            return
        self.account_running = True
        self.stop_flag = False
        for b in (self.btn_start, self.btn_update, self.btn_stamina,
                  self.btn_register, self.btn_batch, self.btn_switch):
            b.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.pb_batch.configure(maximum=n, value=0)
        self.lbl_batch.configure(text="0 / %d" % n)
        self.log("=== 批量開箱開始：%d 個（並發）===" % n)
        self.log("　版本：%s" % BUILD_TAG)

        def worker():
            outdir = os.path.join(APP_DIR, "batch_out")
            shutil.rmtree(outdir, ignore_errors=True)
            os.makedirs(outdir, exist_ok=True)
            procs = []
            # 先把目前帳號存好
            try:
                if UID:
                    self._account_add_current()
            except Exception:
                pass
            for i in range(1, n + 1):
                out = os.path.join(outdir, "%02d.json" % i)
                try:
                    p = subprocess.Popen(_self_cmd("--worker", str(i), out),
                                         stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, cwd=APP_DIR)
                    procs.append({"seq": i, "p": p, "out": out})
                except Exception as ex:
                    self.log("　第 %d 號啟動失敗：%s" % (i, str(ex)[:60]))
                time.sleep(0.2)
            self.log("　已啟動 %d 個子進程，等待完成…" % len(procs))
            done = 0
            okc = 0
            while procs and not self.stop_flag:
                for item in list(procs):
                    if item["p"].poll() is None:
                        continue
                    res = None
                    try:
                        with open(item["out"], encoding="utf-8") as f:
                            res = json.load(f)
                    except Exception:
                        res = None
                    if res and res.get("ok"):
                        okc += 1
                        try:
                            upsert_account({
                                "uid": res.get("uid", ""), "session": res.get("session", ""),
                                "jwt": res.get("jwt", ""), "cookie": "",
                                "deviceKey": res.get("device", ""), "uniqueKey": res.get("uniqueKey", ""),
                                "loginToken": "", "sysInfo": res.get("sysInfo", SYS_INFO),
                                "cardGuid": res.get("cardGuid", ""), "aaMode": "new",
                                "level": res.get("level", ""), "name": "",
                                "createdAt": str(int(time.time()))})
                        except Exception:
                            pass
                        self.log("　✅ 第 %d 號完成 uid=%s 魔法石=%s 耗時%ss" % (
                            item["seq"], res.get("uid"), res.get("diamond"), res.get("cost")))
                    else:
                        self.log("　❌ 第 %d 號失敗：%s" % (
                            item["seq"], (res or {}).get("err", "無輸出")))
                    done += 1
                    procs.remove(item)
                    self._post(lambda d=done, o=okc: (
                        self.pb_batch.configure(value=d),
                        self.lbl_batch.configure(text="%d / %d　成功 %d" % (d, n, o))))
                time.sleep(0.6)
            # 被停止 → 收掉還沒跑完的
            for item in procs:
                try:
                    item["p"].kill()
                except Exception:
                    pass
            self.log("=== 批量開箱結束：成功 %d / %d ===" % (okc, n))
            self._post(lambda: self._refresh_account_list())
            self._post(self._account_finished)

        threading.Thread(target=worker, daemon=True).start()

    def _on_register_account(self):
        if self.running or self.account_running:
            messagebox.showwarning("目前忙碌中","請先停止目前執行，再開始新帳號開箱。"); return
        if not messagebox.askyesno("新帳號開箱","將註冊新帳號並自動完成教學、主線、7319、領卡及設隊長。\n\n繼續嗎？"): return
        self.account_running=True; self.stop_flag=False
        for button in (self.btn_start,self.btn_update,self.btn_stamina,self.btn_register): button.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        # 先把目前這支帳號存進帳號庫，否則開箱後 UID 換掉就找不回來
        try:
            if UID:
                self._account_add_current()
                self.log("已保存目前帳號 UID %s 到帳號庫" % UID)
        except Exception:
            pass
        self.log("=== 新帳號開箱開始 ===")
        self.log("　版本：%s" % BUILD_TAG)
        def worker():
            try:
                r=new_account_full_flow(self.log,lambda:self.stop_flag)
                if r.get("ok") and r.get("cardGuid"):
                    self.log("✅ 開箱完成：UID %s"%r["account"]["uid"])
                    self._post(lambda: self._account_add_current(r["cardGuid"], r.get("level")))
                    self._post(lambda:messagebox.showinfo("開箱完成","新帳號已完成，可直接開始執行。"))
                else:
                    self.log("❌ 開箱失敗：%s"%r.get("error","未知錯誤"))
                    self._post(lambda:messagebox.showerror("開箱失敗",r.get("error","未知錯誤")))
                self._post(self._refresh_account_label)
            except Exception as ex: self.log("❌ 開箱異常：%s"%friendly_error(ex))
            finally:
                self.account_running=False; self._post(self._account_finished)
        threading.Thread(target=worker,daemon=True).start()

    def _account_finished(self):
        if self.root.winfo_exists():
            for button in (self.btn_start,self.btn_update,self.btn_stamina,self.btn_register):
                button.configure(state="normal")
            for name in ("btn_batch", "btn_switch", "btn_del_account", "sp_batch"):
                if hasattr(self, name):
                    getattr(self, name).configure(state="normal")
            self.btn_stop.configure(state="disabled"); self.lbl_status.configure(text="●  待機中")

    def _refresh_account_label(self):
        """更新介面上的帳號資訊。"""
        try:
            mode = "召喚師隊" if NEW_CARD_GUID else "模板隊"
            if hasattr(self, "lbl_account"):
                self.lbl_account.configure(text="目前帳號：UID %s　·　%s" % (UID or "(未載入)", mode))
        except Exception:
            pass

    def _account_label(self, acc):
        """下拉選單顯示：UID · 名稱 · Lv · 建立日 · 隊伍模式"""
        import datetime
        tag = "召喚師隊" if acc.get("aaMode") == "new" else "模板隊"
        lv, name = acc.get("level"), acc.get("name")
        if acc.get("jwt") and (not lv or not name):
            j_lv, j_nm = account_level_from_jwt(acc["jwt"])
            lv, name = lv or j_lv, name or j_nm
        parts = ["UID %s" % acc.get("uid", "?")]
        if name:
            parts.append(name)
        parts.append("Lv%s" % (lv or "-"))
        ts = acc.get("createdAt")
        try:
            parts.append(datetime.datetime.fromtimestamp(int(ts)).strftime("%m/%d") if ts else "-")
        except Exception:
            parts.append("-")
        parts.append(tag)
        return "  ·  ".join(parts)

    def _refresh_account_list(self, select_uid=None):
        try:
            self._accounts = load_accounts()
            if UID and not any(str(a.get("uid")) == str(UID) for a in self._accounts):
                self._accounts = upsert_account({
                    "uid": UID, "session": SESSION, "jwt": JWT, "cookie": COOKIE,
                    "deviceKey": DEVICE_KEY, "uniqueKey": UNIQUE_KEY, "loginToken": LOGIN_TOKEN,
                    "cardGuid": NEW_CARD_GUID or CARD_GUID,
                    "aaMode": "new" if NEW_CARD_GUID else "template",
                    "level": "", "name": "", "createdAt": str(int(time.time()))})
            labels = [self._account_label(a) for a in self._accounts]
            self._label_map = {lab: a for lab, a in zip(labels, self._accounts)}
            self.cb_account.configure(values=labels)
            target = select_uid or UID
            for i, a in enumerate(self._accounts):
                if str(a.get("uid")) == str(target):
                    self.cb_account.current(i)
                    break
        except Exception:
            pass
        self._refresh_account_label()

    def _on_switch_account(self):
        if self.running or getattr(self, "account_running", False):
            messagebox.showwarning("正在執行", "請先停止目前執行再切換帳號。")
            return
        picked = self.var_account.get()
        acc = getattr(self, "_label_map", {}).get(picked)
        if not acc:
            messagebox.showinfo("切換帳號", "請先從下拉選單選擇一個帳號。")
            return
        if not acc.get("session"):
            messagebox.showerror("切換失敗", "這個帳號缺少 session，請重新匯入 HAR 或重新開箱。")
            return
        apply_account(acc)
        lv, nm = query_account_level()
        if lv or nm:
            acc["level"] = lv or acc.get("level")
            acc["name"] = nm or acc.get("name")
            upsert_account(acc)
            self._refresh_account_list(select_uid=UID)
        self._refresh_account_label()
        self.log("✅ 已切換帳號：UID %s（%s）" % (
            acc.get("uid"), "召喚師隊" if NEW_CARD_GUID else "模板隊"))
        messagebox.showinfo("切換完成", "目前帳號：UID %s\n隊伍模式：%s"
                            % (acc.get("uid"), "召喚師隊" if NEW_CARD_GUID else "模板隊"))

    def _on_delete_account(self):
        idx = self.cb_account.current()
        if idx < 0 or idx >= len(getattr(self, "_accounts", [])):
            return
        acc = self._accounts[idx]
        if not messagebox.askyesno("刪除帳號",
                                   "從清單移除 UID %s？\n\n（遊戲帳號本身不受影響）" % acc.get("uid")):
            return
        save_accounts([a for a in load_accounts() if str(a.get("uid")) != str(acc.get("uid"))])
        self._refresh_account_list()
        self.log("已從清單移除 UID %s" % acc.get("uid"))

    def _account_add_current(self, card_guid="", level=None):
        if not UID:
            return
        lv, nm = query_account_level()
        if level:
            lv = str(level)
        rec = {"uid": UID, "session": SESSION, "jwt": JWT, "cookie": COOKIE,
               "deviceKey": DEVICE_KEY, "uniqueKey": UNIQUE_KEY, "loginToken": LOGIN_TOKEN,
               "sysInfo": SYS_INFO,
               "cardGuid": card_guid or CARD_GUID,
               "aaMode": "new" if (card_guid or NEW_CARD_GUID) else "template",
               "level": lv or "", "name": nm or ""}
        existing = [a for a in load_accounts() if str(a.get("uid")) == str(UID)]
        rec["createdAt"] = existing[0].get("createdAt") if existing and existing[0].get("createdAt") else str(int(time.time()))
        upsert_account(rec)
        self._refresh_account_list()

    def _sync_account_level(self, level):
        try:
            if not level:
                return
            lst = load_accounts()
            for a in lst:
                if str(a.get("uid")) == str(UID):
                    if str(a.get("level")) == str(level):
                        return
                    a["level"] = str(level)
                    save_accounts(lst)
                    self._refresh_account_list(select_uid=UID)
                    return
        except Exception:
            pass

    def _open_floor_list(self):
        """開啟完整關卡清單；所有已載入關卡都會顯示，可搜尋及雙擊選取。"""
        win = tk.Toplevel(self.root)
        win.title("完整關卡清單")
        win.geometry("760x720")
        win.minsize(620, 480)
        win.configure(bg=self.COLORS["bg"])
        frame = ttk.Frame(win, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="完整關卡清單", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(frame, text="可輸入名稱或 ID 篩選；雙擊項目即可套用到主畫面。",
                  style="Muted.TLabel").pack(anchor="w", pady=(3, 8))
        query = tk.StringVar()
        search = ttk.Entry(frame, textvariable=query)
        search.pack(fill="x", pady=(0, 8))
        list_frame = ttk.Frame(frame)
        list_frame.pack(fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical")
        box = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, activestyle="none",
                         bg=self.COLORS["surface2"], fg=self.COLORS["text"],
                         selectbackground=self.COLORS["accent2"],
                         selectforeground=self.COLORS["text"],
                         relief="flat", borderwidth=0, highlightthickness=0,
                         font=("Microsoft JhengHei UI", 10))
        scrollbar.configure(command=box.yview)
        box.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        count_label = ttk.Label(frame, text="", style="Muted.TLabel")
        count_label.pack(anchor="w", pady=(8, 0))
        all_labels = list(self._all_floor_labels)
        def refresh(*_):
            needle = query.get().strip().lower()
            values = [x for x in all_labels if not needle or needle in x.lower()]
            box.delete(0, "end")
            if values:
                box.insert("end", *values)
            count_label.configure(text=f"顯示 {len(values)} / {len(all_labels)} 個關卡")
        def choose(event=None):
            selected = box.curselection()
            if not selected:
                return
            label = box.get(selected[0])
            self.var_floor_pick.set(label)
            self._on_floor_pick()
            win.destroy()
        query.trace_add("write", refresh)
        box.bind("<Double-Button-1>", choose)
        box.bind("<Return>", choose)
        refresh()
        search.focus_set()

    def _on_floor_pick(self, event=None):
        """选中關卡名稱 → 自動填 ID + 波數"""
        try:
            label = self.var_floor_pick.get()
            if not label:
                return
            fid = self._floor_label_map.get(label)
            if not fid:
                return
            info = get_floor_info(fid)
            self.ent_floor.delete(0, "end")
            self.ent_floor.insert(0, fid)
            if info:
                self.ent_waves.delete(0, "end")
                self.ent_waves.insert(0, str(info["waves"]))
                self.log(f"已選關卡：{label} → ID={fid} stage={info['stage']} "
                         f"zone={info['zone']} waves={info['waves']} 體力={info['stamina']}")
            else:
                self.log(f"已選關卡 ID={fid}（無詳細資料，波數需手填）")
        except Exception as e:
            self.log(f"選擇關卡失敗: {type(e).__name__}")

    def _refresh_chapters(self):
        """刷新章節列表"""
        try:
            for iid in self.tv_chapters.get_children():
                self.tv_chapters.delete(iid)
            needle = self.var_chapter_search.get().strip().lower()
            for idx, c in enumerate(CHAPTERS):
                searchable = " ".join([
                    str(c.get("stage", "")), str(c.get("name", "")),
                    " ".join(str(row[0]) for row in c.get("floors", []))
                ]).lower()
                if needle and needle not in searchable:
                    continue
                picked = "✔" if idx in self.chapter_picked else ""
                # 估算體力（含 0 體力章節）
                self.tv_chapters.insert("", "end", iid=str(idx),
                                        values=(picked, c["name"][:40], len(c["floors"]), c["stamina"]),
                                        tags=("picked" if idx in self.chapter_picked else
                                              ("even" if idx % 2 == 0 else "odd"),))
            self._update_chapter_sum()
        except Exception:
            pass

    def _filter_chapters(self, *_):
        """章節搜尋文字變更時即時刷新清單。"""
        self._refresh_chapters()

    def _on_chapter_click(self, event=None):
        """點行切換勾選"""
        try:
            row = self.tv_chapters.identify_row(event.y)
            if not row:
                return
            idx = int(row)
            if idx in self.chapter_picked:
                self.chapter_picked.discard(idx)
            else:
                self.chapter_picked.add(idx)
            c = CHAPTERS[idx]
            self.tv_chapters.item(row, values=("✔" if idx in self.chapter_picked else "",
                                               c["name"][:40], len(c["floors"]), c["stamina"]),
                                  tags=("picked" if idx in self.chapter_picked else
                                        ("even" if idx % 2 == 0 else "odd"),))
            self._update_chapter_sum()
        except Exception:
            pass

    def _update_chapter_sum(self):
        """更新體力預估"""
        try:
            total_f = sum(len(CHAPTERS[i]["floors"]) for i in self.chapter_picked if i < len(CHAPTERS))
            total_s = sum(CHAPTERS[i]["stamina"] for i in self.chapter_picked if i < len(CHAPTERS))
            self.lbl_ch_total.configure(
                text=f"已選 {len(self.chapter_picked)} 章節 / {total_f} 關 / 預估體力 {total_s}")
        except Exception:
            pass

    def _clear_chapters(self):
        self.chapter_picked.clear()
        self._refresh_chapters()

    def start_chapters(self):
        """按勾選章節順序打（每個章節內按 floorId 升序，打完即停）"""
        if not self.chapter_picked:
            self.log("⚠ 請先勾選章節")
            return
        if not CHAPTERS:
            self.log("⚠ 章節資料未載入")
            return
        # 按 floorId 升序排所有要打的關卡
        all_floors = []
        for i in sorted(self.chapter_picked):
            if i >= len(CHAPTERS):
                continue
            for fid, waves, stam in CHAPTERS[i]["floors"]:
                all_floors.append((fid, waves))
        if not all_floors:
            self.log("⚠ 勾選的章節沒有關卡")
            return
        self.log("=" * 50)
        self.log(f"章節統整：共 {len(all_floors)} 關，按順序打完即停")
        self.log("=" * 50)
        # 存到佇列，交給 farm_loop 逐關執行
        self.chapter_queue = list(all_floors)
        self.chapter_mode = True
        self.start(loops=len(all_floors))

    def _refresh_floor_list(self):
        """重新整理關卡下拉清單（名稱 → ID 映射）"""
        try:
            self._floor_label_map = {}
            labels = []
            # 固定模式優先
            for fid in ("7640", "7707"):
                info = get_floor_info(fid)
                if info:
                    lbl = f"[固定] {fid} {info['name'][:20]} (體力{info['stamina']})"
                    self._floor_label_map[lbl] = fid
                    labels.append(lbl)
            # 其他關卡（體力>0 的才有意义，加上免費的特例）
            for fid, info in FLOOR_TABLE.items():
                if fid in ("7640", "7707"):
                    continue
                nm = info["name"][:20] if info["name"] else "(無名)"
                lbl = f"{fid} {nm} (體力{info['stamina']} 波{info['waves']})"
                self._floor_label_map[lbl] = fid
                labels.append(lbl)
            labels.sort(key=lambda x: (not x.startswith("[固定]"), int(x.split(" ", 1)[0].lstrip("[固定] ") or 0)))
            self._all_floor_labels = labels
            self.cb_floor["values"] = labels[:200]
            self.log(f"關卡清單已載入：{len(labels)} 個（下拉先顯示 200 筆，可輸入名稱篩選）")
        except Exception as e:
            self.log(f"重新整理關卡清單失敗: {type(e).__name__}")

    def _filter_floor_list(self, event=None):
        """只將符合輸入文字的前 200 筆放入下拉框，避免大量項目造成卡頓。"""
        try:
            query = self.var_floor_pick.get().strip().lower()
            if not query:
                filtered = self._all_floor_labels[:200]
            else:
                filtered = [label for label in self._all_floor_labels
                            if query in label.lower()][:200]
            self.cb_floor["values"] = filtered
        except Exception:
            pass

    def _update_items_ui(self):
        """更新藥水數量顯示"""
        try:
            c1 = get_item_count("100001")
            c3 = get_item_count("100006")
            c2 = get_item_count("100005")
            self.lbl_item1.configure(text=f"體力藥水 {c1}")
            self.lbl_item3.configure(text=f"體力藥水100點 {c3}")
            self.lbl_item2.configure(text=f"體力藥水50點 {c2}")
            self.lbl_bag.configure(text=f"背包 {CARD_COUNT}/{CARD_CAPACITY}")
        except Exception:
            pass

    def _ui_stats_now(self, loop, total):
        el = time.time() - self.stats["start"]
        self.progress.configure(value=loop, maximum=total)
        self.lbl_progress.configure(text=f"{loop} / {total}    耗時 {el:.0f}s    已完成 {self.stats['loop']} 輪")
        if self.stats["coin"]:
            self.lbl_coin.configure(text=f"金幣 {self.stats['coin']:,}  (+{self.stats['coin_gain']:,})")
        if self.stats["exp"]:
            self.lbl_exp.configure(text=f"經驗 {self.stats['exp']:,}  (+{self.stats['exp_gain']:,})")
        if self.stats["stamina"]:
            max_stam = self.account_info.get("max_stamina", "?")
            self.lbl_stam.configure(text=f"體力 {self.stats['stamina']} / {max_stam}")
        self._refresh_detail_stats(total)

    def finish(self):
        self._post(self._finish_now)

    def _finish_now(self):
        el = time.time() - self.stats["start"] if self.stats["start"] else 0
        self._log_now(f"=== 結束，完成 {self.stats['loop']} 輪，總耗時 {el:.0f} 秒 ===")
        self._refresh_detail_stats(self.stats.get("attempted", self.stats["loop"]))
        self.lbl_status.configure(text="●  已停止")
        self.running = False
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        # 完成一批執行後自動重新整理體力、魔法石與等級。
        self.root.after(300, self._auto_query_stamina)
    def _handle_auth_expired(self):
        """JWT 被頂掉 → 自動用 loginToken 續期（不用擷取封包）"""
        self.log("⚠ JWT 已失效（手機游戏登入过）")
        self.log("🔄 正在用 loginToken 自動續期...")
        self.ui_status("自動續期中...", self.COLORS["accent2"])
        ok, err = relogin()
        if ok:
            self.log("✅ 自動續期成功！新 JWT 已生效")
            self.log(f"   新 session = {SESSION[:16]}...")
            self.ui_status("續期成功，繼續刷关", self.COLORS["success"])
            return True
        # 續期也失敗 → 才要求重新擷取封包
        self.log(f"❌ 續期失敗：{err[:80]}")
        self.log("=" * 52)
        self.log("【需要重新擷取封包】loginToken 可能已失效")
        self.log("  ① 關閉手機游戏")
        self.log("  ② Stream 擷取封包（登入游戏一次）")
        self.log("  ③ 點「匯入 HAR 更新」")
        self.log("=" * 52)
        self.ui_status("loginToken 失效，請重新抓 HAR", self.COLORS["danger"])
        return False

    def _adapt_waves(self, bf, nw):
        """把戰鬥數據的波數改成 nw（自訂關卡關鍵：波數錯就沒收益）"""
        bf = dict(bf)
        bf["waves"] = str(nw)
        bf["f"] = str(nw)
        for key in ("bl", "bm", "bn", "bo", "bp", "bq", "br"):
            cur = bf.get(key, "")
            parts = [p for p in cur.split(",") if p]
            first = parts[0] if parts else "0|0|0|0|0|0"
            bf[key] = ",".join([first] * nw)
        return bf

    def _farm_chapters(self):
        """章節統整：按順序逐關打完，結束即停"""
        q = list(getattr(self, "chapter_queue", []))
        self.chapter_mode = False
        self.chapter_queue = []
        self.running = True
        self.stop_flag = False
        ok_cnt = 0
        fail_cnt = 0
        t0 = time.time()
        self.log(f"章節統整開始：{len(q)} 關，按 floorId 順序打")
        for idx, (fid, waves) in enumerate(q, 1):
            if self.stop_flag:
                self.log(f"已停止（{idx-1}/{len(q)}）")
                break
            try:
                fl = str(fid)
                # 0) reset（固定關卡需要，失敗不中斷）
                try:
                    self.request("/v2/summoner/card/reset",
                                 {"cardGuid": CARD_GUID, "clientTime": str(int(time.time()))},
                                 "v2/user/login")
                except Exception:
                    pass
                # 1) enter
                p = dict(TPL_ENTER)
                p["floorId"] = fl
                p["team"] = TPL_ENTER.get("team", "6") if not NEW_CARD_GUID else "0"
                p["teamId"] = str(TPL_ENTER.get("teamId", "7")) if not NEW_CARD_GUID else "5"
                p["aa"] = get_aa(fl)
                r = self.request("/floor/enter", p, "v2/user/login")
                j = r.json()
                ent = j.get("respond")
                if ent != 1:
                    _e = str(j.get("errorMessage", ""))
                    self.log(f"[{idx}/{len(q)}] {fl} enter失敗 {_e[:40]}")
                    if any(k in _e for k in ("Already Completed", "Invalid floor", "Not eligible")):
                        fail_cnt += 1; time.sleep(0.3); continue
                    break
                mm = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
                if not mm:
                    self.log(f"[{idx}/{len(q)}] {fl} 無 hash")
                    fail_cnt += 1; continue
                # 2) complete（按該關波數）
                bf = dict(TPL_COMPLETE)
                bf["floorId"] = fl
                bf["waves"] = str(waves)
                bf["f"] = str(waves)
                for kk in ("bl","bm","bn","bo","bp","bq","br"):
                    cur = bf.get(kk, "")
                    ps = [x for x in cur.split(",") if x]
                    first = ps[0] if ps else "0|0|0|0|0|0"
                    bf[kk] = ",".join([first] * waves)
                bf["floorHash"] = mm.group(1)
                bf["clientTime"] = str(int(time.time()))
                bf["aa"] = get_aa(fl)
                r2 = self.request("/v2/floor/complete", bf, "floor/enter")
                j2 = r2.json()
                if j2.get("respond") == 1:
                    ok_cnt += 1
                    mc = re.search(r'"coinGain":(\d+)', r2.text)
                    me = re.search(r'"expGain":(\d+)', r2.text)
                    self.log(f"[{idx}/{len(q)}] {fl} ✅ 金幣+{mc.group(1) if mc else '?'} 經驗+{me.group(1) if me else '?'}")
                else:
                    fail_cnt += 1
                    self.log(f"[{idx}/{len(q)}] {fl} complete失敗 {str(j2.get('errorMessage',''))[:40]}")
            except Exception as ex:
                fail_cnt += 1
                self.log(f"[{idx}/{len(q)}] {fid} 異常 {type(ex).__name__}")
            time.sleep(0.15)
        cost = time.time() - t0
        self.log("=" * 50)
        self.log(f"章節統整完成：成功 {ok_cnt} / 失敗 {fail_cnt} / 共 {len(q)} 關，耗時 {cost:.1f} 秒")
        self.log("=" * 50)
        # 使用共用收尾流程，恢復控制台的開始／停止按鈕與狀態。
        self.finish()

    def farm_loop(self, total):
        if getattr(self, "chapter_mode", False):
            return self._farm_chapters()
        self.log(f"=== 開始刷關 次數={total} ===")
        # 啟動前檢查目前要刷的關卡；自訂模式不固定探測 7707。
        try:
            _chk = api("/floor/helpers", {"floorId": self.floor_id}, "v2/user/login")
            _jchk = _chk.json()
            if _jchk.get("respond") != 1:
                _msg = str(_jchk.get("errorMessage", "")).lower()
                auth_words = ("signed in", "another device", "token", "jwt", "session", "unauthorized", "login")
                if any(word in _msg for word in auth_words):
                    if not self._handle_auth_expired():
                        self.finish(); return
                    _chk = api("/floor/helpers", {"floorId": self.floor_id}, "v2/user/login")
                    if _chk.json().get("respond") != 1:
                        self.log("❌ 續期後仍無法訪問目前關卡"); self.finish(); return
                else:
                    self.log(f"❌ 啟動檢查失敗：{api_response_error(_jchk)}")
                    self.finish(); return
            self.log("✅ JWT 有效，開始刷關")
        except Exception as e:
            self.log(f"❌ 啟動檢查異常：{friendly_error(e)}")
            self.finish(); return
        # 找戰友
        try:
            r = self.request("/floor/helpers", {"floorId": self.floor_id})
            j = r.json()
            helper = None
            for u in j.get("data",{}).get("alluserList",[]):
                p = u.split("|")
                if len(p) > 7 and "#" in p[7]:
                    seg = p[7].split("#")
                    if len(seg) > 1 and seg[1] == HELPER_CARD:
                        helper = {"uid": p[0], "card": "|".join(seg[:8])}; break
        except Exception as e:
            self.log(f"❌ 戰友讀取失敗：{friendly_error(e)}"); self.finish(); return
        if not helper:
            helper = {"uid": "0", "card": DEFAULT_HELPER_CARD}
            self.log(f"⚠ 清單沒有 {HELPER_CARD}，改用預設戰友 {DEFAULT_HELPER_CARD[:24]}")
        self.log(f"✅ 戰友: uid={helper['uid']} 卡={helper['card'][:24]}")
        try:
            self._account_add_current()
        except Exception:
            pass
        aa = get_aa(self.floor_id)

        for i in range(1, total+1):
            if self.stop_flag: break
            self.stats["attempted"] = i
            t0 = time.time()
            self.ui_status(f"第 {i} 輪進行中...", "#f0b90b")
            try:
                # ① reset（只有固定模式需要；自訂關卡單線不重置）
                is_custom = self.floor_id != "7640"
                if is_custom:
                    rst_ok = True   # 自訂模式不重置
                else:
                    # reset 遇到 Calling Too Fast 時，以遞增等待重試；
                    # 重試仍失敗就跳過本輪，不再進入 7707 劇情流程。
                    rst_ok = False
                    _reset_err = "reset 沒有回應"
                    _rate_limited = False
                    for _reset_attempt in range(1, 4):
                        try:
                            r_rst = self.request("/v2/summoner/card/reset",
                                {"cardGuid": CARD_GUID, "clientTime": str(int(time.time()))},
                                "v2/user/login")
                            _j_rst = r_rst.json()
                            rst_ok = _j_rst.get("respond") == 1
                            if rst_ok:
                                break
                            _reset_err = api_response_error(_j_rst)
                        except Exception as _reset_ex:
                            _reset_err = friendly_error(_reset_ex)
                        _rate_limited = "伺服器限速" in _reset_err
                        if _rate_limited and _reset_attempt < 3:
                            _wait = float(_reset_attempt * 1.5)
                            self.stats["retries"] += 1
                            self.log(f"[{i}] ⚠ reset 被限速，{_wait:.1f} 秒後重試（{_reset_attempt}/2）")
                            self._record_failure(
                                f"第 {i} 輪 reset 限速：{_reset_err}，等待 {_wait:.1f} 秒後重試",
                                "伺服器限速")
                            self._sleep_interruptible(_wait)
                            continue
                        break
                    if not rst_ok:
                        _kind = "伺服器限速" if _rate_limited else "失敗"
                        self.log(f"[{i}] ⚠ reset 失敗，跳過本輪：{_reset_err}")
                        self._record_failure(f"第 {i} 輪 reset 失敗，未進入劇情流程：{_reset_err}", _kind)
                        self._sleep_interruptible(0.5)
                        continue
                # ② enter
                r = self.request("/floor/enter", {"floorId": self.floor_id,"team":get_team()[0],"teamId":get_team()[1],"aa":get_aa(self.floor_id),
                    "helperUid":helper["uid"],"clientHelperCard":helper["card"],
                    "chrononCards":"","geo_longitude":"0","geo_latitude":"0","deviceType":"high"},
                    "v2/summoner/card/reset")
                j = r.json()
                enter_ok = j.get("respond") == 1
                # 體力不足 → 自動回体后重試
                if not enter_ok and "Not enough stamina" in str(j.get("errorMessage","")):
                    rec = self.recover_mode
                    if rec == "none":
                        self.log(f"[{i}] ❌ 體力不足（未開啟回體）")
                        self._record_failure(f"第 {i} 輪體力不足，且未開啟回體", "失敗")
                        break
                    self.log(f"[{i}] 🔄 體力不足，自動回體中...")
                    if rec in ("100001", "100005", "100006"):
                        self.request("/user/items/consume", {"itemId":rec}, "v2/summoner/card/reset")
                        if ITEM_COUNT.get(rec, 0) > 0:
                            ITEM_COUNT[rec] -= 1
                    else:
                        self.request("/v2/user/diamond/restore/stamina", None, "v2/summoner/card/reset")
                    self._post(self._update_items_ui)
                    self._sleep_interruptible(1)
                    r = self.request("/floor/enter", {"floorId": self.floor_id,"team":get_team()[0],"teamId":get_team()[1],"aa":get_aa(self.floor_id),
                        "helperUid":helper["uid"],"clientHelperCard":helper["card"],
                        "chrononCards":"","geo_longitude":"0","geo_latitude":"0","deviceType":"high"},
                        "v2/summoner/card/reset")
                    j = r.json()
                    enter_ok = j.get("respond") == 1
                if not enter_ok:
                    _err2 = api_response_error(j)
                    if any(k in _err2 for k in ("Already Completed", "Invalid floor", "Not eligible")):
                        self.log(f"[{i}] ⚠ 進關無效（{_err2[:40]}）跳過，繼續下一輪")
                        self._record_failure(f"第 {i} 輪進關略過：{_err2}", "可略過")
                        self.stats["failed"] = self.stats.get("failed", 0) + 1
                        time.sleep(0.5)
                        continue
                    self.log(f"[{i}] ❌ enter：{_err2}")
                    self._record_failure(f"第 {i} 輪 enter 失敗：{_err2}", "失敗")
                    break
                m = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
                if not m:
                    self.log(f"[{i}] ❌ 無hash")
                    self._record_failure(f"第 {i} 輪進關回應找不到 floorHash", "失敗")
                    break
                fh = m.group(1)
                # ③ complete（自訂模式要改波數）
                bf = dict(TPL_COMPLETE)
                if self.floor_id != "7640":
                    # 優先用內建關卡表的波數（自動），沒有才用手填的
                    _fi = get_floor_info(self.floor_id)
                    _nw = _fi["waves"] if _fi else self.custom_waves
                    bf = self._adapt_waves(bf, _nw)
                    bf["floorId"] = self.floor_id

                # 新帳號必須換成自己的召喚師 aa，否則伺服器回 Summoner card not found
                if NEW_CARD_GUID:
                    _aa = get_aa(self.floor_id)
                    bf["aa"] = _aa
                    bf["fg"] = _aa
                    bf["team"] = get_team()[0]
                bf["floorHash"] = fh
                bf["clientTime"] = str(int(time.time()))
                r = self.request("/v2/floor/complete", bf, "floor/enter")
                j = r.json()
                if j.get("respond") != 1:
                    _err = api_response_error(j)
                    if any(k in _err for k in ("Already Completed", "Invalid floor", "Not eligible")):
                        self.log(f"[{i}] ⚠ 本輪無效（{_err[:40]}）跳過，繼續下一輪")
                        self._record_failure(f"第 {i} 輪 complete 略過：{_err}", "可略過")
                        self.stats["failed"] = self.stats.get("failed", 0) + 1
                        time.sleep(0.5)
                        continue
                    self.log(f"[{i}] ❌ complete：{_err}")
                    self._record_failure(f"第 {i} 輪 complete 失敗：{_err}", "失敗")
                    break
                # 解析收益
                mc = re.search(r'"coin":(\d+)', r.text); me = re.search(r'"exp":(\d+)', r.text)
                mcg = re.search(r'"coinGain":(\d+)', r.text); meg = re.search(r'"expGain":(\d+)', r.text)
                if not mcg:
                    _cn = re.search(r'"coin":"?(\d+)', r.text)
                    if _cn:
                        _prev = globals().get("_LAST_COIN_NOW")
                        try:
                            _cur = int(_cn.group(1))
                            if _prev is not None and _cur > _prev:
                                _gain = _cur - _prev
                                globals()["_LAST_COIN_NOW"] = _cur
                                _cn2 = _gain if _prev is not None else 0
                            globals()["_LAST_COIN_NOW"] = _cur
                        except Exception:
                            pass
                ms = re.search(r'"currentStamina":(\d+)', r.text)
                if mc: self.stats["coin"] = int(mc.group(1))
                if mcg: self.stats["coin_gain"] = int(mcg.group(1))
                if me: self.stats["exp"] = int(me.group(1))
                if meg: self.stats["exp_gain"] = int(meg.group(1))
                mlv = re.search(r'"level":"?(\d+)', r.text)
                if mlv and i % 10 == 1:
                    self._sync_account_level(mlv.group(1))
                # 體力顯示：固定模式 +10（story 回体），自订模式無回体
                if ms:
                    self.stats["stamina"] = int(ms.group(1)) + (0 if self.floor_id != "7640" else 10)
                # ④ 剧情（只有固定模式需要：回体 +10）
                if self.floor_id != "7640":
                    # 自訂關卡單線：跳過 7707
                    self.stats["loop"] = i
                    self.stats["success"] += 1
                    self._record_duration(time.time() - t0)
                    self.ui_stats(i, total)
                    self.log(f"[{i}/{total}] 自訂{self.floor_id} 波數{self.custom_waves} "
                             f"體力{self.stats['stamina']} "
                             f"💰{self.stats['coin']:,}(+{self.stats['coin_gain']:,}) "
                             f"⭐+{self.stats['exp_gain']:,} {time.time()-t0:.1f}秒")
                    self._sleep_interruptible(self.delay_seconds)
                    continue
                r = self.request("/v2/floor/story/enter", {"floorId":"7707"}, "v2/floor/complete")
                m2 = re.search(r'"floorHash":"([a-f0-9]{32})"', r.text)
                story_ok = False
                if m2:
                    sc = dict(TPL_STORY_COMPLETE)
                    sc["floorHash"] = m2.group(1)
                    sc["clientTime"] = str(int(time.time()))
                    if NEW_CARD_GUID:
                        # 新帳號的召喚師卡 guid 與模板不同，帶錯會回 Summoner card not found
                        sc["summonerCardGuid"] = NEW_CARD_GUID
                    r_sc = self.request("/v2/floor/story/complete", sc, "v2/floor/story/enter")
                    js_sc = r_sc.json()
                    story_ok = js_sc.get("respond") == 1
                if not story_ok:
                    if m2:
                        story_detail = str(r_sc.json())[:120]
                    else:
                        try:
                            story_detail = api_response_error(r.json())
                        except Exception:
                            story_detail = (r.text or "找不到 floorHash")[:120]
                    self.log(f"[{i}] ⚠ story失敗 hash={'有' if m2 else '無'} resp={story_detail[:60]}")
                    self._record_failure(f"第 {i} 輪 story 失敗：{story_detail}", "失敗")
                self.stats["loop"] = i
                cost = time.time() - t0
                if story_ok:
                    self.stats["success"] += 1
                    self._record_duration(cost)
                self.ui_stats(i, total)
                self.log(f"[{i}/{total}] reset={'OK' if rst_ok else 'X'} "
                         f"7640={'OK' if enter_ok else 'X'} 7707={'OK' if story_ok else 'X'} "
                         f"體力{self.stats['stamina']} "
                         f"💰{self.stats['coin']:,}(+{self.stats['coin_gain']:,}) "
                         f"⭐+{self.stats['exp_gain']:,} {cost:.1f}秒")
                # 回体判断
                if self.stats["stamina"] and self.stats["stamina"] < 10:
                    rec = self.recover_mode
                    if rec != "none":
                        if rec in ("100001", "100005", "100006"):
                            # 用指定藥水
                            self.request("/user/items/consume", {"itemId":rec}, "v2/summoner/card/reset")
                            if ITEM_COUNT.get(rec, 0) > 0:
                                ITEM_COUNT[rec] -= 1
                        else:
                            self.request("/v2/user/diamond/restore/stamina", None, "v2/summoner/card/reset")
                        self._post(self._update_items_ui)
                        self.log(f"[{i}] 🔄 已自動回體")
                self._sleep_interruptible(self.delay_seconds)
            except Exception as e:
                error_text = friendly_error(e)
                self.log(f"[{i}] ❌ {error_text}")
                self._record_failure(f"第 {i} 輪未處理例外：{error_text}", "失敗")
                break
        self.finish()


def _worker_main(seq, out_path):
    """子進程：開 1 個號，結果寫 JSON。全域狀態天然獨立。"""
    global UID, SESSION, JWT, DEVICE_KEY, NEW_CARD_GUID, CARD_GUID, _LAST_DIAMOND
    UID = ""; SESSION = ""; JWT = ""; DEVICE_KEY = ""
    NEW_CARD_GUID = ""; CARD_GUID = ""
    t0 = time.time()
    res = {"seq": seq, "ok": False, "uid": "", "diamond": None,
           "device": "", "cost": 0.0, "err": ""}
    try:
        r = new_account_full_flow(None, lambda: False)
        res["ok"] = bool(r.get("ok"))
        res["uid"] = (r.get("account") or {}).get("uid", "")
        res["diamond"] = _LAST_DIAMOND
        res["level"] = r.get("level", "")
        res["cardGuid"] = r.get("cardGuid", "")
        res["session"] = (r.get("account") or {}).get("session", "")
        res["jwt"] = (r.get("account") or {}).get("jwt", "")
        res["uniqueKey"] = (r.get("account") or {}).get("uniqueKey", "")
        res["err"] = str(r.get("error", ""))[:150]
    except Exception as ex:
        res["err"] = "%s: %s" % (type(ex).__name__, str(ex)[:100])
    res["device"] = DEVICE_KEY
    res["sysInfo"] = SYS_INFO
    res["cost"] = round(time.time() - t0, 1)
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    except Exception:
        pass
    return res


def _self_cmd(*extra):
    """組出重新啟動自己的指令（支援打包成 exe 的情況）。"""
    if getattr(sys, "frozen", False):
        return [sys.executable, *extra]
    return [sys.executable, os.path.abspath(__file__), *extra]


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        _worker_main(int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "/tmp/w.json")
        sys.exit(0)
    root = tk.Tk()
    app = TOSBot(root)
    root.mainloop()
