import unittest
from pathlib import Path

import pandas as pd
from lxml import html
from streamlit.testing.v1 import AppTest

import app
import equity_property as ep
import equity_property_view as view


SNAPSHOTS = Path(__file__).resolve().parents[1] / "data" / "snapshot_parquet"
NOV = "2026-11-30"
LATEST = "2026-12-24"


def snapshot(date):
    return pd.read_parquet(SNAPSHOTS / f"{date}.parquet")


class EquityPropertyTest(unittest.TestCase):
    def test_overview_uses_exact_report_classes(self):
        labels = ["未上市企业股权", "股权基金", "股权计划", "不动产基金", "不动产直投", "公募REITS",
                  "长股投股票", "已上市股票", "股票", "持有型不动产ABS", "不动产债权计划", "股权类产品"]
        summary = app.enrich_asset_class_display(pd.DataFrame({"asset_class": labels}))
        self.assertEqual(summary.asset_theme.tolist(), ["股权"] * 3 + ["不动产"] * 3 + ["常规品种"] * 6)
        self.assertCountEqual(app.include_focus_asset_labels(summary, []), summary.asset_class_display[:6])
        self.assertEqual(app.asset_class_theme(" 公募REITs "), "不动产")

    def test_november_report_controls(self):
        # November report, 总表 rows 15–17 and 24–26, columns C, G and I (亿元).
        controls = {
            "未上市企业股权": (95.9557731692, 37.2457977928, 37.2458250553),
            "股权基金": (203.3411747302, 6.6921901327, 7.1425268968),
            "股权计划": (11.6872257963, .0817039276, .0817039276),
            "不动产直投": (53.3859445919, .564422625, .564422625),
            "不动产基金": (59.5719975831, .3115112177, .3115112177),
            "公募REITS": (3.3910950165, .1445891539, -.063587923),
        }
        source = snapshot(NOV)
        rows = ep.report_rows(source, True)
        self.assertNotIn("theme", source)
        self.assertEqual(set(rows.asset_class), set(controls))
        summary = ep.product_summary(rows, ep.rate_balances(rows, NOV))
        by_class = summary.set_index("asset_class")
        for product, amounts in controls.items():
            for column, value in zip(["full_market_value", *ep.YTD_INCOME], amounts):
                with self.subTest(product=product, column=column):
                    self.assertAlmostEqual(by_class.loc[product, column], value, places=8)
        totals = summary[summary.asset_class.eq("合计")].set_index("theme")
        self.assertAlmostEqual(totals.loc["股权", "average_balance"], 303.39562941570836)
        self.assertAlmostEqual(totals.loc["不动产", "average_balance"], 114.72933425982502)
        self.assertEqual(set(ep.direct_property(rows).index), {"物权", "其他应收款", "贷款"})
        self.assertAlmostEqual(ep.direct_property(rows).sum(), controls["不动产直投"][0])

    def test_november_rates_match_all_six_products_and_both_subtotals(self):
        # Cached formula values in 总表!E14:F17 and E23:F26 before display rounding.
        controls = {
            ("股权", "合计"): (.15828007184561416, .1598994300802154),
            ("股权", "未上市企业股权"): (.3900165753439362, .39001686082115816),
            ("股权", "股权基金"): (.038951301601480214, .041572446962396106),
            ("股权", "股权计划"): (.007561313446965845, .007561313446965845),
            ("不动产", "合计"): (.009703689310629714, .007724228110281619),
            ("不动产", "不动产直投"): (.011519204502720242, .011519204502720242),
            ("不动产", "不动产基金"): (.0058879893926412135, .0058879893926412135),
            ("不动产", "公募REITS"): (.04429894960863798, -.019481946748530987),
        }
        source = snapshot(NOV)
        source["avg_capital_ytd"] = 0.  # No use of time-weighted capital in the report rates.
        for ytd in (True, False):
            rows = ep.report_rows(source, ytd)
            summary = ep.product_summary(rows, ep.rate_balances(rows, NOV)).set_index(["theme", "asset_class"])
            self.assertEqual(set(summary.index), set(controls))
            for key, rates in controls.items():
                with self.subTest(view_ytd=ytd, key=key):
                    for column, expected in zip(["finance_rate", "income_rate"], rates):
                        self.assertAlmostEqual(summary.loc[key, column], expected, places=12)

    def test_rate_balances_keep_restatements_separate_from_holdings(self):
        dates = pd.period_range("2025-12", "2026-11", freq="M").to_timestamp(how="end")
        data = pd.concat([snapshot(d.strftime("%Y-%m-%d")) for d in dates], ignore_index=True)
        rows = ep.report_rows(data, True)
        before = rows.copy()
        basis = ep.rate_balances(rows, NOV)
        self.assertEqual(len(basis), 72)
        self.assertFalse(basis.isna().any().any())
        changes = basis.loc[basis.difference.abs().gt(0), "difference"]
        self.assertEqual(changes.groupby(level=0).size().to_dict(),
                         {"2025-12-31": 3, "2026-01-31": 3, "2026-05-31": 2})
        self.assertAlmostEqual(changes["2026-05-31", "股权基金"], -.1)
        self.assertAlmostEqual(changes["2026-05-31", "不动产基金"], .1)
        self.assertAlmostEqual(changes["2026-01-31", "股权基金"], 1.6548695322)
        pd.testing.assert_frame_equal(rows, before)

    def test_rate_cutoff_interim_and_new_year(self):
        data = pd.concat([snapshot(d) for d in ["2024-12-31", "2025-01-31", NOV,
                                                "2026-12-03", "2026-12-17", LATEST]], ignore_index=True)
        rows = ep.report_rows(data, False)
        january = "2025-01-31"
        basis = ep.rate_balances(rows, january)
        self.assertTrue(basis.report_balance.isna().all())
        self.assertEqual(len(basis), 12)
        current = rows.loc[rows.snapshot_date.eq(january)]
        jan = ep.product_summary(current, basis).set_index("asset_class")
        fund = rows.loc[rows.asset_class.eq("股权基金")]
        avg = fund.loc[fund.snapshot_date.le(january), "full_market_value"].sum() / 2
        income = fund.loc[fund.snapshot_date.eq(january), "finance_income_ytd"].sum()
        self.assertAlmostEqual(jan.loc["股权基金", "finance_rate"], income / avg * 12)

        interim = "2026-12-17"
        basis = ep.rate_balances(rows, interim)
        self.assertEqual(len(basis), 78)
        self.assertEqual(basis.report_balance.count(), 72)
        self.assertEqual(list(basis.index.get_level_values(0).unique())[-2:], [NOV, interim])
        dec = ep.product_summary(rows.loc[rows.snapshot_date.eq(interim)], basis).set_index("asset_class")
        closing = fund.loc[fund.snapshot_date.eq(interim), "full_market_value"].sum()
        self.assertAlmostEqual(dec.loc["股权基金", "average_balance"], (187.428166805525 * 12 + closing) / 13)
        self.assertAlmostEqual(dec.loc["股权基金", "income_rate"],
                               dec.loc["股权基金", "comprehensive_income_ytd"] / dec.loc["股权基金", "average_balance"])

    def test_zero_balance_earnings_and_account_aggregation(self):
        rows = ep.report_rows(snapshot(LATEST), True)
        equity = rows[rows.theme.eq("股权")]
        self.assertEqual(len(rows), 63)
        self.assertAlmostEqual(equity.loc[equity.full_market_value.eq(0), "income"].sum(), 37.0906239592)
        assets = ep.positions(equity)
        self.assertAlmostEqual(assets.income.sum(), equity.income.sum())
        self.assertAlmostEqual(assets.full_market_value.sum(), 309.9334005)
        top = ep.ranking(assets, True).iloc[0]
        self.assertEqual(top.full_market_value, 0)
        self.assertAlmostEqual(top.income, 36.35)
        largest = ep.ranking(assets, False)
        self.assertEqual(len(largest), 5)
        self.assertTrue(largest.full_market_value.gt(0).all())
        self.assertEqual(largest.iloc[0].asset_name, "中国互联网投资基金")
        self.assertAlmostEqual(largest.iloc[0].full_market_value, 65.31255074)
        self.assertAlmostEqual(ep.direct_property(rows)["其他应收款"], 10.47)
        self.assertAlmostEqual(ep.direct_property(rows)["贷款"], 0)

    def test_unchanged_codes_keep_income_and_absent_codes_fall_back_to_names(self):
        rows = pd.DataFrame({
            "asset_code": ["A", "A", None, "", "-"],
            "asset_name": ["甲", "甲", "乙", "丙", "乙"],
            "full_market_value": [3., 0., 1., 2., 0.],
            "income": [.5, -.6, 0., .2, .3],
        })
        assets = ep.positions(rows)
        self.assertEqual(len(assets), 3)
        self.assertAlmostEqual(assets.set_index("asset_name").loc["甲", "income"], -.1)
        self.assertEqual(ep.ranking(assets, True).asset_name.tolist(), ["乙", "丙", "甲"])
        self.assertEqual(ep.ranking(assets, False).asset_name.tolist(), ["甲", "丙", "乙"])

    def test_monthly_metrics_and_history_cutoff(self):
        data = pd.concat([snapshot(d) for d in [NOV, "2026-12-03", "2026-12-17", LATEST]], ignore_index=True)
        monthly = ep.report_rows(data, False)
        self.assertTrue(monthly.income.equals(monthly.comprehensive_income_mtd))
        self.assertTrue(monthly.finance.equals(monthly.finance_income_mtd))
        self.assertTrue(monthly.capital.equals(monthly.avg_capital_mtd))
        ytd = ep.report_rows(data, True)
        history = ep.history(ytd, "2026-12-17")
        self.assertEqual(len(history), 4)
        self.assertEqual(set(history.snapshot_date), {NOV, "2026-12-17"})
        self.assertEqual(len(ep.history(monthly, NOV)), 2)
        pd.testing.assert_frame_equal(history, ep.history(monthly, "2026-12-17"))
        chart = view._trend(history.loc[history.theme.eq("股权")], "股权")
        self.assertEqual(list(chart.data[0].x), [NOV, "2026-12-17"])
        self.assertAlmostEqual(chart.data[1].y[0], .07681666)

    def test_incomplete_data_and_nonpositive_base(self):
        frame = snapshot("2025-01-31").loc[lambda d: d.asset_class.eq("股权基金")].head(1).copy()
        frame["asset_name"] = "<i>项目</i>"
        frame["comprehensive_income_ytd"] = -1.
        rows = ep.report_rows(frame, True)
        basis = ep.rate_balances(rows, "2025-01-31")
        self.assertTrue(ep.product_summary(rows, basis).income_rate.isna().all())
        basis["balance"] = 0.
        rates = ep.product_summary(rows, basis)
        self.assertTrue(rates.income_rate.isna().all())
        card = html.fromstring(view._card(rows, "股权", "收益前五", "年内", [("较年初", None)], rates.iloc[-1]))
        self.assertIn("较年初 —", card.text_content())
        self.assertIn("<i>项目</i>", card.text_content())
        self.assertFalse(card.findall(".//i"))
        self.assertIn("未提供", view._card(rows.iloc[0:0], "不动产", "账户", "年内", [], None))

    def test_streamlit_switches_modes_and_opens_detail_lazily(self):
        at = AppTest.from_string(f"""
import pandas as pd
import equity_property as ep
import equity_property_view as view
data = pd.read_parquet({str(SNAPSHOTS / (NOV + ".parquet"))!r})
view.render_equity_property(ep.report_rows(data, True), "{NOV}", "年初以来", "", pd.Series(dtype=float))
""", default_timeout=15).run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.dataframe), 0)
        for rate in ("15.83%", "15.99%", "0.97%", "0.77%"):
            self.assertIn(rate, at.get("html")[0].proto.body)
        for option, text in [("品种", "公募 REITs"), ("账户", "分红一"), ("余额前五", "中国互联网投资基金"),
                             ("收益前五", "合肥长鑫项目"), ("历史趋势", "不动产直投")]:
            at.radio(key="equity-property-view").set_value(option).run()
            self.assertFalse(at.exception)
            self.assertIn(text, at.get("html")[0].proto.body)
        self.assertEqual(len(at.get("plotly_chart")), 2)
        at.session_state["detail-equity-property"] = True
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual([len(frame.value) for frame in at.dataframe], [8, 63])
        self.assertEqual(len(at.get("download_button")), 1)
        self.assertIn("年化综合收益率", at.dataframe[0].value.columns)
        at.session_state["detail-equity-property"] = True
        at.toggle(key="ep-balance-check").set_value(True).run()
        self.assertFalse(at.exception)
        self.assertEqual([len(frame.value) for frame in at.dataframe], [8, 72, 63])
