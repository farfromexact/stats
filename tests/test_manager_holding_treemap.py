import unittest
from unittest.mock import patch

import pandas as pd

from app import render_manager_holding_treemap
from manager_attribution import build_manager_attribution_rows, manager_holding_map
from tests.test_manager_attribution import source_row


class ManagerHoldingTreemapTest(unittest.TestCase):
    def test_fixed_income_duration_uses_current_positive_rows_and_reports_coverage(self):
        source = pd.DataFrame([
            dict(source_row(asset_name="重仓券", full_market_value=6), duration=10),
            dict(source_row(asset_name="重仓券", full_market_value=2), duration=4),
            dict(source_row(asset_name="重仓券", full_market_value=-1), duration=30),
            dict(source_row(asset_name="重仓券", snapshot_date="2026-06-30"), duration=25),
            dict(source_row(asset_name="缺失券", full_market_value=5), duration=None),
            dict(source_row(asset_name="债券甲", full_market_value=3), duration=6),
            dict(source_row(asset_name="债券乙", full_market_value=1), duration=2),
            dict(source_row(asset_name="债券丙", full_market_value=1), duration=0),
        ])
        data = build_manager_attribution_rows(source)
        holdings = manager_holding_map(
            data, "2026-07-31", "固收", data.iloc[0]["attribution_entity_id"],
            max_assets=2, prior_snapshot_date="2026-06-30",
        )
        with patch("app.st") as st:
            render_manager_holding_treemap(holdings, pd.DataFrame(), chart_key="fixed")
        trace = st.plotly_chart.call_args.args[0].data[0]
        nodes = dict(zip(trace.labels, trace.customdata))
        self.assertIn("%{customdata[10]}", trace.texttemplate)
        self.assertIn("%{customdata[11]}", trace.hovertemplate)
        self.assertEqual(nodes["重仓券"][10], "<br>久期 8.50年")
        self.assertEqual(nodes["缺失券"][10], "<br>久期 —")
        self.assertEqual(nodes["其他企业债持仓（3项）"][10], "<br>加权久期 5.00年")
        self.assertIn("80.00%", nodes["其他企业债持仓（3项）"][11])
        self.assertIn("加权久期 7.33年", nodes["企业债"][11])

    def test_compact_text_layout_keeps_small_holding_labels_readable(self):
        holdings = pd.DataFrame(
            [
                {
                    "prior_snapshot_date": "2026-07-31",
                    "asset_class": "股票",
                    "holding_label": "测试资产",
                    "holding_kind": "单项资产",
                    "holding_count": 1,
                    "full_market_value": 1.0,
                    "market_value_share": 1.0,
                    "prior_full_market_value": 0.8,
                    "monthly_position_flow_delta": 0.1,
                    "comprehensive_income_mtd": 0.02,
                    "avg_capital_mtd": 0.5,
                    "comprehensive_return_mtd": 0.04,
                    "comprehensive_income_ytd": 0.1,
                    "avg_capital_ytd": 1.0,
                    "comprehensive_return_ytd": 0.1,
                    "position_change_status": "increase",
                }
            ]
        )

        with (
            patch("app.st.markdown"),
            patch("app.st.caption"),
            patch("app.st.plotly_chart") as plotly_chart,
        ):
            render_manager_holding_treemap(
                holdings,
                pd.DataFrame(),
                chart_key="manager-holding-map-test",
            )

        figure = plotly_chart.call_args.args[0]
        self.assertEqual(
            figure.data[0].texttemplate,
            "<b>%{label}</b><br>%{customdata[2]} %{customdata[6]}",
        )
        self.assertEqual(figure.layout.uniformtext.minsize, 10)
        self.assertEqual(figure.layout.uniformtext.mode, "hide")

    def test_period_choice_updates_holding_map_values_and_tooltip(self):
        holdings = pd.DataFrame(
            [
                {
                    "prior_snapshot_date": "2026-07-31",
                    "asset_class": "股票",
                    "holding_label": "测试资产",
                    "holding_kind": "单项资产",
                    "holding_count": 1,
                    "full_market_value": 1.0,
                    "market_value_share": 1.0,
                    "prior_full_market_value": 0.8,
                    "monthly_position_flow_delta": 0.1,
                    "comprehensive_income_mtd": 0.02,
                    "avg_capital_mtd": 0.5,
                    "comprehensive_return_mtd": 0.04,
                    "comprehensive_income_ytd": 0.1,
                    "avg_capital_ytd": 1.0,
                    "comprehensive_return_ytd": 0.1,
                    "position_change_status": "increase",
                }
            ]
        )

        with (
            patch("app.st.markdown"),
            patch("app.st.caption"),
            patch("app.st.plotly_chart") as plotly_chart,
        ):
            render_manager_holding_treemap(
                holdings,
                pd.DataFrame(),
                chart_key="manager-holding-map-mtd-test",
                period_choice="单月复盘",
            )

        trace = plotly_chart.call_args.args[0].data[0]
        self.assertIn("MTD 综合收益", trace.hovertemplate)
        self.assertNotIn("YTD 综合收益", trace.hovertemplate)
        self.assertEqual(trace.customdata[0][3], "+0.02 亿")
        self.assertEqual(trace.customdata[0][4], "4.00%")


if __name__ == "__main__":
    unittest.main()
