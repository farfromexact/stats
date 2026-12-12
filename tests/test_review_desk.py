import unittest
from html import escape

import pandas as pd

from review_desk import LIMIT, group_rows, portfolio_periods, ranked_rows, ranking_html


class ReviewDeskTest(unittest.TestCase):
    def setUp(self):
        self.raw = pd.DataFrame({
            "account_bucket": ["甲", "甲", "乙"],
            "comprehensive_income_ytd": [6, 2, -1],
            "comprehensive_income_mtd": [1, -2, 3],
            "finance_income_ytd": [2, 0, 3],
            "finance_income_mtd": [2, 1, -1],
            "avg_capital_ytd": [80, 20, 40],
            "avg_capital_mtd": [30, 10, 0.0001],
        })
        self.comparison = pd.DataFrame({
            "account_bucket": ["乙", "甲", "丙"],
            "full_market_value_current": [30, 90, 0],
            "full_market_value_delta": [7, -2, -50],
            "record_count_current": [1, 2, 0],
            # The YTD comparison aliases its income into the MTD display column.
            "comprehensive_income_mtd_current": [-1, 8, 0],
        })

    def test_periods_use_each_raw_period_and_ratio_of_sums(self):
        periods = portfolio_periods(self.raw, 0.0001)
        self.assertEqual(periods["ytd"]["comprehensive"], 7)
        self.assertEqual(periods["ytd"]["spread"], 2)
        self.assertAlmostEqual(periods["ytd"]["finance_rate"], 5 / 140)
        self.assertEqual(periods["mtd"]["finance"], 2)
        self.assertAlmostEqual(periods["mtd"]["comprehensive_rate"], 2 / 40.0001)
        self.assertTrue(pd.isna(portfolio_periods(self.raw.tail(1), 0.0001)["mtd"]["finance_rate"]))

    def test_group_join_preserves_exits_only_for_market_value_changes(self):
        rows = group_rows(self.raw, self.comparison, "account_bucket", "comprehensive", 0.0001)
        by_name = rows.set_index("label")
        self.assertEqual(by_name.loc["甲", "comprehensive_income_mtd"], -1)
        self.assertAlmostEqual(by_name.loc["甲", "comprehensive_return_ytd"], 8 / 100)
        self.assertTrue(pd.isna(by_name.loc["乙", "comprehensive_return_mtd"]))
        self.assertTrue(pd.isna(by_name.loc["丙", "comprehensive_income_ytd"]))
        for metric in ("full_market_value", "comprehensive_income_ytd", "comprehensive_income_mtd"):
            self.assertNotIn("丙", ranked_rows(rows, metric, True)["label"].tolist())
        self.assertEqual(ranked_rows(rows, "full_market_value_delta", False)["label"].tolist(), ["乙", "甲", "丙"])

    def test_compact_ranking_keeps_extremes_and_full_view_keeps_zero(self):
        frame = pd.DataFrame({"amount": list(range(-LIMIT, LIMIT + 1))[::-1]})
        top = ranked_rows(frame, "amount", False)["amount"]
        self.assertEqual((len(top), top.iloc[0], top.iloc[-1]), (LIMIT, LIMIT, -LIMIT))
        self.assertNotIn(0, top.tolist())
        losses = pd.DataFrame({"amount": [0, -5, -2]})
        self.assertEqual(ranked_rows(losses, "amount", False)["amount"].tolist(), [-2, -5])
        self.assertEqual(ranked_rows(losses, "amount", True)["amount"].tolist(), [0, -2, -5])

    def test_html_respects_active_period_and_escapes_names_and_small_losses(self):
        rows = group_rows(self.raw, self.comparison, "account_bucket", "finance", 0.0001)
        name = '乙"<b>&'
        rows.loc[rows.label == "乙", "label"] = name
        monthly = ranking_html(rows, "账户", "mtd", "财务收益", True)
        annual = ranking_html(rows, "账户", "ytd", "财务收益", True)
        self.assertNotIn(name, monthly)
        self.assertLess(monthly.index("甲"), monthly.index(escape(name)))
        self.assertLess(annual.index(escape(name)), annual.index("甲"))
        managers = pd.DataFrame({
            "attribution_scope": ["委内&"], "attribution_entity_name": [name], "full_market_value": [10],
            "comprehensive_income_ytd": [5], "comprehensive_income_mtd": [-0.0001277528],
            "comprehensive_return_mtd": [-0.00001277528],
        })
        body = ranking_html(managers, "经理", "mtd", "综合收益", False, managers=True)
        self.assertIn(escape(name), body)
        self.assertIn("委内&amp;", body)
        self.assertIn("-1.28万", body)
