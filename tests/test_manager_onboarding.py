"""Regression coverage for single-manager entry and period-safe labels."""

import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

import app
from tests.test_manager_attribution import source_row


def manager_page():
    import streamlit as st
    import app

    # The router decides which history to load before rendering the module.
    st.session_state["focus_at_page_entry"] = st.session_state.get("review_focus")
    app.render_manager_attribution_dashboard(
        st.session_state["rows"], "2026-12-10", app.SNAPSHOT_COMPARISON_MODE, "2026-12-03"
    )


def sample_rows():
    records = []
    for date in ["2026-12-03", "2026-12-10"]:
        for manager in ["甲", "乙"]:
            records.append(source_row(
                snapshot_date=date, snapshot_status="interim", manager=manager,
                asset_name=f"{manager}持仓", full_market_value=12.0 if date.endswith("10") else 10.0,
            ))
        records.append(source_row(
            snapshot_date=date, snapshot_status="interim", manager="丙",
            asset_name="丙持仓", asset_major_class="权益", trade_strategy="交易", asset_class="股票",
        ))
    return app.build_manager_attribution_rows(pd.DataFrame(records))


class ManagerOnboardingTest(unittest.TestCase):
    def test_month_alignment_requires_the_immediately_preceding_month_end(self):
        self.assertTrue(app._manager_month_aligned("2024-03-07", "2024-02-29"))
        self.assertTrue(app._manager_month_aligned("2026-01-15", "2025-12-31"))
        for baseline in ["2026-12-03", "2026-10-31", "2026-12-31", ""]:
            self.assertFalse(app._manager_month_aligned("2026-12-10", baseline))

    def test_home_selection_drives_detail_and_only_selected_view_is_computed(self):
        page = AppTest.from_function(manager_page, default_timeout=30)
        page.session_state["rows"] = sample_rows()
        page.session_state["review_board"] = "固收"
        page.session_state["review_focus"] = True
        page.session_state["review_entity"] = "委内::甲"
        with patch("app.render_position_peer_comparison") as peers:
            page.run()
            self.assertFalse(page.exception)
            peers.assert_not_called()
            self.assertEqual(page.selectbox[0].value, "委内::甲")
            self.assertIn("主体详情｜甲", " ".join(x.value for x in page.markdown))
            self.assertTrue(any("2026-12-01" in x.value for x in page.info))
            labels = " ".join(x.value for x in [*page.markdown, *page.caption])
            self.assertIn("市值变化扣本月收益", labels)
            self.assertNotIn("2026-12-03 月末", labels)
            page.selectbox[0].set_value("委内::乙").run()
            self.assertEqual(page.session_state["review_entity"], "委内::乙")
            with patch("app.manager_asset_detail") as detail:
                page.radio(key="manager-attribution-focus").set_value(False).run()
                self.assertFalse(page.exception)
                self.assertFalse(page.session_state["focus_at_page_entry"])
                peers.assert_not_called()
                grid = page.dataframe[0].value
                self.assertIn("市值变化扣本月收益(亿)", grid)
                self.assertEqual(grid["MTD综合收益(亿)"].tolist(), [1.0, 1.0])
                self.assertEqual(grid["MTD收益率"].tolist(), [0.1, 0.1])
                self.assertEqual(grid["较对比时点变化(亿)"].tolist(), [2.0, 2.0])
                page.toggle(key="show-peer-history").set_value(True).run()
                peers.assert_called_once()
                detail.assert_not_called()
                self.assertFalse(page.selectbox)
            page.radio(key="manager-attribution-focus").set_value(True).run()
            self.assertTrue(page.session_state["focus_at_page_entry"])
            self.assertEqual(page.selectbox[0].value, "委内::乙")
            page.radio(key="manager-attribution-board").set_value("权益").run()
            self.assertFalse(page.exception)
            self.assertEqual(page.session_state["review_board"], "权益")
            self.assertEqual(page.selectbox[0].value, "委内::丙")

            # An unavailable selection must not silently become another manager.
            page.session_state["review_entity"] = "委内::其他主体"
            page.run()
            self.assertFalse(page.exception)
            self.assertIsNone(page.selectbox[0].value)
            self.assertTrue(any("未找到" in x.value for x in page.info))
            self.assertFalse(any("主体详情" in x.value for x in page.markdown))

    def test_manager_grid_matches_selection_after_metric_sort_and_preserves_prior_only_rows(self):
        rows = sample_rows()
        current, prior = "2026-12-10", "2026-12-03"
        summary = app.manager_attribution_summary(rows, current, "固收")
        changes = app.manager_attribution_change_summary(rows, current, prior, "固收")
        summary.loc[summary.attribution_entity_name == "甲", "comprehensive_return_ytd"] = 0.31
        previous = changes.iloc[[0]].assign(
            attribution_entity_id="委内::上期", attribution_entity_name="上期", current_full_market_value=0.0,
            full_market_value_delta=-10.0, estimated_flow=-10.0,
        )
        state = {"grid": {"selection": {"rows": [0]}}}
        with (
            patch("app.st.session_state", state),
            patch("app.st.markdown"),
            patch("app.st.caption"),
            patch("app.st.dataframe") as table,
        ):
            app.render_manager_comparison_table(
                pd.concat([changes, previous]), current, prior, "grid",
                summary=summary, comparison_mode=app.YEAR_TO_DATE_MODE, view_choice="综合收益率",
            )
            display = table.call_args.args[0].data
            self.assertEqual(display["投资经理/受托机构"].tolist(), ["甲", "乙", "上期"])
            self.assertEqual(display["YTD综合收益(亿)"].iloc[0], 2.0)
            self.assertEqual(display["YTD收益率"].iloc[0], 0.31)
            self.assertTrue(pd.isna(display["YTD收益率"].iloc[-1]))
            self.assertTrue(pd.isna(display["YTD综合收益(亿)"].iloc[-1]))
            self.assertIn("仅基准日", display["委内/委外"].iloc[-1])
            table.call_args.kwargs["on_select"]()
            self.assertTrue(state["review_focus"])
            self.assertEqual(state["review_entity"], "委内::甲")

    def test_grid_keeps_returns_when_month_end_is_missing(self):
        summary = app.manager_attribution_summary(sample_rows(), "2026-12-10", "固收")
        with patch("app.st.markdown"), patch("app.st.caption"), patch("app.st.dataframe") as table:
            app.render_manager_comparison_table(
                pd.DataFrame(), "2026-12-10", "", "grid", summary=summary,
                comparison_mode=app.YEAR_TO_DATE_MODE,
            )
        display = table.call_args.args[0].data
        self.assertEqual(len(display), 2)
        self.assertIn("YTD收益率", display)
        self.assertNotIn("较上月末变化(亿)", display)

    def test_interim_baseline_keeps_reconciliation_but_omits_trading_badges(self):
        rows = sample_rows()
        holdings = app.manager_holding_map(
            rows, "2026-12-10", "固收", "委内::甲", prior_snapshot_date="2026-12-03"
        )
        with patch("app.st.markdown"), patch("app.st.caption"), patch("app.st.plotly_chart") as chart:
            app.render_manager_holding_treemap(holdings, pd.DataFrame(), "test-holdings", aligned=False)
        trace = chart.call_args.args[0].data[0]
        self.assertNotIn("上月末", trace.hovertemplate)
        self.assertTrue(len(trace.customdata))
        for node in trace.customdata:
            self.assertEqual(node[6], "")
            self.assertEqual(node[7], "2026-12-03")
            self.assertIn("+1.00 亿", node[9])
            self.assertIn("仅供对账", node[9])
