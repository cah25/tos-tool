#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tos_bp.goal / _pick 的槽位邏輯測試

重點覆蓋：
  ① 任務不滿 8 個時，目標要按實際槽數封頂，不能為了湊不存在的數量
     把已經合格的 100EXP 刷掉
  ② need100 == 0 時絕不碰 100EXP
  ③ 完全合格時立刻收手，一次都不刷
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tos_bp as B


def M(mid, tpl, exp, prog=0, mx=100):
    return {"missionId": mid, "missionTemplateId": tpl, "rewardQuantity": str(exp),
            "progress": prog, "maxProgress": mx}


T5, T6 = 5, 6
T4, T17, T18 = 4, 17, 18
T12, T21, T22 = 12, 21, 22


class FakeServer:
    """把伺服器行為固化成可控：每次刷新固定回傳指定模板。"""

    def __init__(self, missions, refresh_to):
        self.missions = list(missions)
        self.refresh_to = dict(refresh_to)
        self.refreshed = []

    def info(self, c):
        return {"seasonId": 65, "level": 1, "exp": 0}, list(self.missions)

    def refresh(self, c, mid):
        self.refreshed.append(mid)
        spec = self.refresh_to.get(mid) or self.refresh_to.get("*")
        if spec is None:
            return True, "", None
        tpl, exp = spec
        for i, m in enumerate(self.missions):
            if m["missionId"] == mid:
                self.missions[i] = M(mid, tpl, exp, 0, exp)
                return True, "", self.missions[i]
        return True, "", None


def run_goal(server, **kw):
    with patch.object(B, "info", server.info), \
         patch.object(B, "refresh", server.refresh), \
         patch.object(B.time, "sleep", lambda s: None):
        return B.goal(None, **kw)


class CapTest(unittest.TestCase):
    """① 不滿 8 個槽時按實際槽數封頂"""

    def test_three_slots_one100_two50_keeps_the_100(self):
        """3 槽（1個100 + 2個50），want100=7 want21=1。
        期望：把 2 個 50 刷成 100，然後達標停手，原本那個 100 不能被刷。"""
        srv = FakeServer(
            [M("a", T17, 100), M("b", T5, 50), M("c", T6, 50)],
            {"b": (T18, 100), "c": (T4, 100)},
        )
        ok = run_goal(srv, want100=7, want21=1)
        self.assertTrue(ok, "應在 3 槽全合格後達標")
        self.assertEqual(sorted(srv.refreshed), ["b", "c"],
                         "只該刷兩個 50，不能碰 100 那個")
        self.assertNotIn("a", srv.refreshed, "原本的 100EXP 被刷掉了")

    def test_three_slots_never_exceeds_cap(self):
        """3 槽封頂後目標是 3 個 100，不是 7 個。"""
        srv = FakeServer(
            [M("a", T17, 100), M("b", T5, 50), M("c", T6, 50)],
            {"b": (T18, 100), "c": (T4, 100)},
        )
        run_goal(srv, want100=7, want21=1)
        self.assertLessEqual(len(srv.refreshed), 2, "封頂後最多刷 2 次就該停")

    def test_six_slots_want7_caps_at_6(self):
        srv = FakeServer(
            [M("a", T17, 100), M("b", T18, 100), M("c", T4, 100),
             M("d", T17, 100), M("e", T5, 50), M("f", T6, 50)],
            {"e": (T18, 100), "f": (T4, 100)},
        )
        ok = run_goal(srv, want100=7, want21=1)
        self.assertTrue(ok)
        self.assertEqual(sorted(srv.refreshed), ["e", "f"])
        self.assertNotIn("a", srv.refreshed)


class NoTouchTest(unittest.TestCase):
    """② need100 == 0 時不碰 100EXP"""

    def test_all_100_want21_0_does_nothing(self):
        ms = [M("m%d" % i, T18, 100) for i in range(8)]
        srv = FakeServer(ms, {"*": (T18, 100)})
        ok = run_goal(srv, want100=7, want21=0)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, [], "全合格時不該刷任何東西")

    def test_already_perfect_no_refresh(self):
        ms = [M("m%d" % i, T18, 100) for i in range(7)] + [M("z", T21, 300, 0, 5)]
        srv = FakeServer(ms, {"*": (T18, 100)})
        ok = run_goal(srv, want100=7, want21=1)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, [])


class Tpl21Test(unittest.TestCase):
    """③ 有 300EXP 但非 tpl21 時，優先刷它"""

    def test_tpl12_refreshed_to_tpl21(self):
        ms = [M("m%d" % i, T18, 100) for i in range(7)] + [M("x", T12, 300, 0, 250)]
        srv = FakeServer(ms, {"x": (T21, 300)})
        ok = run_goal(srv, want100=7, want21=1)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, ["x"], "只該刷 tpl12 那一個")
        self.assertEqual(srv.missions[7]["missionTemplateId"], T21)

    def test_50_refreshed_before_100(self):
        ms = [M("a", T17, 100), M("b", T5, 50)]
        srv = FakeServer(ms, {"b": (T18, 100)})
        ok = run_goal(srv, want100=2, want21=0)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, ["b"])
        self.assertNotIn("a", srv.refreshed)


class PickTest(unittest.TestCase):
    """_pick 的優先序"""

    def test_pick_ignores_100_when_need100_is_zero(self):
        ms = [M("a", T17, 100), M("b", T18, 100)]
        self.assertIsNone(B._pick(ms, 0, 0), "need 全為 0 時不該挑任何槽")

    def test_pick_prefers_bad300_over_50(self):
        ms = [M("a", T12, 300, 0, 250), M("b", T5, 50)]
        tgt = B._pick(ms, 1, 1)
        self.assertEqual(tgt["missionId"], "a", "先啃 300 檔")

    def test_pick_50_before_100(self):
        ms = [M("a", T17, 100), M("b", T5, 50)]
        tgt = B._pick(ms, 0, 1)
        self.assertEqual(tgt["missionId"], "b")

    def test_pick_never_bets_100(self):
        """100/50 刷新不會跳出 300，任何情況都不該拿 100 去賭 tpl21。"""
        ms = [M("a", T17, 100), M("b", T18, 100)]
        self.assertIsNone(B._pick(ms, 1, 1), "need100>0 時不該碰 100")
        self.assertIsNone(B._pick(ms, 1, 0),
                          "need100=0 也不該拿 100 去賭（刷不出 300）")
        self.assertIsNone(B._pick(ms, 0, 0))

    def test_pick_none_when_all_good(self):
        ms = [M("a", T18, 100), M("b", T21, 300, 0, 5)]
        self.assertIsNone(B._pick(ms, 0, 0))


class HelperTest(unittest.TestCase):

    def test_qualified(self):
        self.assertTrue(B.qualified(M("a", T18, 100)))
        self.assertTrue(B.qualified(M("a", T17, 100)))
        self.assertTrue(B.qualified(M("a", T4, 100)))
        self.assertTrue(B.qualified(M("a", T21, 300)))
        self.assertFalse(B.qualified(M("a", T22, 300)))
        self.assertFalse(B.qualified(M("a", T12, 300)))
        self.assertFalse(B.qualified(M("a", T5, 50)))
        self.assertFalse(B.qualified(M("a", T6, 50)))

    def test_exp_and_tpl(self):
        m = M("a", T18, 100)
        self.assertEqual(B.exp_of(m), 100)
        self.assertEqual(B.tpl_of(m), 18)

    def test_fmt_wait(self):
        import time as _t
        now = int(_t.time())
        self.assertIn("秒", B.fmt_wait(now + 30))
        self.assertIn("分", B.fmt_wait(now + 300))
        self.assertIn("小時", B.fmt_wait(now + 7200))



class LockTest(unittest.TestCase):
    """檔位鎖死：50/100 槽絕不出 300，300 槽絕不出 50/100"""

    def test_50_slot_never_targeted_for_tpl21(self):
        """場上只有 50 槽，need21=1 → 不該挑任何槽（出不了 300）"""
        ms = [M("a", T5, 50), M("b", T6, 50)]
        self.assertIsNone(B._pick(ms, 1, 0),
                          "50 槽刷不出 tpl21，不該被選中")

    def test_100_slot_never_targeted_for_tpl21(self):
        """場上只有 100 槽，need21=1 → 不該挑任何槽"""
        ms = [M("a", T17, 100), M("b", T18, 100)]
        self.assertIsNone(B._pick(ms, 1, 0),
                          "100 槽刷不出 tpl21，不該被選中")

    def test_300_slot_never_targeted_for_100(self):
        """場上只有 300 槽，need100=1 → 不該挑任何槽（300 只出 300）"""
        ms = [M("a", T12, 300, 0, 250), M("b", T22, 300)]
        self.assertIsNone(B._pick(ms, 0, 1),
                          "300 槽刷不出 100EXP，不該被選中")

    def test_100_slot_never_targeted_for_100(self):
        """need100=1 但場上只有 100 槽 → 不刷（刷了只會變回 50）"""
        ms = [M("a", T17, 100)]
        self.assertIsNone(B._pick(ms, 0, 1),
                          "100 槽刷 100 只會變回 50，不該被選中")

    def test_mixed_priority(self):
        """混合場景：先啃非 tpl21 的 300，再刷 50"""
        ms = [M("a", T12, 300, 0, 250), M("b", T5, 50), M("c", T17, 100)]
        self.assertEqual(B._pick(ms, 1, 1)["missionId"], "a", "先刷 300 檔")
        self.assertEqual(B._pick(ms, 0, 1)["missionId"], "b", "再刷 50 檔")
        self.assertIsNone(B._pick(ms, 0, 0), "need 全 0 時不動")



class ImmutableTest(unittest.TestCase):
    """已合格的槽必須鎖死：100EXP 不刷、tpl21 不刷"""

    def test_seven_100_plus_one_tpl21_nothing_refreshed(self):
        """最理想狀態：7 個 100 + 1 個 tpl21 → 一次都不刷，不會沒完沒了"""
        ms = [M("m%d" % i, T18, 100) for i in range(7)] + [M("z", T21, 300, 0, 5)]
        srv = FakeServer(ms, {"*": (T5, 50)})
        self.assertTrue(run_goal(srv, want100=7, want21=1))
        self.assertEqual(srv.refreshed, [], "已完美時不該刷任何槽")

    def test_existing_tpl21_never_refreshed_even_if_need21(self):
        """want21=2 但場上只有 1 個 tpl21 + 沒有其他 300 → 不能拿 tpl21 去刷"""
        ms = [M("z", T21, 300, 0, 5)] + [M("m%d" % i, T18, 100) for i in range(3)]
        srv = FakeServer(ms, {"*": (T12, 300, 0, 250)})
        run_goal(srv, want100=3, want21=2)
        self.assertNotIn("z", srv.refreshed, "已達標的 tpl21 被刷掉了")

    def test_completed_slot_skipped(self):
        """isCompleted 的槽不該被刷"""
        m1 = M("a", T5, 50); m1["isCompleted"] = True
        m2 = M("b", T5, 50)
        ms = [m1, m2]
        srv = FakeServer(ms, {"b": (T18, 100)})
        run_goal(srv, want100=1, want21=0)
        self.assertNotIn("a", srv.refreshed, "已完成的槽被刷了")
        self.assertIn("b", srv.refreshed)

    def test_all_locked_returns_none(self):
        """全場都是已合格 → _pick 回 None"""
        ms = [M("a", T18, 100), M("b", T17, 100), M("z", T21, 300, 0, 5)]
        self.assertIsNone(B._pick(ms, 1, 1))
        self.assertIsNone(B._pick(ms, 0, 5))
        self.assertIsNone(B._pick(ms, 5, 0))



class NoLoopTest(unittest.TestCase):
    """防死循環：300 槽一直刷不到 tpl21 時必須收手"""

    def test_300_never_becomes_21_stops(self):
        """300 槽每次都刷成 tpl12，永遠不出 tpl21 → 必須停，不能無限刷"""
        ms = [M("z", T12, 300, 0, 250)] + [M("m%d" % i, T18, 100) for i in range(7)]
        srv = FakeServer(ms, {"z": (T12, 300)})   # 永遠 tpl12
        run_goal(srv, want100=7, want21=1)
        self.assertLessEqual(len(srv.refreshed), 30,
                             "300 槽刷超過 30 次 = 沒停手")
        self.assertLess(len(srv.refreshed), 100, "明顯在死循環")

    def test_no_300_slot_only_refreshes_50(self):
        """場上沒 300 → 只刷 50，不會去碰 100"""
        ms = [M("a", T17, 100), M("b", T17, 100), M("c", T5, 50)]
        srv = FakeServer(ms, {"c": (T18, 100)})
        ok = run_goal(srv, want100=3, want21=1)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, ["c"], "只該刷那一個 50")
        self.assertNotIn("a", srv.refreshed)
        self.assertNotIn("b", srv.refreshed)

    def test_stall_guard(self):
        """50 槽一直刷成 50（無進展）→ stall 保護必須停手"""
        ms = [M("x", T5, 50), M("y", T5, 50)]
        srv = FakeServer(ms, {"x": (T5, 50), "y": (T5, 50)})  # 永遠 50
        run_goal(srv, want100=2, want21=0)
        self.assertLessEqual(len(srv.refreshed), 6,
                             "連續無進展 6 次就該停")

    def test_empty_missions_returns_false(self):
        srv = FakeServer([], {})
        self.assertFalse(run_goal(srv, want100=1, want21=0))
        self.assertEqual(srv.refreshed, [])



class All300Test(unittest.TestCase):
    """300 槽只要 tpl21，tpl12 / tpl22 一律刷掉"""

    def test_two_300_slots_only_one_tpl21_possible(self):
        """tpl21 場上唯一：已有 1 個 tpl21 時，其它 300 槽刷不出第二個，所以不刷"""
        ms = [M("p", T21, 300, 0, 5), M("q", T12, 300, 0, 250)] + \
             [M("m%d" % i, T18, 100) for i in range(6)]
        srv = FakeServer(ms, {"q": (T21, 300)})
        ok = run_goal(srv, want100=6, want21=1)
        self.assertTrue(ok)
        self.assertNotIn("q", srv.refreshed,
                         "已有 tpl21 時，其它 300 槽刷不出第二個，不該白花錢")
        self.assertNotIn("p", srv.refreshed, "已達標的 tpl21 不該被刷")

    def test_two_300_slots_no21_picks_one_to_refresh(self):
        """場上有 2 個 300（tpl12 + tpl22）且沒有 tpl21 → 刷其中一個成 tpl21"""
        ms = [M("p", T12, 300, 0, 250), M("q", T22, 300)] + \
             [M("m%d" % i, T18, 100) for i in range(6)]
        srv = FakeServer(ms, {"p": (T21, 300)})
        ok = run_goal(srv, want100=6, want21=1)
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, ["p"], "該刷一個 300 成 tpl21，只刷一個")

    def test_tpl22_also_refreshed(self):
        """tpl22 也要刷掉"""
        ms = [M("p", T22, 300)] + [M("m%d" % i, T18, 100) for i in range(7)]
        srv = FakeServer(ms, {"p": (T21, 300)})
        ok = run_goal(srv, want100=7, want21=0)   # want21=0 也要刷 300
        self.assertTrue(ok)
        self.assertEqual(srv.refreshed, ["p"])

    def test_want21_zero_still_refreshes_300(self):
        """want21=0 但場上有 300 → 仍然要刷成 tpl21"""
        ms = [M("z", T12, 300, 0, 250)] + [M("m%d" % i, T18, 100) for i in range(7)]
        srv = FakeServer(ms, {"z": (T21, 300)})
        ok = run_goal(srv, want100=7, want21=0)
        self.assertTrue(ok)
        self.assertIn("z", srv.refreshed)



class BudgetTest(unittest.TestCase):
    """預算上限：不能無限刷"""

    def test_budget_caps_refresh_count(self):
        """50 槽一直刷成 50（無進展）→ 最多刷 budget 次"""
        ms = [M("x%d" % i, T5, 50) for i in range(8)]
        srv = FakeServer(ms, {"*": (T5, 50)})     # 永遠 50
        run_goal(srv, want100=8, want21=0, max_spend=5)
        self.assertLessEqual(len(srv.refreshed), 5, "超過預算上限")

    def test_budget_zero_uses_default_50(self):
        """budget=0 → 用 max_spend 當上限"""
        ms = [M("x%d" % i, T5, 50) for i in range(8)]
        srv = FakeServer(ms, {"*": (T5, 50)})
        run_goal(srv, want100=8, want21=0, budget=0, max_spend=3)
        self.assertLessEqual(len(srv.refreshed), 3)

    def test_tpl21_desc_shows_combo(self):
        """tpl21 的描述要帶 [5combo]"""
        self.assertIn("5combo", B.desc(M("a", T21, 300, 0, 5)))

    def test_other_desc_no_combo(self):
        """其它模板不該有 5combo"""
        for tpl in (4, 5, 6, 12, 17, 18, 22):
            self.assertNotIn("5combo", B.desc(M("a", tpl, 100)))


if __name__ == "__main__":
    unittest.main(verbosity=2)