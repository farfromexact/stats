import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import app


class ReturnPlanTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.write_plan(2026, 100)

    def write_plan(self, year, balance):
        (self.root / f"asset_return_plan_{year}.csv").write_text(
            "plan_asset,display_order,plan_balance,target_return_mid,target_return_low,"
            "target_return_high,mapped_asset_classes,enabled\n"
            f"政府债,1,{balance},0.05,0.04,0.06,政府债,true\n",
            encoding="utf-8",
        )

    def test_never_look_ahead_or_apply_plan_to_another_year(self):
        self.write_plan(2027, 200)
        dates = ["2026-12-31", "2026-06-30", "2025-12-31", "2027-01-07"]
        plans, _ = app.available_return_plans(dates, "2026-06-30", self.root)
        self.assertEqual(list(plans), ["2026"])
        self.assertEqual(plans["2026"][0], "2026-06-30")
        self.assertFalse(app.available_return_plans(dates, "2025-12-31", self.root)[0])
        self.assertFalse(app.available_return_plans(["2028-01-31"], "2028-01-31", self.root)[0])

    def test_incomplete_plan_does_not_replace_previous_year(self):
        self.write_plan(2027, "")
        dates = ["2026-12-24", "2027-01-07"]
        plans, warnings = app.available_return_plans(dates, dates[-1], self.root)
        self.assertEqual(list(plans), ["2026"])
        self.assertIn("2027", warnings[0])
        self.assertEqual(plans["2026"][0], "2026-12-24")

    def test_rollover_and_manual_review_keep_plans_and_income_together(self):
        view = AppTest.from_string("""
import pandas as pd
import app
data = pd.DataFrame({
    "snapshot_date": ["2026-12-24", "2026-12-31", "2027-01-07"],
    "asset_class": "政府债", "asset_name": "测试券",
    "full_market_value": 100, "avg_capital_ytd": 100,
    "comprehensive_income_ytd": [3, 4, 1],
})
app.render_asset_return_completion(data, "2027-01-07")
""", default_timeout=20)

        def check(year, date, target, income):
            self.assertFalse(view.exception)
            self.assertEqual(view.radio[0].value, year)
            self.assertIn(date, view.caption[0].value)
            self.assertFalse(view.expander[0].proto.expanded)
            self.assertEqual(len(view.dataframe), 0)
            view.session_state["detail-plan-totals"] = True
            view.run()
            self.assertFalse(view.exception)
            totals = view.dataframe[0].value.iloc[-1]
            self.assertAlmostEqual(totals["年度计划综合收益(亿)"], target)
            self.assertAlmostEqual(totals["当前YTD综合收益(亿)"], income)
            self.assertAlmostEqual(totals["收益金额完成率"], income / target)
            view.session_state["detail-plan-totals"] = False

        with patch.object(app, "ASSET_RETURN_PLAN_DIR", self.root):
            view.run()
            check("2026", "2026-12-31", 5, 4)
            self.write_plan(2027, 200)
            view.run()
            check("2027", "2027-01-07", 10, 1)
            view.radio[0].set_value("2026").run()
            check("2026", "2026-12-31", 5, 4)
