import json
import unittest

import pandas as pd
from streamlit.testing.v1 import AppTest

from review_history import snapshot_history


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({
            "snapshot_date": ["2026-01-08", "2025-12-31", "2026-01-15", "2026-01-08", "2026-01-08"],
            "snapshot_status": ["interim", "official", "interim", "interim", "interim"],
            "asset_class": ["正回购", "定期存款", "定期存款", "逆回购", "买入返售"],
            "full_market_value": [-3, 0, 100, 2, 5],
            "finance_income_mtd": [-1, 2, 6, 3, 2],
            "finance_income_ytd": [-1, 40, 6, 3, 2],
            "comprehensive_income_mtd": [-2, -1, 9, 7, 2],
            "comprehensive_income_ytd": [-2, 55, 9, 7, 2],
        })

    def test_snapshot_aggregation_preserves_partial_months_and_repo_signs(self):
        original = self.data.copy()
        history = snapshot_history(self.data, {"正回购"}, {"逆回购", "买入返售"})
        self.assertEqual(history.snapshot_date.tolist(), ["2025-12-31", "2026-01-08", "2026-01-15"])
        self.assertEqual(history.comprehensive_income_mtd.tolist(), [-1, 7, 9])
        self.assertEqual(history.finance_income_ytd.tolist(), [40, 4, 6])
        self.assertTrue(pd.isna(history.iloc[0].repo_financing_ratio))
        first = history.iloc[1]
        self.assertEqual((first.repo_financing, first.reverse_repo, first.net_repo_financing), (3, 7, -4))
        self.assertEqual(first.repo_financing_ratio, 0.75)
        pd.testing.assert_frame_equal(self.data, original)

    def test_component_passes_full_history_with_selected_date_and_undefined_ratio(self):
        page = AppTest.from_string("""
import streamlit as st
from review_history import render_history
render_history(st.session_state.data, "2026-01-08", {"正回购"}, {"逆回购", "买入返售"})
""", default_timeout=15)
        page.session_state["data"] = self.data
        page.run()
        self.assertFalse(page.exception)
        chart = json.loads(page.get("bidi_component")[0].proto.json)
        self.assertEqual(chart["selected"], "2026-01-08")
        self.assertEqual([r["snapshot_status"] for r in chart["rows"]], ["official", "interim", "interim"])
        self.assertIsNone(chart["rows"][0]["repo_financing_ratio"])
        self.assertNotIn("asset_class", chart["rows"][0])
        self.assertEqual(len(page.dataframe[0].value), 3)
        page.run()
        self.assertFalse(page.exception)
        self.assertEqual(len(page.get("bidi_component")), 1)
        page.session_state["data"] = self.data.iloc[:0]
        page.run()
        self.assertFalse(page.exception)
        self.assertFalse(page.get("bidi_component"))
        self.assertTrue(page.info)
