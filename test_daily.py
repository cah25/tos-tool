#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tos_daily 单元测试（不碰网络的部分）"""
import unittest, os, sys, json, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


class TestDailyHelpers(unittest.TestCase):

    def setUp(self):
        import tos_daily
        self.D = tos_daily
        self.tmp = tempfile.mkdtemp()
        self._state = tos_daily.STATE
        tos_daily.STATE = os.path.join(self.tmp, "state.json")

    def tearDown(self):
        self.D.STATE = self._state
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ── _as_dict ──
    def test_as_dict_dict(self):
        self.assertEqual(self.D._as_dict({"a": 1}), {"a": 1})

    def test_as_dict_json_obj(self):
        class R:
            def json(self): return {"respond": 1}
        self.assertEqual(self.D._as_dict(R()), {"respond": 1})

    def test_as_dict_unparsable(self):
        class R:
            def json(self): raise ValueError("no json")
            text = "garbage<<<"
        d = self.D._as_dict(R())
        self.assertEqual(d["respond"], 0)
        self.assertIn("unparsable", d["error"])

    # ── save_state / history ──
    def test_save_state_creates(self):
        self.D.save_state({"ts": "t1", "cost": 1.0, "steps": []})
        d = json.load(open(self.D.STATE, encoding="utf-8"))
        self.assertEqual(d["last"]["ts"], "t1")
        self.assertEqual(len(d["history"]), 1)

    def test_save_state_append(self):
        for i in range(3):
            self.D.save_state({"ts": "t%d" % i, "steps": []})
        d = json.load(open(self.D.STATE, encoding="utf-8"))
        self.assertEqual(len(d["history"]), 3)
        self.assertEqual(d["last"]["ts"], "t2")

    def test_save_state_history_capped(self):
        for i in range(210):
            self.D.save_state({"ts": "t%d" % i, "steps": []})
        d = json.load(open(self.D.STATE, encoding="utf-8"))
        self.assertLessEqual(len(d["history"]), 200)
        self.assertEqual(d["last"]["ts"], "t209")

    # ── 结果结构 ──
    def test_run_once_result_shape(self):
        """用假 ns 跑一轮，验证结构（不发网络）"""
        calls = []

        class FakeNS(dict):
            def __getitem__(self, k):
                if k == "api":
                    return lambda path, extra=None, lp="", lt="", timeout=30, fresh=False: {
                        "respond": 1, "updatedKeyList": [],
                        "user": {"diamond": 100, "coin": 200},
                        "secretBaseRecord": {"lounge": {"level": 1}},
                        "userData": {"isNewList": {"secretBaseFriendGift": 0}},
                    }
                if k == "switch_account":
                    return lambda acc, persist=True: None
                if k == "relogin":
                    return lambda: (True, "")
                return dict.__getitem__(self, k)

        ns = FakeNS({"SYS_INFO": "x|y|z|k", "SESSION": "", "JWT": ""})
        out = self.D.run_once(verbose=False, ns=ns, acc={"uid": "999"})
        self.assertIn("ts", out)
        self.assertIn("steps", out)
        self.assertEqual(out["uid"], "999")
        names = [s["name"] for s in out["steps"]]
        self.assertEqual(names, ["签到", "基地列表", "基地领取"])
        self.assertTrue(all(s["ok"] for s in out["steps"]))

    def test_run_once_flags_off(self):
        class FakeNS(dict):
            def __getitem__(self, k):
                if k == "api":
                    return lambda *a, **kw: {"respond": 1}
                if k == "switch_account":
                    return lambda acc, persist=True: None
                if k == "relogin":
                    return lambda: (True, "")
                return dict.__getitem__(self, k)

        ns = FakeNS({"SYS_INFO": "x|y|z|k"})
        out = self.D.run_once(verbose=False, ns=ns, acc={"uid": "1"},
                              do_checkin_flag=False, do_gift_flag=True)
        names = [s["name"] for s in out["steps"]]
        self.assertEqual(names, ["基地列表", "基地领取"])

    def test_run_once_all_off(self):
        class FakeNS(dict):
            def __getitem__(self, k):
                if k == "api":
                    return lambda *a, **kw: {"respond": 1}
                if k == "switch_account":
                    return lambda acc, persist=True: None
                if k == "relogin":
                    return lambda: (True, "")
                return dict.__getitem__(self, k)
        ns = FakeNS({"SYS_INFO": "x|y|z|k"})
        out = self.D.run_once(verbose=False, ns=ns, acc={"uid": "1"},
                              do_checkin_flag=False, do_gift_flag=False)
        self.assertEqual(out["steps"], [])


class TestCliParse(unittest.TestCase):
    """验证 cli.py daily 的参数解析"""

    def test_zero_rounds_becomes_one(self):
        import cli
        import inspect
        src = inspect.getsource(cli.cmd_daily)
        self.assertIn("max(1, int(rounds))", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
