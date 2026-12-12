"""Exercise the real page dispatcher using a tiny in-memory validated snapshot."""
import secrets
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

import app
from review_guide import READING_TIPS
from review_navigation import GROUPS, PAGES, RELATED, scope_labels
from tests.test_manager_attribution import source_row


def review_app():
    import app
    app.main()


def sample_portfolio():
    rows = []
    for day in ["2026-11-30", "2026-12-03", "2026-12-10"]:
        for n, account in enumerate(["传统", "自有"], start=1):
            record = source_row(
                snapshot_date=day, snapshot_status="official" if day.endswith("30") else "interim",
                manager="甲" if n == 1 else "甲（科技）", asset_name=account + "债券",
                full_market_value=10 * n + int(day[-2:]), comprehensive_income_ytd=3 * n,
            )
            record.update(
                duration=1.5, account_bucket=account, market_value_year_open=10 * n,
                source_file_name=day + ".xlsx", source_row_no=n + 1,
            )
            rows.append(record)
    return pd.DataFrame(rows)


class NavigationTest(unittest.TestCase):
    def setUp(self):
        app.refresh_review_data()
        self.addCleanup(app.refresh_review_data)
        self.raw = sample_portfolio()
        self.source = self.enterContext(patch("app.load_snapshots", return_value=(self.raw, pd.DataFrame(), [])))
        self.enterContext(patch("app.data_source_signature", return_value=(("test", 1, 1),)))
        self.enterContext(patch("app.maintenance_mode_enabled", return_value=False))
        self.at = AppTest.from_function(review_app, default_timeout=30)
        self.password = secrets.token_hex(10)
        self.at.secrets["app_password"] = self.password

    def login(self):
        self.at.run()
        self.source.assert_not_called()
        self.at.text_input[0].input(self.password)
        self.at.button[0].click().run()
        self.assertFalse(self.at.exception)

    def markup(self):
        return " ".join(m.value for m in self.at.main.markdown)

    def test_directory_and_deep_links_are_consistent(self):
        self.assertEqual(len(PAGES), sum(map(len, GROUPS.values())))
        self.assertEqual(set(PAGES) - {"guide", "glossary"}, set(READING_TIPS))
        for page, targets in RELATED.items():
            self.assertIn(page, PAGES)
            self.assertTrue(set(targets).issubset(PAGES))
        self.login()
        keys = {b.key for b in self.at.sidebar.button}
        self.assertTrue({f"nav-{name}" for name in PAGES}.issubset(keys))
        self.assertFalse(self.at.dataframe)
        self.assertIn("全组合收益", self.markup())
        self.assertIn(">9.00<", self.markup())
        self.assertIn(">2.00<", self.markup())
        self.assertEqual(self.markup().count('class="desk-rank"'), 3)
        self.assertNotIn("项质量提示", self.markup())

    def test_local_account_detail_does_not_filter_home_or_change_the_period(self):
        self.login()
        at = self.at
        at.selectbox(key="home_account").set_value("自有").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.selectbox(key="账户").value, "自有")
        self.assertEqual(set(at.dataframe[0].value["账户"]), {"自有"})
        self.assertIn("6.00 亿", self.markup())
        at.selectbox(key="分析视角").set_value("时点对比").run()
        self.assertIn("12.01 至 12.10", self.markup())
        self.assertEqual(at.selectbox(key="对比数据时点").value, "2026-12-03")
        at.button(key="home-link").click().run()
        self.assertFalse(at.exception)
        self.assertIn("全组合", self.markup())
        self.assertIsNone(at.selectbox(key="home_account").value)
        self.assertIn("自有", self.markup())
        self.assertIn("传统", self.markup())
        self.assertIn(">+14.00<", self.markup())
        self.assertIn(">2.00<", self.markup())
        self.assertEqual(at.selectbox(key="分析视角").value, "时点对比")
        self.source.assert_called_once()
        pd.testing.assert_frame_equal(self.raw, sample_portfolio())

    def test_named_manager_opens_without_loading_history_and_refresh_clears_caches(self):
        self.login()
        at = self.at
        with patch("app.cached_manager_history") as history:
            at.selectbox(key="home_manager").set_value("甲（科技） · 委内 · 固收").run()
            self.assertFalse(at.exception)
            self.assertIn("主体详情｜甲（科技）", self.markup())
            self.assertEqual(at.session_state["review_entity"], "委内::甲（科技）")
            at.radio(key="manager-attribution-focus").set_value(False).run()
            self.assertFalse(at.exception)
            history.assert_not_called()
            with patch("app.render_position_peer_comparison") as peers:
                at.toggle(key="show-peer-history").set_value(True).run()
                history.assert_called_once()
                peers.assert_called_once()
        at.button(key="home-link").click().run()
        self.assertIsNone(at.selectbox(key="home_manager").value)
        replacement = sample_portfolio()
        replacement["manager"] = "新经理"
        self.source.return_value = (replacement, pd.DataFrame(), [])
        next(b for b in at.sidebar.button if b.label == "刷新数据").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.selectbox(key="home_manager").options, ["新经理 · 委内 · 固收"])
        self.assertEqual(self.source.call_count, 2)

    def test_return_from_help_restores_named_manager(self):
        self.login()
        at = self.at
        at.selectbox(key="home_manager").set_value("甲（科技） · 委内 · 固收").run()
        at.button(key="terms-link").click().run()
        at.button(key="nav-guide").click().run()
        at.button(key="return-link").click().run()
        self.assertFalse(at.exception)
        self.assertIn("主体详情｜甲（科技）", self.markup())

    def test_catalog_needs_complete_opening_values(self):
        self.raw.loc[self.raw.index[-1], "market_value_year_open"] = float("nan")
        self.login()
        self.assertNotIn("年初以来", self.at.selectbox(key="分析视角").options)
        self.at.selectbox(key="review_date").set_value("2026-12-03").run()
        self.assertIn("年初以来", self.at.selectbox(key="分析视角").options)

    def test_guided_monthly_review_and_period_specific_scopes(self):
        self.login()
        self.at.button(key="nav-guide").click().run()
        next(b for b in self.at.main.button if "看总体表现" in b.label).click().run()
        self.assertFalse(self.at.exception)
        self.assertEqual(self.at.selectbox(key="分析视角").value, "单月复盘")
        self.assertIn("2026-11-30", self.markup())
        args = ("2026-12-10", "年初以来", "2026-11-30", "2025-12-31")
        self.assertEqual(dict(scope_labels("overview", *args))["市值比较基准"], "2025-12-31")
        self.assertEqual(dict(scope_labels("manager-attribution", *args))["市值比较基准"], "2026-11-30")
        self.assertNotIn("收益期间", dict(scope_labels("duration-overview", *args)))
        plan = dict(scope_labels("return-plan", "2026-12-10", "单月复盘", "2026-11-30"))
        self.assertEqual(plan["收益期间"], "01.01 至 12.10")
