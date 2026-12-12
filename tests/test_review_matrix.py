import json
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

from review_matrix import account_matrix_data, industry_matrix_data
from stock_industry_concentration import concentration_distribution


class ReviewMatrixTest(unittest.TestCase):
    def setUp(self):
        self.summary = pd.DataFrame({
            "account_bucket": ["甲", "甲", "乙", "乙", "乙"],
            "asset_class": ["股票", "正回购", "股票", "金融债", "已退出"],
            "record_count_current": [2, 1, 1, 1, 0],
            "comprehensive_income_mtd_current": [3, -10, 0, -1, 0],
            "comprehensive_return_mtd": [.03, -.1, 0, None, None],
            "full_market_value_current": [100, -100, 12, 24, 0],
            "full_market_value_delta": [3, 15, 0, -3, -5],
        })

    def test_account_preserves_zero_missing_and_baseline_only(self):
        original = self.summary.copy(deep=True)
        data = account_matrix_data(self.summary, None, "本月以来", {"正回购"})
        self.assertEqual(data["columns"], ["甲", "乙"])
        rows = {row["name"]: row["cells"] for row in data["rows"]}
        self.assertIsNone(rows["金融债"][0])
        self.assertIsNone(rows["金融债"][1]["v"][1])
        self.assertEqual(rows["股票"][1]["v"][:2], [0, 0])
        self.assertEqual(rows["已退出"][1]["v"][:4], [None, None, None, -5])
        self.assertTrue(rows["已退出"][1]["prior"])
        self.assertIsNone(rows["正回购"][0]["score"][0])
        self.assertEqual(rows["股票"][0]["score"][:2], [1, 1])
        self.assertEqual(rows["金融债"][1]["score"][0], -.5)
        json.dumps(data, allow_nan=False)
        pd.testing.assert_frame_equal(self.summary, original)

    def test_single_account_excludes_other_accounts(self):
        data = account_matrix_data(self.summary, "甲", "年初以来", {"正回购"})
        self.assertEqual(data["kind"], "single")
        self.assertEqual(data["columns"], ["甲"])
        self.assertEqual([r["name"] for r in data["rows"]], ["正回购", "股票"])
        self.assertTrue(data["rows"][0]["funding"])

    def test_industry_same_row_has_different_denominators(self):
        rows = pd.DataFrame({
            "industry": ["银行", "电子", "银行", "电子"],
            "portfolio": ["委内交易盘", "委内交易盘", "委内 OCI", "委外股票"],
            "full_market_value": [4, 1, 3, 2],
        })
        dist = concentration_distribution(rows, "委内合计")
        data = industry_matrix_data(dist, "电子", True)
        self.assertEqual(data["columns"], ["委内交易盘", "委内 OCI"])
        self.assertEqual(data["rows"][0]["total"], 7)
        self.assertEqual(data["rows"][0]["cells"][0], [4, .5, .4, .8])
        self.assertIsNone(data["rows"][1]["cells"][1])
        json.dumps(data, allow_nan=False)

    def test_industry_click_and_picker_update_detail_and_keep_download(self):
        at = AppTest.from_string(
            """
import pandas as pd
from stock_industry_view import render_stock_industry_concentration
day = "2026-11-30"
render_stock_industry_concentration(pd.read_parquet(f"data/snapshot_parquet/{day}.parquet"), day)
""",
            default_timeout=45,
        ).run()
        self.assertFalse(at.exception)
        first, second = at.selectbox[0].options[:2]
        # AppTest does not drive browser JS. Send the same state message as a tile click.
        states = at._tree.get_widget_states()
        message = states.widgets.add()
        message.id = at.get("bidi_component")[0].proto.id
        message.json_value = json.dumps({"industry": {"name": second, "time": 1}})
        at._run(states)
        self.assertFalse(at.exception)
        self.assertEqual(at.selectbox[0].value, second)
        self.assertIn(second, at.caption[-1].value)
        self.assertAlmostEqual(at.dataframe[0].value["占所选行业"].sum(), 1)
        at.selectbox[0].select(first).run()
        self.assertFalse(at.exception)
        self.assertIn(first, at.caption[-1].value)
        self.assertEqual(len(at.get("download_button")), 1)


if __name__ == "__main__":
    unittest.main()
