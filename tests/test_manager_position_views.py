import unittest
from unittest.mock import patch

import pandas as pd

from manager_position_views import (
    peer_history_coverage_caption, position_peer_history, render_position_peer_comparison,
)


def row(name, asset_class, value, date="2026-07-31", scope="委内", board="权益", status="official", included=True):
    return dict(attribution_entity_id=f"{scope}::{name}", attribution_entity_name=name,
                attribution_scope=scope, attribution_board=board, attribution_in_scope=included,
                snapshot_date=date, snapshot_month=date[:7], snapshot_status=status,
                asset_class=asset_class, full_market_value=value)


class PositionPeerHistoryTest(unittest.TestCase):
    def test_history_legend_hover_and_heatmap_keep_source_gaps_distinct(self):
        data = pd.DataFrame([
            row("甲", "股票", 10, "2026-05-31"), row("乙", "股票", 8, "2026-06-30"),
            row("甲", "股票", 11), row("乙", "股票", 6),
            row("甲", "股票", 11, "2026-08-06", status="interim"),
            row("乙", "股票", 7, "2026-08-06", status="interim"),
        ]).assign(comprehensive_income_mtd=1.2, avg_capital_mtd=5)
        with patch("manager_position_views.st") as display:
            display.radio.return_value = "委内股票"
            render_position_peer_comparison(
                data, "2026-08-06", "权益", False, "test", period="mtd", view_choice="综合收益率"
            )
        trend, heat = [call.args[0].to_dict() for call in display.altair_chart.call_args_list]
        self.assertTrue(any(p.get("bind") == "legend" for p in trend["params"]))
        self.assertTrue(any(p["select"].get("nearest") for p in trend["params"]))
        lines = next(layer for layer in trend["layer"] if layer["mark"]["type"] == "line")
        self.assertEqual(lines["encoding"]["detail"]["field"], "_segment")
        self.assertEqual(lines["encoding"]["y"]["field"], "comprehensive_return_mtd")
        segments = {
            row["_segment"] for data in trend["datasets"].values() for row in data
            if row["attribution_entity_name"] == "甲"
        }
        self.assertEqual(len(segments), 2)
        self.assertEqual(
            {p["select"]["fields"][0] for p in heat["params"]},
            {"_date_label", "attribution_entity_name"},
        )
        labels = {
            (row["attribution_entity_name"], row["_date_label"]): row["_value_label"]
            for data in heat["datasets"].values() for row in data
        }
        self.assertEqual(labels[("甲", "2026-06-30")], "未覆盖")
        self.assertEqual(labels[("甲", "2026-07-31")], "首期")
        self.assertEqual(labels[("乙", "2026-07-31")], "-2.00")
        self.assertEqual(labels[("甲", "2026-08-06 *")], "+0.00")
        self.assertIn("24.0000%", display.html.call_args.args[0])
        exported = display.download_button.call_args.args[1].decode("utf-8-sig")
        self.assertNotIn("_coverage", exported)
        self.assertNotIn("_date_label", exported)

    def test_same_manager_splits_assets_and_does_not_allocate_shared_cash(self):
        data = pd.DataFrame([row("甲", "股票", 80), row("甲", "股票型基金", 20), row("甲", "活期存款", 10)])
        history, peers = position_peer_history(data, "2026-07-31", "权益")
        values = peers.set_index("peer_group")["investment_value"].to_dict()
        self.assertEqual(values, {"委内股票": 80, "委内权益产品": 20})
        self.assertTrue(history["investment_share"].isna().all())

    def test_external_keeps_products_and_direct_in_one_trustee_group(self):
        data = pd.DataFrame([row("机构", "股票", 70, scope="委外"), row("机构", "股票型基金", 10, scope="委外"), row("机构", "活期存款", 20, scope="委外")])
        history, peers = position_peer_history(data, "2026-07-31", "权益")
        self.assertEqual(peers["peer_group"].tolist(), ["权益委外"])
        self.assertAlmostEqual(history["investment_share"].iloc[0], .8)

    def test_fixed_groups_include_deposits_and_exclude_hierarchy_duplicates(self):
        data = pd.DataFrame([row("甲", "存款", 100, board="固收"), row("乙", "债券型基金", 30, board="固收"), row("机构", "企业债", 40, board="固收", scope="委外"), row("乙", "债券型基金", 999, board="固收", included=False)])
        history, peers = position_peer_history(data, "2026-07-31", "固收")
        self.assertEqual(set(peers["peer_group"]), {"委内固收直投", "委内固收产品", "固收委外"})
        self.assertAlmostEqual(history["investment_value"].sum(), 170)

    def test_missing_snapshot_is_not_a_zero_or_a_cross_gap_change(self):
        data = pd.DataFrame([row("甲", "股票", 10, "2026-05-31"), row("乙", "股票", 20, "2026-06-30"), row("甲", "股票", 30, "2026-07-31")])
        history, _ = position_peer_history(data, "2026-07-31", "权益")
        a = history[history["attribution_entity_name"].eq("甲")]
        self.assertTrue(a["market_value_change"].isna().all())
        self.assertTrue(pd.isna(a.loc[a.snapshot_date.eq("2026-06-30"), "investment_value"].iloc[0]))

    def test_latest_interim_is_automatic_and_bounded_by_selected_date(self):
        data = pd.DataFrame([row("甲", "股票", 10), row("甲", "股票", 20, "2026-08-06", status="interim"), row("甲", "股票", 999, "2026-08-31")])
        history, _ = position_peer_history(data, "2026-08-06", "权益")
        self.assertEqual(history.snapshot_date.tolist(), ["2026-07-31", "2026-08-06"])
        history, _ = position_peer_history(data, "2026-08-06", "权益", True)
        self.assertEqual(history.snapshot_date.tolist(), ["2026-07-31", "2026-08-06"])
        self.assertEqual(history.market_value_change.iloc[-1], 10)

    def test_latest_interim_compares_to_formal_month_end_not_previous_interim(self):
        data = pd.DataFrame([
            row("甲", "股票", 10), row("甲", "股票", 20, "2026-08-06", status="interim"),
            row("甲", "股票", 25, "2026-08-27", status="interim"),
            row("甲", "股票", 40, "2026-09-03", status="interim"),
        ])
        history, _ = position_peer_history(data, "2026-09-03", "权益")
        self.assertEqual(history.snapshot_date.tolist(), ["2026-07-31", "2026-09-03"])
        self.assertEqual(history.market_value_change.iloc[-1], 30)
        self.assertEqual(history.baseline_snapshot_date.iloc[-1], "2026-07-31")
        data = pd.concat([data, pd.DataFrame([row("甲", "股票", 32, "2026-08-31")])], ignore_index=True)
        history, _ = position_peer_history(data, "2026-09-03", "权益")
        self.assertEqual(history.market_value_change.iloc[-1], 8)
        self.assertEqual(history.baseline_snapshot_date.iloc[-1], "2026-08-31")

    def test_formal_date_does_not_append_older_interim_and_no_baseline_stays_missing(self):
        data = pd.DataFrame([row("甲", "股票", 20, "2026-07-23", status="interim"), row("甲", "股票", 30)])
        history, _ = position_peer_history(data, "2026-07-31", "权益")
        self.assertEqual(history.snapshot_date.tolist(), ["2026-07-31"])
        self.assertTrue(history.market_value_change.isna().all())
        history, _ = position_peer_history(data, "2026-07-23", "权益")
        self.assertEqual(history.snapshot_date.tolist(), ["2026-07-23"])
        self.assertTrue(history.market_value_change.isna().all())

    def test_income_stays_in_group_and_shared_adjustments_are_not_duplicated(self):
        def income_row(asset_class, value, income, capital):
            return dict(row("甲", asset_class, value), comprehensive_income_ytd=income, avg_capital_ytd=capital)
        data = pd.DataFrame([income_row("股票", 80, 8, 40), income_row("股票型基金", 20, -2, 10), income_row("其它", 0, 5, 0)])
        history, _ = position_peer_history(data, "2026-07-31", "权益")
        by_group = history.set_index("peer_group")
        self.assertEqual(by_group.loc["委内股票", "comprehensive_income_ytd"], 8)
        self.assertEqual(by_group.loc["委内权益产品", "comprehensive_income_ytd"], -2)
        self.assertAlmostEqual(by_group.loc["委内股票", "comprehensive_return_ytd"], .2)
        self.assertAlmostEqual(by_group.loc["委内权益产品", "comprehensive_return_ytd"], -.2)
        history, _ = position_peer_history(data.iloc[[0, 2]], "2026-07-31", "权益")
        self.assertEqual(history.comprehensive_income_ytd.iloc[0], 13)

    def test_coverage_caption_distinguishes_uncovered_history_from_zero(self):
        selected = pd.DataFrame(
            {
                "snapshot_date": ["2024-12-31", "2025-01-31", "2025-02-28", "2025-02-28"],
                "investment_value": [float("nan"), float("nan"), 10.0, float("nan")],
            }
        )
        caption = peer_history_coverage_caption(
            selected,
            ["2024-12-31", "2025-01-31", "2025-02-28"],
            2,
            {"2024-12-31": "monthly_monitor", "2025-01-31": "monthly_monitor"},
        )
        self.assertIn("0/2", caption)
        self.assertIn("资产配置月度监测未覆盖本组", caption)
        self.assertIn("不按零规模计算", caption)
        self.assertIn("1/2", caption)

    def test_coverage_caption_explains_partial_history_without_a_leading_gap(self):
        selected = pd.DataFrame(
            {
                "snapshot_date": ["2024-12-31", "2025-01-31"],
                "investment_value": [10.0, float("nan")],
            }
        )
        caption = peer_history_coverage_caption(
            selected,
            ["2024-12-31", "2025-01-31"],
            2,
        )
        self.assertIn("1/2", caption)
        self.assertIn("未覆盖", caption)
        self.assertIn("首期", caption)


if __name__ == "__main__":
    unittest.main()
