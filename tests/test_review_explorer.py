import json
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

import review_explorer as ex


class ExplorerTest(unittest.TestCase):
    def test_keep_missing_values_distinct_and_send_only_displayed_fields(self):
        data = pd.DataFrame({
            "account": ["甲", "乙", "丙"], "asset_class": ["正回购", "股票", "债券"],
            ex.MV: [-5, 20, 0], ex.INC: [-0.01, 0, None],
            ex.RET: [None, 0, float("inf")], "unused_column": ["hidden"] * 3,
        })
        chart = ex.build_chart_data(
            data, title="收益", label="account", x=ex.RET, y=ex.INC,
            order=["乙", "甲"], neutral={"正回购"},
        )
        self.assertNotIn("hidden", json.dumps(chart, allow_nan=False))
        zero, repo, missing = chart["rows"]
        self.assertEqual(zero["v"][ex.RET], 0)
        self.assertEqual(repo["v"][ex.MV], -5)
        self.assertTrue(repo["neutral"])
        self.assertIsNone(repo["v"][ex.RET])
        self.assertIsNone(missing["v"][ex.RET])
        self.assertIsNone(missing["v"][ex.INC])
        self.assertEqual(data.account.to_list(), ["甲", "乙", "丙"])

    def test_duration_reference_uses_valid_market_value_only(self):
        page = AppTest.from_string("""
import streamlit as st
from review_explorer import duration_chart
duration_chart(st.session_state.frame, ["甲", "乙"])
""", default_timeout=20)
        frame = pd.DataFrame({
            "account_bucket": ["乙", "甲", "丙"],
            ex.DUR: [10, 2, None], ex.COVER: [0.5, 1, 0],
            "duration_market_value": [60, 20, 100], ex.MV: [120, 20, 200],
        })
        page.session_state["frame"] = frame
        for _ in range(2):
            page.run()
            self.assertFalse(page.exception)
            chart = json.loads(page.get("bidi_component")[0].proto.json)
            self.assertEqual(chart["refs"][ex.DUR]["value"], 8)
            self.assertEqual([r["name"] for r in chart["rows"]], ["甲", "乙"])
            self.assertEqual(chart["rows"][1]["v"][ex.COVER], 0.5)
        page.session_state["frame"] = frame.tail(1)
        page.run()
        self.assertTrue(page.info)
        self.assertFalse(page.get("bidi_component"))

    def test_targets_and_signed_cost_are_independent_of_observed_values(self):
        page = AppTest.from_string("""
import pandas as pd
import review_explorer as ex
ex.plan_chart(pd.DataFrame([{
    "plan_asset": "债券", ex.ACTUAL: 1.25, "income_gap": -2.75, "planned_income": 4,
    ex.ANNUAL: .035, "target_return_mid": .04, "target_return_low": .03, "target_return_high": .05,
}]))
ex.stock_chart(pd.DataFrame([{"stock_label": "甲", ex.MV: 2, ex.PNL: 3, ex.COST: -1}]))
""", default_timeout=20).run()
        self.assertFalse(page.exception)
        plan, stock = [json.loads(c.proto.json) for c in page.get("bidi_component")]
        self.assertEqual(plan["mode"], "lanes")
        values = plan["rows"][0]["v"]
        self.assertEqual(values[plan["markers"][ex.ACTUAL]], 4)
        self.assertEqual([values[k] for k in plan["ranges"][ex.ANNUAL]], [.03, .05])
        self.assertEqual(stock["rows"][0]["v"][stock["markers"][ex.MV]], -1)
