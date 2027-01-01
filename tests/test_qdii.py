import unittest
from pathlib import Path

import pandas as pd
from lxml import html
from streamlit.testing.v1 import AppTest

import qdii
import qdii_view


SNAPSHOT = Path(__file__).resolve().parents[1] / "data/snapshot_parquet/2026-11-30.parquet"


def holding(**values):
    row = dict(snapshot_date="2026-12-24", mandate_type="委托太保投资香港",
               fund_book_name="传统保险产品QDII（太保委托专户）", asset_class="股票",
               asset_name="奥克斯电气", asset_code="02580.STK.HK", full_market_value=2.,
               comprehensive_income_ytd=-1., avg_capital_ytd=3.,
               comprehensive_income_mtd=0.1, avg_capital_mtd=2.)
    return {**row, **values}


class QdiiTest(unittest.TestCase):
    def test_asset_legend_matches_segments_without_inflating_small_holdings(self):
        data = pd.DataFrame([
            holding(asset_class="金融债", full_market_value=70),
            holding(asset_class="股票", full_market_value=19.75),
            holding(asset_class="股票型基金", full_market_value=0.25),
            holding(asset_class="活期存款", full_market_value=10),
            holding(asset_class="其它", full_market_value=-6),
        ])
        rows, _ = qdii.split_books(data, True)
        card = html.fromstring(qdii_view._summary("太保投资香港", rows))
        segments = card.find_class("q-bar")[0].findall("i")
        keys = card.find_class("q-legend")[0].findall("div/i")
        self.assertEqual([key.tail for key in keys], ["债券", "股票", "基金", "现金及货基"])
        self.assertEqual(len({key.get("class") for key in keys}), 4)
        for segment, key, share in zip(segments, keys, [0.7, 0.1975, 0.0025, 0.1], strict=True):
            self.assertEqual(segment.get("class"), key.get("class"))
            self.assertIn(f"width:{share:.5%}", segment.get("style"))

    def test_scope_requires_both_book_and_mandate(self):
        data = pd.DataFrame([
            holding(), holding(mandate_type="委托国寿", fund_book_name="传统保险产品QDII（国寿委托专户）"),
            holding(mandate_type="委托国寿", fund_book_name="传统浦发委托国寿资产"),
            holding(mandate_type="直投", fund_book_name="自有工行境外QDII"),
            holding(mandate_type="委托华泰", fund_book_name="华泰专户", asset_code="02580.STK.SHSC"),
            holding(fund_book_name="传统工行境外ODI"),
            holding(mandate_type="委托太平资产香港", fund_book_name="分红一工行境外股票"),
            holding(asset_code="02580.STK.SZSC"),
        ])
        rows, excluded = qdii.split_books(data, True)
        self.assertEqual(rows.trustee.tolist(), ["太保投资香港", "国寿富兰克林"])
        self.assertEqual(excluded.index.tolist(), [5, 6, 7])
        self.assertNotIn("trustee", data)

    def test_exclusion_removes_exits_and_capital_only_for_special_codes(self):
        data = pd.DataFrame([
            holding(), holding(full_market_value=0, comprehensive_income_ytd=-0.5),
            holding(asset_code="02460.STK.HK", asset_name="华润饮料"),
            holding(asset_code="US001.STK.XNYS", asset_name="美股", comprehensive_income_ytd=0.3),
            holding(asset_class="其它", asset_code="fee", full_market_value=-0.1,
                    comprehensive_income_ytd=-0.1, avg_capital_ytd=0),
        ])
        rows, _ = qdii.split_books(data, True)
        positions = qdii.holdings(rows)
        self.assertEqual(len(positions), 3)
        self.assertEqual(positions.loc[positions.security.eq("02580.STK.HK"), "income"].item(), -1.5)
        filtered = qdii.overview(rows.loc[~rows.special])
        self.assertAlmostEqual(filtered["value"], 1.9)
        self.assertAlmostEqual(filtered["rate"], 0.2 / 3)
        self.assertAlmostEqual(qdii.overview(qdii.split_books(data, False)[0])["income"], 0.5)

    def test_bond_duration_and_partial_coverage(self):
        bond = dict(asset_class="金融债", asset_code="XS01.BOND.OTH", asset_name="测试债")
        rows, _ = qdii.split_books(pd.DataFrame([
            holding(**bond, duration=0), holding(**bond, duration=3),
            holding(**bond, duration=6, full_market_value=4),
        ]), True)
        line = qdii.holdings(rows).iloc[0]
        self.assertEqual(line.duration, 5)
        self.assertEqual(line.coverage, 0.75)
        rows["duration"] = 0
        self.assertIn("加权久期 未提供", qdii_view.dashboard_html(rows, False, qdii.holdings(rows)))

    def test_real_snapshot_reconciles_and_controls_work(self):
        data = pd.read_parquet(SNAPSHOT)
        rows, _ = qdii.split_books(data, True)
        self.assertEqual(set(rows.trustee), set(qdii.TRUSTEES))
        self.assertEqual(set(qdii.holdings(rows).segment) & {"港股", "美股"}, {"港股", "美股"})
        self.assertAlmostEqual(sum(qdii.overview(rows)["allocation"].values()), rows.full_market_value.sum())
        view = AppTest.from_string(f"""
import pandas as pd
import qdii_view
qdii_view.render_qdii(pd.read_parquet({str(SNAPSHOT)!r}), "2026-11-30", "年初以来")
""", default_timeout=20).run()
        self.assertFalse(view.exception)
        self.assertTrue(all(not item.proto.expanded for item in view.expander))
        self.assertEqual(len(view.dataframe), 0)
        self.assertEqual(len(view.get("download_button")), 0)
        view.session_state["detail-qdii-positions"] = True
        view.run()
        self.assertEqual(len(view.dataframe), 1)
        self.assertEqual(len(view.get("download_button")), 1)
        initial = len(view.dataframe[0].value)
        view.session_state["detail-qdii-positions"] = True
        view.toggle[0].set_value(True).run()
        self.assertFalse(view.exception)
        self.assertEqual(len(view.dataframe[0].value), initial - 2)
        view.session_state["detail-qdii-positions"] = True
        view.session_state["detail-qdii-audit"] = True
        view.radio[0].set_value("国寿富兰克林").run()
        self.assertFalse(view.exception)
        self.assertEqual(set(view.dataframe[1].value["受托机构"]), {"国寿富兰克林"})
